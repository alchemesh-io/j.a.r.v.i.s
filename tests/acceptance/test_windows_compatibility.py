"""Acceptance tests: a native Windows checkout behaves like a Linux one."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _output(*cmd: str) -> str:
    return subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=True).stdout


class TestWindowsCompatibility(unittest.TestCase):
    def test_checkout_uses_lf_whatever_core_autocrlf_says(self) -> None:
        for path in ("scripts/check.sh", ".claude/hooks/stop-check.sh", "Makefile"):
            self.assertIn("eol: lf", _output("git", "check-attr", "eol", "--", path), path)

    def test_ci_runs_the_checks_on_windows(self) -> None:
        workflow = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("runs-on: windows-latest", workflow)
        self.assertIn("./make.ps1 bootstrap check", workflow)
        self.assertRegex(workflow, r"needs:\n(      - \w+\n)*      - windows\n")

    def test_plugin_integrity_passes(self) -> None:
        # Windows has no executable bit on disk: the mode recorded in git is what counts.
        script = ".github/scripts/check_plugin_integrity.py"
        proc = subprocess.run(
            [sys.executable, script], cwd=REPO_ROOT, capture_output=True, text=True, check=False
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
