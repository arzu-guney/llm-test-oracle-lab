"""Pilot evaluation tests use a scripted Docker client. They do not start a container."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tests.test_execution import (
    _NAME,
    SECRET,
    TOKEN,
    _junit,
    _settings,
    _write_run,
)

from oracle_lab.__main__ import main
from oracle_lab.evaluation import evaluate_oracles, evaluate_validated_run
from oracle_lab.evaluation.pilot import evaluate_validated_run as run_pilot
from oracle_lab.evaluation.report import PilotEvaluation
from oracle_lab.evaluation.variants import (
    MissingFaultFixture,
    build_variant,
    registered_faults,
)
from oracle_lab.execution.docker_cli import ContainerOutput
from oracle_lab.execution.errors import ExecutionInputError
from oracle_lab.execution.workspace import stage_workspace
from oracle_lab.generation.prompt import build_messages
from oracle_lab.models import GeneratedTestSuite
from oracle_lab.tasks import GenerationCondition, generation_paths

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
_BARE = (
    "from decimal import Decimal\n"
    "from pricing import calculate_discount\n"
    "\n"
    "def test_discount_is_zero_at_threshold():\n"
    "    calculate_discount(Decimal('100.00'))\n"
)


class ScriptedDocker:
    """Return one prepared container result per run, in order."""

    def __init__(self, steps: list[tuple[ContainerOutput, str | None]]) -> None:
        self.steps = steps
        self.argv: list[list[str]] = []
        self.calls = 0

    def probe(self) -> str | None:
        return None

    def image_present(self, image: str) -> bool:
        return True

    def run(self, argv: list[str], *, timeout: float, container_name: str) -> ContainerOutput:
        self.argv.append(list(argv))
        self.calls += 1
        return self.steps[self.calls - 1][0]

    def copy_out(self, container_name: str, container_path: str, destination: Path) -> bool:
        junit = self.steps[self.calls - 1][1]
        if junit is None:
            return False
        destination.write_text(junit, encoding="utf-8")
        return True

    def remove(self, container_name: str) -> None:
        return None


def _output(code: int, *, timed_out: bool = False, stdout: str = "") -> ContainerOutput:
    return ContainerOutput(code, stdout, "", timed_out, False)


def _pass() -> tuple[ContainerOutput, str | None]:
    return _output(0), _junit(_NAME)


def _assertion_failure() -> tuple[ContainerOutput, str | None]:
    return _output(1), _junit(_NAME, "assert 10.00 == 0.00")


def _import_error() -> tuple[ContainerOutput, str | None]:
    junit = _junit(_NAME).replace(
        f'name="{_NAME}" time="0.01">',
        f'name="{_NAME}" time="0.01"><error message="ImportError">import</error>',
    )
    return _output(1), junit


def _pilot(
    directory: Path,
    steps: list[tuple[ContainerOutput, str | None]],
    monkeypatch: pytest.MonkeyPatch,
    *,
    source: str | None = None,
):
    if source is None:
        _write_run(directory)
    else:
        _write_run(directory, source=source)
    docker = ScriptedDocker(steps)
    report, path = run_pilot(
        directory,
        settings=_settings(monkeypatch),
        docker=docker,
        now=NOW,
        run_token=TOKEN,
    )
    return report, path, docker


def test_reference_pass_and_assertion_failure_detects_the_fault(tmp_path, monkeypatch):
    report, _, docker = _pilot(
        tmp_path / "run",
        [_pass(), _assertion_failure(), _assertion_failure(), _assertion_failure()],
        monkeypatch,
    )
    assert docker.calls == 4
    assert report.reference_passed == 1
    assert report.known_faults_detected == 3
    assert report.known_faults_not_detected == 0
    assert report.fault_detection_rate == "3/3"
    assert report.accepted_as_validation is True
    assert report.faults[0].detecting_test_ids == ["case-1"]
    assert report.faults[0].outcome == "detected"


def test_reference_and_mutant_both_passing_is_not_detection(tmp_path, monkeypatch):
    report, _, _docker = _pilot(tmp_path / "run", [_pass(), _pass(), _pass(), _pass()], monkeypatch)
    assert report.known_faults_detected == 0
    assert report.known_faults_not_detected == 3
    assert report.fault_detection_rate == "0/3"
    assert all(item.outcome == "not_detected" for item in report.faults)


def test_reference_failure_is_not_detection(tmp_path, monkeypatch):
    report, _, _docker = _pilot(
        tmp_path / "run",
        [_assertion_failure(), _assertion_failure(), _pass(), _pass()],
        monkeypatch,
    )
    assert report.reference_failed == 1
    assert report.reference_passed == 0
    assert report.known_faults_detected == 0
    assert report.inconclusive_reference_tests == 1
    assert report.faults[0].comparisons[0].inconclusive_reason == "reference_failed"


def test_infrastructure_error_excludes_every_fault(tmp_path, monkeypatch):
    report, _, docker = _pilot(
        tmp_path / "run",
        [(_output(125, stdout="daemon"), None)],
        monkeypatch,
    )
    assert docker.calls == 1
    assert report.reference_status == "sandbox_unavailable"
    assert report.known_faults_excluded == 3
    assert report.known_faults_eligible == 0
    assert report.fault_detection_rate is None
    assert report.accepted_as_validation is False
    assert {item.exclusion_reason for item in report.faults} == {"infrastructure"}


def test_timeout_is_excluded_and_not_counted_as_detection(tmp_path, monkeypatch):
    report, _, docker = _pilot(
        tmp_path / "run",
        [_pass(), _assertion_failure(), _pass(), (_output(137, timed_out=True), None)],
        monkeypatch,
    )
    assert docker.calls == 4
    by_id = {item.fault_id: item for item in report.faults}
    assert by_id["ECOM-F1"].outcome == "detected"
    assert by_id["ECOM-F2"].outcome == "not_detected"
    assert by_id["ECOM-F3"].outcome == "excluded"
    assert by_id["ECOM-F3"].exclusion_reason == "timeout"
    assert report.known_faults_total == 3
    assert report.known_faults_eligible == 2
    assert report.known_faults_detected == 1
    assert report.known_faults_not_detected == 1
    assert report.known_faults_excluded == 1
    assert report.fault_detection_rate == "1/2"


def test_import_error_on_a_mutant_is_not_detection(tmp_path, monkeypatch):
    report, _, _docker = _pilot(
        tmp_path / "run",
        [_pass(), _import_error(), _pass(), _pass()],
        monkeypatch,
    )
    assert report.faults[0].outcome == "not_detected"
    assert report.faults[0].comparisons[0].mutant_status == "error"
    assert report.known_faults_detected == 0


def test_empty_suite_is_refused_before_docker(tmp_path, monkeypatch):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "suite.json").write_text('{"cases": []}', encoding="utf-8")
    docker = ScriptedDocker([])
    with pytest.raises(ExecutionInputError, match="no tests"):
        run_pilot(run_dir, settings=_settings(monkeypatch), docker=docker, now=NOW, run_token=TOKEN)
    assert docker.calls == 0


def test_suite_without_an_assertion_is_not_accepted(tmp_path, monkeypatch):
    report, _, _docker = _pilot(
        tmp_path / "run",
        [_pass(), _pass(), _pass(), _pass()],
        monkeypatch,
        source=_BARE,
    )
    assert report.assertion_bearing_count == 0
    assert report.syntactically_valid_count == 1
    assert report.accepted_as_validation is False
    assert report.known_faults_detected == 0


def test_missing_fault_fixture_is_excluded(tmp_path, monkeypatch):
    def selective(task_id: str, spec):
        if spec.fault_id == "ECOM-F2":
            raise MissingFaultFixture("ECOM-F2 has no function")
        return build_variant(task_id, spec)

    monkeypatch.setattr("oracle_lab.evaluation.pilot.build_variant", selective)
    report, _, docker = _pilot(
        tmp_path / "run",
        [_pass(), _assertion_failure(), _assertion_failure()],
        monkeypatch,
    )
    assert docker.calls == 3
    missing = report.faults[1]
    assert missing.fault_id == "ECOM-F2"
    assert missing.outcome == "excluded"
    assert missing.exclusion_reason == "missing_fixture"
    assert report.fault_detection_rate == "2/2"


def test_invalid_metadata_does_not_call_docker(tmp_path, monkeypatch):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "suite.json").write_text("{", encoding="utf-8")
    (run_dir / "run.json").write_text("{}", encoding="utf-8")
    docker = ScriptedDocker([])
    with pytest.raises(ExecutionInputError, match="malformed"):
        run_pilot(run_dir, settings=_settings(monkeypatch), docker=docker, now=NOW, run_token=TOKEN)
    assert docker.calls == 0
    assert not (run_dir / "evaluations").exists()


def test_report_is_persisted_and_not_overwritten(tmp_path, monkeypatch):
    steps = [
        _pass(),
        _assertion_failure(),
        _pass(),
        (_output(137, timed_out=True, stdout=SECRET), None),
    ]
    report, path, docker = _pilot(tmp_path / "run", steps, monkeypatch)
    stored = PilotEvaluation.model_validate_json(path.read_text(encoding="utf-8"))
    assert stored == report
    assert SECRET not in path.read_text(encoding="utf-8")
    assert stored.study_label == "small-pilot"
    assert stored.model == "fake-model"
    assert stored.prompt_version == "v1"
    assert stored.condition == "specification_only"
    assert stored.reference_sha256
    assert "llm_api_key" not in stored.sandbox
    with pytest.raises(ExecutionInputError, match="overwrite"):
        run_pilot(
            tmp_path / "run",
            settings=_settings(monkeypatch),
            docker=docker,
            now=NOW,
            run_token=TOKEN,
        )


def test_private_catalogues_do_not_enter_generation_or_the_container(tmp_path, monkeypatch):
    messages = build_messages("ecommerce", GenerationCondition.SPECIFICATION_ONLY)
    prompt = "\n".join(message["content"] for message in messages)
    assert "reference_oracles" not in prompt
    assert "faulty_output" not in prompt
    assert "ECOM-F1" not in prompt
    paths = generation_paths("ecommerce-pricing", GenerationCondition.SPECIFICATION_ONLY)
    assert all("reference_oracles" not in path for path in paths)

    staged: list[bytes | None] = []
    original = stage_workspace

    def spy(workspace, task_id, suite, *, implementation=None):
        staged.append(implementation)
        return original(workspace, task_id, suite, implementation=implementation)

    monkeypatch.setattr("oracle_lab.execution.runner.stage_workspace", spy)
    _report, _path, docker = _pilot(
        tmp_path / "run",
        [_pass(), _pass(), _pass(), _pass()],
        monkeypatch,
    )
    assert staged[0] is None
    assert all(payload is not None and b"faulty_output" not in payload for payload in staged[1:])
    command = " ".join(" ".join(argv) for argv in docker.argv)
    assert "reference_oracles" not in command
    assert "docker.sock" not in command
    assert "--privileged" not in command
    variant = build_variant("ecommerce-pricing", registered_faults("ecommerce-pricing")[0])
    tree = ast.parse(variant.source.decode("utf-8"))
    names = [node.name for node in tree.body if isinstance(node, ast.FunctionDef)]
    assert "discount_rate_20" in names
    assert "calculate_order_total = discount_rate_20" in variant.source.decode("utf-8")


def test_cli_prints_the_pilot_summary(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _write_run(tmp_path / "run")
    scripted = ScriptedDocker([_pass(), _assertion_failure(), _pass(), _pass()])
    monkeypatch.setattr("oracle_lab.execution.runner.DockerCli", lambda: scripted)
    _settings(monkeypatch)
    assert main(["evaluate", "--run", "run"]) == 0
    printed = capsys.readouterr().out
    assert "Fault-detection rate: 1/3" in printed
    assert "does not prove that an oracle is correct" in printed
    assert "small pilot" in printed
    with pytest.raises(SystemExit):
        main(["execute", "--run", "run", "--implementation", "faults.py"])


def test_unstructured_evaluation_still_fails_closed():
    with pytest.raises(NotImplementedError, match="not implemented"):
        evaluate_oracles("unused")


def test_evaluate_oracles_is_not_the_pilot_entry():
    assert run_pilot is evaluate_validated_run


@pytest.mark.integration
def test_docker_detects_only_the_threshold_fault(tmp_path, monkeypatch):
    from oracle_lab.execution.docker_cli import DockerCli

    client = DockerCli()
    if client.probe() is not None or not client.image_present("oracle-lab-sandbox:local"):
        pytest.skip("sandbox image is not available")
    run_dir = tmp_path / "run"
    _write_run(run_dir)
    suite_text = (run_dir / "suite.json").read_text(encoding="utf-8")
    suite = GeneratedTestSuite.model_validate_json(suite_text)
    assert "100.00" in suite.cases[0].source
    settings = _settings(monkeypatch, sandbox_timeout_seconds=120)
    report, _path = run_pilot(run_dir, settings=settings, docker=client, now=NOW)
    by_id = {item.fault_id: item.outcome for item in report.faults}
    assert report.reference_passed == 1
    assert by_id == {"ECOM-F1": "not_detected", "ECOM-F2": "detected", "ECOM-F3": "not_detected"}
    assert report.fault_detection_rate == "1/3"
    assert report.accepted_as_validation is True
    assert report.model == "fake-model"
