"""Build and check the docker run command.

The command is a list of arguments. It is never passed through a shell.
``require_isolated_argv`` refuses to start a container when any required
control is missing or the mount reaches outside the staged workspace.
"""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from oracle_lab.execution.errors import IsolationRefused

_IMAGE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,254}$")
_CONTAINER_NAME = re.compile(r"^oracle-lab-[a-z0-9]{8}$")
_VALUE_FLAGS = {
    "--name",
    "--network",
    "--cap-drop",
    "--security-opt",
    "--user",
    "--memory",
    "--memory-swap",
    "--cpus",
    "--pids-limit",
    "--tmpfs",
    "--mount",
    "--workdir",
    "--env",
}
_ALLOWED_ENV = {
    "PYTHONDONTWRITEBYTECODE=1",
    "PYTHONPATH=/work",
    "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
    "HOME=/tmp",
    "TMPDIR=/tmp",
}


def image_name_ok(image: str) -> bool:
    """Return whether an image name is safe to pass as one docker argument."""
    return bool(_IMAGE_NAME.fullmatch(image)) and ".." not in image.split("/")


def build_run_argv(
    *,
    container_name: str,
    image: str,
    workspace: Path,
    junit_dir: Path,
    memory_mb: int,
    cpus: float,
    pids_limit: int,
) -> list[str]:
    """Return the docker run arguments for one staged workspace.

    Pytest writes JUnit XML under ``junit_dir``. A tmpfs would disappear when
    the container stops, so the report is a separate directory outside the
    repository and outside the staged sources.
    """
    source = _mount_source(workspace)
    report = _mount_source(junit_dir)
    work_mount = f"type=bind,src={source},dst=/work,readonly"
    report_mount = f"type=bind,src={report},dst=/report"
    argv = [
        "docker",
        "run",
        "--name",
        container_name,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--user",
        "10001:10001",
        "--memory",
        f"{memory_mb}m",
        "--memory-swap",
        f"{memory_mb}m",
        "--cpus",
        f"{cpus:g}",
        "--pids-limit",
        str(pids_limit),
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=64m,uid=10001,gid=10001",
        "--mount",
        work_mount,
        "--mount",
        report_mount,
        "--workdir",
        "/work",
    ]
    for item in sorted(_ALLOWED_ENV):
        argv.extend(["--env", item])
    argv.extend(
        [
            image,
            "python",
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "--junitxml=/report/junit.xml",
            "--tb=line",
            "-q",
            "/work/tests",
        ]
    )
    return argv


def require_isolated_argv(
    argv: list[str],
    *,
    workspace: Path,
    junit_dir: Path,
    repo: Path,
) -> None:
    """Raise when ``argv`` could start a broader container than the contract."""
    program = Path(argv[0]).name.lower() if argv else ""
    if program not in {"docker", "docker.exe"} or len(argv) < 2 or argv[1] != "run":
        raise IsolationRefused("the sandbox command must start with docker run")
    if "--privileged" in argv or "-v" in argv or "--env-file" in argv:
        raise IsolationRefused("the sandbox command uses a forbidden docker option")
    joined = "\n".join(argv)
    if "docker.sock" in joined or "reference_oracles" in joined:
        raise IsolationRefused("the sandbox command mounts forbidden host data")
    if "--read-only" not in argv:
        raise IsolationRefused("the sandbox command must keep the root filesystem read-only")
    if _value(argv, "--network") != "none":
        raise IsolationRefused("the sandbox command must disable networking")
    if _value(argv, "--cap-drop") != "ALL":
        raise IsolationRefused("the sandbox command must drop all capabilities")
    if _value(argv, "--security-opt") != "no-new-privileges":
        raise IsolationRefused("the sandbox command must set no-new-privileges")
    if "seccomp=unconfined" in joined:
        raise IsolationRefused("the sandbox command must keep the default seccomp profile")
    if _value(argv, "--user") != "10001:10001":
        raise IsolationRefused("the sandbox command must run as uid 10001")
    if not re.fullmatch(r"[1-9][0-9]*m", _value(argv, "--memory")):
        raise IsolationRefused("the sandbox command must set a memory limit")
    if _value(argv, "--memory") != _value(argv, "--memory-swap"):
        raise IsolationRefused("the sandbox command must not allow extra swap")
    if _cpu_value(_value(argv, "--cpus")) <= 0:
        raise IsolationRefused("the sandbox command must set a CPU limit")
    if not re.fullmatch(r"[1-9][0-9]*", _value(argv, "--pids-limit")):
        raise IsolationRefused("the sandbox command must set a process limit")
    tmpfs = _value(argv, "--tmpfs")
    if not tmpfs.startswith("/tmp:") or "uid=10001" not in tmpfs or "noexec" not in tmpfs:
        raise IsolationRefused("the sandbox command must use a noexec tmpfs for temporary files")
    if _value(argv, "--workdir") != "/work":
        raise IsolationRefused("the sandbox command must use the staged work directory")
    name = _value(argv, "--name")
    if not _CONTAINER_NAME.fullmatch(name):
        raise IsolationRefused("unexpected container name")
    if set(_values(argv, "--env")) != _ALLOWED_ENV:
        raise IsolationRefused("the sandbox command has an unexpected environment")
    _require_mounts(argv, workspace=workspace, junit_dir=junit_dir, repo=repo)
    tail = _command_tail(argv)
    if len(tail) < 4 or tail[1:4] != ["python", "-m", "pytest"]:
        raise IsolationRefused("the sandbox command must run pytest on the staged tests")
    image = tail[0]
    if image.startswith("-") or not image_name_ok(image):
        raise IsolationRefused("the sandbox image name is not usable")
    if "/work/tests" not in tail or "--junitxml=/report/junit.xml" not in tail:
        raise IsolationRefused("the sandbox command does not run the staged tests")


def _value(argv: list[str], flag: str) -> str:
    found = _values(argv, flag)
    if len(found) != 1:
        raise IsolationRefused(f"the sandbox command must set {flag} once")
    return found[0]


def _values(argv: list[str], flag: str) -> list[str]:
    return [argv[index + 1] for index, item in enumerate(argv[:-1]) if item == flag]


def _mount_source(path: Path) -> str:
    source = path.resolve().as_posix()
    if "," in source:
        raise IsolationRefused("a sandbox path must not contain a comma")
    return source


def _require_mounts(argv: list[str], *, workspace: Path, junit_dir: Path, repo: Path) -> None:
    specs = _values(argv, "--mount")
    if len(specs) != 2:
        raise IsolationRefused("the sandbox command must mount work and report only")
    parsed = [_parse_mount(spec) for spec in specs]
    by_dst = {fields.get("dst", ""): (fields, flags) for fields, flags in parsed}
    if set(by_dst) != {"/work", "/report"}:
        raise IsolationRefused("the sandbox mounts must be /work and /report")
    _check_mount(
        by_dst["/work"],
        expected=workspace,
        readonly=True,
        repo=repo,
        mismatch="the sandbox mount is not the staged workspace",
    )
    _check_mount(
        by_dst["/report"],
        expected=junit_dir,
        readonly=False,
        repo=repo,
        mismatch="the report mount is not the junit directory",
    )
    staged = workspace.resolve()
    report = junit_dir.resolve()
    if staged == report or staged in report.parents or report in staged.parents:
        raise IsolationRefused("the report mount must not overlap the staged workspace")


def _parse_mount(spec: str) -> tuple[dict[str, str], set[str]]:
    fields: dict[str, str] = {}
    flags: set[str] = set()
    for part in spec.split(","):
        if "=" in part:
            key, value = part.split("=", 1)
            fields[key] = value
        else:
            flags.add(part)
    return fields, flags


def _check_mount(
    parsed: tuple[dict[str, str], set[str]],
    *,
    expected: Path,
    readonly: bool,
    repo: Path,
    mismatch: str,
) -> None:
    fields, flags = parsed
    source = fields.get("src", "")
    parts = PurePosixPath(source).parts
    readable = "readonly" in flags
    if fields.get("type") != "bind" or readable is not readonly:
        raise IsolationRefused("a sandbox mount has the wrong mode")
    if ".env" in parts or any(part.startswith(".env") for part in parts):
        raise IsolationRefused("the sandbox command mounts forbidden host data")
    resolved = Path(source).resolve()
    repo_root = repo.resolve()
    if resolved != expected.resolve():
        raise IsolationRefused(mismatch)
    if resolved == repo_root or repo_root in resolved.parents or resolved in repo_root.parents:
        raise IsolationRefused("refusing to mount the repository into the sandbox")
    if "reference_oracles" in resolved.parts:
        raise IsolationRefused("refusing to mount private reference data")


def _cpu_value(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        return 0


def _command_tail(argv: list[str]) -> list[str]:
    skip_value = False
    for index, item in enumerate(argv[2:], start=2):
        if skip_value:
            skip_value = False
            continue
        if item in _VALUE_FLAGS:
            skip_value = True
            continue
        if item.startswith("-"):
            continue
        return argv[index:]
    raise IsolationRefused("the sandbox command must name an image")
