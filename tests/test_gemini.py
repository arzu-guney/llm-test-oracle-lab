"""Gemini adapter tests use a fake SDK. They do not call the Gemini API."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.test_generation import NOW, SECRET, TOKEN, _settings, _valid_payload

from oracle_lab.generation.pipeline import generate_test_suite
from oracle_lab.generation.records import GenerationRun
from oracle_lab.generation.validate import response_format
from oracle_lab.llm import complete_text
from oracle_lab.llm.errors import (
    GenerationFailed,
    MissingCredentialsError,
    ProviderError,
)
from oracle_lab.llm.gemini_adapter import GeminiCompletionClient, build_sdk
from oracle_lab.llm.openai_adapter import OpenAICompletionClient

_MESSAGES = [
    {"role": "system", "content": "Follow the specification."},
    {"role": "user", "content": "Write tests."},
]


class _Response:
    def __init__(self, text: object) -> None:
        self.text = text


class _Models:
    def __init__(self, text: object = '{"cases": []}', error: Exception | None = None) -> None:
        self.text = text
        self.error = error
        self.calls: list[dict[str, object]] = []

    def generate_content(self, *, model: str, contents: str, config: object) -> _Response:
        self.calls.append({"model": model, "contents": contents, "config": config})
        if self.error is not None:
            raise self.error
        return _Response(self.text)


class _SDK:
    def __init__(self, text: object = '{"cases": []}', error: Exception | None = None) -> None:
        self.models = _Models(text, error)


def _client(monkeypatch: pytest.MonkeyPatch, sdk: object, **env: str) -> GeminiCompletionClient:
    settings = _settings(monkeypatch, provider="gemini", **env)
    return GeminiCompletionClient(settings, sdk=sdk)


def _complete(client: GeminiCompletionClient, *, model: str = "fake-model") -> str:
    return client.complete_text(
        model=model,
        messages=_MESSAGES,
        response_format=response_format(),
        temperature=0,
        seed=1,
    )


def test_missing_gemini_credentials_do_not_construct_a_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _settings(monkeypatch, provider="gemini", key="")

    def fail(*args: object, **kwargs: object) -> object:
        raise AssertionError("sdk was constructed")

    monkeypatch.setattr("oracle_lab.llm.gemini_adapter.build_sdk", fail)
    with pytest.raises(MissingCredentialsError, match="ORACLE_LAB_LLM_API_KEY"):
        GeminiCompletionClient(settings)


def test_gemini_client_refuses_another_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(monkeypatch, provider="openai")
    with pytest.raises(MissingCredentialsError, match="must be gemini"):
        GeminiCompletionClient(settings, sdk=_SDK())


def test_structured_request_uses_the_configured_model(monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = _SDK('{"cases": []}')
    client = _client(monkeypatch, sdk, model="configured-model")
    assert _complete(client, model="configured-model") == '{"cases": []}'
    call = sdk.models.calls[0]
    assert call["model"] == "configured-model"
    config = call["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["required"] == ["cases"]
    assert config.automatic_continuation is False
    assert config.temperature == 0
    assert config.seed == 1
    assert len(sdk.models.calls) == 1


def test_missing_schema_is_not_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = _SDK()
    client = _client(monkeypatch, sdk)
    with pytest.raises(ProviderError, match="response schema is missing"):
        client.complete_text(
            model="fake-model",
            messages=_MESSAGES,
            response_format={"type": "text"},
            temperature=None,
            seed=None,
        )
    assert sdk.models.calls == []


def test_unsupported_structured_output_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = _SDK(error=RuntimeError(f"response_json_schema unsupported for {SECRET}"))
    client = _client(monkeypatch, sdk)
    with pytest.raises(ProviderError, match="structured output was rejected") as caught:
        _complete(client)
    assert SECRET not in str(caught.value)
    assert len(sdk.models.calls) == 1


def test_rate_limit_is_reported_once(monkeypatch: pytest.MonkeyPatch) -> None:
    class _RateLimit(Exception):
        code = 429
        status = "RESOURCE_EXHAUSTED"

        def __str__(self) -> str:
            return f"429 RESOURCE_EXHAUSTED {SECRET}"

    sdk = _SDK(error=_RateLimit())
    client = _client(monkeypatch, sdk)
    with pytest.raises(ProviderError, match="not retried") as caught:
        _complete(client)
    assert SECRET not in str(caught.value)
    assert len(sdk.models.calls) == 1


def test_invalid_model_identifier_is_not_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = _SDK()
    client = _client(monkeypatch, sdk)
    with pytest.raises(ProviderError, match="not usable"):
        _complete(client, model="not a model")
    assert sdk.models.calls == []

    class _Missing(Exception):
        code = 404
        status = "NOT_FOUND"

        def __str__(self) -> str:
            return f"404 NOT_FOUND {SECRET}"

    sdk.error = _Missing()
    sdk.models.error = _Missing()
    with pytest.raises(ProviderError, match="rejected the model identifier") as caught:
        _complete(client, model="missing-model")
    assert SECRET not in str(caught.value)
    assert [call["model"] for call in sdk.models.calls] == ["missing-model"]


def test_empty_message_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, _SDK(text="  "))
    with pytest.raises(ProviderError, match="empty message"):
        _complete(client)


def test_sdk_is_constructed_without_vertex_or_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "other-key")
    settings = _settings(monkeypatch, provider="gemini")
    captured: dict[str, object] = {}

    def fake_client(**kwargs: object) -> object:
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("google.genai.Client", fake_client)
    build_sdk(settings)
    assert captured["api_key"] == SECRET
    assert captured["vertexai"] is False
    assert "project" not in captured
    assert "credentials" not in captured
    options = captured["http_options"]
    assert options.retry_options.attempts == 1
    assert options.base_url is None


def test_complete_text_selects_gemini_only(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(monkeypatch, provider="gemini", model="configured-model")
    seen: dict[str, str] = {}

    class _Marker:
        def __init__(self, settings: object, sdk: object | None = None) -> None:
            seen["init"] = "gemini"

        def complete_text(self, **kwargs: object) -> str:
            seen["model"] = str(kwargs["model"])
            return "{}"

    def fail(*args: object, **kwargs: object) -> object:
        raise AssertionError("openai client was constructed")

    monkeypatch.setattr("oracle_lab.llm.GeminiCompletionClient", _Marker)
    monkeypatch.setattr("oracle_lab.llm.OpenAICompletionClient", fail)
    assert complete_text(settings=settings, messages=_MESSAGES, response_format=response_format())
    assert seen == {"init": "gemini", "model": "configured-model"}
    with pytest.raises(MissingCredentialsError, match="must be openai"):
        OpenAICompletionClient(settings)


def test_gemini_generation_validates_with_the_existing_schema(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch, provider="gemini", model="configured-model")

    class _Fake:
        def complete_text(self, **kwargs: object) -> str:
            assert kwargs["model"] == "configured-model"
            return _valid_payload()

    run = generate_test_suite(
        "ecommerce",
        "specification_only",
        settings=settings,
        client=_Fake(),
        now=NOW,
        run_token=TOKEN,
    )
    assert run.provider == "gemini"
    assert run.model == "configured-model"
    assert run.validation_status.value == "validated"
    assert run.case_count == 2
    prompt = (tmp_path / run.prompt_path).read_text(encoding="utf-8")
    assert "reference_oracles" not in prompt
    assert "faulty_output" not in prompt
    assert SECRET not in (tmp_path / run.output_dir / "suite.json").read_text(encoding="utf-8")


def test_malformed_gemini_output_is_not_replaced(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch, provider="gemini")

    class _Fake:
        def complete_text(self, **kwargs: object) -> str:
            return "not json"

    with pytest.raises(GenerationFailed, match="not valid JSON") as caught:
        generate_test_suite(
            "booking",
            settings=settings,
            client=_Fake(),
            now=NOW,
            run_token=TOKEN,
        )
    run = caught.value.run
    assert isinstance(run, GenerationRun)
    output = tmp_path / run.output_dir
    assert run.validation_status.value == "failed"
    assert not (output / "suite.json").exists()
    assert (output / "raw_response.txt").read_text(encoding="utf-8") == "not json"


def test_gemini_rate_limit_during_generation_is_saved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings(monkeypatch, provider="gemini")

    class _Fake:
        def complete_text(self, **kwargs: object) -> str:
            raise ProviderError(f"provider rate limit reached and was not retried: {SECRET}")

    with pytest.raises(GenerationFailed, match="not retried") as caught:
        generate_test_suite(
            "ecommerce",
            settings=settings,
            client=_Fake(),
            now=NOW,
            run_token=TOKEN,
        )
    text = (tmp_path / caught.value.run.output_dir / "run.json").read_text(encoding="utf-8")
    assert SECRET not in text
    assert "suite.json" not in text or '"suite_path": null' in text
