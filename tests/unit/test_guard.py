"""Unit tests for .github/scripts/guard.py: the detective control that audits main."""

from __future__ import annotations

import datetime as dt
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[2] / ".github" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import guard  # noqa: E402

NOW = dt.datetime(2026, 12, 21, tzinfo=dt.UTC)
SHA = "a" * 40
BASE = "e" * 40


def signed(sha: str) -> dict[str, Any]:
    return {"sha": sha, "commit": {"verification": {"verified": True, "reason": "valid"}}}


def pr(
    number: int = 1, author: str = "dev", merged: bool = True, base: str = "main"
) -> dict[str, Any]:
    return {
        "number": number,
        "merged_at": "2026-12-19T00:00:00Z" if merged else None,
        "base": {"ref": base},
        "user": {"login": author},
        "head": {"sha": "b" * 40},
    }


def review(user: str, state: str = "APPROVED") -> dict[str, Any]:
    return {"user": {"login": user}, "state": state}


def table() -> dict[str, Any]:
    return {
        "repos/o/r/commits/" + SHA + "/pulls": [pr()],
        "repos/o/r/commits/" + SHA: signed(SHA),
        "repos/o/r/pulls/1/reviews": [review("reviewer")],
        "repos/o/r/commits/" + "b" * 40 + "/check-runs": {
            "check_runs": [{"status": "completed", "conclusion": "success", "completed_at": "t1"}]
        },
    }


def fake_api(answers: dict[str, Any]) -> guard.Api:
    def api(endpoint: str) -> Any:
        for prefix, value in answers.items():
            if endpoint.startswith(prefix):
                return value
        raise AssertionError(f"unexpected endpoint {endpoint}")

    return api


def audit(answers: dict[str, Any], **kw: Any) -> list[guard.Violation]:
    return guard.audit("o/r", "main", api=fake_api(answers), now=NOW, **kw)[0]


class Approvals(unittest.TestCase):
    def test_author_never_counts(self) -> None:
        self.assertEqual(guard.approvals([review("dev")], "dev"), 0)

    def test_latest_decision_per_reviewer_wins(self) -> None:
        reviews = [review("a"), review("a", "CHANGES_REQUESTED"), review("b")]
        self.assertEqual(guard.approvals(reviews, "dev"), 1)

    def test_comments_do_not_override(self) -> None:
        self.assertEqual(guard.approvals([review("a"), review("a", "COMMENTED")], "dev"), 1)


class Checks(unittest.TestCase):
    def test_requires_a_completed_run_and_takes_the_latest(self) -> None:
        runs: dict[str, Any] = {
            "repos/o/r/commits/" + SHA + "/check-runs": {
                "check_runs": [
                    {"status": "completed", "conclusion": "failure", "completed_at": "t1"},
                    {"status": "completed", "conclusion": "success", "completed_at": "t2"},
                ]
            }
        }
        self.assertTrue(guard.check_succeeded("o/r", SHA, "Required checks", fake_api(runs)))

    def test_missing_or_unfinished_run_is_not_a_success(self) -> None:
        cases: list[dict[str, Any]] = [
            {"check_runs": []},
            {"check_runs": [{"status": "in_progress"}]},
        ]
        for runs in cases:
            self.assertFalse(
                guard.check_succeeded("o/r", SHA, "x", fake_api({"repos/o/r/commits/": runs}))
            )


class Audit(unittest.TestCase):
    def test_clean_push_passes(self) -> None:
        self.assertEqual(audit(table(), after=SHA), [])

    def test_direct_push(self) -> None:
        answers: dict[str, Any] = table() | {"repos/o/r/commits/" + SHA + "/pulls": []}
        self.assertEqual([v.control for v in audit(answers, after=SHA)], ["pr-only"])

    def test_unmerged_or_other_branch_pull_request(self) -> None:
        for prs in ([pr(merged=False)], [pr(base="dev")]):
            answers: dict[str, Any] = table() | {"repos/o/r/commits/" + SHA + "/pulls": prs}
            self.assertEqual([v.control for v in audit(answers, after=SHA)], ["pr-only"])

    def test_unsigned_commit(self) -> None:
        unsigned = {
            "sha": SHA,
            "commit": {"verification": {"verified": False, "reason": "unsigned"}},
        }
        answers = table() | {"repos/o/r/commits/" + SHA: unsigned}
        self.assertEqual([v.control for v in audit(answers, after=SHA)], ["signed-commits"])

    def test_self_approval_and_failed_check(self) -> None:
        answers = table() | {
            "repos/o/r/pulls/1/reviews": [review("dev")],
            "repos/o/r/commits/" + "b" * 40 + "/check-runs": {"check_runs": []},
        }
        self.assertEqual(
            sorted(v.control for v in audit(answers, after=SHA)), ["required-checks", "review"]
        )

    def test_force_push_is_detected_from_the_compare(self) -> None:
        before = "c" * 40
        answers = table() | {
            f"repos/o/r/compare/{before}...{SHA}": {"status": "diverged", "commits": []}
        }
        violations, _ = guard.audit(
            "o/r", "main", api=fake_api(answers), before=before, after=SHA, now=NOW
        )
        self.assertEqual([v.control for v in violations], ["no-force-push"])

    def test_baseline_skips_accepted_history(self) -> None:
        answers: dict[str, Any] = {"repos/o/r/commits?sha=main": [signed(SHA), signed("d" * 40)]}
        answers[f"repos/o/r/compare/{BASE}...main"] = {
            "status": "ahead",
            "total_commits": 1,
            "commits": [signed(SHA)],
        }
        answers |= table()
        violations, audited = guard.audit(
            "o/r", "main", api=fake_api(answers), since_days=7, baseline=BASE, now=NOW
        )
        self.assertEqual((violations, audited), ([], 1))

    def test_baseline_not_an_ancestor_is_a_rewrite_and_stops(self) -> None:
        answers = {
            "repos/o/r/commits?sha=main": [signed(SHA)],
            f"repos/o/r/compare/{BASE}...main": {"status": "diverged", "commits": []},
        }
        violations, audited = guard.audit(
            "o/r", "main", api=fake_api(answers), since_days=7, baseline=BASE, now=NOW
        )
        self.assertEqual(([v.control for v in violations], audited), (["no-force-push"], 0))

    def test_oversized_comparison_fails_closed(self) -> None:
        answers = {
            "repos/o/r/commits?sha=main": [signed(SHA)],
            f"repos/o/r/compare/{BASE}...main": {
                "status": "ahead",
                "total_commits": 500,
                "commits": [],
            },
        }
        with self.assertRaises(RuntimeError):
            guard.audit("o/r", "main", api=fake_api(answers), since_days=7, baseline=BASE, now=NOW)

    def test_non_sha_arguments_are_rejected(self) -> None:
        bad: list[dict[str, Any]] = [{"after": "main"}, {"before": "x"}, {"baseline": "abc"}]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                guard.audit("o/r", "main", api=fake_api({}), now=NOW, since_days=1, **kw)

    def test_no_range_is_a_value_error(self) -> None:
        with self.assertRaises(ValueError):
            guard.audit("o/r", "main", api=fake_api({}), now=NOW)


class GhApi(unittest.TestCase):
    def test_returns_parsed_json(self) -> None:
        proc = mock.Mock(returncode=0, stdout='{"a": 1}', stderr="")
        with mock.patch.object(subprocess, "run", return_value=proc):
            self.assertEqual(guard.gh_api("repos/o/r"), {"a": 1})

    def test_empty_output_is_none_and_failure_raises(self) -> None:
        ok = mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(subprocess, "run", return_value=ok):
            self.assertIsNone(guard.gh_api("x"))
        bad = mock.Mock(returncode=1, stdout="", stderr="boom")
        with (
            mock.patch.object(subprocess, "run", return_value=bad),
            self.assertRaises(RuntimeError),
        ):
            guard.gh_api("x")


class Main(unittest.TestCase):
    def run_main(self, argv: list[str], env: dict[str, str] | None = None) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        merged = {"GITHUB_ACTIONS": ""} | (env or {})
        with (
            mock.patch.dict("os.environ", merged),
            mock.patch.object(sys, "stdout", out),
            mock.patch.object(sys, "stderr", err),
        ):
            code = guard.main(argv)
        return code, out.getvalue() + err.getvalue()

    def test_exit_codes(self) -> None:
        violation = ([guard.Violation("pr-only", SHA, "x")], 1)
        with mock.patch.object(guard, "audit", return_value=violation):
            code, text = self.run_main(["--repo", "o/r", "--after", SHA])
        self.assertEqual(code, 1)
        self.assertIn("VIOLATION", text)
        with mock.patch.object(guard, "audit", return_value=([], 3)):
            self.assertEqual(
                self.run_main(["--repo", "o/r", "--after", SHA, "--baseline", BASE])[0], 0
            )
        with mock.patch.object(guard, "audit", side_effect=RuntimeError("no access")):
            self.assertEqual(self.run_main(["--repo", "o/r", "--after", SHA])[0], 2)
        self.assertEqual(self.run_main(["--after", SHA])[0], 2)

    def test_actions_annotations_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            summary = Path(td) / "summary.md"
            env = {"GITHUB_ACTIONS": "true", "GITHUB_STEP_SUMMARY": str(summary)}
            found = ([guard.Violation("review", SHA, "no approval")], 1)
            with mock.patch.object(guard, "audit", return_value=found):
                code, text = self.run_main(["--repo", "o/r", "--after", SHA], env=env)
            self.assertEqual(code, 1)
            self.assertIn("::error::", text)
            self.assertIn("no approval", summary.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
