"""Failures from the isolated runner.

Messages describe the outcome. They do not include API keys or test source.
"""


class ExecutionInputError(ValueError):
    """The run directory cannot be executed."""


class IsolationRefused(RuntimeError):
    """The container command does not meet the sandbox contract."""


class DockerRunError(RuntimeError):
    """The docker CLI failed before pytest could report a result."""
