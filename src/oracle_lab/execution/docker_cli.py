"""Docker CLI adapter.

This module starts and removes containers. It does not import generated
tests and it does not invoke pytest except as an argument to ``docker run``.
"""

from __future__ import annotations

import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from oracle_lab.execution.errors import DockerRunError

_STREAM_LIMIT = 100_000


@dataclass(frozen=True)
class ContainerOutput:
    """Captured result of one ``docker run`` invocation."""

    returncode: int | None
    stdout: str
    stderr: str
    timed_out: bool
    truncated: bool


class SandboxDocker(Protocol):
    """The operations the runner needs. Tests supply a fake."""

    def probe(self) -> str | None:
        """Return None when the daemon answers, otherwise a short reason."""

    def image_present(self, image: str) -> bool:
        """Return whether the sandbox image is available locally."""

    def run(self, argv: list[str], *, timeout: float, container_name: str) -> ContainerOutput:
        """Run one container and return its captured output."""

    def copy_out(self, container_name: str, container_path: str, destination: Path) -> bool:
        """Copy one file out of a stopped container."""

    def remove(self, container_name: str) -> None:
        """Remove the container. A missing container is not an error."""


class DockerCli:
    """Call the local ``docker`` executable without a shell."""

    def __init__(self, docker_bin: str = "docker") -> None:
        self._bin = docker_bin

    def probe(self) -> str | None:
        try:
            completed = subprocess.run(
                [self._bin, "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                timeout=20,
                check=False,
            )
        except FileNotFoundError:
            return "docker executable was not found"
        except subprocess.TimeoutExpired:
            return "docker info timed out"
        except OSError:
            return "docker executable could not be started"
        if completed.returncode != 0:
            return "docker daemon is not available"
        return None

    def image_present(self, image: str) -> bool:
        try:
            completed = subprocess.run(
                [self._bin, "image", "inspect", "--format", "{{.Id}}", image],
                capture_output=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return completed.returncode == 0

    def run(self, argv: list[str], *, timeout: float, container_name: str) -> ContainerOutput:
        try:
            process = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as exc:
            raise DockerRunError("docker run could not be started") from exc
        stdout_box: list[str] = [""]
        stderr_box: list[str] = [""]
        truncated = {"stdout": False, "stderr": False}

        def read_stream(stream: object, key: str, box: list[str]) -> None:
            text, cut = _read_tail(stream, _STREAM_LIMIT, process)
            box[0] = text
            truncated[key] = cut

        threads = [
            threading.Thread(target=read_stream, args=(process.stdout, "stdout", stdout_box)),
            threading.Thread(target=read_stream, args=(process.stderr, "stderr", stderr_box)),
        ]
        for thread in threads:
            thread.start()
        timed_out = False
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            self.remove(container_name)
        for thread in threads:
            thread.join(timeout=5)
        return ContainerOutput(
            returncode=process.returncode,
            stdout=stdout_box[0],
            stderr=stderr_box[0],
            timed_out=timed_out,
            truncated=truncated["stdout"] or truncated["stderr"],
        )

    def copy_out(self, container_name: str, container_path: str, destination: Path) -> bool:
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            completed = subprocess.run(
                [self._bin, "cp", f"{container_name}:{container_path}", str(destination)],
                capture_output=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return completed.returncode == 0 and destination.is_file()

    def remove(self, container_name: str) -> None:
        try:
            subprocess.run(
                [self._bin, "rm", "-f", container_name],
                capture_output=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return


def _read_tail(stream: object, limit: int, process: subprocess.Popen[bytes]) -> tuple[str, bool]:
    """Keep the last ``limit`` bytes and stop a stream that grows past it."""
    chunks: list[bytes] = []
    stored = 0
    seen = 0
    truncated = False
    while True:
        block = stream.read(8192)  # type: ignore[attr-defined]
        if not block:
            break
        seen += len(block)
        chunks.append(block)
        stored += len(block)
        while stored > limit and chunks:
            extra = stored - limit
            if len(chunks[0]) <= extra:
                stored -= len(chunks[0])
                chunks.pop(0)
            else:
                chunks[0] = chunks[0][extra:]
                stored -= extra
            truncated = True
        if seen > limit:
            truncated = True
            process.kill()
    return b"".join(chunks).decode("utf-8", errors="replace"), truncated
