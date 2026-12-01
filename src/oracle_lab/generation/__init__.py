"""Generation of unit tests from a programming task and a behavioural specification.

The generator reads only the files selected by ``generation_paths``, asks the
configured provider for JSON, and validates that JSON into a
``GeneratedTestSuite``. Parsing a test does not execute it. A validated suite
is not a claim that its assertions are correct.

Execution and oracle evaluation are separate packages and are not invoked here.
"""

from oracle_lab.generation.pipeline import generate_test_suite
from oracle_lab.generation.prompt import PROMPT_VERSION
from oracle_lab.generation.records import format_summary

__all__ = ["PROMPT_VERSION", "format_summary", "generate_test_suite"]
