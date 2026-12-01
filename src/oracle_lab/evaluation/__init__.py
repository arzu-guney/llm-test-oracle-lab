"""Comparison of generated oracles with independent reference behaviour.

Status: not implemented.

The planned stage will read a generated suite and a reference oracle, then
produce ``OracleEvaluationResult`` records. This package does not score
oracles and does not invent verdicts.
"""


def evaluate_oracles(*_args: object, **_kwargs: object) -> None:
    """Refuse to evaluate oracles until the comparison procedure exists.

    Arguments are ignored. No verdict is produced.
    """
    raise NotImplementedError("Oracle evaluation is not implemented.")


__all__ = ["evaluate_oracles"]
