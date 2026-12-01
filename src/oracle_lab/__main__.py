"""Command line for allow-listed generation and isolated execution.

Examples::

    python -m oracle_lab generate --task ecommerce --condition specification_only
    python -m oracle_lab generate --task booking --condition specification_only
    python -m oracle_lab execute --run experiments/runs/<run-id>
    python -m oracle_lab evaluate --run experiments/runs/<run-id>

``execute`` and ``evaluate`` run pytest in Docker. They do not run generated
tests on the host.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from oracle_lab.evaluation import evaluate_validated_run, format_pilot_summary
from oracle_lab.execution import execute_validated_run, format_execution_summary
from oracle_lab.execution.errors import ExecutionInputError
from oracle_lab.execution.workspace import load_validated_run
from oracle_lab.generation import format_summary, generate_test_suite
from oracle_lab.generation.records import GenerationRun
from oracle_lab.llm.errors import (
    GenerationFailed,
    GenerationValidationError,
    MissingCredentialsError,
    ProviderError,
)
from oracle_lab.models import ExecutionStatus
from oracle_lab.tasks import GenerationCondition


def main(argv: list[str] | None = None) -> int:
    """Run one command and return a process status code."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "generate":
        return _generate(args.task, args.condition)
    if args.command == "execute":
        return _execute(args.run)
    if args.command == "evaluate":
        return _evaluate(args.run)
    parser.error("a command is required")


def _generate(task: str, condition: str) -> int:
    try:
        run = generate_test_suite(task, condition)
    except GenerationFailed as exc:
        failed = exc.run
        if isinstance(failed, GenerationRun):
            print(format_summary(failed))
        print(str(exc), file=sys.stderr)
        return 1
    except (
        MissingCredentialsError,
        ProviderError,
        GenerationValidationError,
        KeyError,
        ValueError,
    ) as exc:
        print(f"Validation: failed\n{exc}", file=sys.stderr)
        return 1
    print(format_summary(run))
    return 0


def _execute(run: str) -> int:
    run_dir = Path(run)
    try:
        result, report = execute_validated_run(run_dir)
        loaded, _suite = load_validated_run(run_dir)
    except ExecutionInputError as exc:
        print(f"Execution: not run\n{exc}", file=sys.stderr)
        return 2
    shown = _display_output(run_dir, report, Path(run))
    print(format_execution_summary(result, task_id=loaded.task_id, output=shown))
    if result.status is ExecutionStatus.PASSED:
        return 0
    if result.status is ExecutionStatus.SANDBOX_UNAVAILABLE:
        return 2
    return 1


def _evaluate(run: str) -> int:
    run_dir = Path(run)
    try:
        report, destination = evaluate_validated_run(run_dir)
    except ExecutionInputError as exc:
        print(f"Evaluation: not run\n{exc}", file=sys.stderr)
        return 2
    shown = _display_output(run_dir, destination, Path(run))
    print(format_pilot_summary(report, shown.as_posix()))
    if report.reference_status == ExecutionStatus.SANDBOX_UNAVAILABLE.value:
        return 2
    return 0


def _display_output(run_dir: Path, report: Path, requested: Path) -> Path:
    try:
        relative = report.resolve().relative_to(run_dir.resolve())
    except ValueError:
        return Path(report.name)
    return Path(requested.as_posix()) / Path(relative.as_posix())


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m oracle_lab",
        description="Generate tests and execute a validated suite in Docker.",
    )
    subcommands = parser.add_subparsers(dest="command", required=True)
    generate = subcommands.add_parser(
        "generate",
        help="generate a test suite with the configured model",
    )
    generate.add_argument(
        "--task",
        required=True,
        help="Task id or alias: ecommerce, booking, ecommerce-pricing, booking-validation.",
    )
    generate.add_argument(
        "--condition",
        default=GenerationCondition.SPECIFICATION_ONLY.value,
        choices=[item.value for item in GenerationCondition],
        help="Context allow-list. The default is specification_only.",
    )
    execute = subcommands.add_parser(
        "execute",
        help="run a validated suite inside the Docker sandbox",
    )
    execute.add_argument(
        "--run",
        required=True,
        help="Directory containing run.json and suite.json from a generation run.",
    )
    evaluate = subcommands.add_parser(
        "evaluate",
        help="compare a validated suite with the reference and known faults",
    )
    evaluate.add_argument(
        "--run",
        required=True,
        help="Directory containing run.json and suite.json from a generation run.",
    )
    return parser


if __name__ == "__main__":
    sys.exit(main())
