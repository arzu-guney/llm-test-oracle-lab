"""Run a validated suite inside the Docker sandbox.

The host process writes a copy of the implementation and the generated tests,
then asks Docker to run pytest. It does not import, compile, or execute those
files itself. ``execute_generated_suite`` remains a host-side refusal.
"""

from __future__ import annotations

import re
import shutil
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from oracle_lab.config import Settings, load_settings
from oracle_lab.execution.command import (
    build_run_argv,
    image_name_ok,
    require_isolated_argv,
)
from oracle_lab.execution.docker_cli import ContainerOutput, DockerCli, SandboxDocker
from oracle_lab.execution.errors import DockerRunError, ExecutionInputError, IsolationRefused
from oracle_lab.execution.junit_report import overall_status, parse_junit
from oracle_lab.execution.workspace import load_validated_run, stage_workspace
from oracle_lab.llm import scrub_secret
from oracle_lab.models import (
    MAX_EXCERPT_CHARS,
    ExecutionStatus,
    SandboxLimits,
    TestCaseExecution,
    TestExecutionResult,
)
from oracle_lab.tasks import repo_root

_TOKEN = re.compile(r"^[a-z0-9]{8}$")
_LOG_LIMIT = 100_000


def execute_validated_run(
    run_dir: Path,
    *,
    settings: Settings | None = None,
    docker: SandboxDocker | None = None,
    now: datetime | None = None,
    run_token: str | None = None,
    implementation: bytes | None = None,
) -> tuple[TestExecutionResult, Path]:
    """Execute ``run_dir`` in Docker and return the report plus its path.

    ``implementation``, when set, is the only module body staged in place of
    the reference file. The command line does not accept it.
    """
    run, suite = load_validated_run(run_dir)
    active = settings if settings is not None else load_settings()
    client = docker if docker is not None else DockerCli()
    created_at = _require_now(now)
    token = run_token if run_token is not None else uuid4().hex[:8]
    if not _TOKEN.fullmatch(token):
        raise ExecutionInputError("run token must be 8 lowercase letters or digits")
    execution_id = f"{created_at.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')}-{token}"
    report_dir = run_dir / "executions" / execution_id
    try:
        report_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        raise ExecutionInputError("refusing to overwrite an existing execution report") from None

    limits = _limits(active)
    secret = _secret(active)
    container_name = f"oracle-lab-{token}"
    refusal = _refusal(active, client)
    if refusal is not None:
        result = _result(
            execution_id=execution_id,
            suite_id=suite.suite_id,
            status=ExecutionStatus.SANDBOX_UNAVAILABLE,
            limits=limits,
            message=refusal,
            output=None,
            cases=[],
            started_at=None,
            duration=None,
            secret=secret,
            isolation=False,
        )
        return _persist(report_dir, result, secret, output=None), report_dir / "execution.json"

    root = Path(tempfile.mkdtemp(prefix="oracle-lab-exec-"))
    workspace = root / "work"
    junit_dir = root / "junit"
    workspace.mkdir()
    junit_dir.mkdir()
    output: ContainerOutput | None = None
    cases: list[TestCaseExecution] = []
    started_at: datetime | None = None
    duration: float | None = None
    reason: str | None = None
    isolation = False
    try:
        stage_workspace(workspace, run.task_id, suite, implementation=implementation)
        argv = build_run_argv(
            container_name=container_name,
            image=active.sandbox_image,
            workspace=workspace,
            junit_dir=junit_dir,
            memory_mb=active.sandbox_memory_mb,
            cpus=active.sandbox_cpus,
            pids_limit=active.sandbox_pids_limit,
        )
        require_isolated_argv(argv, workspace=workspace, junit_dir=junit_dir, repo=repo_root())
        started_at = created_at
        clock = time.monotonic()
        output = client.run(
            argv,
            timeout=float(active.sandbox_timeout_seconds),
            container_name=container_name,
        )
        duration = min(time.monotonic() - clock, 3600)
        junit_path = _junit_file(client, container_name, junit_dir, report_dir)
        if junit_path is not None:
            cases = parse_junit(junit_path.read_text(encoding="utf-8"), suite)
        if output.returncode == 125:
            cases = []
    except IsolationRefused as exc:
        reason = str(exc)
        output = None
    except DockerRunError:
        reason = "docker run could not be started"
        output = None
    except ExecutionInputError:
        shutil.rmtree(report_dir, ignore_errors=True)
        raise
    finally:
        client.remove(container_name)
        shutil.rmtree(root, ignore_errors=True)

    if output is None:
        status = ExecutionStatus.SANDBOX_UNAVAILABLE
        isolation = False
        cases = []
        started_at = None
        duration = None
    else:
        status = overall_status(output.returncode, timed_out=output.timed_out, cases=cases)
        isolation = status not in {ExecutionStatus.NOT_RUN, ExecutionStatus.SANDBOX_UNAVAILABLE}
        if output.truncated:
            note = "output exceeded the capture limit"
            reason = note if not output.stderr else f"{note}\n{output.stderr}"
    result = _result(
        execution_id=execution_id,
        suite_id=suite.suite_id,
        status=status,
        limits=limits,
        message=reason,
        output=output,
        cases=cases,
        started_at=started_at,
        duration=duration,
        secret=secret,
        isolation=isolation,
    )
    return _persist(report_dir, result, secret, output=output), report_dir / "execution.json"


def _junit_file(
    client: SandboxDocker,
    container_name: str,
    junit_dir: Path,
    report_dir: Path,
) -> Path | None:
    """Return the JUnit file, preferring the host directory pytest wrote."""
    captured = junit_dir / "junit.xml"
    if not captured.is_file():
        client.copy_out(container_name, "/report/junit.xml", captured)
    if not captured.is_file():
        return None
    saved = report_dir / "junit.xml"
    saved.write_text(captured.read_text(encoding="utf-8"), encoding="utf-8")
    return saved


def format_execution_summary(result: TestExecutionResult, *, task_id: str, output: Path) -> str:
    """Return the command summary. It does not include test source or credentials."""
    passed = sum(item.status is ExecutionStatus.PASSED for item in result.case_results)
    failed = sum(item.status is ExecutionStatus.FAILED for item in result.case_results)
    errors = sum(item.status is ExecutionStatus.ERROR for item in result.case_results)
    isolation = "enforced" if result.isolation_enforced else "not enforced"
    exit_code = "none" if result.exit_code is None else str(result.exit_code)
    lines = [
        f"Task: {task_id}",
        f"Suite: {result.suite_id}",
        f"Status: {result.status.value}",
        f"Cases: {len(result.case_results)}",
        f"Passed: {passed}",
        f"Failed: {failed}",
        f"Errors: {errors}",
        f"Isolation: {isolation}",
        f"Exit: {exit_code}",
        f"Output: {output.as_posix()}",
    ]
    if result.duration_seconds is not None:
        lines.append(f"Duration: {result.duration_seconds:.2f}s")
    if result.status is ExecutionStatus.SANDBOX_UNAVAILABLE and result.stderr_excerpt:
        lines.append(f"Reason: {result.stderr_excerpt.splitlines()[0][:200]}")
    return "\n".join(lines)


def _refusal(settings: Settings, docker: SandboxDocker) -> str | None:
    if not image_name_ok(settings.sandbox_image):
        return "sandbox image name is not usable"
    if not settings.sandbox_network_disabled:
        return "refusing to start a container while network access is enabled"
    probed = docker.probe()
    if probed is not None:
        return probed
    if not docker.image_present(settings.sandbox_image):
        return f"sandbox image is not available: {settings.sandbox_image}"
    return None


def _limits(settings: Settings) -> SandboxLimits:
    return SandboxLimits(
        network_disabled=settings.sandbox_network_disabled,
        memory_mb=settings.sandbox_memory_mb,
        timeout_seconds=settings.sandbox_timeout_seconds,
        pids_limit=settings.sandbox_pids_limit,
        read_only_root=True,
        run_as_non_root=True,
        cpus=settings.sandbox_cpus,
        dropped_capabilities=True,
        no_new_privileges=True,
        image=settings.sandbox_image,
    )


def _result(
    *,
    execution_id: str,
    suite_id: str,
    status: ExecutionStatus,
    limits: SandboxLimits,
    message: str | None,
    output: ContainerOutput | None,
    cases: list[TestCaseExecution],
    started_at: datetime | None,
    duration: float | None,
    secret: str | None,
    isolation: bool,
) -> TestExecutionResult:
    stdout = output.stdout if output is not None else ""
    stderr = message if message is not None else (output.stderr if output is not None else "")
    exit_code = None
    if output is not None and output.returncode is not None and 0 <= output.returncode <= 255:
        exit_code = output.returncode
    finished = None
    if started_at is not None:
        finished = datetime.now(UTC)
        if finished < started_at:
            finished = started_at
    scrubbed_cases = [_scrub_case(case, secret) for case in cases]
    return TestExecutionResult(
        execution_id=execution_id,
        suite_id=suite_id,
        status=status,
        case_results=scrubbed_cases,
        sandbox=limits,
        started_at=started_at,
        finished_at=finished,
        isolation_enforced=isolation,
        exit_code=exit_code,
        duration_seconds=duration,
        stdout_excerpt=scrub_secret(_excerpt(stdout), secret),
        stderr_excerpt=scrub_secret(_excerpt(stderr), secret),
    )


def _scrub_case(case: TestCaseExecution, secret: str | None) -> TestCaseExecution:
    if case.failure_message is None:
        return case
    return case.model_copy(update={"failure_message": scrub_secret(case.failure_message, secret)})


def _persist(
    report_dir: Path,
    result: TestExecutionResult,
    secret: str | None,
    *,
    output: ContainerOutput | None,
) -> TestExecutionResult:
    (report_dir / "execution.json").write_text(
        result.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    stdout = "" if output is None else output.stdout
    stderr = result.stderr_excerpt if output is None else output.stderr
    log = f"STDOUT\n{stdout[-_LOG_LIMIT:]}\n\nSTDERR\n{stderr[-_LOG_LIMIT:]}\n"
    (report_dir / "output.log").write_text(scrub_secret(log, secret), encoding="utf-8")
    return result


def _secret(settings: Settings) -> str | None:
    if settings.llm_api_key is None:
        return None
    value = settings.llm_api_key.get_secret_value().strip()
    return value or None


def _excerpt(text: str) -> str:
    if len(text) <= MAX_EXCERPT_CHARS:
        return text
    return text[-MAX_EXCERPT_CHARS:]


def _require_now(now: datetime | None) -> datetime:
    current = now if now is not None else datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ExecutionInputError("timestamp must be timezone-aware")
    return current
