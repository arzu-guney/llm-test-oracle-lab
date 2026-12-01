"""Execution of generated tests.

``execute_generated_suite`` refuses to run source on the host. Validated
suites are executed only by ``execute_validated_run``, which stages a narrow
workspace and asks Docker to run pytest. This process does not import the
generated tests.
"""

from oracle_lab.execution.runner import execute_validated_run, format_execution_summary


def execute_generated_suite(*_args: object, **_kwargs: object) -> None:
    """Refuse to execute generated tests on the host.

    Arguments are ignored. In particular, test source passed here is not
    compiled or run.
    """
    raise NotImplementedError(
        "Refusing to execute untrusted tests on the host. "
        "Use the execute command to run a validated suite in Docker."
    )


__all__ = ["execute_generated_suite", "execute_validated_run", "format_execution_summary"]
