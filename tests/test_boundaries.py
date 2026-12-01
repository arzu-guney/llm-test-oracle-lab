"""Raw source execution, evaluation, and reporting still fail closed.

Generation is covered by ``tests/test_generation.py``. Docker execution of a
validated suite is covered by ``tests/test_execution.py``.
``execute_generated_suite`` still refuses to run source on the host.
"""

import pytest

from oracle_lab import ProgrammingTask, __version__
from oracle_lab.evaluation import evaluate_oracles
from oracle_lab.execution import execute_generated_suite
from oracle_lab.reporting import write_experiment_record


def test_package_exports_the_foundation_contract() -> None:
    assert __version__ == "0.1.0"
    assert ProgrammingTask.__name__ == "ProgrammingTask"


@pytest.mark.parametrize(
    "function",
    [evaluate_oracles, write_experiment_record],
)
def test_unimplemented_stages_raise(function: object) -> None:
    with pytest.raises(NotImplementedError):
        function("unused")  # type: ignore[operator]


def test_execution_refuses_to_run_untrusted_source_on_the_host() -> None:
    source = "computed = 1 / 0\n"
    with pytest.raises(NotImplementedError, match="host"):
        execute_generated_suite(source)
