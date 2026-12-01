"""Generate a test suite from allow-listed context and save the attempt.

The provider response is validated and stored. It is not imported, compiled,
or executed. A failed response is saved as a failed run and is not replaced
with invented tests.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from oracle_lab.config import Settings, load_settings
from oracle_lab.generation.prompt import PROMPT_VERSION, build_messages
from oracle_lab.generation.records import GenerationRun, ValidationStatus
from oracle_lab.generation.validate import (
    assert_cases_match_task,
    build_suite,
    parse_cases,
    response_format,
)
from oracle_lab.llm import complete_text, require_provider_settings, scrub_secret
from oracle_lab.llm.errors import GenerationFailed, GenerationValidationError, ProviderError
from oracle_lab.llm.openai_adapter import CompletionClient
from oracle_lab.models import GenerationProvenance
from oracle_lab.tasks import GenerationCondition, get_task

_RUN_TOKEN = re.compile(r"^[a-z0-9]{8}$")


def generate_test_suite(
    task: str,
    condition: GenerationCondition | str = GenerationCondition.SPECIFICATION_ONLY,
    *,
    settings: Settings | None = None,
    client: CompletionClient | None = None,
    experiments_root: Path | None = None,
    now: datetime | None = None,
    run_token: str | None = None,
) -> GenerationRun:
    """Create one generation run for a registered task.

    ``experiments_root`` overrides the runs directory for tests. When it is
    omitted, runs are written under the configured experiments directory.
    """
    selected = _coerce_condition(condition)
    programming_task = get_task(task)
    active_settings = settings if settings is not None else load_settings()
    secret = require_provider_settings(active_settings)
    messages = build_messages(programming_task.task_id, selected)
    prompt = _render_prompt(messages)
    if secret in prompt:
        raise GenerationValidationError("refusing to send a prompt that contains the API key")

    created_at = _require_now(now)
    token = run_token if run_token is not None else uuid4().hex[:8]
    run_id = _run_id(programming_task.task_id, selected.value, created_at, token)
    directory, output_dir = _prepare_directory(active_settings, experiments_root, run_id)
    prompt_path = f"{output_dir}/prompt.txt"
    _write(directory, "prompt.txt", prompt)

    try:
        raw = complete_text(
            settings=active_settings,
            messages=messages,
            response_format=response_format(),
            client=client,
        )
    except ProviderError as exc:
        message = scrub_secret(str(exc), secret)
        raise _failed_run(
            directory,
            _base_run(
                active_settings,
                run_id=run_id,
                task_id=programming_task.task_id,
                condition=selected.value,
                created_at=created_at,
                output_dir=output_dir,
                prompt_path=prompt_path,
            ),
            message=message,
            raw_response_path=None,
            raw_response_redacted=False,
        ) from None

    saved_raw, redacted = _redact_for_storage(raw, secret)
    raw_path = f"{output_dir}/raw_response.txt"
    _write(directory, "raw_response.txt", saved_raw)
    base = _base_run(
        active_settings,
        run_id=run_id,
        task_id=programming_task.task_id,
        condition=selected.value,
        created_at=created_at,
        output_dir=output_dir,
        prompt_path=prompt_path,
        raw_response_path=raw_path,
        raw_response_redacted=redacted,
    )
    try:
        cases = parse_cases(raw)
        assert_cases_match_task(cases, programming_task)
        suite = build_suite(
            suite_id=run_id,
            task=programming_task,
            cases=cases,
            provenance=_provenance(active_settings, created_at, prompt_path, raw_path),
        )
    except GenerationValidationError as exc:
        raise _failed_run(directory, base, message=scrub_secret(str(exc), secret)) from None

    suite_path = f"{output_dir}/suite.json"
    suite_text = scrub_secret(suite.model_dump_json(indent=2) + "\n", secret)
    _write(directory, "suite.json", suite_text)
    run = base.model_copy(
        update={
            "suite_path": suite_path,
            "validation_status": ValidationStatus.VALIDATED,
            "case_count": len(suite.cases),
            "error": "",
        }
    )
    _write(directory, "run.json", run.model_dump_json(indent=2) + "\n")
    return run


def _coerce_condition(condition: GenerationCondition | str) -> GenerationCondition:
    if isinstance(condition, GenerationCondition):
        return condition
    try:
        return GenerationCondition(condition)
    except ValueError:
        raise ValueError(f"unknown generation condition: {condition}") from None


def _render_prompt(messages: list[dict[str, str]]) -> str:
    return "\n\n".join(f"[{message['role']}]\n{message['content']}" for message in messages)


def _require_now(now: datetime | None) -> datetime:
    current = now if now is not None else datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return current


def _run_id(task_id: str, condition: str, now: datetime, token: str) -> str:
    if not _RUN_TOKEN.fullmatch(token):
        raise ValueError("run token must be 8 lowercase letters or digits")
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{task_id}-{condition}-{token}"


def _prepare_directory(
    settings: Settings,
    experiments_root: Path | None,
    run_id: str,
) -> tuple[Path, str]:
    if settings.experiments_dir.is_absolute():
        raise ValueError("ORACLE_LAB_EXPERIMENTS_DIR must be a relative path")
    if experiments_root is None:
        base = Path.cwd() / settings.experiments_dir / "runs"
        relative_base = f"{settings.experiments_dir.as_posix()}/runs"
    else:
        base = experiments_root
        relative_base = (
            Path(experiments_root).resolve().relative_to(Path.cwd().resolve()).as_posix()
        )
    output_dir = f"{relative_base}/{run_id}"
    directory = base / run_id
    try:
        directory.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise ValueError("refusing to overwrite an existing generation run") from None
    return directory, output_dir


def _base_run(
    settings: Settings,
    *,
    run_id: str,
    task_id: str,
    condition: str,
    created_at: datetime,
    output_dir: str,
    prompt_path: str,
    raw_response_path: str | None = None,
    raw_response_redacted: bool = False,
) -> GenerationRun:
    return GenerationRun(
        run_id=run_id,
        task_id=task_id,
        condition=condition,
        prompt_version=PROMPT_VERSION,
        provider=settings.llm_provider.lower(),
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        seed=settings.llm_seed,
        created_at=created_at,
        output_dir=output_dir,
        prompt_path=prompt_path,
        raw_response_path=raw_response_path,
        suite_path=None,
        validation_status=ValidationStatus.FAILED,
        case_count=0,
        error="",
        raw_response_redacted=raw_response_redacted,
        config_snapshot=settings.redacted_snapshot(),
    )


def _failed_run(
    directory: Path,
    base: GenerationRun,
    *,
    message: str,
    raw_response_path: str | None = None,
    raw_response_redacted: bool = False,
) -> GenerationFailed:
    run = base.model_copy(
        update={
            "validation_status": ValidationStatus.FAILED,
            "case_count": 0,
            "error": message[:2_000],
            "raw_response_path": raw_response_path
            if raw_response_path is not None
            else base.raw_response_path,
            "raw_response_redacted": raw_response_redacted or base.raw_response_redacted,
            "suite_path": None,
        }
    )
    _write(directory, "run.json", run.model_dump_json(indent=2) + "\n")
    return GenerationFailed(run.error, run)


def _provenance(
    settings: Settings,
    created_at: datetime,
    prompt_path: str,
    raw_path: str,
) -> GenerationProvenance:
    return GenerationProvenance(
        provider=settings.llm_provider.lower(),
        model=settings.llm_model,
        prompt_version=PROMPT_VERSION,
        temperature=settings.llm_temperature,
        seed=settings.llm_seed,
        prompt_path=prompt_path,
        raw_response_path=raw_path,
        created_at=created_at,
    )


def _redact_for_storage(raw: str, secret: str) -> tuple[str, bool]:
    saved = scrub_secret(raw, secret)
    return saved, saved != raw


def _write(directory: Path, name: str, text: str) -> None:
    (directory / name).write_text(text, encoding="utf-8")


__all__ = ["generate_test_suite"]
