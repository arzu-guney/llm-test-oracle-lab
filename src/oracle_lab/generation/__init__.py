"""Generation of unit tests from a programming task and a behavioural specification.

Status: not implemented.

The planned stage will ask the provider adapter for structured output and
validate it into ``GeneratedTestSuite``. Validation parses Python. It does
not execute it.
"""


def generate_test_suite(*_args: object, **_kwargs: object) -> None:
    """Refuse to generate tests until the provider adapter exists.

    Arguments are ignored. No prompt is built and no model is called.
    """
    raise NotImplementedError("LLM test generation is not implemented.")


__all__ = ["generate_test_suite"]
