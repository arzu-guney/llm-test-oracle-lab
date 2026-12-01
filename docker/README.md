# Sandbox design skeleton

Status: **not implemented**. Nothing in this directory executes generated tests, and building the image does not produce a safe runner.

Generated Python is untrusted. The host process must not import it, compile it with `exec`, or run it under pytest on the developer machine. `oracle_lab.execution.execute_generated_suite` raises `NotImplementedError` for that reason.

## What the skeleton image does

`docker/Dockerfile`:

- starts from `python:3.11-slim`
- creates a non-root user, uid `10001`, with a non-login shell
- sets that user and a home working directory
- runs a fixed print statement

It does not copy the repository, install the sample projects, or define an entrypoint that accepts test code.

## Contract a future runner has to enforce

The image cannot apply several of the required controls by itself. The runner must supply them at container start:

| Control | Required runtime setting |
| --- | --- |
| No network | `--network=none` |
| Read-only root filesystem | `--read-only`, plus a tmpfs only for the runner's work directory |
| Dropped capabilities | `--cap-drop=ALL` |
| No privilege escalation | `--security-opt no-new-privileges` |
| Memory and CPU limits | `--memory` and `--cpus` |
| Process-count limit | `--pids-limit` |
| Non-root user | user `10001` (already the image default) |
| No host trust | no Docker socket, no `.env`, no credential mounts |
| Wall-clock limit | enforced by the runner, which must kill the container |

`SandboxLimits` and `TestExecutionResult.isolation_enforced` in `oracle_lab.models` record whether a future run met the network, read-only root, and non-root parts of this contract. The foundation code never sets `isolation_enforced` to true.

## Image tag

The base image is not pinned to a digest yet. Digest pinning is a later hardening step, not a claim that isolation already works.
