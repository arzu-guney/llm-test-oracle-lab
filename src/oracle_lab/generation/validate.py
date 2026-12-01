"""Turn provider text into a ``GeneratedTestSuite`` without executing it.

JSON parsing and ``GeneratedTestCase`` validation, including ``ast.parse``,
check structure only. They do not compile, import, or run the source.
"""

from __future__ import annotations

import ast
import json

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from oracle_lab.generation.prompt import PROMPT_VERSION
from oracle_lab.llm.errors import GenerationValidationError
from oracle_lab.models import (
    MAX_CASES_PER_SUITE,
    GeneratedTestCase,
    GeneratedTestSuite,
    GenerationProvenance,
    ProgrammingTask,
)

MAX_MODEL_RESPONSE_CHARS = 200_000
_COMMON_IMPORTS = {"decimal", "datetime", "collections", "typing", "pytest"}

_CASE_FIELDS = (
    "test_id",
    "name",
    "target",
    "source",
    "oracle_kind",
    "oracle_description",
)


class ModelCaseBatch(BaseModel):
    """Provider payload before suite ids and provenance are attached."""

    model_config = ConfigDict(extra="forbid")

    cases: list[GeneratedTestCase] = Field(min_length=1, max_length=MAX_CASES_PER_SUITE)


def provider_response_schema() -> dict[str, object]:
    """Return the JSON schema requested from the provider.

    Local ``GeneratedTestCase`` validation is stricter than this schema.
    The schema lists the same field names and the oracle-kind enum.
    """
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "cases": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "test_id": {"type": "string"},
                        "name": {"type": "string"},
                        "target": {"type": "string"},
                        "source": {"type": "string"},
                        "oracle_kind": {
                            "type": "string",
                            "enum": ["assertion", "exception", "approximate"],
                        },
                        "oracle_description": {"type": "string"},
                    },
                    "required": list(_CASE_FIELDS),
                },
            }
        },
        "required": ["cases"],
    }


def response_format() -> dict[str, object]:
    """Return the OpenAI structured-output wrapper."""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "generated_test_suite",
            "strict": True,
            "schema": provider_response_schema(),
        },
    }


def parse_cases(raw: str) -> list[GeneratedTestCase]:
    """Parse and validate case objects. Source is parsed, not executed."""
    if len(raw) > MAX_MODEL_RESPONSE_CHARS:
        raise GenerationValidationError("model response exceeds the size limit")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise GenerationValidationError("model response is not valid JSON") from None
    try:
        batch = ModelCaseBatch.model_validate(payload)
    except ValidationError as exc:
        detail = str(exc).splitlines()[0][:500]
        raise GenerationValidationError(
            f"model response does not match the test suite schema: {detail}"
        ) from None
    return list(batch.cases)


def assert_cases_match_task(cases: list[GeneratedTestCase], task: ProgrammingTask) -> None:
    """Reject targets and imports outside the selected task."""
    for case in cases:
        if case.target not in task.public_api:
            message = f"{case.test_id} target is outside the task public API"
            raise GenerationValidationError(message)
        for module in _imported_modules(case.source):
            if not _import_allowed(module, task):
                raise GenerationValidationError(
                    f"{case.test_id} imports a module outside the task boundary: {module}"
                )


def build_suite(
    *,
    suite_id: str,
    task: ProgrammingTask,
    cases: list[GeneratedTestCase],
    provenance: GenerationProvenance,
) -> GeneratedTestSuite:
    """Attach provenance and enforce unique ids through the suite model."""
    if provenance.prompt_version != PROMPT_VERSION:
        raise GenerationValidationError("prompt version does not match the template")
    try:
        return GeneratedTestSuite(
            suite_id=suite_id,
            task_id=task.task_id,
            cases=cases,
            provenance=provenance,
        )
    except ValidationError as exc:
        detail = str(exc).splitlines()[0][:500]
        message = f"generated suite is internally inconsistent: {detail}"
        raise GenerationValidationError(message) from None


def _imported_modules(source: str) -> list[str]:
    tree = ast.parse(source)
    modules: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level != 0 or node.module is None:
                raise GenerationValidationError("relative imports are outside the task boundary")
            modules.append(node.module)
    return modules


def _import_allowed(module: str, task: ProgrammingTask) -> bool:
    root = module.split(".", maxsplit=1)[0]
    if root in _COMMON_IMPORTS and module == root:
        return True
    if root in _COMMON_IMPORTS and module.startswith(root + "."):
        return True
    public_roots = {name.split(".", maxsplit=1)[0] for name in task.public_api}
    if module in public_roots:
        return True
    package = task.project_path.replace("/", ".")
    return module == package or module.startswith(package + ".")
