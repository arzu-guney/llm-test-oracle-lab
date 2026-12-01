"""Shared assertions for repository-authored reference behaviour.

These helpers call the sample implementations and the controlled fault
functions. They do not execute model-generated code.
"""

from __future__ import annotations

import pytest

from oracle_lab.fixtures import ExpectationKind, ReferenceScenario, ScenarioExpectation
from reference_oracles.codec import decode_arguments, decode_expected

_EXCEPTIONS = {"ValueError": ValueError, "TypeError": TypeError}


def assert_expectation(
    function: object,
    scenario: ReferenceScenario,
    expectation: ScenarioExpectation,
) -> None:
    """Require ``function`` to match one expectation, twice, so the result is stable."""
    arguments = decode_arguments(scenario)
    if expectation.kind is ExpectationKind.EXCEPTION:
        exception = _EXCEPTIONS[expectation.exception_type or ""]
        for _ in range(2):
            with pytest.raises(exception, match=expectation.match):
                function(**arguments)  # type: ignore[operator]
        return
    first = function(**arguments)  # type: ignore[operator]
    second = function(**arguments)  # type: ignore[operator]
    assert first == second
    assert first == decode_expected(scenario, expectation)
