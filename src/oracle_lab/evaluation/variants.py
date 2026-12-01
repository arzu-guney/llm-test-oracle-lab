"""Build an allow-listed faulty module without executing it.

The catalogue says which public name to replace and which function body to
copy. Only that function is appended to the reference source. Scenario files
and the rest of the fault module stay on the host.
"""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass

from oracle_lab.execution.errors import ExecutionInputError
from oracle_lab.tasks import implementation_paths, repo_root
from reference_oracles.codec import load_bundle

_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PROJECTS = {
    "ecommerce-pricing": "ecommerce",
    "booking-validation": "booking",
}
_FAULT_FILES = {
    "ecommerce-pricing": "reference_oracles/ecommerce/faults.py",
    "booking-validation": "reference_oracles/booking/faults.py",
}


class MissingFaultFixture(ExecutionInputError):
    """A registered fault id has no extractable function body."""


@dataclass(frozen=True)
class FaultSpec:
    """One catalogue fault the evaluator is allowed to stage."""

    fault_id: str
    function: str
    entrypoint: str


@dataclass(frozen=True)
class StagedVariant:
    """Bytes that replace the reference module for one fault."""

    fault_id: str
    function: str
    entrypoint: str
    source: bytes
    sha256: str


def project_for(task_id: str) -> str:
    """Return the catalogue project id for a canonical task."""
    try:
        return _PROJECTS[task_id]
    except KeyError:
        raise ExecutionInputError("the suite task has no registered fault catalogue") from None


def reference_digest(task_id: str) -> str:
    """Return the SHA-256 of the registered reference implementation."""
    return hashlib.sha256(_read_allow_listed(implementation_paths(task_id)[0])).hexdigest()


def registered_faults(task_id: str) -> tuple[FaultSpec, ...]:
    """Return the catalogue faults in their stored order."""
    bundle = load_bundle(project_for(task_id))
    specs: list[FaultSpec] = []
    for fault in bundle.faults.faults:
        if fault.project != project_for(task_id):
            raise ExecutionInputError("the fault catalogue does not match the task")
        specs.append(
            FaultSpec(
                fault_id=fault.fault_id,
                function=fault.function,
                entrypoint=fault.entrypoint,
            )
        )
    return tuple(specs)


def build_variant(task_id: str, spec: FaultSpec) -> StagedVariant:
    """Return a reference module with one public name bound to a fault function."""
    if not _NAME.fullmatch(spec.function) or not _NAME.fullmatch(spec.entrypoint):
        raise MissingFaultFixture("the fault entrypoint is not a plain function name")
    reference = _read_allow_listed(implementation_paths(task_id)[0]).decode("utf-8")
    fault_source = _read_allow_listed(_FAULT_FILES[task_id]).decode("utf-8")
    if spec.function not in _function_names(reference):
        raise MissingFaultFixture(f"{spec.fault_id} does not name a reference function")
    body = _extract_function(fault_source, spec.entrypoint)
    if body is None:
        raise MissingFaultFixture(f"{spec.fault_id} has no function named {spec.entrypoint}")
    combined = f"{reference.rstrip()}\n\n{body}\n\n{spec.function} = {spec.entrypoint}\n"
    try:
        ast.parse(combined)
    except SyntaxError:
        raise MissingFaultFixture(f"{spec.fault_id} did not form a valid module") from None
    payload = combined.encode("utf-8")
    return StagedVariant(
        fault_id=spec.fault_id,
        function=spec.function,
        entrypoint=spec.entrypoint,
        source=payload,
        sha256=hashlib.sha256(payload).hexdigest(),
    )


def _allowed_paths() -> set[str]:
    paths = set(_FAULT_FILES.values())
    for task_id in _PROJECTS:
        paths.update(implementation_paths(task_id))
    return paths


def _read_allow_listed(relative: str) -> bytes:
    root = repo_root().resolve()
    candidate = (root / relative).resolve()
    try:
        inside = candidate.relative_to(root).as_posix()
    except ValueError:
        raise ExecutionInputError("a variant path escapes the repository") from None
    if inside != relative or inside not in _allowed_paths() or not candidate.is_file():
        raise ExecutionInputError("refusing to read a path outside the variant allow-list")
    return candidate.read_bytes()


def _function_names(source: str) -> set[str]:
    tree = ast.parse(source)
    return {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}


def _extract_function(source: str, name: str) -> str | None:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return ast.get_source_segment(source, node)
    return None
