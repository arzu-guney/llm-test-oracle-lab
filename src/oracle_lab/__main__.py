"""Command line for allow-listed test generation.

Examples::

    python -m oracle_lab generate --task ecommerce --condition specification_only
    python -m oracle_lab generate --task booking --condition specification_only

The command does not execute the generated tests.
"""

from __future__ import annotations

import argparse
import sys

from oracle_lab.generation import format_summary, generate_test_suite
from oracle_lab.generation.records import GenerationRun
from oracle_lab.llm.errors import (
    GenerationFailed,
    GenerationValidationError,
    MissingCredentialsError,
    ProviderError,
)
from oracle_lab.tasks import GenerationCondition


def main(argv: list[str] | None = None) -> int:
    """Run the generation command and return a process status code."""
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command != "generate":
        parser.error("a command is required")
    try:
        run = generate_test_suite(args.task, args.condition)
    except GenerationFailed as exc:
        run = exc.run
        if isinstance(run, GenerationRun):
            print(format_summary(run))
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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m oracle_lab",
        description="Generate structured pytest cases from public task context.",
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
    return parser


if __name__ == "__main__":
    sys.exit(main())
