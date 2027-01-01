"""Repository-level acceptance tests for j.a.r.v.i.s development setup.

These tests verify the behavioral contracts required for safe, autonomous
development sessions (local, cloud, and CI):
- Every deterministic governance check passes on the repository.
- The Claude Code Stop hook obeys the exit-code-2, non-empty-stdout,
  cloud-only guard, and 3-attempt loop-cap contract.
- Repo-level .claude/settings.json protects secrets, destructive git/merge
  actions, and check/hook files without weakening personal sandbox settings.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _run(
    cmd: list[str],
    cwd: Path,
    env: dict[str, str] | None = None,
    stdin: str = "",
) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    # On Windows a bare `bash` finds System32's WSL launcher before PATH: resolve it on PATH first.
    return subprocess.run(
        [shutil.which(cmd[0]) or cmd[0], *cmd[1:]],
        cwd=str(cwd),
        env=merged,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


class TestStopHookContract(unittest.TestCase):
    """Verify .claude/hooks/stop-check.sh enforces the Claude Code Stop contract."""

    def test_skips_locally_when_not_in_cloud_session(self) -> None:
        payload = json.dumps({"session_id": "accept-local-skip", "stop_hook_active": False})
        proc = _run(
            ["bash", ".claude/hooks/stop-check.sh"],
            cwd=REPO_ROOT,
            env={"CLAUDE_CODE_REMOTE": "", "JARVIS_RUN_STOP_HOOK": "0"},
            stdin=payload,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_exits_2_on_failure_and_releases_after_cap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sandbox_repo = Path(td) / "repo"
            shutil.copytree(REPO_ROOT / ".claude", sandbox_repo / ".claude")
            (sandbox_repo / "scripts").mkdir(parents=True, exist_ok=True)
            # Plant a fast, deterministic failing check.sh whose stderr contains
            # "no such file" to also test the non-empty stdout guardrail.
            fake_check = sandbox_repo / "scripts" / "check.sh"
            fake_check.write_text(
                "#!/usr/bin/env bash\necho 'fixture: no such file' >&2\nexit 1\n",
                encoding="utf-8",
            )
            fake_check.chmod(0o755)

            sid = f"accept-cap-{os.getpid()}"
            payload = json.dumps({"session_id": sid, "stop_hook_active": False})
            env = {
                "CLAUDE_CODE_REMOTE": "true",
                "JARVIS_STOP_HOOK_MAX_ATTEMPTS": "3",
            }

            try:
                for attempt in (1, 2, 3):
                    proc = _run(
                        ["bash", ".claude/hooks/stop-check.sh"],
                        cwd=sandbox_repo,
                        env=env,
                        stdin=payload,
                    )
                    self.assertEqual(
                        proc.returncode,
                        2,
                        f"attempt {attempt} must exit 2 to keep Claude working, got {proc.returncode}",
                    )
                    self.assertTrue(
                        proc.stdout.strip(),
                        f"attempt {attempt} must emit non-empty stdout to avoid false missing-hook detection",
                    )
                    self.assertIn("scripts/check.sh failed", proc.stderr)

                # 4th consecutive failure hits the 3-attempt cap and exits 0
                proc_cap = _run(
                    ["bash", ".claude/hooks/stop-check.sh"],
                    cwd=sandbox_repo,
                    env=env,
                    stdin=payload,
                )
                self.assertEqual(proc_cap.returncode, 0, proc_cap.stderr)
                self.assertIn("reached 3 consecutive failures", proc_cap.stderr)
            finally:
                Path(f"/tmp/jarvis-stop-hook-{sid}.count").unlink(missing_ok=True)

    def test_exits_0_when_checks_pass_in_cloud(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sandbox_repo = Path(td) / "repo"
            shutil.copytree(REPO_ROOT / ".claude", sandbox_repo / ".claude")
            (sandbox_repo / "scripts").mkdir(parents=True, exist_ok=True)
            fake_check = sandbox_repo / "scripts" / "check.sh"
            fake_check.write_text(
                "#!/usr/bin/env bash\necho 'ALL PASSED'\nexit 0\n", encoding="utf-8"
            )
            fake_check.chmod(0o755)

            sid = f"accept-pass-{os.getpid()}"
            payload = json.dumps({"session_id": sid, "stop_hook_active": False})
            proc = _run(
                ["bash", ".claude/hooks/stop-check.sh"],
                cwd=sandbox_repo,
                env={"CLAUDE_CODE_REMOTE": "true"},
                stdin=payload,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)


class TestRepoGuardrails(unittest.TestCase):
    """Verify repo-level permissions, CODEOWNERS, and REVIEW.md contracts."""

    def test_claude_settings_enforces_irreversible_deny_rules(self) -> None:
        settings = json.loads((REPO_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        deny = set(settings.get("permissions", {}).get("deny", []))
        for required in (
            "Read(/.env)",
            "Read(.env)",
            "Bash(git * --hard*)",
            "Bash(git push --force*)",
            "Bash(git push * --force*)",
            "Bash(git push -f)",
            "Bash(git push * -f)",
            "Bash(gh pr merge *)",
            "Edit(/.claude/hooks/**)",
            "Write(/.claude/hooks/**)",
            "Edit(/.claude/settings*.json)",
            "Write(/.claude/settings*.json)",
            "Edit(/scripts/check.sh)",
            "Write(/scripts/check.sh)",
            "Edit(/scripts/cloud-setup.sh)",
            "Write(/scripts/cloud-setup.sh)",
            "Edit(/.github/scripts/**)",
            "Write(/.github/scripts/**)",
            "Edit(/.github/workflows/**)",
            "Write(/.github/workflows/**)",
            "Edit(/REVIEW.md)",
            "Write(/REVIEW.md)",
            "Edit(/.github/CODEOWNERS)",
            "Write(/.github/CODEOWNERS)",
        ):
            self.assertIn(required, deny, f"Missing deny rule: {required}")
        self.assertNotIn("sandbox", settings)
        self.assertFalse(settings.get("permissions", {}).get("ask"))

        stop_hooks = settings.get("hooks", {}).get("Stop", [])
        commands = [h.get("command", "") for entry in stop_hooks for h in entry.get("hooks", [])]
        self.assertTrue(
            any("CLAUDE_PROJECT_DIR" in c and "stop-check.sh" in c for c in commands),
            f"Stop hook must resolve via CLAUDE_PROJECT_DIR, found: {commands}",
        )

    def test_codeowners_protects_acceptance_tests_and_checks(self) -> None:
        codeowners = (REPO_ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
        for path_rule in (
            "/.github/",
            "/.claude/",
            "/scripts/check.sh",
            "/scripts/cloud-setup.sh",
            "/tests/acceptance/",
            "/REVIEW.md",
            "/governance/design-architecture/",
        ):
            self.assertIn(path_rule, codeowners, f"CODEOWNERS must protect {path_rule}")

    def test_review_md_caps_nits_and_rounds(self) -> None:
        review = (REPO_ROOT / "REVIEW.md").read_text(encoding="utf-8")
        self.assertIn("5", review)
        self.assertIn("3", review)
        self.assertIn("file:line", review)


if __name__ == "__main__":
    unittest.main()
