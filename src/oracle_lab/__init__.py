"""LLM Test Oracle Reliability Lab.

Research package for generating, and later executing and evaluating,
unit-test oracles produced by a language model.

This version can ask a configured model for structured tests and can ask
Docker to run a validated suite. Importing the package does not call a model
or start a container. It does not score oracles.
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
