"""The guard (detective control) and the plan-limit exception that depends on it."""

import datetime as dt
import json
import os
import unittest
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock

from agent_readiness import exceptions, guard
from agent_readiness.context import Context
from agent_readiness.runner import run
from tests.test_cli_and_github import fake_gh, make_repo

NOW = dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc)
SHA = "a" * 40
PLAN_403 = (403, {"message": "Upgrade to GitHub Pro or make this repository public to enable this feature."})


def signed(sha: str) -> dict[str, Any]:
    return {"sha": sha, "commit": {"verification": {"verified": True, "reason": "valid"}}}


def fake_api(table: dict[str, Any]) -> guard.Api:
    def api(endpoint: str) -> Any:
        for prefix, value in table.items():
            if endpoint.startswith(prefix):
                return value
        raise AssertionError(f"unexpected endpoint {endpoint}")

    return api


def pr(number: int = 1, author: str = "dev", merged: bool = True, base: str = "main") -> dict[str, Any]:
    return {
        "number": number,
        "merged_at": "2026-12-19T00:00:00Z" if merged else None,
        "base": {"ref": base},
        "user": {"login": author},
        "head": {"sha": "b" * 40},
    }


def approved(user: str) -> dict[str, Any]:
    return {"user": {"login": user}, "state": "APPROVED"}


def green() -> dict[str, Any]:
    return {"check_runs": [{"status": "completed", "conclusion": "success", "completed_at": "2026-12-19T01:00:00Z"}]}


def healthy_table() -> dict[str, Any]:
    return {
        "repos/o/r/commits/" + SHA + "/pulls": [pr()],
        "repos/o/r/commits/" + SHA: signed(SHA),
        "repos/o/r/pulls/1/reviews": [approved("reviewer")],
        "repos/o/r/commits/" + "b" * 40 + "/check-runs": green(),
    }


class Approvals(unittest.TestCase):
    def test_author_never_counts(self) -> None:
        self.assertEqual(guard.approvals([approved("dev")], "dev"), 0)

    def test_latest_decision_per_reviewer_wins(self) -> None:
        reviews = [approved("a"), {"user": {"login": "a"}, "state": "CHANGES_REQUESTED"}, approved("b")]
        self.assertEqual(guard.approvals(reviews, "dev"), 1)

    def test_comments_do_not_override(self) -> None:
        self.assertEqual(guard.approvals([approved("a"), {"user": {"login": "a"}, "state": "COMMENTED"}], "dev"), 1)


class Guard(unittest.TestCase):
    def audit(self, table: dict[str, Any], **kw: Any) -> list[guard.Violation]:
        return guard.audit("o/r", "main", api=fake_api(table), after=SHA, now=NOW, **kw)[0]

    def test_clean_push_passes(self) -> None:
        self.assertEqual(self.audit(healthy_table()), [])

    def test_direct_push_without_a_pull_request(self) -> None:
        table: dict[str, Any] = healthy_table() | {"repos/o/r/commits/" + SHA + "/pulls": []}
        self.assertEqual([v.control for v in self.audit(table)], ["pr-only"])

    def test_pull_request_not_merged_or_into_another_branch(self) -> None:
        for prs in ([pr(merged=False)], [pr(base="dev")]):
            with self.subTest(prs=prs):
                table = healthy_table() | {"repos/o/r/commits/" + SHA + "/pulls": prs}
                self.assertEqual([v.control for v in self.audit(table)], ["pr-only"])

    def test_unsigned_commit(self) -> None:
        unsigned = {"sha": SHA, "commit": {"verification": {"verified": False, "reason": "unsigned"}}}
        table = healthy_table() | {"repos/o/r/commits/" + SHA: unsigned}
        self.assertEqual([v.control for v in self.audit(table)], ["signed-commits"])

    def test_self_approved_pull_request(self) -> None:
        table = healthy_table() | {"repos/o/r/pulls/1/reviews": [approved("dev")]}
        self.assertEqual([v.control for v in self.audit(table)], ["review"])

    def test_required_check_missing_or_failed(self) -> None:
        cases: list[dict[str, Any]] = [
            {"check_runs": []},
            {"check_runs": [{"status": "completed", "conclusion": "failure", "completed_at": "x"}]},
        ]
        for runs in cases:
            with self.subTest(runs=runs):
                table = healthy_table() | {"repos/o/r/commits/" + "b" * 40 + "/check-runs": runs}
                self.assertEqual([v.control for v in self.audit(table)], ["required-checks"])

    def test_a_later_green_rerun_after_a_failure_counts(self) -> None:
        runs = {
            "check_runs": [
                {"status": "completed", "conclusion": "failure", "completed_at": "2026-12-19T00:00:00Z"},
                {"status": "completed", "conclusion": "success", "completed_at": "2026-12-19T02:00:00Z"},
            ]
        }
        table = healthy_table() | {"repos/o/r/commits/" + "b" * 40 + "/check-runs": runs}
        self.assertEqual(self.audit(table), [])

    def test_force_push_is_detected_from_the_compare(self) -> None:
        before = "c" * 40
        table = healthy_table() | {f"repos/o/r/compare/{before}...{SHA}": {"status": "diverged", "commits": []}}
        violations, _ = guard.audit("o/r", "main", api=fake_api(table), before=before, after=SHA, now=NOW)
        self.assertEqual([v.control for v in violations], ["no-force-push"])

    def test_pull_request_verdict_is_computed_once_per_pull_request(self) -> None:
        calls: list[str] = []
        base = fake_api(
            healthy_table() | {"repos/o/r/commits/" + "d" * 40 + "/pulls": [pr()], "repos/o/r/commits/" + "d" * 40: signed("d" * 40)}
        )

        def api(endpoint: str) -> Any:
            calls.append(endpoint)
            return base(endpoint)

        cmp = {"status": "ahead", "commits": [signed(SHA), signed("d" * 40)]}
        guard.audit("o/r", "main", api=lambda e: cmp if "/compare/" in e else api(e), before="c" * 40, after=SHA, now=NOW)
        self.assertEqual(sum("/pulls/1/reviews" in c for c in calls), 1)

    BASE = "e" * 40

    def _since(self, compare: dict[str, Any], extra: dict[str, Any] | None = None) -> tuple[list[guard.Violation], int]:
        table = healthy_table() | {f"repos/o/r/compare/{self.BASE}...main": compare} | (extra or {})
        listing = {"repos/o/r/commits?sha=main": [signed(SHA), signed("d" * 40)]}
        return guard.audit("o/r", "main", api=fake_api(listing | table), since_days=7, baseline=self.BASE, now=NOW)

    def test_baseline_skips_accepted_history_and_audits_what_came_after(self) -> None:
        # the accepted commit has NO api entry: touching it would raise, so a pass proves it was never queried
        compare = {"status": "ahead", "total_commits": 1, "commits": [signed(SHA)]}
        violations, audited = self._since(compare)
        self.assertEqual((violations, audited), ([], 1))

    def test_baseline_still_catches_violations_after_it(self) -> None:
        compare = {"status": "ahead", "total_commits": 1, "commits": [signed(SHA)]}
        violations, _ = self._since(compare, {"repos/o/r/commits/" + SHA + "/pulls": []})
        self.assertEqual([v.control for v in violations], ["pr-only"])

    def test_a_baseline_that_is_not_an_ancestor_is_a_rewrite(self) -> None:
        violations, _ = self._since({"status": "diverged", "commits": []})
        self.assertIn("no-force-push", [v.control for v in violations])

    def test_a_comparison_too_large_to_audit_fails_closed(self) -> None:
        with self.assertRaises(RuntimeError):
            self._since({"status": "ahead", "total_commits": 500, "commits": [signed(SHA)]})

    def test_non_sha_arguments_are_rejected(self) -> None:
        bad: list[dict[str, Any]] = [{"after": "main"}, {"before": "x; rm -rf /"}, {"baseline": "abc123"}]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                guard.audit("o/r", "main", api=fake_api({}), now=NOW, since_days=1, **kw)

    def test_api_failure_is_an_error_not_a_pass(self) -> None:
        def boom(_: str) -> Any:
            raise RuntimeError("gh api failed")

        with mock.patch.object(guard, "gh_api", boom), self.assertRaises(RuntimeError):
            guard.audit("o/r", "main", after=SHA, now=NOW)

    def test_main_exit_codes(self) -> None:
        import contextlib
        import io

        def call(argv: list[str]) -> int:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return guard.main(argv)

        with mock.patch.object(guard, "audit", return_value=([guard.Violation("pr-only", SHA, "x")], 1)):
            self.assertEqual(call(["--repo", "o/r", "--after", SHA]), 1)
        with mock.patch.object(guard, "audit", return_value=([], 3)):
            self.assertEqual(call(["--repo", "o/r", "--after", SHA]), 0)
        with mock.patch.object(guard, "audit", side_effect=RuntimeError("no access")):
            self.assertEqual(call(["--repo", "o/r", "--after", SHA]), 2)
        self.assertEqual(call(["--after", SHA]), 2)


GUARD_WF = (
    "name: Guard main\non:\n  push:\n    branches: [main]\npermissions:\n  contents: read\n  pull-requests: read\n  checks: read\n"
    "jobs:\n  guard:\n    runs-on: ubuntu-latest\n    steps:\n      - run: python3 -m agent_readiness.guard --repo x --after y\n"
)


def declaration(**over: Any) -> str:
    decl = {
        "owner": "Jane Doe",
        "reason": "GitHub Free refuses rulesets",
        "expires": "2027-03-01",
        "guard_workflow": ".github/workflows/guard-main.yml",
    } | over
    return json.dumps({"exceptions": {"github-plan-limit": decl}})


class PlanLimitException(unittest.TestCase):
    def scan(self, files: dict[str, str], answers: dict[str, tuple[int, Any]]) -> dict[str, dict[str, Any]]:
        _, env = fake_gh(answers)
        with mock.patch.dict(os.environ, env), mock.patch("agent_readiness.exceptions.dt") as fake_dt:
            fake_dt.date = dt.date
            fake_dt.datetime = dt.datetime
            report = run(make_repo(files), use_github=True)
        self.report = report
        return {c["id"]: c for c in report["checks"]}

    API_OK: ClassVar[dict[str, tuple[int, Any]]] = {
        "repos/acme/widget": (200, {"default_branch": "main"}),
        "repos/acme/widget/rules/branches/main": PLAN_403,
        "repos/acme/widget/actions/workflows/guard-main.yml/runs?branch=main&status=completed&per_page=1": (
            200,
            {"workflow_runs": [{"conclusion": "success", "updated_at": "2026-12-19T00:00:00Z"}]},
        ),
    }
    CI = "name: CI\non: pull_request\npermissions:\n  contents: read\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: pytest -q\n      - run: ruff check .\n"
    FILES: ClassVar[dict[str, str]] = {
        ".agent-readiness.json": declaration(),
        ".github/workflows/guard-main.yml": GUARD_WF,
        ".github/workflows/ci.yml": CI,
        "test_a.py": "def test(): pass",
        "README.md": "x",
    }

    def statuses(self, checks: dict[str, dict[str, Any]]) -> dict[str, str]:
        return {k: checks[k]["status"] for k in exceptions.COVERS}

    def test_without_a_declaration_nothing_changes(self) -> None:
        files = {k: v for k, v in self.FILES.items() if k != ".agent-readiness.json"}
        checks = self.scan(files, self.API_OK)
        self.assertTrue(all(v == "inconclusive" for v in self.statuses(checks).values()), self.statuses(checks))

    def test_verified_exception_turns_inconclusive_into_pass_and_says_so(self) -> None:
        with mock.patch("agent_readiness.runner.dt") as rd:
            rd.datetime.now.return_value = NOW
            rd.timezone = dt.timezone
            checks = self.scan(self.FILES, self.API_OK)
        self.assertTrue(all(v == "pass" for v in self.statuses(checks).values()), self.statuses(checks))
        self.assertEqual(checks["ci-pr-only"]["source"], "exception")
        self.assertIn("Plan-limit exception", checks["ci-pr-only"]["evidence"])
        self.assertTrue(self.report["exceptions"][0]["active"])

    def test_readable_rules_ignore_the_exception(self) -> None:
        answers = self.API_OK | {"repos/acme/widget/rules/branches/main": (200, [{"type": "pull_request"}])}
        checks = self.scan(self.FILES, answers)
        self.assertEqual(checks["ci-pr-only"]["source"], "check")
        self.assertFalse(self.report["exceptions"][0]["active"])

    def test_a_non_plan_403_does_not_activate_it(self) -> None:
        answers = self.API_OK | {"repos/acme/widget/rules/branches/main": (403, {"message": "Resource not accessible by integration"})}
        self.scan(self.FILES, answers)
        self.assertFalse(self.report["exceptions"][0]["active"])

    def test_each_precondition_is_required(self) -> None:
        c = Context(make_repo(self.FILES), use_github=False)
        exc = exceptions.PlanLimitException("Jane", "r", dt.date(2027, 3, 1), ".github/workflows/guard-main.yml")
        with (
            mock.patch.object(Context, "rules_plan_limited", True),
            mock.patch.object(Context, "latest_run", return_value=("success", "t")),
        ):
            self.assertTrue(exceptions.verify(c, exc, NOW).active)
            late = dt.datetime(2027, 4, 1, tzinfo=dt.timezone.utc)
            self.assertIn("expired", exceptions.verify(c, exc, late).detail)
            far = exceptions.PlanLimitException("Jane", "r", dt.date(2028, 1, 1), exc.guard_workflow)
            self.assertIn("days away", exceptions.verify(c, far, NOW).detail)
            missing = exceptions.PlanLimitException("Jane", "r", exc.expires, ".github/workflows/nope.yml")
            self.assertIn("not tracked", exceptions.verify(c, missing, NOW).detail)
        with (
            mock.patch.object(Context, "rules_plan_limited", True),
            mock.patch.object(Context, "latest_run", return_value=("failure", "t")),
        ):
            self.assertIn("unresolved", exceptions.verify(c, exc, NOW).detail)
        with mock.patch.object(Context, "rules_plan_limited", True), mock.patch.object(Context, "latest_run", return_value=(None, None)):
            self.assertIn("no completed run", exceptions.verify(c, exc, NOW).detail)

    def test_a_guard_that_cannot_fail_is_rejected(self) -> None:
        for bad in (
            GUARD_WF + "      - run: exit 0\n    continue-on-error: true\n",
            GUARD_WF.replace("python3 -m agent_readiness.guard --repo x --after y", "python3 -m agent_readiness.guard || true"),
        ):
            with self.subTest(bad=bad[-60:]):
                c = Context(make_repo({".github/workflows/guard-main.yml": bad}), use_github=False)
                exc = exceptions.PlanLimitException("Jane", "r", dt.date(2027, 3, 1), ".github/workflows/guard-main.yml")
                with (
                    mock.patch.object(Context, "rules_plan_limited", True),
                    mock.patch.object(Context, "latest_run", return_value=("success", "t")),
                ):
                    self.assertIn("fail silently", exceptions.verify(c, exc, NOW).detail)

    def test_a_workflow_not_triggered_on_main_or_not_running_the_guard_is_rejected(self) -> None:
        exc = exceptions.PlanLimitException("Jane", "r", dt.date(2027, 3, 1), ".github/workflows/guard-main.yml")
        for text, needle in (
            (GUARD_WF.replace("branches: [main]", "branches: [dev]"), "does not run on push"),
            (GUARD_WF.replace("python3 -m agent_readiness.guard --repo x --after y", "echo hi"), "does not run the guard"),
            (GUARD_WF.replace("push:", "pull_request:"), "does not run on push"),
        ):
            with self.subTest(needle=needle):
                c = Context(make_repo({".github/workflows/guard-main.yml": text}), use_github=False)
                with (
                    mock.patch.object(Context, "rules_plan_limited", True),
                    mock.patch.object(Context, "latest_run", return_value=("success", "t")),
                ):
                    self.assertIn(needle, exceptions.verify(c, exc, NOW).detail)

    def test_malformed_declarations_warn_and_are_ignored(self) -> None:
        for decl in (
            declaration(owner=""),
            declaration(expires="soon"),
            declaration(reason=" "),
            json.dumps({"exceptions": {"github-plan-limit": "yes"}}),
        ):
            with self.subTest(decl=decl[:60]):
                c = Context(make_repo({".agent-readiness.json": decl}), use_github=False)
                exc, warns = exceptions.load(c)
                self.assertIsNone(exc)
                self.assertTrue(warns)

    def test_push_trigger_parsing(self) -> None:
        self.assertTrue(exceptions._pushes_on("on:\n  push:\n    branches:\n      - main\n", "main"))
        self.assertTrue(exceptions._pushes_on("on:\n  push:\n    branches: ['main', 'dev']\n", "main"))
        self.assertFalse(exceptions._pushes_on("on:\n  push:\n    branches: [mainline]\n", "main"))
        self.assertFalse(exceptions._pushes_on("on:\n  pull_request:\n    branches: [main]\n", "main"))
        self.assertFalse(Path(".").exists() and exceptions._pushes_on("", "main"))


if __name__ == "__main__":
    unittest.main()
