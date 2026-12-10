# LLM Test Oracle Lab

**An independent AI-assisted software testing and reliability project.**

Status: **generation, isolated execution, and a small pilot evaluator (0.1.0)**. A configured model can be asked for structured pytest cases. A validated suite can be run in Docker against the reference implementation and the registered faults. A pass on the reference does not prove an oracle is correct. Detecting a known fault is evidence only about that fault. No statistically significant result is claimed, and the method is not scientifically validated.

This repository is a personal technical project: an experimental testing pipeline for LLM-generated unit tests. It is an AI reliability prototype, not a finished product. The preliminary pilot does not establish general reliability.

Personal research prototype for studying a PhD direction: the reliability of test oracles that a language model writes for code.

## Problem

Language models can generate an implementation and the unit tests that are supposed to check it. A passing run only shows that the implementation agrees with the assertions in those tests. If an assertion encodes the wrong expected behaviour, a faulty program can pass and a correct program can fail. The generated code and the generated tests can contain the same mistake.

The oracle is the part of a test that decides expected behaviour. The lab keeps four artefacts separate: the specification, the generated test, the execution result, and an independent reference behaviour.

## Goal

Explore the reliability of LLM-generated unit tests and the expected results they assert. The implemented path is:

**Requirements → LLM generation → Validation → Docker execution → Evaluation.**

Validation checks the shape of a response. It does not decide that the assertions are right. Docker execution shows whether those assertions agree with the program under test. The pilot evaluator then compares one saved suite with a reference implementation and the registered faults for that task. Independent oracle-correctness verification, against the private scenario catalogue, is not fully implemented: `evaluate_oracles()` still fails closed.

The two sample applications are e-commerce pricing and booking validation. Each suite can be generated from the specification alone, or from the specification plus one implementation file.

## Questions the pipeline is built to investigate

The pipeline is being built so these questions can be investigated. It does not answer them.

1. When a model generates unit tests from a behavioural specification, how often do the assertions disagree with an independent reference behaviour?
2. When those tests are executed, how often does a pass hide an incorrect oracle, and how often does a failure come from an over-constrained oracle rather than a faulty implementation?
3. Which recorded properties of the task, the specification, and the model output are associated with those disagreements?

## Architecture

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
2. Ask the configured provider for JSON tests, using only the files selected by `generation_paths`. **Implemented** for the OpenAI and Gemini adapters.
3. Validate the response into a `GeneratedTestSuite`. Source is parsed with `ast.parse` and is not executed. **Implemented.** A suite that validates is not a correct suite.
4. Execute the suite in a container sandbox. **Implemented** for one Docker image. See [docker/README.md](docker/README.md). A passing run is not evidence that the assertions are correct.
5. Compare a validated suite with the reference implementation and each registered fault, inside Docker. **Implemented** as a small pilot. See [Pilot evaluation](#pilot-evaluation). A detection is not general correctness.
6. Store an `ExperimentResult` and the raw inputs and outputs it points at. **Schema implemented. Writer not implemented.** A generation run writes its own `run.json` under `experiments/runs/`.

Stages exchange these Pydantic records. They do not share a live object graph, so a later provider, runner, or evaluator can be replaced without changing the records.

| Path | Role in the pipeline |
| --- | --- |
| `src/oracle_lab/models.py` | Record contract and validation rules |
| `src/oracle_lab/config.py` | Environment configuration, with secrets excluded from snapshots |
| `src/oracle_lab/llm/` | OpenAI and Gemini adapters. Both return message text and do not execute it |
| `src/oracle_lab/generation/` | Prompt template `v1`, response checks, and artefact storage |
| `src/oracle_lab/execution/` | Docker runner for a validated suite. Host execution of source is refused |
| `src/oracle_lab/evaluation/` | Pilot comparison of one suite with the reference and known faults |
| `src/oracle_lab/reporting/` | Future preservation of raw artefacts |
| `sample_projects/` | Public implementations under test: pricing and booking |
| `specifications/` | Public behavioural specifications |
| `reference_oracles/` | Private scenarios, expected outputs, and known faults |
| `src/oracle_lab/tasks.py` | Public task records and the generation allow-list |
| `src/oracle_lab/fixtures.py` | Schema for reference scenarios and known faults |
| `experiments/` | Reserved for protocols and preserved raw files |
| `results/` | Reserved for result indexes. Contents are gitignored |
| `docker/` | Sandbox image. The runner applies isolation flags at container start |

## Current implementation status

| Component | Status |
| --- | --- |
| Package layout, pytest, Ruff, CI | Implemented |
| Pydantic records for the six pipeline artefacts | Implemented |
| Environment configuration without embedded credentials | Implemented |
| LLM generation from the allow-list | Implemented. Assertions are not verified |
| Sample projects, specifications, and reference scenarios | Implemented |
| Intentional faulty variants, checked by repository tests | Implemented |
| Isolated execution of a validated suite | Implemented. Assertions are still not verified |
| Pilot fault-detection evaluation | Implemented. Counts come only from an actual run |
| Experiment writer and measured raw runs | Writer not implemented. Raw model runs are gitignored. A summary of four local runs is in [docs/pilot-results.md](docs/pilot-results.md) |

A suite that passes the reference implementation is not a correct oracle. A fault-detection rate from this pilot describes only the registered faults that were eligible. It is not a statistically significant result and it does not generalise to industrial systems.

## Technologies

| Piece | Role |
| --- | --- |
| Python 3.11+ | Package language. The sandbox image is Python 3.11 |
| pytest | Runs generated suites in Docker, and repository tests on the host |
| Pydantic | Records passed between pipeline stages |
| OpenAI SDK and Google GenAI SDK | Structured JSON generation. Neither provider is a fallback for the other |
| Docker | Isolated execution. The image tag is local and is not pinned to a digest |
| Ruff and GitHub Actions | Lint, format check, and tests. CI does not call a model or need an API key |

## Preliminary pilot

One Gemini model (`gemini-3.5-flash-lite`), two Python projects, two generation conditions, and one attempt per condition. The raw run directories are gitignored. The counts below come from the four saved runs and are written up in [docs/pilot-results.md](docs/pilot-results.md).

| Observation | Result |
| --- | --- |
| Python sample projects | 2 |
| Gemini runs | 4 |
| Generated tests | 41 |
| Reference passes | 41/41 |
| Fault-condition comparisons | 12/12 |
| Distinct registered faults | 6 |
| Attempts per condition | 1 |

12/12 means each of the six registered faults was distinguished in each of the two conditions. It is not an accuracy score, and it is not a claim that the oracles are correct.

- A reference pass does not prove that an oracle is correct.
- The pilot is small and is not statistically significant.
- Independent oracle-correctness verification is not fully implemented.
- These results do not establish general reliability.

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

Local credentials belong in `.env` at the repository root, copied from `.env.example`. Put the Gemini key on the `ORACLE_LAB_LLM_API_KEY=` line in that file. The loader reads this file even when the shell's working directory is elsewhere. A blank `ORACLE_LAB_LLM_API_KEY` in PowerShell does not erase it. A non-empty shell variable still overrides the file for that window. `.env` is gitignored. Tests pass `_env_file=None` and do not read it.

## Two sample Python applications

Two deterministic Python tasks are the subjects for later oracle experiments.

**E-commerce pricing** (`sample_projects/ecommerce/pricing.py`, specified in `specifications/ecommerce_pricing.md`) prices one order. A subtotal strictly above £100 receives a 10% discount. £100 and below receive none. The discount applies to the order subtotal, an empty order totals 0.00, and money is `Decimal` rounded half-up to a penny. Negative and non-decimal inputs are rejected.

**Booking validation** (`sample_projects/booking/validation.py`, specified in `specifications/booking_validation.md`) checks half-open date intervals `[start, end)`. The start must be earlier than the end, so a same-day booking is invalid. Adjacent bookings do not overlap. Partial overlap and containment do overlap. The functions do not read the current date, a timezone, a database, or the network.

These implementations are candidate reference behaviour. The repository tests check them against the specifications. That agreement is not a proof, and it is not the result of an LLM study.

## Two generation conditions

Reference catalogues stay out of the generation prompt. Generation reads only this allow-list. It does not walk the repository:

| Condition | Files a generator may read |
| --- | --- |
| `specification_only` (the default) | The task's specification only |
| `specification_and_implementation` | That specification plus the one implementation file |

`oracle_lab.tasks.generation_paths` returns those paths. It does not return `reference_oracles/`, the reference tests, expected-output catalogues, or fault descriptions. The default condition also leaves out the implementation source.

The public specifications include the examples needed to state the rules, including £0, £80, £100, £100.01, and £200. This README is project documentation and is not returned by `generation_paths`. The scenario files and faulty callables below are private:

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

`python -m pytest` runs the foundation tests, the reference checks, and the generation and execution tests. Those tests use a fake provider and a fake Docker client. They do not call a model, need an API key, or require Docker. An optional integration test runs only when the sandbox image is already available.

A live generation run needs the variables below and writes a new directory under `experiments/runs/`. That directory is gitignored.

```bash
python -m oracle_lab generate --task ecommerce --condition specification_only
python -m oracle_lab generate --task booking --condition specification_only
python -m oracle_lab generate --task ecommerce --condition specification_and_implementation
python -m oracle_lab generate --task booking --condition specification_and_implementation
```

`ecommerce` and `booking` are aliases for `ecommerce-pricing` and `booking-validation`. The command prints the task, model, condition, number of cases, output directory, and validation status. `validated` means the response matched the schema. It does not mean the tests are correct. A provider or schema failure still leaves `run.json`, returns exit code 1, and does not invent a suite.

PowerShell, without writing the key into a file:

```powershell
$env:ORACLE_LAB_LLM_PROVIDER = "openai"
$env:ORACLE_LAB_LLM_MODEL = "gpt-4.1-mini"
$env:ORACLE_LAB_LLM_API_KEY = "<your key>"
python -m oracle_lab generate --task ecommerce --condition specification_only
python -m oracle_lab generate --task booking --condition specification_only
```

Unix:

```bash
export ORACLE_LAB_LLM_PROVIDER=openai
export ORACLE_LAB_LLM_MODEL=gpt-4.1-mini
export ORACLE_LAB_LLM_API_KEY="<your key>"
python -m oracle_lab generate --task ecommerce --condition specification_only
python -m oracle_lab generate --task booking --condition specification_only
```

`gpt-4.1-mini` is one OpenAI model id you can choose. It is not a fixed experimental constant. The selected model must accept structured JSON output. If it does not, the command fails and does not invent tests.

Gemini uses the same commands. Set the provider and a model id explicitly. The model id is the one shown for your key in [Google AI Studio](https://aistudio.google.com/). This lab does not select a model, and it does not replace a rejected or rate-limited model with another one.

```powershell
$env:ORACLE_LAB_LLM_PROVIDER = "gemini"
$env:ORACLE_LAB_LLM_MODEL = "<model id from Google AI Studio>"
$env:ORACLE_LAB_LLM_API_KEY = "<your Gemini Developer API key>"
python -m oracle_lab generate --task ecommerce --condition specification_only
```

Use a key from the Gemini Developer API, not a Vertex AI or billed Google Cloud project, when you want the call to stay on that API. The adapter sets Vertex off and does not retry a rate limit. A quota error stops the run. Whether that key is on a free tier is decided by the Google account, not by this repository.

Build the sandbox once, then execute a saved run:

```bash
docker build -t oracle-lab-sandbox:local -f docker/Dockerfile .
python -m oracle_lab execute --run experiments/runs/<run-id>
python -m oracle_lab evaluate --run experiments/runs/<run-id>
```

## Configuration

Settings use the `ORACLE_LAB_` prefix. See `.env.example`. There is no settings object at import time, and the model name is not a constant in the source.

| Variable | Role |
| --- | --- |
| `ORACLE_LAB_LLM_PROVIDER` | `openai` or `gemini` for a live run. Tests leave it `unset` |
| `ORACLE_LAB_LLM_MODEL` | Model id sent to the provider. Required for a live run |
| `ORACLE_LAB_LLM_API_KEY` | Read from the environment only. Never written to artefacts |
| `ORACLE_LAB_LLM_BASE_URL` | Optional `http` or `https` endpoint, with no embedded credentials |
| `ORACLE_LAB_LLM_TEMPERATURE` | Optional sampling temperature from 0 to 2. Blank means omit it |
| `ORACLE_LAB_LLM_SEED` | Optional non-negative seed. Blank means omit it |
| `ORACLE_LAB_EXPERIMENTS_DIR` | Relative directory for run artefacts. Default `experiments` |
| `ORACLE_LAB_SANDBOX_IMAGE` | Local image tag. Default `oracle-lab-sandbox:local` |
| `ORACLE_LAB_SANDBOX_TIMEOUT_SECONDS` | Wall-clock limit, 1 to 300. Default 30 |
| `ORACLE_LAB_SANDBOX_MEMORY_MB` | Memory ceiling. Default 256 |
| `ORACLE_LAB_SANDBOX_CPUS` | CPU ceiling. Default 1 |
| `ORACLE_LAB_SANDBOX_PIDS_LIMIT` | Process ceiling. Default 64 |
| `ORACLE_LAB_SANDBOX_NETWORK_DISABLED` | Must stay `true`. A `false` value refuses to start a container |

`Settings.redacted_snapshot()` is the mapping stored on a generation run and allowed on an `ExperimentResult`. It records whether a key is configured. It does not record the key. `model_dump()` also excludes the key field.

## Generation pipeline

`python -m oracle_lab generate` loads the task, selects a condition, builds prompt template `v1`, and calls the configured adapter with the same JSON schema. The schema names the same fields as `GeneratedTestCase`. Local validation is stricter than that schema: identifiers, sizes, one function per test, `ast.parse`, and the task's public API. OpenAI receives the schema as `response_format`. Gemini receives it as structured JSON. Neither adapter drops the schema and retries without it.

The two conditions differ only by the files placed in the prompt:

- `specification_only` sends the public specification, the task's public signatures, and the generation instructions.
- `specification_and_implementation` sends those plus the one allow-listed implementation file.

Neither condition sends `reference_oracles/`, expected-output catalogues, fault descriptions, faulty implementations, repository tests, or this README. The prompt tells the model: "Do not assume that an implementation is correct simply because it produces a particular result. Expected outcomes should follow the stated requirements."

Each attempt gets a new directory, `experiments/runs/<timestamp>-<task>-<condition>-<token>/`, and is not overwritten:

| File | Contents |
| --- | --- |
| `prompt.txt` | System and user messages, including the allow-listed files |
| `raw_response.txt` | Provider message, written only when a message arrived. Separate from the suite |
| `suite.json` | Validated `GeneratedTestSuite`. Written only after validation succeeds |
| `run.json` | Task, condition, prompt version, provider, model, non-secret settings, paths, and validation outcome |

If the configured key appears in text that would be stored, the stored copy replaces it with `[redacted]`. A prompt that already contains the key is refused before a directory is created. If the selected model rejects structured JSON output, the adapter raises and does not substitute a made-up suite.

Parsing uses `ast.parse`. That is a syntax check. It does not import, compile, or execute the generated source, and it does not make an assertion true.

## Isolated execution

`python -m oracle_lab execute --run <run-directory>` loads `suite.json` and `run.json`. It copies the task's registered implementation and the generated test source into a temporary directory, then starts the sandbox image. The host process does not import those files and does not run pytest on them.

The report is a new directory, `<run-directory>/executions/<timestamp>-<token>/`:

| File | Contents |
| --- | --- |
| `execution.json` | `TestExecutionResult`, including per-case status when JUnit XML was captured |
| `output.log` | Capped stdout and stderr |
| `junit.xml` | Pytest report written to a temporary directory outside the repository, when one was produced |

An existing execution directory is not overwritten.

| Status | Meaning |
| --- | --- |
| `passed` | Pytest exited 0. The assertions agreed with the staged implementation. They were not checked against the private reference catalogue |
| `failed` | Pytest reported a test failure, usually exit code 1. This is a genuine failure, not a Docker error |
| `error` | The container ran, but pytest did not produce a clean pass or failure |
| `timed_out` | The runner killed the container at the time limit |
| `sandbox_unavailable` | Docker did not run the tests. `isolation_enforced` is false |

Exit code 0 means the sandbox reported `passed`. Exit code 1 means the sandbox ran and the suite did not pass. Exit code 2 means the run directory was unusable or the sandbox was unavailable.

Details and the limits of the container are in [docker/README.md](docker/README.md).

## Pilot evaluation

`python -m oracle_lab evaluate --run <run-directory>` loads one saved suite. It runs that suite, unchanged, in Docker against the registered reference implementation, then against each registered fault for that task. The host process does not import the generated tests. Private catalogues are read only after generation, on the host, to choose an allow-listed function. The container receives the reference module with that one function appended and the public name rebound. It does not receive `scenarios.json`, `faults.json`, or the rest of the fault module.

The report is a new directory, `<run-directory>/evaluations/<timestamp>-<token>/evaluation.json`. An existing evaluation directory is not overwritten. Each Docker attempt also keeps its own execution directory.

| Count | Definition |
| --- | --- |
| Generated tests | Cases stored in the validated suite |
| Syntactically valid tests | Cases whose source parses. Parsing does not run them |
| Assertion-bearing tests | Cases whose function contains `assert` or `pytest.raises`. This does not prove the assertion is a meaningful oracle |
| Reference outcomes | Per-test pass, failure, and error counts from the reference run |
| Reference-passing tests | Tests whose reference status is `passed` |
| Inconclusive reference tests | Tests that did not pass on the reference, including failures, errors, and missing results |
| Known faults detected | Eligible faults for which at least one assertion-bearing test passed on the reference and failed by assertion on that fault |
| Known faults not detected | Eligible faults that completed without such a test |
| Known faults excluded | Faults that cannot support the comparison: infrastructure failure, timeout, or a missing fixture. A blocked reference run excludes every fault |
| Fault-detection rate | `detected / eligible`. Undefined when no fault is eligible. Stored as that fraction, not a rounded decimal |

A fault is not detected by an infrastructure error, a timeout, a syntax error, or an import error. An empty suite is refused. A suite with no assertion-shaped statement is not accepted as validation, even if pytest exits 0.

`accepted_as_validation` is true only when the suite has at least one assertion-shaped statement and the reference run completed. It does not mean the oracles are correct.

Exit code 0 means a report was written and the reference run completed. Exit code 2 means the run directory was unusable or the sandbox did not start. A low fault-detection rate does not by itself change the exit code.

### How to read a report

Read the per-fault `outcome` and the detecting test ids before the rate. The rate has a denominator: excluded faults are omitted. A reference pass only says the staged reference implementation satisfied that assertion. A detection only says this suite distinguished that one registered fault from the reference by an assertion failure. Neither observation is general correctness.

The report records the run id, task, model, prompt version, generation condition, reference hash, fault ids, sandbox settings, timestamp, and the raw per-test statuses used in the counts.

### Limits of a pilot measurement

This evaluator is a small pilot instrument. It does not sample models, tasks, or faults widely enough to support a significance claim. It does not estimate how often model-written oracles are correct. It does not claim that the six registered faults represent faults in industrial systems. Counts in a report are observations of that run. If a report was not produced by running this command on a saved suite, it is not a result of this lab.

## Safety

Generated model output is untrusted input.

- Do not execute generated Python on the host. `execute_generated_suite` raises `NotImplementedError` and does not compile or run its arguments. The `execute` command is the path that runs a validated suite, and only inside Docker.
- The runner requires a working Docker daemon and the local sandbox image. It disables the network, drops capabilities, sets no-new-privileges, runs as uid 10001, uses a read-only root plus a noexec tmpfs, and applies CPU, memory, process, time, and output limits. It does not mount the repository, `reference_oracles/`, secrets, or the Docker socket, and it does not use privileged mode. If one of those controls cannot be applied, it does not start the container.
- Docker isolation reduces risk. It is not a proof that hostile code cannot escape the container. The image is not pinned to a digest.
- Validating a test parses it with `ast.parse`. Parsing is not a security sandbox and does not make the source safe to import or execute. The generator additionally rejects imports outside a small allow-list for the selected task. That check is not a sandbox either.
- Generated tests are not verified as correct by parsing or by a reference pass. Fault detection is measured only for the registered faults that were eligible, and only when a test passes on the reference and fails by assertion on that fault. The result is a small pilot observation, not a statistically significant or general claim.
- Generation tests replace the provider. Execution tests replace Docker. Neither CI job needs an API key or a daemon. A missing key, a provider error, malformed JSON, a schema failure, or a syntax failure is reported. None of those paths invent tests.
- `.env` is gitignored. `.env.example` contains empty placeholders.
- Do not log `ValidationError` values raised while loading settings. Pydantic includes the rejected input, and that input might be a credential.
- Experiment snapshots reject secret-like keys and values that use common credential prefixes. Rejection errors do not echo the value. Raw prompts and raw responses are file paths, not fields on the suite.

## Architecture decisions

- **Src layout.** `oracle_lab` is imported from `src` so tests exercise the package rather than a loose script.
- **Records are the API.** Each stage's package is independently replaceable. Unfinished stages fail closed instead of returning an empty success.
- **Provider SDKs are confined to the adapters.** CI installs them with the package. Tests inject a fake client, so CI does not need an API key or a network call. Gemini is forced onto the Developer API, with retries disabled, and is not a fallback for OpenAI.
- **Raw artefacts stay files.** Provenance stores paths and a prompt version, not the prompt body or the provider payload, so a validated record is not a place to hide a key.
- **Isolation is a recorded claim, not a default.** `isolation_enforced` defaults to false and the schema rejects the claim when the sandbox contract is missing or the attempt did not run.
- **Paths in records are repository-relative.** Parent segments and absolute paths are rejected so a record cannot point outside the tree by accident.
- **Public tasks and private oracles are different directories.** Specifications and implementations can be selected as generation context. Scenario catalogues and fault callables cannot.

Validation rules and field descriptions live on the models in `src/oracle_lab/models.py` and in their JSON schema.

## Licence

MIT. See [LICENSE](LICENSE).
