"""Every developer task, for Linux, macOS and Windows: `python scripts/tasks.py <task>...`

`make <task>` and `.\\make.ps1 <task>` only launch this script; CI goes through them. It runs under
`uv run --no-project --isolated`, outside `.venv`, so that `bootstrap` and `clean` can change it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK_UNITS = "governance/design-architecture/architecture/work-units"
BUILDER = "services/architecture-builder"
UNIT_TESTS = (f"{WORK_UNITS}/tests", "tests/unit", f"{BUILDER}/tests")


class TaskError(Exception):
    pass


def _environment() -> dict[str, str]:
    env = os.environ.copy()
    env.pop("VIRTUAL_ENV", None)  # the launcher's throwaway environment, not the project's
    # Windows would otherwise decode files in its locale encoding, which makes detect-secrets
    # silently skip some of them.
    env["PYTHONUTF8"] = "1"
    return env


def _uv() -> str:
    return os.environ.get("UV", "uv")


def _run(*command: str, env: dict[str, str] | None = None, cwd: Path = ROOT) -> None:
    code = subprocess.run(command, cwd=cwd, env=env or _environment(), check=False).returncode
    if code != 0:
        raise TaskError(f"`{' '.join(command)}` failed with exit code {code}")


def _tool(*command: str, env: dict[str, str] | None = None) -> None:
    """Run a command inside the project's pinned environment."""
    _run(_uv(), "run", "--no-sync", *command, env=env)


def _tests(runner: tuple[str, ...], directories: tuple[str, ...]) -> None:
    env = _environment()
    env["PYTHONPATH"] = os.pathsep.join((WORK_UNITS, ".github/scripts"))
    for directory in directories:
        _tool(*runner, "-m", "unittest", "discover", "-s", directory, env=env)


def _git_bash() -> str:
    """Git for Windows' bash: a bare `bash` there can be System32's WSL launcher."""
    git = shutil.which("git")
    for parent in Path(git).parents if git else ():
        bash = parent / "bin" / "bash.exe"
        if bash.is_file():
            return str(bash)
    raise TaskError("Git Bash not found: install Git for Windows.")


def bootstrap() -> None:
    """install the pinned toolchain from uv.lock"""
    _run(_uv(), "sync", "--frozen")


def governance() -> None:
    """the repository's governance checks and acceptance tests (what the Stop hook runs)"""
    env = _environment()
    bash = "bash"
    if sys.platform == "win32":
        bash = _git_bash()
        # check.sh and the acceptance tests call `bash` and `python3` by name.
        python_bin = subprocess.run(
            [_uv(), "python", "dir", "--bin"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        ).stdout.strip()
        env["PATH"] = os.pathsep.join((str(Path(bash).parent), python_bin, env["PATH"]))
    _run(bash, "scripts/check.sh", env=env)


def unit() -> None:
    """unit tests of the check scripts and the work-units model"""
    _tests(("python",), UNIT_TESTS)


def test() -> None:
    """everything that runs tests"""
    governance()
    unit()


def cov() -> None:
    """tests with branch coverage; fails below the floor in pyproject.toml"""
    _tool("coverage", "erase")
    env = _environment()
    if sys.platform == "win32":
        env["PATH"] = os.pathsep.join((str(Path(_git_bash()).parent), env["PATH"]))
    env["PYTHONPATH"] = os.pathsep.join((WORK_UNITS, ".github/scripts"))
    for directory in (*UNIT_TESTS, "tests/acceptance"):
        _tool("coverage", "run", "-a", "-m", "unittest", "discover", "-s", directory, env=env)
    _tool("coverage", "report")


def lint() -> None:
    """lint, format check, strict types"""
    _tool("ruff", "check", ".")
    _tool("ruff", "format", "--check", ".")
    _tool("mypy")


def fmt() -> None:
    """apply formatting and safe lint fixes"""
    _tool("ruff", "format", ".")
    _tool("ruff", "check", ".", "--fix")


def security() -> None:
    """static analysis, secret scan, dependency audit"""
    _tool(
        "bandit",
        "-q",
        "-r",
        ".github/scripts",
        f"{WORK_UNITS}/workunits",
        f"{BUILDER}/architecture_builder",
        "-ll",
    )
    listing = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
    ).stdout
    files = [name for name in listing.decode("utf-8").split("\0") if name]
    # In batches: Windows limits the length of a command line.
    failure = None
    for start in range(0, len(files), 100):
        batch = files[start : start + 100]
        try:
            _tool("detect-secrets-hook", "--baseline", ".secrets.baseline", *batch)
        except TaskError as error:  # keep going, so that one run reports every finding
            failure = error
    if failure:
        raise failure
    _tool("python", "scripts/pip-audit-locked.py")


def check() -> None:
    """everything the pull-request gate runs"""
    for task in (lint, cov, security, governance):
        task()


def scan() -> None:
    """the repository scanning itself, failing below MIN_LEVEL"""
    scanner = os.environ.get("SCANNER", "")
    if not scanner or not Path(scanner).is_dir():
        raise TaskError(
            "set SCANNER=/path/to/agentic-readiness/scanner (see docs/agentic-readiness.md)"
        )
    # Enforced level. Raise to 5 once the org plan allows branch rules (docs/agentic-readiness.md).
    level = os.environ.get("MIN_LEVEL", "4")
    _run(
        *(_uv(), "run", "python", "-m", "agent_readiness", str(ROOT), "--min-level", level),
        cwd=Path(scanner),
    )


def clean() -> None:
    """remove the environment and caches"""
    for name in (".venv", ".mypy_cache", ".ruff_cache"):
        if (ROOT / name).exists():
            shutil.rmtree(ROOT / name)
    (ROOT / ".coverage").unlink(missing_ok=True)


TASKS: dict[str, Callable[[], None]] = {
    task.__name__: task
    for task in (bootstrap, governance, test, unit, cov, lint, fmt, security, check, scan, clean)
}


def main(arguments: list[str]) -> int:
    if arguments == ["--list"]:
        print("\n".join(TASKS))
        return 0
    names = arguments or ["check"]
    unknown = [name for name in names if name not in TASKS]
    if unknown:
        print(f"Unknown task {', '.join(unknown)}. Tasks:", file=sys.stderr)
        for name, task in TASKS.items():
            print(f"  {name:<11} {task.__doc__}", file=sys.stderr)
        return 2
    try:
        for name in names:
            TASKS[name]()
    except (TaskError, subprocess.CalledProcessError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
