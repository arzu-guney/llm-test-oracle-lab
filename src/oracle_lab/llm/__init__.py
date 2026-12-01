"""LLM provider adapter.

Status: not implemented.

A future adapter will send a prompt and return raw model text to the
generation stage. It must read the API key from ``Settings`` only when a call
is made, and it must not write that key into logs, exceptions, or saved
responses.
"""


def complete(*_args: object, **_kwargs: object) -> None:
    """Refuse to call a model until an adapter exists.

    Arguments are ignored. Nothing is sent over the network.
    """
    raise NotImplementedError("No LLM provider adapter is implemented.")


__all__ = ["complete"]
