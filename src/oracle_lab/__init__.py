"""LLM Test Oracle Reliability Lab.

Research package for generating, and later executing and evaluating,
unit-test oracles produced by a language model.

This version can ask a configured model for structured tests, ask Docker to
run a validated suite, and compare that suite with the registered faults.
Importing the package does not call a model, start a container, or score a run.
"""

from oracle_lab.models import (
    ExperimentResult,
    GeneratedTestCase,
    GeneratedTestSuite,
    OracleEvaluationResult,
    ProgrammingTask,
    TestExecutionResult,
)

__version__ = "0.1.0"

__all__ = [
    "ExperimentResult",
    "GeneratedTestCase",
    "GeneratedTestSuite",
    "OracleEvaluationResult",
    "ProgrammingTask",
    "TestExecutionResult",
    "__version__",
]
