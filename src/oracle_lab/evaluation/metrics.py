"""Classify reference and fault outcomes. This module does not run tests."""

from __future__ import annotations

from oracle_lab.models import ExecutionStatus, TestExecutionResult

_INFRASTRUCTURE = {ExecutionStatus.SANDBOX_UNAVAILABLE, ExecutionStatus.NOT_RUN}
_RUN_COMPLETED = {ExecutionStatus.PASSED, ExecutionStatus.FAILED, ExecutionStatus.ERROR}


def run_completed(result: TestExecutionResult) -> bool:
    """Return whether pytest produced a result rather than an infrastructure failure."""
    return result.status in _RUN_COMPLETED


def exclusion_reason(result: TestExecutionResult) -> str | None:
    """Return why a run cannot support fault detection, if it cannot."""
    if result.status is ExecutionStatus.TIMED_OUT:
        return "timeout"
    if result.status in _INFRASTRUCTURE:
        return "infrastructure"
    return None


def detects_fault(
    *,
    assertion_bearing: bool,
    reference_status: ExecutionStatus | None,
    mutant_status: ExecutionStatus | None,
) -> bool:
    """Return whether one test shows assertion-level detection of one fault.

    Detection requires a pass on the reference and an assertion failure on the
    faulty variant. An error, a timeout, or a missing result does not count.
    """
    return (
        assertion_bearing
        and reference_status is ExecutionStatus.PASSED
        and mutant_status is ExecutionStatus.FAILED
    )


def inconclusive_reason(
    *,
    assertion_bearing: bool,
    reference_status: ExecutionStatus | None,
    mutant_status: ExecutionStatus | None,
    detected: bool,
) -> str | None:
    """Return why a test does not contribute a detection, when that is so."""
    if detected:
        return None
    if not assertion_bearing:
        return "no_assertion"
    if reference_status is None:
        return "reference_missing"
    if reference_status is not ExecutionStatus.PASSED:
        return f"reference_{reference_status.value}"
    if mutant_status is None:
        return "mutant_missing"
    if mutant_status is ExecutionStatus.FAILED:
        return None
    return f"mutant_{mutant_status.value}"
