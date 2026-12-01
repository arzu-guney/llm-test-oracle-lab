"""Load a validated run and copy only the files the sandbox may see.

The copy is byte-for-byte. Nothing in this module imports the generated
tests or the implementation.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from oracle_lab.execution.errors import ExecutionInputError
from oracle_lab.generation.records import GenerationRun, ValidationStatus
from oracle_lab.models import GeneratedTestSuite
from oracle_lab.tasks import get_task, implementation_paths, repo_root

_MAX_STAGED_TESTS = 2_000_000


def load_validated_run(run_dir: Path) -> tuple[GenerationRun, GeneratedTestSuite]:
    """Read ``run.json`` and ``suite.json`` from one generation directory."""
    run_path = run_dir / "run.json"
    suite_path = run_dir / "suite.json"
    if not run_path.is_file() or not suite_path.is_file():
        raise ExecutionInputError("the run directory must contain run.json and suite.json")
    try:
        run = GenerationRun.model_validate_json(run_path.read_text(encoding="utf-8"))
        suite = GeneratedTestSuite.model_validate_json(suite_path.read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        raise ExecutionInputError("run files are malformed") from None
    if run.validation_status is not ValidationStatus.VALIDATED:
        raise ExecutionInputError("only a validated suite can be executed")
    if suite.task_id != run.task_id or suite.suite_id != run.run_id:
        raise ExecutionInputError("suite.json does not match run.json")
    return run, suite


def stage_workspace(
    workspace: Path,
    task_id: str,
    suite: GeneratedTestSuite,
    *,
    implementation: bytes | None = None,
) -> None:
    """Write one implementation and the generated tests into ``workspace``.

    ``implementation`` replaces the registered reference file. The evaluator
    uses it for an allow-listed fault variant. Callers cannot choose a path.
    """
    try:
        relative_paths = implementation_paths(task_id)
        project = get_task(task_id).project_path
    except KeyError:
        raise ExecutionInputError("the suite task is not a registered public task") from None
    if len(relative_paths) != 1:
        raise ExecutionInputError("the runner stages exactly one implementation file")
    if implementation is not None:
        payload = _checked_payload(implementation)
    else:
        payload = _read_implementation(relative_paths[0])
    module_name = Path(relative_paths[0]).name
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / module_name).write_bytes(payload)
    package = workspace.joinpath(*project.split("/"))
    package.mkdir(parents=True)
    _empty_packages(workspace, package)
    (package / module_name).write_bytes(payload)
    tests = workspace / "tests"
    tests.mkdir()
    rendered = _render_tests(suite)
    (tests / "test_generated.py").write_text(rendered, encoding="utf-8")
    _reject_private_entries(workspace)


def _checked_payload(payload: bytes) -> bytes:
    if not payload or b"\x00" in payload or len(payload) > 200_000:
        raise ExecutionInputError("the staged implementation is empty, unsafe, or too large")
    return payload


def _read_implementation(relative: str) -> bytes:
    root = repo_root().resolve()
    candidate = (root / relative).resolve()
    try:
        inside = candidate.relative_to(root).as_posix()
    except ValueError:
        raise ExecutionInputError("implementation path escapes the repository") from None
    if inside != relative or "reference_oracles" in inside.split("/"):
        raise ExecutionInputError("refusing to stage a path outside the implementation allow-list")
    if not candidate.is_file():
        raise ExecutionInputError("implementation file is missing")
    return candidate.read_bytes()


def _empty_packages(workspace: Path, package: Path) -> None:
    current = package
    while current != workspace:
        init = current / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")
        if current.parent == current:
            break
        current = current.parent


def _render_tests(suite: GeneratedTestSuite) -> str:
    parts = [case.source.rstrip() + "\n" for case in suite.cases]
    rendered = "\n".join(parts)
    if len(rendered) > _MAX_STAGED_TESTS:
        raise ExecutionInputError("the staged tests exceed the size limit")
    return rendered


def _reject_private_entries(workspace: Path) -> None:
    for path in workspace.rglob("*"):
        if "reference_oracles" in path.parts or path.name in {"faults.py", "scenarios.json"}:
            raise ExecutionInputError("refusing to stage private reference data")
