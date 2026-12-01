"""LLM Test Oracle Reliability Lab.

Foundation package for a pipeline that will later generate, execute, and
evaluate unit-test oracles produced by a language model.

This version validates data, loads configuration, and describes the public
sample tasks. It does not call a model, run generated tests, or score oracles.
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
