"""Pilot comparison of a generated suite with reference behaviour and known faults.

``evaluate_oracles`` still refuses an unstructured call. ``evaluate_validated_run``
loads one saved suite and executes it only through the Docker runner.
"""

from oracle_lab.evaluation.pilot import evaluate_validated_run
from oracle_lab.evaluation.report import format_pilot_summary


def evaluate_oracles(*_args: object, **_kwargs: object) -> None:
    """Refuse an unstructured evaluation call.

    Arguments are ignored. No verdict is produced. Use the evaluate command
    for a saved run.
    """
    raise NotImplementedError("Oracle evaluation is not implemented.")


__all__ = ["evaluate_oracles", "evaluate_validated_run", "format_pilot_summary"]
