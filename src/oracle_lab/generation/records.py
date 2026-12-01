"""Metadata for one generation attempt.

A validated suite is a separate file. This record points at the prompt, the
raw provider response, and that suite. It does not score the assertions.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from oracle_lab.models import _aware_datetime, _bounded_text, _identifier, _relative_posix_path


class ValidationStatus(StrEnum):
    """Whether the provider text became a ``GeneratedTestSuite``.

    ``VALIDATED`` means the text matched the schema. It does not mean the
    assertions are correct.
    """

    VALIDATED = "validated"
    FAILED = "failed"


class GenerationRun(BaseModel):
    """Inspectable record of one generation attempt."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: str = Field(
        description="Collision-resistant id. Also the suite id when validation succeeds."
    )
    task_id: str = Field(description="Canonical programming task id.")
    condition: str = Field(description="Generation condition that selected the context files.")
    prompt_version: str = Field(description="Prompt template version.")
    provider: str = Field(description="Provider name. This is not an API key.")
    model: str = Field(description="Model identifier requested for the run.")
    temperature: float | None = Field(
        default=None, description="Sampling temperature sent, if any."
    )
    seed: int | None = Field(default=None, description="Sampling seed sent, if any.")
    created_at: datetime = Field(
        description="Timezone-aware time when the run directory was created."
    )
    output_dir: str = Field(
        description="Repository-relative or working-directory-relative run directory."
    )
    prompt_path: str = Field(description="Saved prompt, including the allow-listed context.")
    raw_response_path: str | None = Field(
        default=None, description="Saved provider message, if one arrived."
    )
    suite_path: str | None = Field(
        default=None, description="Validated suite, if validation succeeded."
    )
    validation_status: ValidationStatus = Field(
        description="Schema outcome, not oracle correctness."
    )
    case_count: int = Field(
        ge=0, description="Validated cases. Zero when validation did not succeed."
    )
    error: str = Field(default="", description="Failure text with credentials removed.")
    raw_response_redacted: bool = Field(
        default=False,
        description="True when the saved response had the configured API key removed.",
    )
    config_snapshot: dict[str, str] = Field(
        description="Non-secret settings snapshot. Never an API key."
    )

    @field_validator("run_id", "task_id")
    @classmethod
    def identifiers(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("condition", "prompt_version", "provider", "model")
    @classmethod
    def labels(cls, value: str) -> str:
        text = _bounded_text(value, 128)
        if not text.strip():
            raise ValueError("run labels must not be blank")
        return text

    @field_validator("created_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        return _aware_datetime(value)

    @field_validator("output_dir", "prompt_path")
    @classmethod
    def required_paths(cls, value: str) -> str:
        return _relative_posix_path(value)

    @field_validator("raw_response_path", "suite_path")
    @classmethod
    def optional_paths(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _relative_posix_path(value)

    @field_validator("error")
    @classmethod
    def error_text(cls, value: str) -> str:
        return _bounded_text(value, 2_000)

    @field_validator("config_snapshot")
    @classmethod
    def snapshot_text(cls, value: dict[str, str]) -> dict[str, str]:
        return {_bounded_text(key, 64): _bounded_text(item, 500) for key, item in value.items()}


def format_summary(run: GenerationRun) -> str:
    """Return the command summary. It omits prompt text and credentials."""
    return "\n".join(
        [
            f"Task: {run.task_id}",
            f"Model: {run.model}",
            f"Condition: {run.condition}",
            f"Cases: {run.case_count}",
            f"Output: {run.output_dir}",
            f"Validation: {run.validation_status.value}",
        ]
    )
