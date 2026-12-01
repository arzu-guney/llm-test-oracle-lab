"""Execution tests use a fake Docker client. They do not start a container."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from oracle_lab.__main__ import main
from oracle_lab.config import Settings
from oracle_lab.execution.command import build_run_argv, require_isolated_argv
from oracle_lab.execution.docker_cli import ContainerOutput
from oracle_lab.execution.errors import DockerRunError, ExecutionInputError, IsolationRefused
from oracle_lab.execution.junit_report import overall_status
from oracle_lab.execution.runner import execute_validated_run
from oracle_lab.execution.workspace import stage_workspace
from oracle_lab.generation.records import GenerationRun
from oracle_lab.models import (
    ExecutionStatus,
    GeneratedTestCase,
    GeneratedTestSuite,
    GenerationProvenance,
    TestCaseExecution,
    TestExecutionResult,
)
from oracle_lab.tasks import repo_root

SECRET = "sk-test-secret-value"
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
TOKEN = "abcd1234"
_NAME = "test_discount_is_zero_at_threshold"
_SOURCE = (
    "from decimal import Decimal\n"
    "from pricing import calculate_discount\n"
    "\n"
    "def test_discount_is_zero_at_threshold():\n"
    "    assert calculate_discount(Decimal('100.00')) == Decimal('0.00')\n"
)
_BOOKING_SOURCE = (
    "from validation import validate_booking\n"
    "\n"
    "def test_same_day_is_rejected():\n"
    "    validate_booking(None, None)\n"
)


class FakeDocker:
    def __init__(
        self,
        *,
        probe: str | None = None,
        image: bool = True,
        output: ContainerOutput | None = None,
        junit: str | None = None,
        run_error: Exception | None = None,
    ) -> None:
        self.probe_reason = probe
        self.image = image
        self.output = output or ContainerOutput(0, "1 passed", "", False, False)
        self.junit = junit
        self.run_error = run_error
        self.argv: list[list[str]] = []
        self.removed: list[str] = []
        self.probes = 0
        self.timeout: float | None = None

    def probe(self) -> str | None:
        self.probes += 1
        return self.probe_reason

    def image_present(self, image: str) -> bool:
        return self.image

    def run(self, argv: list[str], *, timeout: float, container_name: str) -> ContainerOutput:
        self.argv.append(argv)
        self.timeout = timeout
        if self.run_error is not None:
            raise self.run_error
        return self.output

    def copy_out(self, container_name: str, container_path: str, destination: Path) -> bool:
        if self.junit is None:
            return False
        destination.write_text(self.junit, encoding="utf-8")
        return True

    def remove(self, container_name: str) -> None:
        self.removed.append(container_name)


def _settings(monkeypatch: pytest.MonkeyPatch, **overrides: object) -> Settings:
    for key in (
        "ORACLE_LAB_LLM_PROVIDER",
        "ORACLE_LAB_LLM_MODEL",
        "ORACLE_LAB_LLM_API_KEY",
        "ORACLE_LAB_SANDBOX_IMAGE",
        "ORACLE_LAB_SANDBOX_TIMEOUT_SECONDS",
        "ORACLE_LAB_SANDBOX_MEMORY_MB",
        "ORACLE_LAB_SANDBOX_CPUS",
        "ORACLE_LAB_SANDBOX_PIDS_LIMIT",
        "ORACLE_LAB_SANDBOX_NETWORK_DISABLED",
    ):
        monkeypatch.delenv(key, raising=False)
    values: dict[str, object] = {
        "llm_provider": "unset",
        "llm_model": "",
        "sandbox_image": "oracle-lab-sandbox:local",
        "sandbox_network_disabled": True,
        "sandbox_timeout_seconds": 30,
        "sandbox_memory_mb": 256,
        "sandbox_cpus": 1,
        "sandbox_pids_limit": 64,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def _write_run(
    directory: Path,
    *,
    task_id: str = "ecommerce-pricing",
    name: str = _NAME,
    target: str = "pricing.calculate_discount",
    source: str = _SOURCE,
    status: str = "validated",
) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    run_id = "run-ecommerce-1" if task_id == "ecommerce-pricing" else "run-booking-1"
    created = NOW
    provenance = GenerationProvenance(
        provider="openai",
        model="fake-model",
        prompt_version="v1",
        prompt_path=f"experiments/runs/{run_id}/prompt.txt",
        raw_response_path=f"experiments/runs/{run_id}/raw_response.txt",
        created_at=created,
    )
    suite = GeneratedTestSuite(
        suite_id=run_id,
        task_id=task_id,
        cases=[
            GeneratedTestCase(
                test_id="case-1",
                name=name,
                target=target,
                source=source,
                oracle_kind="assertion",
                oracle_description="A locally authored assertion used to exercise the runner.",
            )
        ],
        provenance=provenance,
    )
    record = GenerationRun(
        run_id=run_id,
        task_id=task_id,
        condition="specification_only",
        prompt_version="v1",
        provider="openai",
        model="fake-model",
        created_at=created,
        output_dir=f"experiments/runs/{run_id}",
        prompt_path=f"experiments/runs/{run_id}/prompt.txt",
        raw_response_path=f"experiments/runs/{run_id}/raw_response.txt",
        suite_path=f"experiments/runs/{run_id}/suite.json",
        validation_status=status,  # type: ignore[arg-type]
        case_count=1,
        config_snapshot={
            "llm_provider": "openai",
            "llm_model": "fake-model",
            "llm_key_configured": "false",
        },
    )
    (directory / "suite.json").write_text(suite.model_dump_json(), encoding="utf-8")
    (directory / "run.json").write_text(record.model_dump_json(), encoding="utf-8")
    return run_id


def _junit(name: str, failure: str | None = None) -> str:
    body = f'<failure message="{failure}">assertion</failure>' if failure else ""
    return (
        "<?xml version='1.0' encoding='utf-8'?>"
        "<testsuite>"
        f'<testcase classname="tests.test_generated" name="{name}" time="0.01">{body}</testcase>'
        "</testsuite>"
    )


def _run(
    directory: Path,
    docker: FakeDocker,
    settings: Settings,
    *,
    monkeypatch: pytest.MonkeyPatch | None = None,
) -> tuple[TestExecutionResult, Path]:
    if monkeypatch is not None:
        workspace = directory.parent / "workspace"

        def make_workspace(prefix: str = "") -> str:
            workspace.mkdir()
            return str(workspace)

        monkeypatch.setattr("oracle_lab.execution.runner.tempfile.mkdtemp", make_workspace)
    return execute_validated_run(
        directory,
        settings=settings,
        docker=docker,
        now=NOW,
        run_token=TOKEN,
    )


def test_command_requires_the_isolation_contract(tmp_path: Path) -> None:
    work = tmp_path / "work"
    junit = tmp_path / "junit"
    work.mkdir()
    junit.mkdir()
    argv = build_run_argv(
        container_name="oracle-lab-abcd1234",
        image="oracle-lab-sandbox:local",
        workspace=work,
        junit_dir=junit,
        memory_mb=256,
        cpus=1,
        pids_limit=64,
    )
    require_isolated_argv(argv, workspace=work, junit_dir=junit, repo=repo_root())
    rendered = "\n".join(argv)
    assert "--privileged" not in argv
    assert "docker.sock" not in rendered
    assert "reference_oracles" not in rendered
    assert argv[argv.index("--network") + 1] == "none"
    assert "--read-only" in argv
    assert "10001:10001" in argv

    privileged = ["--privileged", *argv[2:]]
    privileged.insert(0, "docker")
    privileged.insert(1, "run")
    with pytest.raises(IsolationRefused, match="forbidden"):
        require_isolated_argv(privileged, workspace=work, junit_dir=junit, repo=repo_root())
    leaked = [*argv, "--env", f"ORACLE_LAB_LLM_API_KEY={SECRET}"]
    with pytest.raises(IsolationRefused, match="environment"):
        require_isolated_argv(leaked, workspace=work, junit_dir=junit, repo=repo_root())
    with pytest.raises(IsolationRefused, match="repository"):
        require_isolated_argv(
            build_run_argv(
                container_name="oracle-lab-abcd1234",
                image="oracle-lab-sandbox:local",
                workspace=repo_root(),
                junit_dir=junit,
                memory_mb=256,
                cpus=1,
                pids_limit=64,
            ),
            workspace=repo_root(),
            junit_dir=junit,
            repo=repo_root(),
        )


def test_stage_copies_only_the_selected_implementation(tmp_path: Path) -> None:
    ecommerce = tmp_path / "ecommerce"
    _write_run(ecommerce)
    suite = GeneratedTestSuite.model_validate_json(
        (ecommerce / "suite.json").read_text(encoding="utf-8")
    )
    staged = tmp_path / "staged-ecommerce"
    stage_workspace(staged, "ecommerce-pricing", suite)
    files = {path.relative_to(staged).as_posix() for path in staged.rglob("*") if path.is_file()}
    assert files == {
        "pricing.py",
        "sample_projects/__init__.py",
        "sample_projects/ecommerce/__init__.py",
        "sample_projects/ecommerce/pricing.py",
        "tests/test_generated.py",
    }
    original = repo_root() / "sample_projects/ecommerce/pricing.py"
    assert (staged / "pricing.py").read_bytes() == original.read_bytes()
    blob = "\n".join(
        path.read_text(encoding="utf-8") for path in staged.rglob("*") if path.is_file()
    )
    assert "discount_rate_20" not in blob
    assert "reference_oracles" not in blob

    booking = tmp_path / "booking"
    _write_run(
        booking,
        task_id="booking-validation",
        name="test_same_day_is_rejected",
        target="validation.validate_booking",
        source=_BOOKING_SOURCE,
    )
    booking_suite = GeneratedTestSuite.model_validate_json(
        (booking / "suite.json").read_text(encoding="utf-8")
    )
    booking_stage = tmp_path / "staged-booking"
    stage_workspace(booking_stage, "booking-validation", booking_suite)
    booking_files = {
        path.relative_to(booking_stage).as_posix()
        for path in booking_stage.rglob("*")
        if path.is_file()
    }
    assert "sample_projects/booking/validation.py" in booking_files
    assert "reference_oracles" not in booking_files


def test_missing_and_malformed_runs_do_not_start_docker(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = _settings(monkeypatch)
    docker = FakeDocker()
    with pytest.raises(ExecutionInputError, match="suite.json"):
        execute_validated_run(tmp_path / "missing", settings=settings, docker=docker)
    broken = tmp_path / "broken"
    _write_run(broken)
    (broken / "suite.json").write_text("{", encoding="utf-8")
    with pytest.raises(ExecutionInputError, match="malformed"):
        execute_validated_run(broken, settings=settings, docker=docker)
    failed = tmp_path / "failed"
    _write_run(failed, status="failed")
    with pytest.raises(ExecutionInputError, match="validated"):
        execute_validated_run(failed, settings=settings, docker=docker)
    assert docker.argv == []
    assert docker.probes == 0


def test_docker_unavailable_is_not_a_test_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = _settings(monkeypatch)
    run_dir = tmp_path / "run"
    _write_run(run_dir)

    def forbid_workspace(prefix: str = "") -> str:
        raise AssertionError("workspace was created")

    monkeypatch.setattr("oracle_lab.execution.runner.tempfile.mkdtemp", forbid_workspace)
    offline = FakeDocker(probe="docker daemon is not available")
    result, report = execute_validated_run(
        run_dir, settings=settings, docker=offline, now=NOW, run_token=TOKEN
    )
    assert result.status is ExecutionStatus.SANDBOX_UNAVAILABLE
    assert result.isolation_enforced is False
    assert result.case_results == []
    assert offline.argv == []
    stored = TestExecutionResult.model_validate_json(report.read_text(encoding="utf-8"))
    assert stored == result
    assert "docker daemon is not available" in stored.stderr_excerpt

    missing_image = FakeDocker(image=False)
    image_result, _image_report = execute_validated_run(
        run_dir, settings=settings, docker=missing_image, now=NOW, run_token="bbbb2222"
    )
    assert image_result.status is ExecutionStatus.SANDBOX_UNAVAILABLE
    assert missing_image.argv == []

    closed = _settings(monkeypatch, sandbox_network_disabled=False)
    networked = FakeDocker()
    refused, _report = execute_validated_run(
        run_dir, settings=closed, docker=networked, now=NOW, run_token="cccc3333"
    )
    assert refused.status is ExecutionStatus.SANDBOX_UNAVAILABLE
    assert networked.probes == 0
    assert "network" in refused.stderr_excerpt


def test_successful_execution_persists_and_cleans_the_workspace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = _settings(monkeypatch, llm_api_key=SECRET)
    run_dir = tmp_path / "run"
    _write_run(run_dir)
    docker = FakeDocker(
        output=ContainerOutput(0, f"1 passed {SECRET}", "", False, False),
        junit=_junit(_NAME),
    )
    result, report = _run(run_dir, docker, settings, monkeypatch=monkeypatch)
    assert result.status is ExecutionStatus.PASSED
    assert result.isolation_enforced is True
    assert result.exit_code == 0
    assert result.sandbox is not None
    assert result.sandbox.network_disabled is True
    assert result.sandbox.read_only_root is True
    assert result.sandbox.run_as_non_root is True
    assert [case.status for case in result.case_results] == [ExecutionStatus.PASSED]
    assert docker.timeout == 30
    assert docker.removed == ["oracle-lab-abcd1234"]
    rendered = "\n".join(docker.argv[0])
    assert "reference_oracles" not in rendered
    assert "docker.sock" not in rendered
    assert "--privileged" not in docker.argv[0]
    assert not (tmp_path / "workspace").exists()
    saved = "\n".join(path.read_text(encoding="utf-8") for path in report.parent.iterdir())
    assert SECRET not in saved
    assert "[redacted]" in saved
    with pytest.raises(ExecutionInputError, match="overwrite"):
        _run(run_dir, docker, settings)


def test_assertion_failure_is_not_a_sandbox_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = _settings(monkeypatch)
    run_dir = tmp_path / "run"
    _write_run(run_dir)
    docker = FakeDocker(
        output=ContainerOutput(1, "", "1 failed", False, False),
        junit=_junit(_NAME, failure="assert 0 == 1"),
    )
    result, _report = _run(run_dir, docker, settings, monkeypatch=monkeypatch)
    assert result.status is ExecutionStatus.FAILED
    assert result.isolation_enforced is True
    assert result.case_results[0].status is ExecutionStatus.FAILED
    assert result.case_results[0].failure_message == "assert 0 == 1"
    assert result.status is not ExecutionStatus.SANDBOX_UNAVAILABLE


def test_timeout_and_infrastructure_errors_are_distinct(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = _settings(monkeypatch)
    run_dir = tmp_path / "run"
    _write_run(run_dir)
    timed = FakeDocker(output=ContainerOutput(137, "", "", True, False))
    timed_result, _timed_report = _run(run_dir, timed, settings, monkeypatch=monkeypatch)
    assert timed_result.status is ExecutionStatus.TIMED_OUT
    assert timed_result.isolation_enforced is True
    assert "oracle-lab-abcd1234" in timed.removed

    infrastructure = FakeDocker(output=ContainerOutput(125, "", "daemon", False, False))
    infra_result, _infra_report = execute_validated_run(
        run_dir,
        settings=settings,
        docker=infrastructure,
        now=NOW,
        run_token="dddd4444",
    )
    assert infra_result.status is ExecutionStatus.SANDBOX_UNAVAILABLE
    assert infra_result.isolation_enforced is False
    assert infra_result.case_results == []

    broken = FakeDocker(run_error=DockerRunError("docker run could not be started"))
    broken_result, _broken_report = execute_validated_run(
        run_dir,
        settings=settings,
        docker=broken,
        now=NOW,
        run_token="eeee5555",
    )
    assert broken_result.status is ExecutionStatus.SANDBOX_UNAVAILABLE
    assert "oracle-lab-eeee5555" in broken.removed


def test_an_unsafe_command_is_not_started(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    settings = _settings(monkeypatch)
    run_dir = tmp_path / "run"
    _write_run(run_dir)
    monkeypatch.setattr(
        "oracle_lab.execution.runner.build_run_argv",
        lambda **kwargs: ["docker", "run", "--privileged", "oracle-lab-sandbox:local"],
    )
    docker = FakeDocker()
    result, _report = _run(run_dir, docker, settings, monkeypatch=monkeypatch)
    assert result.status is ExecutionStatus.SANDBOX_UNAVAILABLE
    assert docker.argv == []
    assert "isolation" in result.stderr_excerpt or "forbidden" in result.stderr_excerpt
    assert not (tmp_path / "workspace").exists()


def test_exit_code_without_junit_still_records_a_failure() -> None:
    status = overall_status(1, timed_out=False, cases=[])
    assert status is ExecutionStatus.FAILED
    assert overall_status(125, timed_out=False, cases=[]) is ExecutionStatus.SANDBOX_UNAVAILABLE
    assert (
        overall_status(
            137,
            timed_out=False,
            cases=[TestCaseExecution(test_id="case-1", status=ExecutionStatus.FAILED)],
        )
        is ExecutionStatus.FAILED
    )


def test_command_prints_pass_and_fail(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    _settings(monkeypatch, llm_api_key=SECRET)
    run_dir = Path("runs") / "demo"
    _write_run(run_dir)
    passed = FakeDocker(junit=_junit(_NAME))
    monkeypatch.setattr("oracle_lab.execution.runner.DockerCli", lambda: passed)
    status = main(["execute", "--run", "runs/demo"])
    captured = capsys.readouterr()
    assert status == 0
    assert "Task: ecommerce-pricing" in captured.out
    assert "Status: passed" in captured.out
    assert "Isolation: enforced" in captured.out
    assert SECRET not in captured.out

    _write_run(Path("runs") / "demo-fail")
    failed = FakeDocker(
        output=ContainerOutput(1, "", "1 failed", False, False),
        junit=_junit(_NAME, failure="assert 0 == 1"),
    )
    monkeypatch.setattr("oracle_lab.execution.runner.DockerCli", lambda: failed)
    failed_status = main(["execute", "--run", "runs/demo-fail"])
    failed_out = capsys.readouterr()
    assert failed_status == 1
    assert "Status: failed" in failed_out.out

    missing = main(["execute", "--run", "runs/absent"])
    missing_out = capsys.readouterr()
    assert missing == 2
    assert "suite.json" in missing_out.err


def test_execution_sources_do_not_run_pytest_on_the_host() -> None:
    runner = Path("src/oracle_lab/execution/runner.py").read_text(encoding="utf-8")
    workspace = Path("src/oracle_lab/execution/workspace.py").read_text(encoding="utf-8")
    assert "subprocess" not in runner
    assert "subprocess" not in workspace
    assert "pytest.main" not in runner
    assert "exec(" not in runner
    assert "importlib" not in runner


@pytest.mark.integration
def test_docker_executes_a_local_fixture_when_available(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from oracle_lab.execution.docker_cli import DockerCli

    client = DockerCli()
    reason = client.probe()
    if reason:
        pytest.skip(reason)
    settings = _settings(monkeypatch)
    if not client.image_present(settings.sandbox_image):
        pytest.skip(f"sandbox image is not available: {settings.sandbox_image}")
    source = (
        "from decimal import Decimal\n"
        "from pricing import calculate_discount\n"
        "\n"
        "def test_two_hundred_has_a_twenty_discount():\n"
        "    assert calculate_discount(Decimal('200.00')) == Decimal('20.00')\n"
    )
    run_dir = tmp_path / "run"
    _write_run(run_dir, name="test_two_hundred_has_a_twenty_discount", source=source)
    result, report = execute_validated_run(run_dir, settings=settings, docker=client)
    assert report.is_file()
    assert result.isolation_enforced is True
    assert result.status is ExecutionStatus.PASSED
