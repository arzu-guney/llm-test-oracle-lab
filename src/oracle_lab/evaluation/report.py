"""Structured record of one small pilot evaluation.

The counts are observations about this suite and these faults. A pass on the
reference implementation is not evidence that an oracle is correct. A detected
fault is evidence only about that fault.
"""

from __future__ import annotations

from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from oracle_lab.models import _aware_datetime, _bounded_text, _identifier

_FROZEN = ConfigDict(extra="forbid", frozen=True)

LIMITATIONS = (
    "Passing on the reference implementation does not prove that an oracle is correct.",
    "Fault detection here is evidence only about the registered faults that were eligible.",
    "An assertion-shaped statement is not proof of a meaningful oracle.",
    "Infrastructure errors and timeouts are excluded from the fault-detection rate.",
    "This is a small pilot study, not a statistically significant experiment.",
    "These observations do not generalise to industrial systems.",
)


class TestComparison(BaseModel):
    """One generated test under the reference and one faulty variant."""

    model_config = _FROZEN

    test_id: str
    name: str
    assertion_bearing: bool
    reference_status: str | None = None
    mutant_status: str | None = None
    detects_fault: bool = False
    inconclusive_reason: str | None = None

    @field_validator("test_id", "name")
    @classmethod
    def identifiers(cls, value: str) -> str:
        return _bounded_text(value, 128)


class FaultEvaluation(BaseModel):
    """Whether one known fault was detected by this suite."""

    model_config = _FROZEN

    fault_id: str
    function: str
    entrypoint: str
    variant_sha256: str | None = None
    execution_id: str | None = None
    execution_status: str | None = None
    outcome: str
    exclusion_reason: str | None = None
    detecting_test_ids: list[str] = Field(default_factory=list)
    comparisons: list[TestComparison] = Field(default_factory=list)

    @field_validator("fault_id")
    @classmethod
    def fault_identifier(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("outcome")
    @classmethod
    def known_outcome(cls, value: str) -> str:
        if value not in {"detected", "not_detected", "excluded"}:
            raise ValueError("unknown fault outcome")
        return value


class PilotEvaluation(BaseModel):
    """Counts and per-fault outcomes for one generated suite."""

    model_config = _FROZEN

    evaluation_id: str
    run_id: str
    task_id: str
    project: str
    model: str
    prompt_version: str
    condition: str
    created_at: datetime
    reference_sha256: str
    reference_execution_id: str | None = None
    reference_status: str
    generated_test_count: int = Field(ge=0)
    syntactically_valid_count: int = Field(ge=0)
    assertion_bearing_count: int = Field(ge=0)
    reference_passed: int = Field(ge=0)
    reference_failed: int = Field(ge=0)
    reference_errors: int = Field(ge=0)
    inconclusive_reference_tests: int = Field(ge=0)
    known_faults_total: int = Field(ge=0)
    known_faults_eligible: int = Field(ge=0)
    known_faults_detected: int = Field(ge=0)
    known_faults_not_detected: int = Field(ge=0)
    known_faults_excluded: int = Field(ge=0)
    fault_detection_rate: str | None = None
    accepted_as_validation: bool
    study_label: str = "small-pilot"
    sandbox: dict[str, str]
    faults: list[FaultEvaluation]
    limitations: list[str]

    @field_validator("evaluation_id", "run_id", "task_id")
    @classmethod
    def identifiers(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("created_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        return _aware_datetime(value)

    @field_validator("fault_detection_rate")
    @classmethod
    def rate_is_a_fraction(cls, value: str | None) -> str | None:
        if value is None:
            return None
        detected, _, eligible = value.partition("/")
        if not detected.isdigit() or not eligible.isdigit() or eligible == "0":
            raise ValueError("fault_detection_rate must be detected/eligible")
        return value

    @model_validator(mode="after")
    def counts_match_the_rate(self) -> Self:
        eligible = self.known_faults_detected + self.known_faults_not_detected
        if eligible != self.known_faults_eligible:
            raise ValueError("eligible faults must be detected or not detected")
        if self.known_faults_eligible + self.known_faults_excluded != self.known_faults_total:
            raise ValueError("every known fault is eligible or excluded")
        if self.accepted_as_validation and self.assertion_bearing_count < 1:
            raise ValueError("a suite without assertions is not accepted as validation")
        if self.fault_detection_rate is None:
            if self.known_faults_eligible != 0:
                raise ValueError("a rate is required when faults are eligible")
            return self
        detected, _, claimed = self.fault_detection_rate.partition("/")
        detected_matches = int(detected) == self.known_faults_detected
        eligible_matches = int(claimed) == self.known_faults_eligible
        matches = detected_matches and eligible_matches
        if not matches:
            raise ValueError("fault_detection_rate does not match the counts")
        return self


def format_pilot_summary(report: PilotEvaluation, output: str) -> str:
    """Return the command summary. It states the pilot limits in one line."""
    rate = report.fault_detection_rate or "undefined"
    accepted = "no" if not report.accepted_as_validation else "assertions-present-only"
    return "\n".join(
        [
            "Pilot evaluation",
            f"Task: {report.task_id}",
            f"Model: {report.model}",
            f"Condition: {report.condition}",
            f"Prompt: {report.prompt_version}",
            (
                f"Tests: {report.generated_test_count} generated, "
                f"{report.syntactically_valid_count} syntactically valid, "
                f"{report.assertion_bearing_count} with an assertion"
            ),
            (
                f"Reference: {report.reference_passed} passed, "
                f"{report.reference_failed} failed, {report.reference_errors} errors"
            ),
            (
                f"Faults: {report.known_faults_detected} detected, "
                f"{report.known_faults_not_detected} not detected, "
                f"{report.known_faults_excluded} excluded "
                f"(eligible {report.known_faults_eligible})"
            ),
            f"Fault-detection rate: {rate}",
            f"Accepted as validation: {accepted}",
            f"Output: {output}",
            LIMITATIONS[0],
            LIMITATIONS[4],
        ]
    )
