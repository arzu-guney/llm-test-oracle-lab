"""Errors raised by the provider adapter and the generation pipeline.

Messages must stay free of API keys. Callers scrub provider text before
constructing these errors.
"""


class MissingCredentialsError(RuntimeError):
    """The process is not configured for a live provider call."""


class ProviderError(RuntimeError):
    """The provider rejected the request or returned no usable message.

    This is not replaced with a fabricated test suite.
    """


class GenerationValidationError(ValueError):
    """The provider response is not a valid unexecuted test suite."""


class GenerationFailed(RuntimeError):
    """A run was recorded and did not produce a validated suite."""

    def __init__(self, message: str, run: object) -> None:
        super().__init__(message)
        self.run = run
