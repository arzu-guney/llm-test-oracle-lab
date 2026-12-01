"""Decode reference catalogues and check that the two JSON files agree.

Decoding rules, also stated in ``reference_oracles/README.md``:

- A money string matches ``-?[0-9]+\\.[0-9]{2}`` and becomes ``Decimal``.
- A date string matches ``YYYY-MM-DD`` and becomes ``datetime.date``.
- An object ``{"type": ...}`` is an ``EncodedSpecial`` value.
- Expected money outputs use the same two-place decimal strings.
- ``validate_booking`` success is JSON ``null``. Overlap results are JSON booleans.

This module reads private fixtures. It does not import the sample
implementations and it does not execute generated code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from oracle_lab.fixtures import (
    EncodedSpecial,
    EncodedSpecialType,
    ExpectationKind,
    FaultCatalogue,
    ReferenceCatalogue,
    ReferenceScenario,
    ScenarioExpectation,
)

_ROOT = Path(__file__).resolve().parent
_DECIMAL = re.compile(r"-?\d+\.\d{2}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_PROJECTS = ("ecommerce", "booking")

_SIGNATURES = {
    ("ecommerce", "calculate_discount"): {"subtotal": "decimal"},
    ("ecommerce", "calculate_order_total"): {"prices": "decimal_sequence"},
    ("booking", "validate_booking"): {"start_date": "date", "end_date": "date"},
    ("booking", "bookings_overlap"): {
        "start_a": "date",
        "end_a": "date",
        "start_b": "date",
        "end_b": "date",
    },
}

_VALUE_SHAPES = {
    "calculate_discount": "decimal",
    "calculate_order_total": "decimal",
    "validate_booking": "none",
    "bookings_overlap": "bool",
}


@dataclass(frozen=True)
class ReferenceBundle:
    """One project's scenarios and the faults that are checked against them."""

    scenarios: ReferenceCatalogue
    faults: FaultCatalogue

    def scenario(self, scenario_id: str) -> ReferenceScenario:
        for item in self.scenarios.scenarios:
            if item.scenario_id == scenario_id:
                return item
        raise KeyError(scenario_id)


def load_bundle(project: str) -> ReferenceBundle:
    """Load and cross-check one project's private catalogues."""
    if project not in _PROJECTS:
        raise KeyError(project)
    directory = _ROOT / project
    scenarios = ReferenceCatalogue.model_validate_json(
        (directory / "scenarios.json").read_text(encoding="utf-8")
    )
    faults = FaultCatalogue.model_validate_json(
        (directory / "faults.json").read_text(encoding="utf-8")
    )
    bundle = ReferenceBundle(scenarios=scenarios, faults=faults)
    _check_bundle(bundle)
    return bundle


def load_bundles() -> tuple[ReferenceBundle, ...]:
    """Load every sample project's catalogue in a stable order."""
    bundles = tuple(load_bundle(project) for project in _PROJECTS)
    ids = [scenario.scenario_id for bundle in bundles for scenario in bundle.scenarios.scenarios]
    if len(ids) != len(set(ids)):
        raise ValueError("scenario ids must be unique across projects")
    fault_ids = [fault.fault_id for bundle in bundles for fault in bundle.faults.faults]
    if len(fault_ids) != len(set(fault_ids)):
        raise ValueError("fault ids must be unique across projects")
    return bundles


def decode_arguments(scenario: ReferenceScenario) -> dict[str, object]:
    """Return Python keyword arguments for one scenario."""
    signature = _SIGNATURES.get((scenario.project, scenario.function))
    if signature is None:
        raise ValueError(f"unknown function {scenario.project}.{scenario.function}")
    if set(scenario.input) != set(signature):
        raise ValueError(f"{scenario.scenario_id} arguments do not match {scenario.function}")
    return {name: _decode_input(kind, scenario.input[name]) for name, kind in signature.items()}


def decode_expected(scenario: ReferenceScenario, expectation: ScenarioExpectation) -> object:
    """Return the Python value of a value-expectation.

    Exception expectations have no Python return value; callers should branch
    on ``expectation.kind`` first.
    """
    if expectation.kind is not ExpectationKind.VALUE:
        raise ValueError("exception expectations have no decoded return value")
    shape = _VALUE_SHAPES[scenario.function]
    if shape == "decimal":
        if not isinstance(expectation.value, str):
            raise ValueError(f"{scenario.scenario_id} must expect a decimal string")
        return decode_decimal(expectation.value)
    if shape == "bool":
        if not isinstance(expectation.value, bool):
            raise ValueError(f"{scenario.scenario_id} must expect a boolean")
        return expectation.value
    if expectation.value is not None:
        raise ValueError(f"{scenario.scenario_id} must expect null")
    return None


def decode_decimal(value: str) -> Decimal:
    """Decode a two-place decimal string."""
    if not _DECIMAL.fullmatch(value):
        raise ValueError(
            "decimal encoding must have a sign, digits, and exactly two decimal places"
        )
    return Decimal(value)


def decode_date(value: str) -> date:
    """Decode a ``YYYY-MM-DD`` calendar date."""
    if not _DATE.fullmatch(value):
        raise ValueError("date encoding must be YYYY-MM-DD")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("date encoding must be YYYY-MM-DD")
    return parsed


def _check_bundle(bundle: ReferenceBundle) -> None:
    if bundle.scenarios.project != bundle.faults.project:
        raise ValueError("scenario and fault catalogues name different projects")
    requirements = {item.requirement_id for item in bundle.scenarios.requirements}
    categories = {item.category for item in bundle.scenarios.scenarios}
    if len(categories) < 3:
        raise ValueError(
            f"{bundle.scenarios.project} must include typical, boundary, and invalid cases"
        )
    for scenario in bundle.scenarios.scenarios:
        decode_arguments(scenario)
        if scenario.expected.kind is ExpectationKind.VALUE:
            decode_expected(scenario, scenario.expected)
    for fault in bundle.faults.faults:
        if fault.requirement_id not in requirements:
            raise ValueError(f"{fault.fault_id} requirement is not in the scenario catalogue")
        for check in fault.checks:
            scenario = bundle.scenario(check.scenario_id)
            if scenario.function != fault.function:
                raise ValueError(f"{fault.fault_id} checks a different function from the fault")
            if check.faulty_output is not None:
                if check.faulty_output == scenario.expected:
                    raise ValueError(f"{fault.fault_id} faulty output matches the reference")
                if check.faulty_output.kind is ExpectationKind.VALUE:
                    decode_expected(scenario, check.faulty_output)


def _decode_input(kind: str, raw: object) -> object:
    if isinstance(raw, EncodedSpecial):
        return _decode_special(raw)
    if kind == "decimal" and isinstance(raw, str):
        return decode_decimal(raw)
    if kind == "date" and isinstance(raw, str):
        return decode_date(raw)
    if kind == "decimal_sequence" and isinstance(raw, list):
        values: list[object] = []
        for item in raw:
            if isinstance(item, str):
                values.append(decode_decimal(item))
            elif isinstance(item, EncodedSpecial):
                values.append(_decode_special(item))
            else:
                raise ValueError("a price list contains an unsupported encoding")
        return values
    raise ValueError("input encoding does not match the function signature")


def _decode_special(raw: EncodedSpecial) -> object:
    if raw.type is EncodedSpecialType.NONE:
        return None
    if raw.type is EncodedSpecialType.DECIMAL_NAN:
        return Decimal("NaN")
    if raw.type is EncodedSpecialType.DECIMAL_INFINITY:
        return Decimal("Infinity")
    if raw.type is EncodedSpecialType.BOOL:
        return raw.value
    if raw.type is EncodedSpecialType.INT:
        assert isinstance(raw.value, str)
        return int(raw.value)
    if raw.type is EncodedSpecialType.FLOAT:
        assert isinstance(raw.value, str)
        return float(raw.value)
    if raw.type is EncodedSpecialType.STR:
        return raw.value
    if raw.type is EncodedSpecialType.DECIMAL:
        assert isinstance(raw.value, str)
        return Decimal(raw.value)
    if raw.type is EncodedSpecialType.DATETIME:
        assert isinstance(raw.value, str)
        parsed = datetime.fromisoformat(raw.value)
        if parsed.tzinfo is not None or parsed.utcoffset() is not None:
            raise ValueError("datetime encodings must be naive")
        return parsed
    raise ValueError("unsupported encoded input")
