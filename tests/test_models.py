"""Schema tests. These check validation only. They do not generate or run tests."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from oracle_lab.models import (
    ExecutionStatus,
    ExperimentResult,
    GeneratedTestCase,
    GeneratedTestSuite,
    GenerationProvenance,
    OracleEvaluationResult,
    OracleFaultMode,
    OracleKind,
    OracleVerdict,
    ProgrammingTask,
    SandboxLimits,
    TestCaseExecution,
    TestExecutionResult,
)

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
VALID_SOURCE = "def test_total_is_sum():\n    assert True\n"


def task(**overrides: object) -> ProgrammingTask:
    data: dict[str, object] = {
        "task_id": "cart-total",
        "name": "Cart total",
        "description": "The cart total is the sum of line prices.",
        "project_path": "sample_projects/ecommerce",
        "specification_path": "specifications/ecommerce.md",
        "public_api": ["cart.total"],
        "constraints": ["An empty cart totals zero."],
    }
    data.update(overrides)
    return ProgrammingTask.model_validate(data)


def case(**overrides: object) -> GeneratedTestCase:
    data: dict[str, object] = {
        "test_id": "case-1",
        "name": "test_total_is_sum",
        "target": "cart.total",
        "source": VALID_SOURCE,
        "oracle_kind": OracleKind.ASSERTION,
        "oracle_description": "The assertion claims the total equals the sum of prices.",
    }
    data.update(overrides)
    return GeneratedTestCase.model_validate(data)


def provenance(**overrides: object) -> GenerationProvenance:
    data: dict[str, object] = {
        "provider": "unset",
        "model": "fake-model",
        "prompt_version": "v0",
        "created_at": NOW,
    }
    data.update(overrides)
    return GenerationProvenance.model_validate(data)


def suite(**overrides: object) -> GeneratedTestSuite:
    data: dict[str, object] = {
        "suite_id": "suite-1",
        "task_id": "cart-total",
        "cases": [case()],
        "provenance": provenance(),
    }
    data.update(overrides)
    return GeneratedTestSuite.model_validate(data)


def sandbox(**overrides: object) -> SandboxLimits:
    data: dict[str, object] = {
        "network_disabled": True,
        "memory_mb": 256,
        "timeout_seconds": 30,
        "read_only_root": True,
        "run_as_non_root": True,
        "image": "oracle-lab-sandbox:local",
    }
    data.update(overrides)
    return SandboxLimits.model_validate(data)


def test_programming_task_accepts_a_relative_project() -> None:
    loaded = task()
    assert loaded.language == "python"
    assert loaded.public_api == ["cart.total"]


def test_programming_task_rejects_unknown_fields_and_unsafe_paths() -> None:
    with pytest.raises(ValidationError):
        task(unexpected=True)
    with pytest.raises(ValidationError):
        task(project_path="/tmp/project")
    with pytest.raises(ValidationError):
        task(specification_path="specifications/../secrets.env")
    with pytest.raises(ValidationError):
        task(language="javascript")
    with pytest.raises(ValidationError):
        task(public_api=["cart.total(); __import__('os')"])


def test_schema_documents_task_fields() -> None:
    schema = ProgrammingTask.model_json_schema()
    project_path = schema["properties"]["project_path"]
    assert project_path["type"] == "string"
    assert "Repository-relative" in project_path["description"]


def test_generated_case_stores_source_without_running_it() -> None:
    loaded = case(
        source="from cart import total\n\ndef test_total_is_sum():\n    assert total(()) == 0\n"
    )
    assert "assert total(()) == 0" in loaded.source


def test_module_level_statement_is_rejected_and_not_executed() -> None:
    source = "computed = 1 / 0\n\ndef test_total_is_sum():\n    assert True\n"
    with pytest.raises(ValidationError, match="exactly one function"):
        case(source=source)


def test_case_rejects_mismatched_name_relative_import_and_syntax_errors() -> None:
    with pytest.raises(ValidationError, match="function name must match"):
        case(source="def test_other():\n    assert True\n")
    with pytest.raises(ValidationError, match="relative imports"):
        case(source="from ..cart import total\n\ndef test_total_is_sum():\n    assert True\n")
    with pytest.raises(ValidationError, match="not valid Python syntax"):
        case(source="def test_total_is_sum(:\n    assert True\n")
    with pytest.raises(ValidationError):
        case(name="total_is_sum")


def test_suite_round_trips_and_rejects_duplicate_cases() -> None:
    loaded = suite(provenance=provenance(prompt_path="experiments/prompts/v0.txt"))
    restored = GeneratedTestSuite.model_validate(loaded.model_dump(mode="json"))
    assert restored == loaded

    duplicate = case()
    with pytest.raises(ValidationError, match="test_id values must be unique"):
        suite(cases=[duplicate, duplicate])
    renamed = case(test_id="case-2")
    with pytest.raises(ValidationError, match="test names must be unique"):
        suite(cases=[duplicate, renamed])
    with pytest.raises(ValidationError):
        suite(cases=[])


def test_execution_result_does_not_claim_isolation_by_default() -> None:
    result = TestExecutionResult(
        execution_id="run-1", suite_id="suite-1", status=ExecutionStatus.NOT_RUN
    )
    assert result.isolation_enforced is False
    assert result.case_results == []


def test_isolation_claim_requires_the_sandbox_contract() -> None:
    with pytest.raises(ValidationError, match="cannot claim isolation"):
        TestExecutionResult(
            execution_id="run-1",
            suite_id="suite-1",
            status=ExecutionStatus.NOT_RUN,
            isolation_enforced=True,
            sandbox=sandbox(),
        )
    with pytest.raises(ValidationError, match="requires sandbox limits"):
        TestExecutionResult(
            execution_id="run-1",
            suite_id="suite-1",
            status=ExecutionStatus.PASSED,
            isolation_enforced=True,
        )
    with pytest.raises(ValidationError, match="network disabled"):
        TestExecutionResult(
            execution_id="run-1",
            suite_id="suite-1",
            status=ExecutionStatus.PASSED,
            isolation_enforced=True,
            sandbox=sandbox(network_disabled=False),
        )

    recorded = TestExecutionResult(
        execution_id="run-1",
        suite_id="suite-1",
        status=ExecutionStatus.PASSED,
        isolation_enforced=True,
        sandbox=sandbox(),
        case_results=[TestCaseExecution(test_id="case-1", status=ExecutionStatus.PASSED)],
        started_at=NOW,
        finished_at=NOW,
    )
    assert recorded.isolation_enforced is True


def test_evaluation_defaults_are_not_a_verdict() -> None:
    result = OracleEvaluationResult(
        evaluation_id="eval-1",
        test_id="case-1",
        reference_oracle_id="reference-cart",
    )
    assert result.verdict is OracleVerdict.NOT_EVALUATED
    assert result.fault_mode is OracleFaultMode.NOT_CLASSIFIED

    with pytest.raises(ValidationError, match="cannot carry a fault mode"):
        OracleEvaluationResult(
            evaluation_id="eval-1",
            test_id="case-1",
            reference_oracle_id="reference-cart",
            fault_mode=OracleFaultMode.WRONG_EXPECTATION,
        )


def test_experiment_record_rejects_secrets_and_keeps_raw_paths() -> None:
    record = ExperimentResult(
        experiment_id="exp-1",
        task_id="cart-total",
        created_at=NOW,
        git_commit="abc1234",
        python_version="3.12.10",
        config_snapshot={"llm_provider": "unset", "max_tokens": "512"},
        raw_input_paths=["experiments/exp-1/prompt.txt"],
        raw_output_paths=["experiments/exp-1/response.json"],
    )
    assert record.schema_version == "1"
    assert record.suite_id is None

    with pytest.raises(ValidationError, match="secret-like keys"):
        ExperimentResult(
            experiment_id="exp-1",
            task_id="cart-total",
            created_at=NOW,
            config_snapshot={"api_key": "not-stored"},
        )
    with pytest.raises(ValidationError, match="look like credentials"):
        ExperimentResult(
            experiment_id="exp-1",
            task_id="cart-total",
            created_at=NOW,
            config_snapshot={"model": "sk-test-value"},
        )
    with pytest.raises(ValidationError):
        ExperimentResult(
            experiment_id="exp-1",
            task_id="cart-total",
            created_at=NOW.replace(tzinfo=None),
        )
    with pytest.raises(ValidationError):
        ExperimentResult(
            experiment_id="exp-1",
            task_id="cart-total",
            created_at=NOW,
            raw_output_paths=["../secrets.env"],
        )


def test_naive_provenance_time_is_rejected() -> None:
    with pytest.raises(ValidationError, match="timezone-aware"):
        provenance(created_at=NOW.replace(tzinfo=None))
