"""Execution of generated tests.

Status: not implemented. This package does not run untrusted Python.

Generated tests are untrusted input. A future runner must execute them only
inside the sandbox described in ``docker/README.md``: network disabled,
resource limits, a non-root user, and a read-only root filesystem. Building
the skeleton image does not provide that runner.

``execute_generated_suite`` fails closed so a missing runner cannot fall
through to the host interpreter.
"""


def execute_generated_suite(*_args: object, **_kwargs: object) -> None:
    """Refuse to execute generated tests.

    Arguments are ignored. In particular, test source passed here is not
    compiled or run.
    """
    raise NotImplementedError(
        "Isolated test execution is not implemented. "
        "Refusing to execute untrusted tests on the host."
    )


__all__ = ["execute_generated_suite"]
