"""The GitHub plan-limit exception: a declared, expiring, verified backfill for branch rules the plan refuses.

Private repositories on the GitHub Free plan cannot have rulesets or branch protection (HTTP 403), so the checks that
read them are inconclusive and cap the level. A repository may declare an exception in `.agent-readiness.json`:

    {"exceptions": {"github-plan-limit": {
        "owner": "Jane Doe", "reason": "...", "expires": "2027-06-30",
        "guard_workflow": ".github/workflows/guard-main.yml"}}}

The exception turns an *inconclusive* result into a *pass* only when ALL of these hold, each checked, none trusted:

1. GitHub itself says the rules API is unavailable because of the plan (not a token or network problem).
2. The exception names an owner and a reason, and has not expired (at most MAX_DAYS ahead, so it cannot be forever).
3. The guard workflow is tracked, runs on push to the default branch, runs the guard, and cannot fail silently.
4. Its latest completed run on the default branch succeeded.

It is detective, not preventive: it proves after the fact that no direct push, force-push, unsigned or unreviewed commit
reached the branch. It never overrides a readable rule: when the rules API answers, the real result wins.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass

from .context import Context

CONFIG = ".agent-readiness.json"
KEY = "github-plan-limit"
MAX_DAYS = 180

# check id -> guard controls that compensate for it (see guard.CONTROLS)
COVERS: dict[str, tuple[str, ...]] = {
    "ci-pr-only": ("pr-only", "no-force-push"),
    "ci-review-required": ("review",),
    "ci-gate-tests": ("required-checks",),
    "ci-gate-lint": ("required-checks",),
    "ci-signed-commits": ("signed-commits",),
}


@dataclass(frozen=True)
class PlanLimitException:
    owner: str
    reason: str
    expires: dt.date
    guard_workflow: str


@dataclass(frozen=True)
class Verdict:
    active: bool
    detail: str


def load(c: Context) -> tuple[PlanLimitException | None, list[str]]:
    """Parse the declaration. Malformed input is reported, never silently trusted."""
    path = c.root / CONFIG
    if not path.exists():
        return None, []
    try:
        raw = json.loads(path.read_text()).get("exceptions", {})
    except (json.JSONDecodeError, AttributeError):
        return None, []  # run.load_overrides already reports the unreadable file
    if not isinstance(raw, dict) or KEY not in raw:
        return None, []
    decl = raw[KEY]
    warnings: list[str] = []
    if not isinstance(decl, dict):
        return None, [f"{CONFIG}: exception `{KEY}` must be an object; ignored."]
    owner, reason, guard = (str(decl.get(k, "")).strip() for k in ("owner", "reason", "guard_workflow"))
    for field, value in (("owner", owner), ("reason", reason), ("guard_workflow", guard), ("expires", str(decl.get("expires", "")))):
        if not value:
            warnings.append(f"{CONFIG}: exception `{KEY}` needs a non-empty `{field}`; ignored.")
    try:
        expires = dt.date.fromisoformat(str(decl.get("expires", "")))
    except ValueError:
        if decl.get("expires"):
            warnings.append(f"{CONFIG}: exception `{KEY}` `expires` must be an ISO date (YYYY-MM-DD); ignored.")
        return None, warnings
    if warnings:
        return None, warnings
    return PlanLimitException(owner, reason, expires, guard), []


def _pushes_on(text: str, branch: str) -> bool:
    """True when the workflow has `on: push:` restricted to, or including, `branch` (inline or block list)."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not re.match(r"^\s*push:\s*$", line):
            continue
        indent = len(line) - len(line.lstrip())
        block = []
        for nxt in lines[i + 1 :]:
            if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= indent:
                break
            block.append(nxt)
        body = "\n".join(block)
        if re.search(rf"branches:\s*\[[^\]]*['\"]?\b{re.escape(branch)}\b['\"]?[^\]]*\]", body):
            return True
        if re.search(rf"^\s*-\s*['\"]?{re.escape(branch)}['\"]?\s*$", body, re.M):
            return True
    return False


def verify(c: Context, exc: PlanLimitException, now: dt.datetime) -> Verdict:
    """Decide whether the exception is in force. Returns the reason either way."""
    today = now.date()
    if not c.rules_plan_limited:
        return Verdict(False, "the rules API is readable or failed for another reason: the real result applies, not the exception")
    if exc.expires < today:
        return Verdict(False, f"exception expired on {exc.expires.isoformat()} (owner {exc.owner})")
    if (exc.expires - today).days > MAX_DAYS:
        return Verdict(False, f"exception expires {exc.expires.isoformat()}, more than {MAX_DAYS} days away: renew it in shorter terms")
    wf = c.exists(exc.guard_workflow)
    if not wf:
        return Verdict(False, f"guard workflow `{exc.guard_workflow}` is not tracked")
    text = c.read(wf)
    if not _pushes_on(text, c.default_branch):
        return Verdict(False, f"`{wf}` does not run on push to `{c.default_branch}`")
    if not re.search(r"agent_readiness\.guard|\bguard\.py\b", text):
        return Verdict(False, f"`{wf}` does not run the guard")
    if re.search(r"continue-on-error:\s*true|\|\|\s*true\b", text):
        return Verdict(False, f"`{wf}` can fail silently (`continue-on-error` or `|| true`)")
    conclusion, finished = c.latest_run(wf)
    if conclusion is None:
        return Verdict(False, f"`{wf}` has no completed run on `{c.default_branch}` yet: it proves nothing until it has run once")
    if conclusion != "success":
        return Verdict(False, f"latest run of `{wf}` on `{c.default_branch}` is `{conclusion}`: a violation is unresolved")
    return Verdict(
        True,
        f"compensating control `{wf}` verified (runs on push to `{c.default_branch}`, latest run succeeded {finished}); "
        f"exception owned by {exc.owner}, expires {exc.expires.isoformat()}",
    )
