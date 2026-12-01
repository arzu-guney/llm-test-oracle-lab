"""Read pytest JUnit XML without executing the tests it describes."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from oracle_lab.models import (
    MAX_EXCERPT_CHARS,
    ExecutionStatus,
    GeneratedTestSuite,
    TestCaseExecution,
)

_MAX_JUNIT_CHARS = 200_000


def parse_junit(xml_text: str, suite: GeneratedTestSuite) -> list[TestCaseExecution]:
    """Map JUnit testcase nodes onto the suite's test ids.

    An unreadable report returns no case results. The caller still uses the
    process exit code, so a missing report cannot turn a failure into a pass.
    """
    if len(xml_text) > _MAX_JUNIT_CHARS:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    by_name = {case.name: case.test_id for case in suite.cases}
    found: dict[str, TestCaseExecution] = {}
    for node in root.iter("testcase"):
        name = node.attrib.get("name", "")
        test_id = by_name.get(name)
        if test_id is None or name in found:
            continue
        failure = node.find("failure")
        error = node.find("error")
        if failure is not None:
            status = ExecutionStatus.FAILED
            message = _message(failure)
        elif error is not None:
            status = ExecutionStatus.ERROR
            message = _message(error)
        else:
            status = ExecutionStatus.PASSED
            message = None
        found[name] = TestCaseExecution(
            test_id=test_id,
            status=status,
            duration_seconds=_duration(node.attrib.get("time")),
            failure_message=message,
        )
    return [found[case.name] for case in suite.cases if case.name in found]


def overall_status(
    returncode: int | None,
    *,
    timed_out: bool,
    cases: list[TestCaseExecution],
) -> ExecutionStatus:
    """Classify a finished container without treating infrastructure as a test failure."""
    if timed_out:
        return ExecutionStatus.TIMED_OUT
    if returncode == 125:
        return ExecutionStatus.SANDBOX_UNAVAILABLE
    has_failure = any(case.status is ExecutionStatus.FAILED for case in cases)
    if returncode == 0:
        if has_failure:
            return ExecutionStatus.ERROR
        return ExecutionStatus.PASSED
    if returncode == 1 or has_failure:
        return ExecutionStatus.FAILED
    return ExecutionStatus.ERROR


def _message(node: ET.Element) -> str:
    text = node.attrib.get("message") or (node.text or "")
    text = text.replace("\x00", "")
    if len(text) > MAX_EXCERPT_CHARS:
        return text[-MAX_EXCERPT_CHARS:]
    return text or "pytest reported a failure"


def _duration(raw: str | None) -> float | None:
    if raw is None:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if not 0 <= value <= 300:
        return None
    return value
