"""Audit a protected branch for the controls branch protection would have enforced.

A compensating, detective control for repositories where rulesets are unavailable, for example private
repositories on the GitHub Free plan. It cannot block a bad push; it proves after the fact that none happened and
fails loudly when one did. Single file, standard library only, reads through the `gh` CLI: copy it into a
repository as is.

Controls (the ids are matched by the readiness scanner, do not rename them):

- pr-only           every commit reached the branch through a merged pull request
- no-force-push     the history only moved forward: the audited range descends from the previous head
- review            the pull request has at least `--min-approvals` approvals from someone other than its author
- required-checks   the named status check succeeded on the pull request head
- signed-commits    every commit carries a verified signature

Usage:
    guard.py --repo owner/name --branch main --before SHA --after SHA   # audit a push
    guard.py --repo owner/name --branch main --since-days 7             # audit a time window
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

CONTROLS = ("pr-only", "no-force-push", "review", "required-checks", "signed-commits")
ZERO_SHA = "0" * 40
# UTC built from a zero offset: importable on Python 3.10 (no datetime.UTC) and lint-clean under UP017 on 3.12+.
UTC: dt.tzinfo = dt.timezone(dt.timedelta(0))
SHA_RE = re.compile(r"[0-9a-f]{40}")

Api = Callable[[str], Any]


@dataclass(frozen=True)
class Violation:
    control: str
    sha: str
    message: str

    def __str__(self) -> str:
        return f"[{self.control}] {self.sha[:8]}: {self.message}"


def gh_api(endpoint: str) -> Any:
    """GET `endpoint` through the gh CLI and return the parsed JSON. Raises on any failure: no silent pass."""
    proc = subprocess.run(
        ["gh", "api", endpoint], capture_output=True, text=True, encoding="utf-8", check=False
    )
    if proc.returncode != 0:
        raise RuntimeError(f"gh api {endpoint} failed: {(proc.stderr or proc.stdout).strip()}")
    return json.loads(proc.stdout) if proc.stdout.strip() else None


def approvals(reviews: list[dict[str, Any]], author: str) -> int:
    """Approvals standing after the last decisive review of each reviewer. The author never counts."""
    standing: dict[str, str] = {}
    for review in reviews:  # chronological
        user = (review.get("user") or {}).get("login")
        state = review.get("state")
        if user and user != author and state in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            standing[user] = state
    return sum(1 for state in standing.values() if state == "APPROVED")


def check_succeeded(repo: str, sha: str, name: str, api: Api) -> bool:
    data = api(f"repos/{repo}/commits/{sha}/check-runs?check_name={quote(name)}&per_page=100") or {}
    runs = [r for r in data.get("check_runs", []) if r.get("status") == "completed"]
    if not runs:
        return False
    runs.sort(key=lambda r: str(r.get("completed_at") or ""))
    return bool(runs[-1].get("conclusion") == "success")


def _commits(
    repo: str,
    branch: str,
    api: Api,
    before: str | None,
    after: str | None,
    since_days: int | None,
    now: dt.datetime,
    violations: list[Violation],
) -> list[dict[str, Any]]:
    if after and before and before != ZERO_SHA:
        cmp = api(f"repos/{repo}/compare/{before}...{after}")
        status = cmp.get("status")
        if status not in ("ahead", "identical"):
            violations.append(
                Violation(
                    "no-force-push",
                    after,
                    f"history is `{status}` relative to {before[:8]}: the branch was rewritten",
                )
            )
        commits: list[dict[str, Any]] = cmp.get("commits", [])
        return commits
    if after:
        single: dict[str, Any] = api(f"repos/{repo}/commits/{after}")
        return [single]
    if since_days is not None:
        since = (now - dt.timedelta(days=since_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        listed: list[dict[str, Any]] = (
            api(f"repos/{repo}/commits?sha={branch}&since={since}&per_page=100") or []
        )
        return listed
    raise ValueError("give --after (with optional --before) or --since-days")


def _after_baseline(
    repo: str,
    branch: str,
    baseline: str,
    commits: list[dict[str, Any]],
    api: Api,
    violations: list[Violation],
) -> list[dict[str, Any]]:
    """Keep only the commits that came after `baseline`: history up to it is accepted debt, reviewed once.

    Fails closed: a baseline that is not an ancestor of the branch means history was rewritten, and a comparison
    larger than GitHub returns in one call cannot be audited completely, so it raises instead of guessing.
    """
    cmp = api(f"repos/{repo}/compare/{baseline}...{branch}")
    status = cmp.get("status")
    if status not in ("ahead", "identical"):
        violations.append(
            Violation(
                "no-force-push",
                baseline,
                f"baseline is not an ancestor of `{branch}` (`{status}`): history before it was rewritten",
            )
        )
        return []  # nothing after a rewritten baseline can be trusted as "new": report the rewrite and stop
    ahead = cmp.get("commits", [])
    if int(cmp.get("total_commits", len(ahead))) > len(ahead):
        raise RuntimeError(
            f"{cmp['total_commits']} commits since the baseline, more than one comparison returns: review and move the baseline forward"
        )
    after_baseline = {str(c["sha"]) for c in ahead}
    return [c for c in commits if str(c["sha"]) in after_baseline]


def audit(
    repo: str,
    branch: str,
    *,
    api: Api = gh_api,
    before: str | None = None,
    after: str | None = None,
    since_days: int | None = None,
    baseline: str | None = None,
    check_name: str = "Required checks",
    min_approvals: int = 1,
    now: dt.datetime | None = None,
) -> tuple[list[Violation], int]:
    """Returns (violations, commits audited)."""
    for name, value in (("before", before), ("after", after), ("baseline", baseline)):
        if value and not SHA_RE.fullmatch(value):
            raise ValueError(f"--{name} must be a full 40-character lower-case commit SHA")
    violations: list[Violation] = []
    commits = _commits(
        repo, branch, api, before, after, since_days, now or dt.datetime.now(UTC), violations
    )
    if baseline:
        commits = _after_baseline(repo, branch, baseline, commits, api, violations)
    pr_verdicts: dict[int, list[Violation]] = {}
    for commit in commits:
        sha = str(commit["sha"])
        verification = (commit.get("commit") or {}).get("verification") or {}
        if not verification.get("verified"):
            violations.append(
                Violation(
                    "signed-commits",
                    sha,
                    f"signature not verified ({verification.get('reason', 'unknown')})",
                )
            )
        prs = api(f"repos/{repo}/commits/{sha}/pulls") or []
        merged = [
            p for p in prs if p.get("merged_at") and (p.get("base") or {}).get("ref") == branch
        ]
        if not merged:
            violations.append(
                Violation("pr-only", sha, f"not part of a merged pull request into `{branch}`")
            )
            continue
        pr = merged[0]
        number = int(pr["number"])
        if number not in pr_verdicts:
            found: list[Violation] = []
            reviews = api(f"repos/{repo}/pulls/{number}/reviews?per_page=100") or []
            got = approvals(reviews, str((pr.get("user") or {}).get("login", "")))
            if got < min_approvals:
                found.append(
                    Violation(
                        "review",
                        sha,
                        f"PR #{number} has {got} independent approval(s), needs {min_approvals}",
                    )
                )
            if not check_succeeded(repo, str(pr["head"]["sha"]), check_name, api):
                found.append(
                    Violation(
                        "required-checks",
                        sha,
                        f"PR #{number}: `{check_name}` did not succeed on its head",
                    )
                )
            pr_verdicts[number] = found
        violations.extend(Violation(v.control, sha, v.message) for v in pr_verdicts[number])
    return violations, len(commits)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="guard", description="Audit a branch for the controls branch protection enforces."
    )
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--branch", default=os.environ.get("GITHUB_REF_NAME", "main"))
    ap.add_argument("--before", help="previous head (push event)")
    ap.add_argument("--after", help="new head (push event)")
    ap.add_argument("--since-days", type=int, help="audit the commits of the last N days")
    ap.add_argument(
        "--baseline",
        help="full SHA of a reviewed commit: history up to it is accepted and not audited",
    )
    ap.add_argument(
        "--check-name",
        default="Required checks",
        help="status check that must have succeeded on the PR head",
    )
    ap.add_argument("--min-approvals", type=int, default=1)
    a = ap.parse_args(argv)
    if not a.repo:
        print("error: --repo or GITHUB_REPOSITORY is required", file=sys.stderr)
        return 2
    try:
        violations, audited = audit(
            a.repo,
            a.branch,
            before=a.before,
            after=a.after,
            since_days=a.since_days,
            baseline=a.baseline,
            check_name=a.check_name,
            min_approvals=a.min_approvals,
        )
    except (RuntimeError, ValueError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    in_actions = bool(os.environ.get("GITHUB_ACTIONS"))
    for v in violations:
        print(f"::error::{v}" if in_actions else f"VIOLATION {v}", file=sys.stderr)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(
                f"### Guard `{a.branch}`\n\n{audited} commit(s) audited, {len(violations)} violation(s).\n\n"
            )
            fh.writelines(f"- {v}\n" for v in violations)
    accepted = f", history up to baseline {a.baseline[:8]} accepted" if a.baseline else ""
    print(
        f"{'FAILED' if violations else 'OK'}: {audited} commit(s) audited on {a.repo}@{a.branch}, {len(violations)} violation(s){accepted}."
    )
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
