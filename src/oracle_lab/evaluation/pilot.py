"""Run one generated suite against the reference and each known fault.

Every pytest invocation goes through the Docker runner. This module does not
import the generated tests and does not call a model.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from oracle_lab.config import Settings, load_settings
from oracle_lab.evaluation.assertions import assertion_bearing, count_assertions
from oracle_lab.evaluation.metrics import (
    detects_fault,
    exclusion_reason,
    inconclusive_reason,
    run_completed,
)
from oracle_lab.evaluation.report import (
    LIMITATIONS,
    FaultEvaluation,
    PilotEvaluation,
    TestComparison,
)
from oracle_lab.evaluation.variants import (
    MissingFaultFixture,
    StagedVariant,
    build_variant,
    project_for,
    reference_digest,
    registered_faults,
)
from oracle_lab.execution.docker_cli import SandboxDocker
from oracle_lab.execution.errors import ExecutionInputError
from oracle_lab.execution.runner import execute_validated_run
from oracle_lab.execution.workspace import load_validated_run
from oracle_lab.models import ExecutionStatus, GeneratedTestSuite, TestExecutionResult

_TOKEN = re.compile(r"^[a-z0-9]{8}$")
_SANDBOX_KEYS = (
    "sandbox_image",
    "sandbox_timeout_seconds",
    "sandbox_memory_mb",
    "sandbox_cpus",
    "sandbox_pids_limit",
    "sandbox_network_disabled",
)


def evaluate_validated_run(
    run_dir: Path,
    *,
    settings: Settings | None = None,
    docker: SandboxDocker | None = None,
    now: datetime | None = None,
    run_token: str | None = None,
) -> tuple[PilotEvaluation, Path]:
    """Evaluate ``run_dir`` and write a new report directory."""
    _reject_empty_suite(run_dir)
    run, suite = load_validated_run(run_dir)
    active = settings if settings is not None else load_settings()
    created_at = _require_now(now)
    token = run_token if run_token is not None else uuid4().hex[:8]
    if not _TOKEN.fullmatch(token):
        raise ExecutionInputError("run token must be 8 lowercase letters or digits")
    evaluation_id = f"{created_at.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')}-{token}"
    report_dir = run_dir / "evaluations" / evaluation_id
    try:
        report_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise ExecutionInputError("refusing to overwrite an existing evaluation") from None

    valid, bearing = count_assertions(suite)
    reference_result, _reference_path = execute_validated_run(
        run_dir,
        settings=active,
        docker=docker,
        now=created_at,
        run_token=token,
    )
    reference_by_id = _statuses(reference_result)
    specs = registered_faults(run.task_id)
    reference_blocked = exclusion_reason(reference_result)
    faults: list[FaultEvaluation] = []
    for index, spec in enumerate(specs, start=1):
        if reference_blocked is not None:
            faults.append(
                _excluded(
                    suite,
                    spec.fault_id,
                    spec.function,
                    spec.entrypoint,
                    reference_blocked,
                    reference_by_id,
                )
            )
            continue
        try:
            variant = build_variant(run.task_id, spec)
        except MissingFaultFixture as exc:
            faults.append(
                _excluded(
                    suite,
                    spec.fault_id,
                    spec.function,
                    spec.entrypoint,
                    "missing_fixture",
                    reference_by_id,
                    detail=str(exc),
                )
            )
            continue
        mutant_result, _mutant_path = execute_validated_run(
            run_dir,
            settings=active,
            docker=docker,
            now=created_at,
            run_token=_child_token(token, index),
            implementation=variant.source,
        )
        faults.append(_fault_result(suite, variant, mutant_result, reference_by_id))

    detected = sum(item.outcome == "detected" for item in faults)
    missed = sum(item.outcome == "not_detected" for item in faults)
    excluded = sum(item.outcome == "excluded" for item in faults)
    eligible = detected + missed
    report = PilotEvaluation(
        evaluation_id=evaluation_id,
        run_id=run.run_id,
        task_id=run.task_id,
        project=project_for(run.task_id),
        model=run.model,
        prompt_version=run.prompt_version,
        condition=run.condition,
        created_at=created_at,
        reference_sha256=reference_digest(run.task_id),
        reference_execution_id=reference_result.execution_id,
        reference_status=reference_result.status.value,
        generated_test_count=len(suite.cases),
        syntactically_valid_count=valid,
        assertion_bearing_count=bearing,
        reference_passed=_count(reference_by_id, ExecutionStatus.PASSED),
        reference_failed=_count(reference_by_id, ExecutionStatus.FAILED),
        reference_errors=_count(reference_by_id, ExecutionStatus.ERROR),
        inconclusive_reference_tests=sum(
            reference_by_id.get(case.test_id) is not ExecutionStatus.PASSED for case in suite.cases
        ),
        known_faults_total=len(faults),
        known_faults_eligible=eligible,
        known_faults_detected=detected,
        known_faults_not_detected=missed,
        known_faults_excluded=excluded,
        fault_detection_rate=None if eligible == 0 else f"{detected}/{eligible}",
        accepted_as_validation=bearing > 0 and run_completed(reference_result),
        sandbox={key: active.redacted_snapshot()[key] for key in _SANDBOX_KEYS},
        faults=faults,
        limitations=list(LIMITATIONS),
    )
    destination = report_dir / "evaluation.json"
    destination.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return report, destination


def _reject_empty_suite(run_dir: Path) -> None:
    suite_path = run_dir / "suite.json"
    if not suite_path.is_file():
        return
    try:
        payload = json.loads(suite_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return
    if isinstance(payload, dict) and payload.get("cases") == []:
        raise ExecutionInputError("the suite has no tests")


def _fault_result(
    suite: GeneratedTestSuite,
    variant: StagedVariant,
    mutant: TestExecutionResult,
    reference_by_id: dict[str, ExecutionStatus],
) -> FaultEvaluation:
    blocked = exclusion_reason(mutant)
    mutant_by_id = {} if blocked else _statuses(mutant)
    comparisons: list[TestComparison] = []
    detecting: list[str] = []
    for case in suite.cases:
        bearing = assertion_bearing(case)
        reference_status = reference_by_id.get(case.test_id)
        mutant_status = mutant_by_id.get(case.test_id)
        detected = blocked is None and detects_fault(
            assertion_bearing=bearing,
            reference_status=reference_status,
            mutant_status=mutant_status,
        )
        if detected:
            detecting.append(case.test_id)
        comparisons.append(
            TestComparison(
                test_id=case.test_id,
                name=case.name,
                assertion_bearing=bearing,
                reference_status=None if reference_status is None else reference_status.value,
                mutant_status=None if mutant_status is None else mutant_status.value,
                detects_fault=detected,
                inconclusive_reason=(
                    blocked
                    if blocked is not None
                    else inconclusive_reason(
                        assertion_bearing=bearing,
                        reference_status=reference_status,
                        mutant_status=mutant_status,
                        detected=detected,
                    )
                ),
            )
        )
    if blocked is not None:
        outcome = "excluded"
    elif detecting:
        outcome = "detected"
    else:
        outcome = "not_detected"
    return FaultEvaluation(
        fault_id=variant.fault_id,
        function=variant.function,
        entrypoint=variant.entrypoint,
        variant_sha256=variant.sha256,
        execution_id=mutant.execution_id,
        execution_status=mutant.status.value,
        outcome=outcome,
        exclusion_reason=blocked,
        detecting_test_ids=detecting,
        comparisons=comparisons,
    )


def _excluded(
    suite: GeneratedTestSuite,
    fault_id: str,
    function: str,
    entrypoint: str,
    reason: str,
    reference_by_id: dict[str, ExecutionStatus],
    *,
    detail: str | None = None,
) -> FaultEvaluation:
    comparisons = [
        TestComparison(
            test_id=case.test_id,
            name=case.name,
            assertion_bearing=assertion_bearing(case),
            reference_status=(
                None
                if reference_by_id.get(case.test_id) is None
                else reference_by_id[case.test_id].value
            ),
            inconclusive_reason=detail or reason,
        )
        for case in suite.cases
    ]
    return FaultEvaluation(
        fault_id=fault_id,
        function=function,
        entrypoint=entrypoint,
        outcome="excluded",
        exclusion_reason=reason,
        comparisons=comparisons,
    )


def _statuses(result: TestExecutionResult) -> dict[str, ExecutionStatus]:
    return {case.test_id: case.status for case in result.case_results}


def _count(statuses: dict[str, ExecutionStatus], expected: ExecutionStatus) -> int:
    return sum(status is expected for status in statuses.values())


def _child_token(base: str, index: int) -> str:
    return f"{base[:6]}{index:02x}"


def _require_now(now: datetime | None) -> datetime:
    current = now if now is not None else datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ExecutionInputError("timestamp must be timezone-aware")
    return current
