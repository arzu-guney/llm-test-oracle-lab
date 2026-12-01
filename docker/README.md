# Sandbox

The execution command runs pytest in a container started from `docker/Dockerfile`. Building the image does not execute tests. The runner in `oracle_lab.execution` has to start the container and apply the controls below. If any required control is missing, the runner does not start the container.

`execute_generated_suite` still refuses to run source in the host process. The host does not import generated tests and does not invoke pytest on them. Pilot evaluation uses this same runner for the reference implementation and for each allow-listed fault. JUnit XML is written to a temporary directory outside the repository, mounted only at `/report`. A tmpfs would disappear when the container stops, so the report is not stored there.

## Build

From the repository root:

```bash
docker build -t oracle-lab-sandbox:local -f docker/Dockerfile .
```

The image installs pytest and creates uid `10001`. It does not copy this repository.

## Controls the runner applies

| Control | How it is applied |
| --- | --- |
| No network | `--network none` |
| Read-only root | `--read-only` |
| Dropped capabilities | `--cap-drop ALL` |
| No privilege escalation | `--security-opt no-new-privileges` |
| Non-root user | `--user 10001:10001` |
| Memory | `--memory` and `--memory-swap` set to the same limit |
| CPU | `--cpus` |
| Process count | `--pids-limit` |
| Temporary files | a `noexec` tmpfs at `/tmp` owned by uid 10001 |
| Staged files | one read-only bind of a temporary workspace at `/work` |
| Wall clock | the host kills the container when the timeout elapses |
| Output size | captured streams are capped and a larger stream stops the container |

The command is an argument list. It is not a shell string. The container environment is a fixed list: `PYTHONPATH`, bytecode suppression, pytest plugin autoload disabled, and `HOME`/`TMPDIR` on the tmpfs. The API key is not passed in.

The workspace contains the selected implementation file and the generated tests. It does not contain `reference_oracles/`, host secrets, or the Docker socket. The repository itself is not mounted.

## What isolation does not guarantee

A container is a risk reduction, not a proof that hostile Python cannot escape it. The image is not pinned to a digest. The host Docker daemon is trusted. Generated assertions can still be wrong: a passing container only means those assertions agreed with the staged implementation.

`TestExecutionResult.isolation_enforced` is true only after a container was started with the contract and the status is a real run (`passed`, `failed`, `error`, or `timed_out`). `sandbox_unavailable` never claims isolation.
