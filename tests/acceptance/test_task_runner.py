"""Acceptance tests: one task runner for every OS; `make` and `make.ps1` only launch it."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
TASKS = [
    "bootstrap",
    "governance",
    "test",
    "unit",
    "cov",
    "lint",
    "fmt",
    "security",
    "check",
    "scan",
    "clean",
]


def _runner(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/tasks.py", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


class TestTaskRunner(unittest.TestCase):
    def test_lists_every_task(self) -> None:
        proc = _runner("--list")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(sorted(proc.stdout.split()), sorted(TASKS))

    def test_rejects_an_unknown_task_before_running_any(self) -> None:
        proc = _runner("lint", "nope")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("nope", proc.stderr)

    def test_tools_run_in_utf8_mode(self) -> None:
        # In a Windows locale encoding, detect-secrets silently skips some UTF-8 files.
        spec = importlib.util.spec_from_file_location("tasks", REPO_ROOT / "scripts" / "tasks.py")
        assert spec and spec.loader
        tasks = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tasks)
        self.assertEqual(tasks._environment()["PYTHONUTF8"], "1")

    def test_launchers_hold_no_recipe(self) -> None:
        for launcher in ("Makefile", "make.ps1"):
            text = (REPO_ROOT / launcher).read_text(encoding="utf-8")
            self.assertIn("scripts/tasks.py", text, launcher)
            self.assertNotRegex(text, r"\b(ruff|mypy|coverage|bandit|pip-audit)\b", launcher)

    def test_make_offers_every_task(self) -> None:
        makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
        declared = re.search(r"^([a-z]+(?: [a-z]+)+):$", makefile, re.MULTILINE)
        assert declared
        self.assertEqual(sorted(declared[1].split()), sorted(TASKS))


if __name__ == "__main__":
    unittest.main()
