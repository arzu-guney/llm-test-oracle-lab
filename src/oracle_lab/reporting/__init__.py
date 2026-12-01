"""Persistence of experiment inputs, outputs, and summaries.

Status: not implemented.

A future writer will store raw model responses and validated records as
files, then return paths. It must preserve raw inputs and outputs unchanged
and must refuse to write secret material.
"""


def write_experiment_record(*_args: object, **_kwargs: object) -> None:
    """Refuse to write an experiment record until the reporter exists.

    Arguments are ignored. No file is created.
    """
    raise NotImplementedError("Experiment reporting is not implemented.")


__all__ = ["write_experiment_record"]
