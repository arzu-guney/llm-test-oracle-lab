# LLM Test Oracle Reliability Lab

Status: **sample projects and reference behaviour (0.1.0)**. This repository does not call a language model, run generated tests, or report experimental metrics. The method is not scientifically validated. No LLM experiment has been conducted.

Personal research prototype for studying a PhD direction: the reliability of test oracles that a language model writes for code. It is not an official King's College London project.

## Research motivation

Language models can generate an implementation and the unit tests that are supposed to check it. A passing run only shows that the implementation agrees with the assertions in those tests. If an assertion encodes the wrong expected behaviour, a faulty program can pass and a correct program can fail.

The oracle is the part of a test that decides expected behaviour. This lab is an experimental pipeline for studying that problem on small Python programs. It separates four artefacts that are easy to conflate: the specification, the generated test, the execution result, and an independent reference behaviour.

## Research questions

The pipeline is being built so these questions can be investigated. It does not answer them.

1. When a model generates unit tests from a behavioural specification, how often do the assertions disagree with an independent reference behaviour?
2. When those tests are executed, how often does a pass hide an incorrect oracle, and how often does a failure come from an over-constrained oracle rather than a faulty implementation?
3. Which recorded properties of the task, the specification, and the model output are associated with those disagreements?

## Planned pipeline

```mermaid
flowchart LR
  task[ProgrammingTask] --> generation[Generation]
  generation --> suite[GeneratedTestSuite]
  suite --> execution[Isolated execution]
  execution --> run[TestExecutionResult]
  suite --> evaluation[Oracle evaluation]
  reference[Reference behaviour] --> evaluation
  run --> evaluation
  evaluation --> verdict[OracleEvaluationResult]
  verdict --> record[ExperimentResult]
```

1. Load a `ProgrammingTask`: a small Python project path plus a specification path. Two public tasks are available from `oracle_lab.tasks.public_tasks`.
2. Ask a provider adapter for a test suite. **Not implemented.**
3. Validate the response into a `GeneratedTestSuite`. Source is parsed, not executed. **Schema implemented. Provider not implemented.**
4. Execute the suite in a container sandbox. **Not implemented.** See [docker/README.md](docker/README.md).
5. Compare each generated oracle with independent reference behaviour. **Not implemented.**
6. Store an `ExperimentResult` and the raw inputs and outputs it points at. **Schema implemented. Writer not implemented.**

Stages exchange these Pydantic records. They do not share a live object graph, so a later provider, runner, or evaluator can be replaced without changing the records.

| Path | Role in the pipeline |
| --- | --- |
| `src/oracle_lab/models.py` | Record contract and validation rules |
| `src/oracle_lab/config.py` | Environment configuration, with secrets excluded from snapshots |
| `src/oracle_lab/llm/` | Future provider adapter |
| `src/oracle_lab/generation/` | Future prompt and response handling |
| `src/oracle_lab/execution/` | Future isolated runner. The current function refuses to run code |
| `src/oracle_lab/evaluation/` | Future comparison against reference behaviour |
| `src/oracle_lab/reporting/` | Future preservation of raw artefacts |
| `sample_projects/` | Public implementations under test: pricing and booking |
| `specifications/` | Public behavioural specifications |
| `reference_oracles/` | Private scenarios, expected outputs, and known faults |
| `src/oracle_lab/tasks.py` | Public task records and the generation allow-list |
| `src/oracle_lab/fixtures.py` | Schema for reference scenarios and known faults |
| `experiments/` | Reserved for protocols and preserved raw files |
| `results/` | Reserved for result indexes. Contents are gitignored |
| `docker/` | Image skeleton and the isolation contract the runner does not enforce yet |

## Current implementation status

| Component | Status |
| --- | --- |
| Package layout, pytest, Ruff, CI | Implemented |
| Pydantic records for the six pipeline artefacts | Implemented |
| Environment configuration without embedded credentials | Implemented |
| LLM generation | Not implemented |
| Sample projects, specifications, and reference scenarios | Implemented |
| Intentional faulty variants, checked by repository tests | Implemented |
| Test execution, including container isolation | Not implemented |
| Oracle evaluation | Not implemented |
| Experiment writer and any measured results | Not implemented |

No accuracy, pass rate, or fault rate is known, because no experiment has been run.

## Installation

Requires Python 3.11 or newer.

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Unix:

```bash
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

Copy `.env.example` to `.env` only when a later stage needs a provider. Leave the key blank until then. Tests and CI do not read a real key.

## Sample projects

Two deterministic Python tasks are the subjects for later oracle experiments.

**E-commerce pricing** (`sample_projects/ecommerce/pricing.py`, specified in `specifications/ecommerce_pricing.md`) prices one order. A subtotal strictly above £100 receives a 10% discount. £100 and below receive none. The discount applies to the order subtotal, an empty order totals 0.00, and money is `Decimal` rounded half-up to a penny. Negative and non-decimal inputs are rejected.

**Booking validation** (`sample_projects/booking/validation.py`, specified in `specifications/booking_validation.md`) checks half-open date intervals `[start, end)`. The start must be earlier than the end, so a same-day booking is invalid. Adjacent bookings do not overlap. Partial overlap and containment do overlap. The functions do not read the current date, a timezone, a database, or the network.

These implementations are candidate reference behaviour. The repository tests check them against the specifications. That agreement is not a proof, and it is not the result of an LLM study.

## Reference data stays separate from generation context

Future test generation is not implemented. The allow-list it will have to use is already fixed:

| Condition | Files a generator may read |
| --- | --- |
| `specification_only` (the default) | The task's specification only |
| `specification_and_implementation` | That specification plus the one implementation file |

`oracle_lab.tasks.generation_paths` returns those paths. It does not return `reference_oracles/`, the reference tests, expected-output catalogues, or fault descriptions. The default condition also leaves out the implementation source.

The public specifications include the examples needed to state the rules, including £0, £80, £100, £100.01, and £200. This README is laboratory documentation and is not returned by `generation_paths`. The scenario files and faulty callables below are private:

| Fault | Intentional difference | Distinguishing case |
| --- | --- | --- |
| ECOM-F1 | 20% discount instead of 10% | Order of 200.00 totals 160.00 instead of 180.00 |
| ECOM-F2 | Discount applies at 100.00, not only above it | Discount of 100.00 is 10.00 instead of 0.00 |
| ECOM-F3 | Each item is discounted, then summed | 60.00 plus 60.00 totals 120.00 instead of 108.00 |
| BOOK-F1 | Adjacent bookings count as overlapping | 1–5 January touching 5–8 January returns true |
| BOOK-F2 | Equal start and end dates are accepted | 1 April to 1 April returns success |
| BOOK-F3 | Containment is missed | 3–4 June inside 1–10 June returns false |

Each fault is a separate function. Calling it does not change the sample-project functions. Decoding rules for the JSON catalogues are in [reference_oracles/README.md](reference_oracles/README.md).

## Local commands

From the repository root, with the development environment installed:

```bash
python -m ruff check .
python -m ruff format --check .
python -m pytest
```

`python -m pytest` runs the foundation tests and the deterministic reference checks. It does not call a model.

## Configuration

Settings use the `ORACLE_LAB_` prefix. See `.env.example`. There is no settings object at import time.

`Settings.redacted_snapshot()` is the mapping that may be logged or stored on an `ExperimentResult`. It records whether a key is configured. It does not record the key. `model_dump()` also excludes the key field.

## Safety

Generated model output is untrusted input.

- Do not execute generated Python on the host. `execute_generated_suite` raises `NotImplementedError` and does not compile or run its arguments.
- A future runner must start the sandbox image with network disabled, memory and process limits, a non-root user, a read-only root filesystem, dropped capabilities, and no mounted credentials or Docker socket. The Dockerfile only creates that user and prints a placeholder. It is not the runner.
- Validating a test parses it with `ast.parse`. Parsing does not make the source safe to import or execute. Imports of any module are still untrusted.
- `.env` is gitignored. `.env.example` contains empty placeholders.
- Do not log `ValidationError` values raised while loading settings. Pydantic includes the rejected input, and that input might be a credential.
- Experiment snapshots reject secret-like keys and values that use common credential prefixes. Rejection errors do not echo the value. Raw prompts and raw responses are file paths, not fields on the suite.

## Architecture decisions

- **Src layout.** `oracle_lab` is imported from `src` so tests exercise the package rather than a loose script.
- **Records are the API.** Each stage's package is independently replaceable. Unfinished stages fail closed instead of returning an empty success.
- **No provider SDK in the foundation.** CI installs the package, Ruff, and pytest. It does not need an API key.
- **Raw artefacts stay files.** Provenance stores paths and a prompt version, not the prompt body or the provider payload, so a validated record is not a place to hide a key.
- **Isolation is a recorded claim, not a default.** `isolation_enforced` defaults to false and the schema rejects the claim when the sandbox contract is missing or the attempt did not run.
- **Paths in records are repository-relative.** Parent segments and absolute paths are rejected so a record cannot point outside the tree by accident.
- **Public tasks and private oracles are different directories.** Specifications and implementations can be selected as generation context. Scenario catalogues and fault callables cannot.

Validation rules and field descriptions live on the models in `src/oracle_lab/models.py` and in their JSON schema.

## Licence

MIT. See [LICENSE](LICENSE).
