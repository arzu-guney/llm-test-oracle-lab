"""Generation tests use a fake provider. They do not call an API or execute tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from oracle_lab.__main__ import main
from oracle_lab.config import Settings
from oracle_lab.generation.pipeline import generate_test_suite
from oracle_lab.generation.prompt import REQUIREMENT_RULE, build_messages
from oracle_lab.generation.records import GenerationRun
from oracle_lab.generation.validate import provider_response_schema
from oracle_lab.llm.errors import (
    GenerationFailed,
    GenerationValidationError,
    MissingCredentialsError,
    ProviderError,
)
from oracle_lab.llm.openai_adapter import OpenAICompletionClient
from oracle_lab.models import GeneratedTestCase, GeneratedTestSuite
from oracle_lab.tasks import GenerationCondition

SECRET = "sk-test-secret-value"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
TOKEN = "abcd1234"
_PRIVATE_MARKERS = (
    "reference_oracles",
    "ECOM-F1",
    "BOOK-F1",
    "discount_rate_20",
    "overlap_counts_adjacent",
    "faulty_output",
    "Expected outputs for the independent scenario suite",
)


class FakeClient:
    def __init__(self, text: str = "", error: Exception | None = None) -> None:
        self.text = text
        self.error = error
        self.calls: list[dict[str, object]] = []

    def complete_text(self, **kwargs: object) -> str:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.text


def _settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    for key in (
        "ORACLE_LAB_LLM_PROVIDER",
        "ORACLE_LAB_LLM_MODEL",
        "ORACLE_LAB_LLM_TEMPERATURE",
        "ORACLE_LAB_LLM_SEED",
        "ORACLE_LAB_LLM_API_KEY",
        "ORACLE_LAB_LLM_BASE_URL",
        "ORACLE_LAB_EXPERIMENTS_DIR",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ORACLE_LAB_LLM_PROVIDER", env.get("provider", "openai"))
    monkeypatch.setenv("ORACLE_LAB_LLM_MODEL", env.get("model", "fake-model"))
    monkeypatch.setenv("ORACLE_LAB_LLM_API_KEY", env.get("key", SECRET))
    if "temperature" in env:
        monkeypatch.setenv("ORACLE_LAB_LLM_TEMPERATURE", env["temperature"])
    if "seed" in env:
        monkeypatch.setenv("ORACLE_LAB_LLM_SEED", env["seed"])
    return Settings(_env_file=None)


def _case(name: str, source: str, kind: str = "assertion") -> dict[str, str]:
    return {
        "test_id": name.removeprefix("test_").replace("_", "-"),
        "name": name,
        "target": "pricing.calculate_discount",
        "source": source,
        "oracle_kind": kind,
        "oracle_description": "The assertion states a requirement. It is not a verified oracle.",
    }


def _valid_payload() -> str:
    discount = (
        "from decimal import Decimal\n"
        "from pricing import calculate_discount\n"
        "\n"
        "def test_discount_at_one_hundred_is_zero():\n"
        "    assert calculate_discount(Decimal('100.00')) == Decimal('0.00')\n"
    )
    rejected = (
        "import pytest\n"
        "from decimal import Decimal\n"
        "from pricing import calculate_discount\n"
        "\n"
        "def test_negative_subtotal_is_rejected():\n"
        "    with pytest.raises(ValueError):\n"
        "        calculate_discount(Decimal('-1.00'))\n"
    )
    return json.dumps(
        {
            "cases": [
                _case("test_discount_at_one_hundred_is_zero", discount),
                _case("test_negative_subtotal_is_rejected", rejected, "exception"),
            ]
        }
    )


def _prompt_text(task: str, condition: GenerationCondition) -> str:
    messages = build_messages(task, condition)
    return "\n".join(message["content"] for message in messages)


def test_prompts_follow_the_allow_list_and_omit_private_oracles() -> None:
    spec_only = _prompt_text("ecommerce", GenerationCondition.SPECIFICATION_ONLY)
    with_code = _prompt_text("ecommerce", GenerationCondition.SPECIFICATION_AND_IMPLEMENTATION)
    booking_spec = _prompt_text("booking", GenerationCondition.SPECIFICATION_ONLY)
    booking_code = _prompt_text("booking", GenerationCondition.SPECIFICATION_AND_IMPLEMENTATION)

    assert REQUIREMENT_RULE in spec_only
    assert "Prompt-Version: v1" in spec_only
    assert "===== FILE specifications/ecommerce_pricing.md =====" in spec_only
    assert "===== FILE sample_projects/ecommerce/pricing.py =====" not in spec_only
    assert "def _money_input" not in spec_only
    assert "def _money_input" in with_code
    assert "def _require_interval" not in booking_spec
    assert "def _require_interval" in booking_code
    for prompt in (spec_only, with_code, booking_spec, booking_code):
        for marker in _PRIVATE_MARKERS:
            assert marker not in prompt


def test_provider_schema_uses_the_generated_case_fields() -> None:
    schema = provider_response_schema()
    properties = schema["properties"]["cases"]["items"]["properties"]  # type: ignore[index]
    assert set(properties) == set(GeneratedTestCase.model_fields)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"provider": "unset"}, "ORACLE_LAB_LLM_PROVIDER"),
        ({"model": " "}, "ORACLE_LAB_LLM_MODEL"),
        ({"key": ""}, "ORACLE_LAB_LLM_API_KEY"),
    ],
)
def test_missing_credentials_do_not_call_the_provider(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    overrides: dict[str, str],
    message: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch, **overrides)
    client = FakeClient(_valid_payload())
    with pytest.raises(MissingCredentialsError, match=message):
        generate_test_suite(
            "ecommerce",
            "specification_only",
            settings=settings,
            client=client,
            now=NOW,
            run_token=TOKEN,
        )
    assert client.calls == []
    assert not (tmp_path / "experiments").exists()


def test_successful_response_is_stored_separately_from_the_raw_text(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch, temperature="0", seed="7")
    client = FakeClient(_valid_payload())
    run = generate_test_suite(
        "ecommerce",
        "specification_only",
        settings=settings,
        client=client,
        now=NOW,
        run_token=TOKEN,
    )
    output = tmp_path / run.output_dir
    assert run.validation_status.value == "validated"
    assert run.case_count == 2
    assert run.model == "fake-model"
    assert run.condition == "specification_only"
    assert run.prompt_version == "v1"
    assert (output / "prompt.txt").is_file()
    assert (output / "raw_response.txt").read_text(encoding="utf-8") == _valid_payload()
    suite_text = (output / "suite.json").read_text(encoding="utf-8")
    suite = GeneratedTestSuite.model_validate_json(suite_text)
    assert suite.suite_id == run.run_id
    assert suite.provenance.prompt_path == run.prompt_path
    assert suite.provenance.raw_response_path == run.raw_response_path
    assert suite.provenance.model == "fake-model"
    assert suite.provenance.temperature == 0
    assert suite.provenance.seed == 7
    stored = GenerationRun.model_validate_json((output / "run.json").read_text(encoding="utf-8"))
    assert stored == run
    assert client.calls[0]["model"] == "fake-model"
    response_format = client.calls[0]["response_format"]
    assert isinstance(response_format, dict)
    assert response_format["type"] == "json_schema"
    for file_path in output.iterdir():
        assert SECRET not in file_path.read_text(encoding="utf-8")


def test_malformed_schema_and_syntax_failures_keep_the_raw_response(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch)
    malformed = FakeClient("this is not json")
    with pytest.raises(GenerationFailed, match="not valid JSON"):
        generate_test_suite(
            "ecommerce",
            settings=settings,
            client=malformed,
            now=NOW,
            run_token="aaaa1111",
        )
    failed = tmp_path / "experiments" / "runs"
    raw_files = list(failed.glob("*/raw_response.txt"))
    assert len(raw_files) == 1
    assert raw_files[0].read_text(encoding="utf-8") == "this is not json"
    assert not list(failed.glob("*/suite.json"))
    recorded_text = raw_files[0].with_name("run.json").read_text(encoding="utf-8")
    recorded = GenerationRun.model_validate_json(recorded_text)
    assert recorded.validation_status.value == "failed"

    incomplete = FakeClient(json.dumps({"cases": [{"test_id": "case-1"}]}))
    with pytest.raises(GenerationFailed, match="does not match"):
        generate_test_suite(
            "booking",
            settings=settings,
            client=incomplete,
            now=NOW,
            run_token="bbbb2222",
        )

    syntax = "computed = 1 / 0\n\ndef test_discount_at_one_hundred_is_zero():\n    assert True\n"
    broken = FakeClient(
        json.dumps({"cases": [_case("test_discount_at_one_hundred_is_zero", syntax)]})
    )
    with pytest.raises(GenerationFailed, match="does not match"):
        generate_test_suite(
            "ecommerce",
            settings=settings,
            client=broken,
            now=NOW,
            run_token="cccc3333",
        )


def test_imports_and_targets_must_stay_inside_the_task(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch)
    leaked = (
        "import reference_oracles\n\ndef test_discount_at_one_hundred_is_zero():\n    assert True\n"
    )
    client = FakeClient(
        json.dumps({"cases": [_case("test_discount_at_one_hundred_is_zero", leaked)]})
    )
    with pytest.raises(GenerationFailed, match="outside the task boundary"):
        generate_test_suite(
            "ecommerce",
            settings=settings,
            client=client,
            now=NOW,
            run_token="dddd4444",
        )

    other_project = (
        "from validation import validate_booking\n\n"
        "def test_other_project_is_rejected():\n"
        "    validate_booking(None, None)\n"
    )
    case = _case("test_other_project_is_rejected", other_project)
    case["target"] = "validation.validate_booking"
    crossed = FakeClient(json.dumps({"cases": [case]}))
    with pytest.raises(GenerationFailed, match="outside the task"):
        generate_test_suite(
            "ecommerce",
            settings=settings,
            client=crossed,
            now=NOW,
            run_token="eeee5555",
        )


def test_provider_errors_are_recorded_without_the_api_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch)
    client = FakeClient(error=ProviderError(f"upstream failed bearer {SECRET}"))
    with pytest.raises(GenerationFailed, match="upstream failed") as caught:
        generate_test_suite(
            "ecommerce",
            settings=settings,
            client=client,
            now=NOW,
            run_token=TOKEN,
        )
    assert SECRET not in str(caught.value)
    run = caught.value.run
    assert isinstance(run, GenerationRun)
    output = tmp_path / run.output_dir
    assert SECRET not in (output / "run.json").read_text(encoding="utf-8")
    assert not (output / "raw_response.txt").exists()


def test_a_response_that_echoes_the_key_is_redacted_on_disk(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch)
    payload = json.loads(_valid_payload())
    payload["cases"][0]["oracle_description"] = f"echo {SECRET}"
    client = FakeClient(json.dumps(payload))
    run = generate_test_suite(
        "ecommerce",
        settings=settings,
        client=client,
        now=NOW,
        run_token=TOKEN,
    )
    output = tmp_path / run.output_dir
    combined = "\n".join(path.read_text(encoding="utf-8") for path in output.iterdir())
    assert SECRET not in combined
    assert run.raw_response_redacted is True


def test_existing_runs_are_not_overwritten(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch)
    client = FakeClient(_valid_payload())
    first = generate_test_suite(
        "ecommerce",
        settings=settings,
        client=client,
        now=NOW,
        run_token=TOKEN,
    )
    with pytest.raises(ValueError, match="overwrite"):
        generate_test_suite(
            "ecommerce",
            settings=settings,
            client=client,
            now=NOW,
            run_token=TOKEN,
        )
    assert (tmp_path / first.output_dir / "suite.json").is_file()


def test_response_size_limit_is_enforced(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("oracle_lab.generation.validate.MAX_MODEL_RESPONSE_CHARS", 20)
    settings = _settings(monkeypatch)
    client = FakeClient(_valid_payload())
    with pytest.raises(GenerationFailed, match="size limit"):
        generate_test_suite(
            "ecommerce",
            settings=settings,
            client=client,
            now=NOW,
            run_token=TOKEN,
        )


def _adapter_client(monkeypatch: pytest.MonkeyPatch, sdk: object) -> OpenAICompletionClient:
    for name in (
        "ORACLE_LAB_LLM_PROVIDER",
        "ORACLE_LAB_LLM_MODEL",
        "ORACLE_LAB_LLM_API_KEY",
        "ORACLE_LAB_LLM_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        llm_model="fake-model",
        llm_api_key=SECRET,
    )
    return OpenAICompletionClient(settings, sdk=sdk)


def test_adapter_scrubs_provider_exceptions(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Completions:
        def create(self, **kwargs: object) -> object:
            raise RuntimeError(f"request rejected for {SECRET}")

    class _SDK:
        class chat:  # noqa: N801 - mirrors the OpenAI client attribute
            completions = _Completions()

    client = _adapter_client(monkeypatch, _SDK())
    with pytest.raises(ProviderError, match="provider request failed") as caught:
        client.complete_text(
            model="fake-model",
            messages=[{"role": "user", "content": "hello"}],
            response_format={"type": "json_schema"},
            temperature=None,
            seed=None,
        )
    assert SECRET not in str(caught.value)


def test_adapter_reports_unsupported_structured_output(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Completions:
        def create(self, **kwargs: object) -> object:
            raise RuntimeError("response_format json_schema is unsupported")

    class _SDK:
        class chat:  # noqa: N801 - mirrors the OpenAI client attribute
            completions = _Completions()

    client = _adapter_client(monkeypatch, _SDK())
    with pytest.raises(ProviderError, match="structured output was rejected") as caught:
        client.complete_text(
            model="fake-model",
            messages=[{"role": "user", "content": "hello"}],
            response_format={"type": "json_schema"},
            temperature=None,
            seed=None,
        )
    assert SECRET not in str(caught.value)


def test_command_prints_a_validated_summary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    _settings(monkeypatch)
    monkeypatch.setattr(
        "oracle_lab.generation.pipeline.complete_text",
        lambda **kwargs: _valid_payload(),
    )
    status = main(["generate", "--task", "ecommerce", "--condition", "specification_only"])
    output = capsys.readouterr().out
    assert status == 0
    assert "Task: ecommerce-pricing" in output
    assert "Model: fake-model" in output
    assert "Condition: specification_only" in output
    assert "Cases: 2" in output
    assert "Validation: validated" in output
    assert SECRET not in output


def test_command_reports_a_provider_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    _settings(monkeypatch)

    def fail(**kwargs: object) -> str:
        raise ProviderError("upstream unavailable")

    monkeypatch.setattr("oracle_lab.generation.pipeline.complete_text", fail)
    status = main(["generate", "--task", "booking", "--condition", "specification_only"])
    captured = capsys.readouterr()
    assert status == 1
    assert "Validation: failed" in captured.out
    assert "upstream unavailable" in captured.err
    assert SECRET not in captured.out + captured.err


def test_a_prompt_that_contains_the_key_is_not_written(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch)

    def leaked_prompt(*args: object, **kwargs: object) -> list[dict[str, str]]:
        return [{"role": "user", "content": f"key {SECRET}"}]

    monkeypatch.setattr("oracle_lab.generation.pipeline.build_messages", leaked_prompt)
    client = FakeClient(_valid_payload())
    with pytest.raises(GenerationValidationError, match="API key"):
        generate_test_suite(
            "ecommerce",
            settings=settings,
            client=client,
            now=NOW,
            run_token=TOKEN,
        )
    assert client.calls == []
    assert not (tmp_path / "experiments").exists()


def test_generation_sources_do_not_execute_python() -> None:
    roots = [Path("src/oracle_lab/generation"), Path("src/oracle_lab/llm")]
    for root in roots:
        for path in root.rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            assert "exec(" not in text
            assert "eval(" not in text
            assert "import subprocess" not in text
            assert "subprocess." not in text
            assert "gpt-" not in text
            assert "compile(" not in text.replace("re.compile", "")
