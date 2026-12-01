"""Validated records exchanged by the experiment pipeline.

These models are the contract between stages. A stage accepts and returns
these documents. It does not reach into another stage's internals.

Unknown fields are rejected (``extra="forbid"``). Records are frozen after
validation so a later stage cannot change a stored input in place.

Field names and types are the attribute annotations below. Each ``Field``
description is copied into the JSON schema. Validation rules that do not fit
a single constraint are implemented as validators and summarised on the class.

Limits:

- identifiers: 1 to 128 characters, matching ``^[A-Za-z0-9][A-Za-z0-9._:-]*$``
- repository paths: relative, forward slashes, no empty, ``.``, or ``..`` segments
- generated test source: at most ``MAX_TEST_SOURCE_CHARS`` characters, no null
  bytes, and a restricted module shape checked with ``ast.parse``
- captured process excerpts: at most ``MAX_EXCERPT_CHARS`` characters

``ast.parse`` only builds a syntax tree. It does not execute the source.
Accepting a ``GeneratedTestCase`` does not make that source safe to run.

Reference scenarios for the sample projects are a separate contract in
``oracle_lab.fixtures``. They are not generated-test results.
"""

from __future__ import annotations

import ast
import re
from datetime import datetime
from enum import StrEnum
from typing import ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_TEST_SOURCE_CHARS = 20_000
MAX_EXCERPT_CHARS = 8_000
MAX_DESCRIPTION_CHARS = 10_000
MAX_NOTE_CHARS = 5_000
MAX_CASES_PER_SUITE = 100
MAX_PUBLIC_API = 50
MAX_CONSTRAINTS = 50

_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
_QUALIFIED_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")
_SECRET_SEGMENTS = {
    "secret",
    "secrets",
    "token",
    "password",
    "passwd",
    "authorization",
    "credential",
    "credentials",
}
_SECRET_VALUE_PREFIXES = ("sk-", "ghp_", "github_pat_", "AKIA", "xoxb-", "xoxp-")

_FROZEN = ConfigDict(extra="forbid", frozen=True)


def _identifier(value: str) -> str:
    if not _IDENTIFIER.fullmatch(value) or not 1 <= len(value) <= 128:
        raise ValueError(
            "identifier must be 1-128 characters from letters, digits, '.', '_', ':', or '-'"
        )
    return value


def _bounded_text(value: str, max_length: int) -> str:
    if "\x00" in value:
        raise ValueError("text must not contain null bytes")
    if len(value) > max_length:
        raise ValueError(f"text exceeds {max_length} characters")
    return value


def _relative_posix_path(value: str) -> str:
    if not value or value.startswith(("/", "\\")) or "\\" in value:
        raise ValueError("path must be a relative forward-slash path")
    if len(value) > 500:
        raise ValueError("path exceeds 500 characters")
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("path must not contain empty, current, or parent segments")
    return value


def _aware_datetime(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must be timezone-aware")
    return value


def _validate_test_source(source: str, expected_name: str) -> None:
    """Check stored test source without executing it.

    The module body may contain import statements and exactly one synchronous
    function, whose name matches ``expected_name``. Decorators are stored as
    syntax only. Relative imports are rejected. Any other top-level statement
    is rejected because importing that module would execute it.
    """
    if "\x00" in source:
        raise ValueError("test source must not contain null bytes")
    if len(source) > MAX_TEST_SOURCE_CHARS:
        raise ValueError(f"test source exceeds {MAX_TEST_SOURCE_CHARS} characters")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError("test source is not valid Python syntax") from exc

    allowed_imports = (ast.Import, ast.ImportFrom)
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level != 0:
            raise ValueError("test source must not use relative imports")
    other = [
        node for node in tree.body if not isinstance(node, (*allowed_imports, ast.FunctionDef))
    ]
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    if other or len(functions) != 1:
        raise ValueError("test source must be imports plus exactly one function definition")
    function = functions[0]
    if function.name != expected_name:
        raise ValueError("test function name must match the name field")


def _key_is_secret_like(key: str) -> bool:
    """Return whether a snapshot key names a credential.

    Matching is by path segment, not by substring, so a key such as
    ``max_tokens`` is allowed. ``api_key`` is still rejected because the
    adjacent segments ``api`` and ``key`` combine to ``apikey``.
    """
    segments = [segment for segment in key.lower().replace("-", "_").split("_") if segment]
    if any(segment in _SECRET_SEGMENTS for segment in segments):
        return True
    adjacent = {segments[index] + segments[index + 1] for index in range(len(segments) - 1)}
    return "apikey" in adjacent or "accesstoken" in adjacent


def _reject_secret_material(snapshot: dict[str, str]) -> dict[str, str]:
    for key, raw_value in snapshot.items():
        if not key.strip():
            raise ValueError("config_snapshot keys must not be blank")
        if _key_is_secret_like(key):
            raise ValueError("config_snapshot must not contain secret-like keys")
        stripped = raw_value.strip()
        if stripped.startswith(_SECRET_VALUE_PREFIXES):
            raise ValueError("config_snapshot values must not look like credentials")
    return snapshot


class OracleKind(StrEnum):
    """How a generated test encodes its expected behaviour.

    This classifies the shape of the oracle. It is not a correctness label.
    """

    ASSERTION = "assertion"
    EXCEPTION = "exception"
    APPROXIMATE = "approximate"


class ExecutionStatus(StrEnum):
    """Outcome of an execution attempt.

    ``FAILED`` means pytest reported a test failure inside the sandbox.
    ``SANDBOX_UNAVAILABLE`` means the sandbox did not run the tests. Those
    outcomes are not interchangeable. ``NOT_RUN`` means no attempt was recorded.
    """

    NOT_RUN = "not_run"
    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    TIMED_OUT = "timed_out"
    SANDBOX_UNAVAILABLE = "sandbox_unavailable"


class OracleVerdict(StrEnum):
    """Comparison between a generated oracle and an independent reference.

    These are schema labels for a future evaluator. Constructing a record with
    a verdict does not mean an experiment produced that verdict.
    """

    NOT_EVALUATED = "not_evaluated"
    MATCHES_REFERENCE = "matches_reference"
    CONTRADICTS_REFERENCE = "contradicts_reference"
    INCONCLUSIVE = "inconclusive"


class OracleFaultMode(StrEnum):
    """Optional classification when a generated oracle contradicts the reference.

    ``OVER_CONSTRAINED`` means the oracle rejects behaviour the reference
    accepts. ``UNDER_CONSTRAINED`` means the oracle accepts behaviour the
    reference rejects. ``WRONG_EXPECTATION`` means the encoded expected value
    itself disagrees with the reference. No classifier assigns these yet.
    """

    NONE = "none"
    OVER_CONSTRAINED = "over_constrained"
    UNDER_CONSTRAINED = "under_constrained"
    WRONG_EXPECTATION = "wrong_expectation"
    NOT_CLASSIFIED = "not_classified"


class ProgrammingTask(BaseModel):
    """A small Python project and the specification its tests should encode.

    Paths point at repository files. They are not opened or executed.
    ``public_api`` lists dotted names the tests may target. Each constraint is
    a short natural-language requirement copied from the specification, at
    most 500 characters, with at most ``MAX_CONSTRAINTS`` items.
    """

    model_config = _FROZEN

    task_id: str = Field(description="Stable id of this task.")
    name: str = Field(description="Short human-readable name.")
    description: str = Field(description="Behaviour the implementation is required to provide.")
    language: str = Field(
        default="python", description="Implementation language. Only python is accepted."
    )
    project_path: str = Field(description="Repository-relative path of the project under test.")
    specification_path: str = Field(
        description="Repository-relative path of the behavioural specification."
    )
    public_api: list[str] = Field(
        default_factory=list,
        max_length=MAX_PUBLIC_API,
        description="Dotted names of functions or methods the tests may target.",
    )
    constraints: list[str] = Field(
        default_factory=list,
        max_length=MAX_CONSTRAINTS,
        description="Explicit requirements the specification imposes.",
    )

    @field_validator("task_id")
    @classmethod
    def task_identifier(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("name")
    @classmethod
    def task_name(cls, value: str) -> str:
        text = _bounded_text(value, 200)
        if not text.strip():
            raise ValueError("name must not be blank")
        return text

    @field_validator("description")
    @classmethod
    def task_description(cls, value: str) -> str:
        text = _bounded_text(value, MAX_DESCRIPTION_CHARS)
        if not text.strip():
            raise ValueError("description must not be blank")
        return text

    @field_validator("language")
    @classmethod
    def python_only(cls, value: str) -> str:
        if value != "python":
            raise ValueError("language must be python")
        return value

    @field_validator("project_path", "specification_path")
    @classmethod
    def task_paths(cls, value: str) -> str:
        return _relative_posix_path(value)

    @field_validator("public_api")
    @classmethod
    def api_names(cls, value: list[str]) -> list[str]:
        for name in value:
            if not _QUALIFIED_NAME.fullmatch(name):
                raise ValueError("public_api entries must be dotted Python names")
        return value

    @field_validator("constraints")
    @classmethod
    def constraint_text(cls, value: list[str]) -> list[str]:
        checked = [_bounded_text(item, 500) for item in value]
        if any(not item.strip() for item in checked):
            raise ValueError("constraints must not be blank")
        return checked


class GeneratedTestCase(BaseModel):
    """One untrusted generated test and a description of the oracle it claims.

    ``source`` is stored text. The shape check uses ``ast.parse`` and does not
    run the function, its decorators, or its imports. ``oracle_description``
    is the model's natural-language claim about expected behaviour. It is not
    ground truth.
    """

    model_config = _FROZEN

    test_id: str = Field(description="Stable id of this test case, unique within its suite.")
    name: str = Field(
        description="Pytest function name. Must match the function defined in source."
    )
    target: str = Field(description="Public API symbol this test claims to exercise.")
    source: str = Field(description="Untrusted Python source. Must not be executed on the host.")
    oracle_kind: OracleKind = Field(description="Shape of the encoded expectation.")
    oracle_description: str = Field(
        description="Natural-language claim about the behaviour the assertion encodes."
    )

    @field_validator("test_id")
    @classmethod
    def case_identifier(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("name")
    @classmethod
    def pytest_name(cls, value: str) -> str:
        if not re.fullmatch(r"test_[A-Za-z0-9_]+", value):
            raise ValueError("name must be a pytest-style function name starting with test_")
        return value

    @field_validator("target")
    @classmethod
    def target_name(cls, value: str) -> str:
        if not _QUALIFIED_NAME.fullmatch(value):
            raise ValueError("target must be a dotted Python name")
        return value

    @field_validator("oracle_description")
    @classmethod
    def oracle_text(cls, value: str) -> str:
        text = _bounded_text(value, MAX_DESCRIPTION_CHARS)
        if not text.strip():
            raise ValueError("oracle_description must not be blank")
        return text

    @model_validator(mode="after")
    def source_shape(self) -> Self:
        _validate_test_source(self.source, self.name)
        return self


class GenerationProvenance(BaseModel):
    """How a suite was requested, without the prompt body or the raw response.

    Raw prompts and raw provider payloads belong in files addressed by
    ``prompt_path`` and ``raw_response_path``. Keeping them out of this record
    avoids copying credentials or huge payloads into validated JSON.
    """

    model_config = _FROZEN

    provider: str = Field(description="Provider name. This is not an API key.")
    model: str = Field(description="Model identifier used for the request.")
    prompt_version: str = Field(description="Version of the prompt template, not the prompt text.")
    temperature: float | None = Field(
        default=None,
        ge=0,
        le=2,
        description="Sampling temperature, if the provider used one.",
    )
    seed: int | None = Field(
        default=None, ge=0, description="Sampling seed, when the provider honoured one."
    )
    prompt_path: str | None = Field(
        default=None, description="Relative path of the preserved prompt file."
    )
    raw_response_path: str | None = Field(
        default=None,
        description="Relative path of the preserved raw provider response.",
    )
    created_at: datetime = Field(description="Timezone-aware time when the response was received.")

    @field_validator("provider", "model", "prompt_version")
    @classmethod
    def provenance_text(cls, value: str) -> str:
        text = _bounded_text(value, 128)
        if not text.strip():
            raise ValueError("provenance fields must not be blank")
        return text

    @field_validator("prompt_path", "raw_response_path")
    @classmethod
    def provenance_paths(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _relative_posix_path(value)

    @field_validator("created_at")
    @classmethod
    def provenance_time(cls, value: datetime) -> datetime:
        return _aware_datetime(value)


class GeneratedTestSuite(BaseModel):
    """A validated collection of generated tests for one task.

    The suite must contain between 1 and ``MAX_CASES_PER_SUITE`` cases.
    ``test_id`` and ``name`` are unique inside the suite. The suite does not
    include a pass/fail judgement.
    """

    model_config = _FROZEN

    suite_id: str = Field(description="Stable id of this generated suite.")
    task_id: str = Field(description="Id of the ProgrammingTask the suite was generated for.")
    cases: list[GeneratedTestCase] = Field(
        min_length=1,
        max_length=MAX_CASES_PER_SUITE,
        description="Validated generated tests.",
    )
    provenance: GenerationProvenance = Field(
        description="Non-secret record of how the suite was produced."
    )

    @field_validator("suite_id", "task_id")
    @classmethod
    def suite_identifiers(cls, value: str) -> str:
        return _identifier(value)

    @model_validator(mode="after")
    def unique_cases(self) -> Self:
        ids = [case.test_id for case in self.cases]
        names = [case.name for case in self.cases]
        if len(ids) != len(set(ids)):
            raise ValueError("test_id values must be unique within a suite")
        if len(names) != len(set(names)):
            raise ValueError("test names must be unique within a suite")
        return self


class SandboxLimits(BaseModel):
    """Limits recorded for one sandbox attempt.

    Storing the limits does not prove a container ran. ``TestExecutionResult``
    may claim ``isolation_enforced`` only when the network is disabled, the
    root is read-only, the user is non-root, capabilities are dropped, and
    no-new-privileges is set.
    """

    model_config = _FROZEN

    network_disabled: bool = Field(description="Whether the container network must be disabled.")
    memory_mb: int = Field(gt=0, le=4096, description="Memory ceiling in mebibytes.")
    timeout_seconds: int = Field(gt=0, le=300, description="Wall-clock limit for the run.")
    pids_limit: int = Field(default=64, gt=0, le=256, description="Process-count ceiling.")
    read_only_root: bool = Field(description="Whether the container root filesystem is read-only.")
    run_as_non_root: bool = Field(description="Whether the container user is non-root.")
    cpus: float = Field(default=1, gt=0, le=4, description="CPU ceiling passed to the container.")
    dropped_capabilities: bool = Field(
        default=True, description="Whether all Linux capabilities are dropped."
    )
    no_new_privileges: bool = Field(default=True, description="Whether no-new-privileges is set.")
    image: str = Field(
        min_length=1, max_length=256, description="Image name the runner intended to use."
    )


class TestCaseExecution(BaseModel):
    """Observed outcome of one generated test inside a sandbox run.

    ``__test__`` is false so pytest does not collect this record as a test class.

    Excerpts are bounded. Callers must truncate before constructing the
    record. This model does not read a process.
    """

    __test__: ClassVar[bool] = False
    model_config = _FROZEN

    test_id: str = Field(description="Id of the GeneratedTestCase this outcome refers to.")
    status: ExecutionStatus = Field(description="Observed status of this case.")
    duration_seconds: float | None = Field(
        default=None, ge=0, le=300, description="Case duration, if measured."
    )
    failure_message: str | None = Field(
        default=None, description="Short failure text, if the case failed."
    )
    stdout_excerpt: str = Field(default="", description="Bounded stdout excerpt.")
    stderr_excerpt: str = Field(default="", description="Bounded stderr excerpt.")

    @field_validator("test_id")
    @classmethod
    def execution_case_id(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("failure_message")
    @classmethod
    def failure_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _bounded_text(value, MAX_EXCERPT_CHARS)

    @field_validator("stdout_excerpt", "stderr_excerpt")
    @classmethod
    def excerpt_text(cls, value: str) -> str:
        return _bounded_text(value, MAX_EXCERPT_CHARS)


class TestExecutionResult(BaseModel):
    """Result of attempting to run a generated suite.

    ``__test__`` is false so pytest does not collect this record as a test class.

    ``isolation_enforced`` defaults to false. It may be true only when a
    sandbox contract is attached and the status is an actual run status
    (not ``not_run`` or ``sandbox_unavailable``). ``failed`` means pytest
    reported a test failure. ``sandbox_unavailable`` means the tests did not run.
    """

    __test__: ClassVar[bool] = False
    model_config = _FROZEN

    execution_id: str = Field(description="Stable id of this execution attempt.")
    suite_id: str = Field(description="Id of the GeneratedTestSuite that was submitted.")
    status: ExecutionStatus = Field(description="Overall status of the attempt.")
    case_results: list[TestCaseExecution] = Field(
        default_factory=list,
        description="Per-case outcomes. Empty when the suite was not run.",
    )
    sandbox: SandboxLimits | None = Field(
        default=None,
        description="Declared sandbox contract for this attempt, if one was recorded.",
    )
    started_at: datetime | None = Field(
        default=None, description="Timezone-aware start time, if the run started."
    )
    finished_at: datetime | None = Field(
        default=None, description="Timezone-aware finish time, if the run finished."
    )
    isolation_enforced: bool = Field(
        default=False,
        description="True only if a runner actually enforced the sandbox contract.",
    )
    exit_code: int | None = Field(
        default=None, ge=0, le=255, description="Container exit code, if one was observed."
    )
    duration_seconds: float | None = Field(
        default=None, ge=0, le=3600, description="Wall-clock seconds for the container run."
    )
    stdout_excerpt: str = Field(default="", description="Bounded stdout from the sandbox process.")
    stderr_excerpt: str = Field(
        default="", description="Bounded stderr or the reason the run stopped."
    )

    @field_validator("execution_id", "suite_id")
    @classmethod
    def execution_identifiers(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("started_at", "finished_at")
    @classmethod
    def execution_times(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return _aware_datetime(value)

    @field_validator("stdout_excerpt", "stderr_excerpt")
    @classmethod
    def execution_excerpts(cls, value: str) -> str:
        return _bounded_text(value, MAX_EXCERPT_CHARS)

    @model_validator(mode="after")
    def isolation_claim_matches_contract(self) -> Self:
        not_executed = {ExecutionStatus.NOT_RUN, ExecutionStatus.SANDBOX_UNAVAILABLE}
        if self.status in not_executed and self.isolation_enforced:
            raise ValueError("an attempt that did not run cannot claim isolation was enforced")
        if self.started_at and self.finished_at and self.finished_at < self.started_at:
            raise ValueError("finished_at must not be earlier than started_at")
        if not self.isolation_enforced:
            return self
        sandbox = self.sandbox
        if sandbox is None:
            raise ValueError("isolation_enforced requires sandbox limits")
        contract = (
            sandbox.network_disabled
            and sandbox.read_only_root
            and sandbox.run_as_non_root
            and sandbox.dropped_capabilities
            and sandbox.no_new_privileges
        )
        if not contract:
            raise ValueError(
                "isolation_enforced requires network disabled, a read-only root, "
                "a non-root user, dropped capabilities, and no-new-privileges"
            )
        return self


class OracleEvaluationResult(BaseModel):
    """Comparison of one generated oracle with one reference artefact.

    The default verdict is ``not_evaluated`` and the default fault mode is
    ``not_classified``. A ``not_evaluated`` verdict cannot carry a fault mode
    other than ``not_classified``. ``evidence_note`` is an explanation written
    by a future evaluator, not a metric.
    """

    model_config = _FROZEN

    evaluation_id: str = Field(description="Stable id of this comparison.")
    test_id: str = Field(description="Id of the generated test that was compared.")
    reference_oracle_id: str = Field(description="Id of the independent reference behaviour.")
    verdict: OracleVerdict = Field(
        default=OracleVerdict.NOT_EVALUATED,
        description="Whether the generated oracle matched the reference.",
    )
    fault_mode: OracleFaultMode = Field(
        default=OracleFaultMode.NOT_CLASSIFIED,
        description="Optional fault classification. Not assigned automatically.",
    )
    evidence_note: str = Field(
        default="", description="Explanation of the comparison. Not a score."
    )
    reference_artifact_path: str | None = Field(
        default=None,
        description="Relative path of the reference artefact used for this comparison.",
    )

    @field_validator("evaluation_id", "test_id", "reference_oracle_id")
    @classmethod
    def evaluation_identifiers(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("evidence_note")
    @classmethod
    def evidence_text(cls, value: str) -> str:
        return _bounded_text(value, MAX_NOTE_CHARS)

    @field_validator("reference_artifact_path")
    @classmethod
    def reference_path(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _relative_posix_path(value)

    @model_validator(mode="after")
    def unevaluated_has_no_fault_mode(self) -> Self:
        if self.verdict is OracleVerdict.NOT_EVALUATED and self.fault_mode not in {
            OracleFaultMode.NOT_CLASSIFIED,
            OracleFaultMode.NONE,
        }:
            raise ValueError("a not_evaluated verdict cannot carry a fault mode")
        if self.verdict is OracleVerdict.MATCHES_REFERENCE and self.fault_mode not in {
            OracleFaultMode.NONE,
            OracleFaultMode.NOT_CLASSIFIED,
        }:
            raise ValueError("a matching oracle cannot carry a fault mode")
        return self


class ExperimentResult(BaseModel):
    """Index of one experiment attempt and the files that preserve its raw data.

    ``schema_version`` is ``"1"`` for this foundation schema. ``config_snapshot``
    stores non-secret configuration only: secret-like keys are rejected, and
    values that start with common credential prefixes are rejected. The error
    text does not echo the rejected value.

    Raw prompts, raw model responses, and raw tool logs are referenced by
    relative paths. They are not embedded here. This model does not compute
    pass rates or other experimental metrics.
    """

    model_config = _FROZEN

    schema_version: str = Field(default="1", description="Schema version of this record.")
    experiment_id: str = Field(description="Stable id of this experiment attempt.")
    task_id: str = Field(description="Id of the ProgrammingTask under study.")
    suite_id: str | None = Field(
        default=None, description="Generated suite id, once generation exists."
    )
    execution_id: str | None = Field(
        default=None, description="Execution id, once execution exists."
    )
    evaluation_ids: list[str] = Field(
        default_factory=list,
        description="Evaluation record ids associated with this attempt.",
    )
    created_at: datetime = Field(
        description="Timezone-aware time when the attempt record was created."
    )
    git_commit: str | None = Field(
        default=None, description="Commit that produced the attempt, when known."
    )
    python_version: str | None = Field(
        default=None, description="Python version of the runner, when known."
    )
    config_snapshot: dict[str, str] = Field(
        default_factory=dict,
        description="Allow-listed non-secret configuration. Never store an API key here.",
    )
    raw_input_paths: list[str] = Field(
        default_factory=list,
        description="Relative paths of preserved raw inputs.",
    )
    raw_output_paths: list[str] = Field(
        default_factory=list,
        description="Relative paths of preserved raw outputs.",
    )
    notes: str = Field(default="", description="Operator notes. Not a result metric.")

    @field_validator("schema_version")
    @classmethod
    def supported_schema(cls, value: str) -> str:
        if value != "1":
            raise ValueError("unsupported schema_version")
        return value

    @field_validator("experiment_id", "task_id")
    @classmethod
    def experiment_identifiers(cls, value: str) -> str:
        return _identifier(value)

    @field_validator("suite_id", "execution_id")
    @classmethod
    def optional_identifiers(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _identifier(value)

    @field_validator("evaluation_ids")
    @classmethod
    def evaluation_id_list(cls, value: list[str]) -> list[str]:
        return [_identifier(item) for item in value]

    @field_validator("created_at")
    @classmethod
    def experiment_time(cls, value: datetime) -> datetime:
        return _aware_datetime(value)

    @field_validator("git_commit")
    @classmethod
    def commit_sha(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not re.fullmatch(r"[0-9a-f]{7,40}", value):
            raise ValueError("git_commit must be a 7 to 40 character hex sha")
        return value

    @field_validator("python_version")
    @classmethod
    def python_version_string(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not re.fullmatch(r"\d+\.\d+\.\d+", value):
            raise ValueError("python_version must look like MAJOR.MINOR.PATCH")
        return value

    @field_validator("config_snapshot")
    @classmethod
    def snapshot_has_no_secrets(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 50:
            raise ValueError("config_snapshot exceeds 50 entries")
        checked: dict[str, str] = {}
        for key, item in value.items():
            checked[_bounded_text(key, 64)] = _bounded_text(item, 500)
        return _reject_secret_material(checked)

    @field_validator("raw_input_paths", "raw_output_paths")
    @classmethod
    def artifact_paths(cls, value: list[str]) -> list[str]:
        if len(value) > 100:
            raise ValueError("an experiment record may reference at most 100 artifact paths")
        return [_relative_posix_path(item) for item in value]

    @field_validator("notes")
    @classmethod
    def note_text(cls, value: str) -> str:
        return _bounded_text(value, MAX_NOTE_CHARS)
