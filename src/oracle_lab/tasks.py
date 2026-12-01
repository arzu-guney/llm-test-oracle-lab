"""Public sample tasks and the files a future generator is allowed to read.

``generation_paths`` is an allow-list. The default condition returns the
specification only. Reference catalogues, fault descriptions, and test files
are not returned in any condition. This module does not call a model and does
not read oracle expected outputs.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from oracle_lab.models import ProgrammingTask

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PRIVATE_PREFIXES = ("reference_oracles/", "tests/", "experiments/", "results/")


class GenerationCondition(StrEnum):
    """How much public task material a future generator may receive.

    ``SPECIFICATION_ONLY`` is the default. It is the condition that keeps the
    implementation source out of the prompt. ``SPECIFICATION_AND_IMPLEMENTATION``
    is explicit: the caller has chosen to show the implementation under test.
    Neither condition includes reference expected outputs or known faults.
    """

    SPECIFICATION_ONLY = "specification_only"
    SPECIFICATION_AND_IMPLEMENTATION = "specification_and_implementation"


class _TaskFiles(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    task: ProgrammingTask
    specification: str = Field(min_length=1)
    implementation_paths: tuple[str, ...] = Field(min_length=1)


def _ecommerce() -> _TaskFiles:
    task = ProgrammingTask(
        task_id="ecommerce-pricing",
        name="E-commerce pricing",
        description=(
            "Price an order. Apply a 10% discount only when the order subtotal "
            "is strictly greater than 100.00. Discount the subtotal rather than "
            "each item. Reject invalid money values. An empty order totals 0.00."
        ),
        project_path="sample_projects/ecommerce",
        specification_path="specifications/ecommerce_pricing.md",
        public_api=["pricing.calculate_discount", "pricing.calculate_order_total"],
        constraints=[
            "Apply a 10% discount only when the order subtotal is strictly greater than 100.00.",
            "A subtotal of 100.00 or less receives a discount of 0.00.",
            "Compute the discount from the order subtotal, not from each item separately.",
            "A negative price or subtotal is invalid and raises ValueError.",
            "An empty price list has an order total of 0.00.",
            "Return Decimal values rounded half-up to two decimal places.",
            "Reject non-Decimal, non-finite, and more precise than two-decimal inputs.",
        ],
    )
    return _TaskFiles(
        task=task,
        specification=task.specification_path,
        implementation_paths=("sample_projects/ecommerce/pricing.py",),
    )


def _booking() -> _TaskFiles:
    task = ProgrammingTask(
        task_id="booking-validation",
        name="Booking validation",
        description=(
            "Validate bookings and detect overlaps. A booking uses a half-open "
            "date interval [start, end). The start must be earlier than the end. "
            "Adjacent bookings do not overlap. Reject invalid intervals and "
            "non-date arguments."
        ),
        project_path="sample_projects/booking",
        specification_path="specifications/booking_validation.md",
        public_api=["validation.validate_booking", "validation.bookings_overlap"],
        constraints=[
            "A booking is valid only when start_date is strictly earlier than end_date.",
            "Equal start and end dates are invalid.",
            "Treat every booking as a half-open interval [start, end).",
            "Adjacent half-open bookings do not overlap.",
            "Partial overlaps and bookings contained inside another booking do overlap.",
            "bookings_overlap raises ValueError when either interval is invalid.",
            "Accept datetime.date only. Reject datetime values and other types.",
        ],
    )
    return _TaskFiles(
        task=task,
        specification=task.specification_path,
        implementation_paths=("sample_projects/booking/validation.py",),
    )


_TASKS = {
    "ecommerce-pricing": _ecommerce(),
    "booking-validation": _booking(),
}


_ALIASES = {
    "ecommerce": "ecommerce-pricing",
    "booking": "booking-validation",
}


def repo_root() -> Path:
    """Return the repository root that contains the allow-listed task files."""
    return _REPO_ROOT


def resolve_task_id(name: str) -> str:
    """Return the canonical task id for a public name or alias.

    ``ecommerce`` and ``booking`` are command aliases. Unknown names raise
    ``KeyError``.
    """
    candidate = _ALIASES.get(name, name)
    if candidate not in _TASKS:
        raise KeyError(name)
    return candidate


def get_task(name: str) -> ProgrammingTask:
    """Return one public task by id or alias."""
    return _TASKS[resolve_task_id(name)].task


def public_tasks() -> tuple[ProgrammingTask, ...]:
    """Return the public task records in a stable order."""
    return tuple(item.task for item in _TASKS.values())


def implementation_paths(task_id: str) -> tuple[str, ...]:
    """Return the one public implementation file staged for an execution.

    The path comes from the task registry, not from a generated suite.
    Reference catalogues are not included.
    """
    paths = _TASKS[resolve_task_id(task_id)].implementation_paths
    for path in paths:
        _require_public_file(path)
    return paths


def generation_paths(
    task_id: str,
    condition: GenerationCondition = GenerationCondition.SPECIFICATION_ONLY,
) -> tuple[str, ...]:
    """Return repository-relative files a future generator may read.

    Raises ``KeyError`` for an unknown task and ``ValueError`` when the
    condition is unknown or a selected path is missing, escapes the
    repository, or points at private oracle material.
    """
    task_files = _TASKS[task_id]
    if condition is GenerationCondition.SPECIFICATION_ONLY:
        selected = (task_files.specification,)
    elif condition is GenerationCondition.SPECIFICATION_AND_IMPLEMENTATION:
        selected = (task_files.specification, *task_files.implementation_paths)
    else:
        raise ValueError("unknown generation condition")
    for path in selected:
        _require_public_file(path)
    return selected


def _require_public_file(path: str) -> None:
    if "\\" in path or path.startswith("/"):
        raise ValueError("generation path must be a relative forward-slash path")
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("generation path must not contain parent segments")
    private_name = path.endswith(("faults.py", "faults.json", "scenarios.json"))
    if path.startswith(_PRIVATE_PREFIXES) or private_name:
        raise ValueError("generation context includes private oracle material")
    candidate = (_REPO_ROOT / path).resolve()
    if _REPO_ROOT not in candidate.parents or not candidate.is_file():
        raise ValueError("generation path is not a file inside the repository")
