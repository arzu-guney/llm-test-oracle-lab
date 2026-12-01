"""Versioned prompt for structured pytest generation.

The prompt is built only from ``generation_paths``. File contents are read
one path at a time. The directory is not walked, and private oracle files
are refused even if a caller supplies their paths.
"""

from __future__ import annotations

from oracle_lab.models import ProgrammingTask
from oracle_lab.tasks import GenerationCondition, generation_paths, get_task, repo_root

PROMPT_VERSION = "v1"
MAX_CONTEXT_FILE_CHARS = 100_000

REQUIREMENT_RULE = (
    "Do not assume that an implementation is correct simply because it produces "
    "a particular result. Expected outcomes should follow the stated requirements."
)

_PRIVATE_PREFIXES = ("reference_oracles/", "tests/", "experiments/", "results/")

_SYSTEM_PROMPT = f"""You write pytest unit tests for one Python task.
Return only JSON that matches the response schema. Do not add Markdown fences.

{REQUIREMENT_RULE}

A test that is syntactically valid is not evidence that its assertions are correct.
Expected values and expected exceptions must come from the requirements in the supplied context.

Generate pytest-compatible tests with:
- descriptive test names that start with test_
- explicit assertions, or pytest.raises for invalid input
- at least one ordinary case, one boundary case, and one invalid-input case
  when the requirements support them
- one public target per test, chosen from the listed public API

Each test source contains optional absolute imports and exactly one synchronous function.
The function name equals the name field. Do not import reference oracles, fault modules,
os, subprocess, socket, or network libraries.
"""


def build_messages(task_name: str, condition: GenerationCondition) -> list[dict[str, str]]:
    """Return the system and user messages for one allow-listed generation call."""
    task = get_task(task_name)
    paths = generation_paths(task.task_id, condition)
    context = _read_allow_listed(paths)
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": _user_prompt(task, condition, context)},
    ]


def _read_allow_listed(paths: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    root = repo_root()
    loaded: list[tuple[str, str]] = []
    for path in paths:
        if path.startswith(_PRIVATE_PREFIXES) or ".." in path.split("/"):
            raise ValueError("refusing to read private oracle material")
        file_path = root / path
        if not file_path.is_file():
            raise ValueError(f"allow-listed context is not a file: {path}")
        text = file_path.read_text(encoding="utf-8")
        if len(text) > MAX_CONTEXT_FILE_CHARS:
            raise ValueError(f"allow-listed file exceeds the context size limit: {path}")
        loaded.append((path, text))
    return tuple(loaded)


def _user_prompt(
    task: ProgrammingTask,
    condition: GenerationCondition,
    context: tuple[tuple[str, str], ...],
) -> str:
    functions = "\n".join(f"- {name}" for name in task.public_api)
    constraints = "\n".join(f"- {item}" for item in task.constraints)
    blocks = []
    for path, text in context:
        blocks.append(f"===== FILE {path} =====\n{text.rstrip()}\n===== END FILE {path} =====")
    files = "\n\n".join(blocks)
    implementation_note = ""
    if condition is GenerationCondition.SPECIFICATION_AND_IMPLEMENTATION:
        implementation_note = (
            "The implementation source is context for the functions under test. "
            "It is not an oracle. Apply the requirement rule in the system message.\n\n"
        )
    return (
        f"Prompt-Version: {PROMPT_VERSION}\n"
        f"Task: {task.task_id}\n"
        f"Name: {task.name}\n"
        f"Condition: {condition.value}\n"
        f"Description: {task.description}\n\n"
        f"Public API:\n{functions}\n\n"
        f"Requirements:\n{constraints}\n\n"
        f"{implementation_note}"
        f"Permitted context files:\n{files}\n"
    )
