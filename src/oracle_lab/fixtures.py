"""Schema for independently authored reference scenarios and known faults.

These records describe private oracle material. They are not results from a
model, and loading them does not measure how often a generated test is right.

The identifier rule is the same one used by the pipeline records. Monetary
amounts and calendar dates are stored as strings; ``reference_oracles.codec``
is the decoder.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from oracle_lab.models import _bounded_text, _identifier

_FROZEN = ConfigDict(extra="forbid", frozen=True)


class ScenarioCategory(StrEnum):
    """Role of a reference scenario. This is not an experimental score."""

    TYPICAL = "typical"
    BOUNDARY = "boundary"
    INVALID = "invalid"


class ExpectationKind(StrEnum):
    """Whether the reference expects a returned value or an exception."""

    VALUE = "value"
    EXCEPTION = "exception"


class EncodedSpecialType(StrEnum):
    """Non-shorthand inputs used to exercise rejection rules.

    A normal money or date input is a JSON string. These types represent
    values that the shorthand cannot express. The decoder maps them as follows:

    - ``int``, ``str``, ``float``: construct that Python type from ``value``
    - ``bool``: use the JSON boolean in ``value``
    - ``none``: pass ``None``
    - ``decimal``: ``Decimal(value)`` with no two-place restriction
    - ``decimal_nan`` and ``decimal_infinity``: non-finite ``Decimal`` values
    - ``datetime``: naive ``datetime.fromisoformat(value)``
    """

    INT = "int"
    STR = "str"
    FLOAT = "float"
    BOOL = "bool"
    NONE = "none"
    DECIMAL = "decimal"
    DECIMAL_NAN = "decimal_nan"
    DECIMAL_INFINITY = "decimal_infinity"
    DATETIME = "datetime"


class EncodedSpecial(BaseModel):
    """One input that is not a shorthand decimal or date string."""

    model_config = _FROZEN

    type: EncodedSpecialType = Field(description="How the codec decodes this input.")
    value: str | bool | None = Field(
        default=None,
        description="Payload required by int, str, float, bool, decimal, and datetime.",
    )

    @model_validator(mode="after")
    def payload_matches_type(self) -> Self:
        no_payload = {
            EncodedSpecialType.NONE,
            EncodedSpecialType.DECIMAL_NAN,
            EncodedSpecialType.DECIMAL_INFINITY,
        }
        if self.type in no_payload:
            if self.value is not None:
                raise ValueError("this encoded type does not take a value")
            return self
        if self.type is EncodedSpecialType.BOOL:
            if not isinstance(self.value, bool):
                raise ValueError("bool encodings require a JSON boolean")
            return self
        if not isinstance(self.value, str) or not self.value.strip():
            raise ValueError("this encoded type requires a string value")
        return self


InputScalar = str | EncodedSpecial
InputValue = InputScalar | list[InputScalar]


class ScenarioExpectation(BaseModel):
    """Expected result of one reference scenario.

    ``value`` is a two-place decimal string, a boolean, or null. It is not a
    float. Exception expectations name ``ValueError`` or ``TypeError`` and do
    not carry a value.
    """

    model_config = _FROZEN

    kind: ExpectationKind = Field(description="Whether a value or an exception is expected.")
    value: str | bool | None = Field(default=None, description="Expected return value.")
    exception_type: str | None = Field(default=None, description="Expected exception class name.")
    match: str | None = Field(
        default=None, description="Substring required in the exception message."
    )

    @model_validator(mode="after")
    def shape_matches_kind(self) -> Self:
        if self.kind is ExpectationKind.VALUE:
            if self.exception_type is not None or self.match is not None:
                raise ValueError("a value expectation has no exception fields")
            return self
        if self.value is not None:
            raise ValueError("an exception expectation has no value")
        if self.exception_type not in {"ValueError", "TypeError"}:
            raise ValueError("exception_type must be ValueError or TypeError")
        if self.match is not None:
            _bounded_text(self.match, 200)
            if not self.match.strip():
                raise ValueError("exception match must not be blank")
        return self


class RequirementRecord(BaseModel):
    """One behavioural requirement named by the public specification."""

    model_config = _FROZEN

    requirement_id: str = Field(description="Stable requirement id, such as ECOM-R1.")
    summary: str = Field(description="One-sentence statement of the requirement.")

    @field_validator("requirement_id")
    @classmethod
    def requirement_identifier(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("summary")
    @classmethod
    def requirement_summary(cls, value: str) -> str:
        text = _bounded_text(value, 500)
        if not text.strip():
            raise ValueError("summary must not be blank")
        return text


class ReferenceScenario(BaseModel):
    """One independently specified input and the behaviour it requires.

    ``__test__`` is irrelevant here; the class name is not collected by pytest.
    The scenario states what the reference behaviour must do. It does not
    record what a faulty variant does.
    """

    model_config = _FROZEN

    scenario_id: str = Field(description="Stable id, unique across the catalogue.")
    project: str = Field(description="Sample project id: ecommerce or booking.")
    function: str = Field(description="Public function name inside that project.")
    requirement_id: str = Field(description="Requirement this scenario is written to exercise.")
    category: ScenarioCategory = Field(description="Typical, boundary, or invalid case.")
    input: dict[str, InputValue] = Field(description="Arguments keyed by parameter name.")
    expected: ScenarioExpectation = Field(description="Reference result for this input.")

    @field_validator("scenario_id", "project", "function", "requirement_id")
    @classmethod
    def scenario_identifiers(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("input")
    @classmethod
    def argument_names(cls, value: dict[str, InputValue]) -> dict[str, InputValue]:
        if not value:
            raise ValueError("input must name at least one argument")
        for name in value:
            _identifier(name)
        return value


class ReferenceCatalogue(BaseModel):
    """Reference scenarios for one sample project."""

    model_config = _FROZEN

    schema_version: str = Field(default="1", description="Catalogue schema version.")
    project: str = Field(description="Project id these scenarios belong to.")
    requirements: list[RequirementRecord] = Field(description="Requirements the scenarios cover.")
    scenarios: list[ReferenceScenario] = Field(description="Reference scenarios.")

    @field_validator("schema_version")
    @classmethod
    def supported_schema(cls, value: str) -> str:
        if value != "1":
            raise ValueError("unsupported schema_version")
        return value

    @field_validator("project")
    @classmethod
    def project_identifier(cls, value: str) -> str:
        return _identifier(value)

    @model_validator(mode="after")
    def catalogue_is_consistent(self) -> Self:
        requirement_ids = [item.requirement_id for item in self.requirements]
        if len(requirement_ids) != len(set(requirement_ids)):
            raise ValueError("requirement ids must be unique")
        scenario_ids = [item.scenario_id for item in self.scenarios]
        if len(scenario_ids) != len(set(scenario_ids)):
            raise ValueError("scenario ids must be unique")
        known = set(requirement_ids)
        covered: set[str] = set()
        for scenario in self.scenarios:
            if scenario.project != self.project:
                raise ValueError("scenario project must match the catalogue")
            if scenario.requirement_id not in known:
                raise ValueError("scenario requirement_id is not in the catalogue")
            covered.add(scenario.requirement_id)
        missing = known - covered
        if missing:
            raise ValueError("every requirement needs at least one scenario")
        return self


class FaultCheck(BaseModel):
    """Comparison of one faulty callable with one reference scenario.

    A distinguishing check disagrees with the reference and records the
    faulty output. An unchanged check must still match the reference, which
    keeps the fault from silently changing a neighbouring rule.
    """

    model_config = _FROZEN

    scenario_id: str = Field(description="Reference scenario this check uses.")
    agrees_with_reference: bool = Field(
        description="False when this check distinguishes the fault."
    )
    faulty_output: ScenarioExpectation | None = Field(
        default=None,
        description="Required when the fault disagrees with the reference.",
    )

    @field_validator("scenario_id")
    @classmethod
    def check_identifier(cls, value: str) -> str:
        return _identifier(value)

    @model_validator(mode="after")
    def output_is_present_only_for_disagreement(self) -> Self:
        if self.agrees_with_reference and self.faulty_output is not None:
            raise ValueError("an unchanged check does not record a faulty output")
        if not self.agrees_with_reference and self.faulty_output is None:
            raise ValueError("a distinguishing check requires faulty_output")
        return self


class KnownFault(BaseModel):
    """One intentional, documented fault. It is private oracle material."""

    model_config = _FROZEN

    fault_id: str = Field(description="Stable fault id, such as ECOM-F1.")
    project: str = Field(description="Project whose reference behaviour this fault departs from.")
    function: str = Field(description="Public function this faulty callable replaces.")
    requirement_id: str = Field(description="Requirement the fault violates.")
    summary: str = Field(description="Precise description of the intentional difference.")
    entrypoint: str = Field(description="Function name of the isolated faulty callable.")
    distinguishing_scenario_id: str = Field(description="Primary scenario that reveals this fault.")
    checks: list[FaultCheck] = Field(description="Distinguishing and unchanged scenarios.")

    @field_validator(
        "fault_id",
        "project",
        "function",
        "requirement_id",
        "entrypoint",
        "distinguishing_scenario_id",
    )
    @classmethod
    def fault_identifiers(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("summary")
    @classmethod
    def fault_summary(cls, value: str) -> str:
        text = _bounded_text(value, 1_000)
        if not text.strip():
            raise ValueError("summary must not be blank")
        return text

    @model_validator(mode="after")
    def has_an_isolated_distinguisher(self) -> Self:
        ids = [check.scenario_id for check in self.checks]
        if len(ids) != len(set(ids)):
            raise ValueError("fault checks must use each scenario once")
        if self.distinguishing_scenario_id not in ids:
            raise ValueError("distinguishing scenario is not listed in checks")
        designated = next(
            check for check in self.checks if check.scenario_id == self.distinguishing_scenario_id
        )
        if designated.agrees_with_reference:
            raise ValueError("the distinguishing scenario must disagree with the reference")
        return self


class FaultCatalogue(BaseModel):
    """Known faults for one sample project."""

    model_config = _FROZEN

    schema_version: str = Field(default="1", description="Catalogue schema version.")
    project: str = Field(description="Project id these faults belong to.")
    faults: list[KnownFault] = Field(
        description="Intentional faults. Each is independently callable."
    )

    @field_validator("schema_version")
    @classmethod
    def supported_schema(cls, value: str) -> str:
        if value != "1":
            raise ValueError("unsupported schema_version")
        return value

    @field_validator("project")
    @classmethod
    def project_identifier(cls, value: str) -> str:
        return _identifier(value)

    @model_validator(mode="after")
    def faults_belong_to_the_project(self) -> Self:
        ids = [fault.fault_id for fault in self.faults]
        if len(ids) != len(set(ids)):
            raise ValueError("fault ids must be unique")
        for fault in self.faults:
            if fault.project != self.project:
                raise ValueError("fault project must match the catalogue")
        return self
