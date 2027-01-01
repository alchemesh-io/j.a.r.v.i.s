"""Runs the catalogue against a repository and produces a JSON report.

Order of decisions per check:
1. Relevance — a check whose `kinds` does not intersect the repo's kinds is N/A (stated reason).
2. Override — `.agent-readiness.json` may mark a check N/A (with a reason) or supply a judged result for a
   tier-C check. Overrides are reported as such; they never silently change a deterministic result.
3. Prerequisites — when a `depends_on` check does not pass, the check is not run; its record follows
   `on_unmet` (inconclusive by default, or fail / n/a).
4. Run — the check's function. An exception is recorded as INCONCLUSIVE, never as a pass.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from . import checks as catalogue
from . import exceptions
from .context import Context
from .model import LEVEL_NAMES, Outcome, Result, Status, Tier, compute_level, display_level

CONFIG = ".agent-readiness.json"


def load_overrides(c: Context) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Returns (overrides keyed by check id, warnings). Malformed input is reported, never silently trusted."""
    p = c.root / CONFIG
    if not p.exists():
        return {}, []
    try:
        raw = json.loads(p.read_text()).get("checks", {})
    except (json.JSONDecodeError, AttributeError) as e:
        return {}, [f"{CONFIG} ignored: not valid JSON object ({e.__class__.__name__})."]
    if not isinstance(raw, dict):
        return {}, [f"{CONFIG} ignored: `checks` must be an object."]
    ok, warns = {}, []
    known = {k.id for k in catalogue.CHECKS}
    for cid, ov in raw.items():
        if cid not in known:
            warns.append(f"{CONFIG}: unknown check `{cid}` ignored.")
        elif not isinstance(ov, dict) or ov.get("status") not in ("pass", "fail", "n/a"):
            warns.append(f"{CONFIG}: `{cid}` needs an object with status pass | fail | n/a; ignored.")
        elif ov["status"] != "n/a" and not str(ov.get("reason", "")).strip():
            warns.append(f"{CONFIG}: `{cid}` judged without a reason; ignored.")
        elif ov["status"] == "n/a" and not str(ov.get("reason", "")).strip():
            warns.append(f"{CONFIG}: `{cid}` marked n/a without a reason; ignored.")
        else:
            ok[cid] = ov
    return ok, warns


def run(root: Path, use_github: bool = True) -> dict[str, Any]:
    if not Path(root).is_dir():
        raise FileNotFoundError(f"Not a directory: {root}")
    c = Context(root, use_github)
    overrides, warnings = load_overrides(c)
    plan_exception, exc_warnings = exceptions.load(c)
    warnings = warnings + exc_warnings
    started = dt.datetime.now(dt.timezone.utc)
    exception_verdict = exceptions.verify(c, plan_exception, started) if plan_exception else None
    by_id = {k.id: k for k in catalogue.CHECKS}
    results: dict[str, Result] = {}
    sources: dict[str, str] = {}

    def resolve(cid: str) -> Result:
        if cid in results:
            return results[cid]
        k = by_id[cid]
        ov = overrides.get(cid, {})
        if k.kinds is not None and not (k.kinds & c.kinds):
            r, src = Result(Status.NA, f"Not relevant for this repository's kinds {sorted(c.kinds)}."), "relevance"
        elif ov.get("status") == "n/a":
            r, src = Result(Status.NA, f"Marked not applicable: {ov.get('reason', 'no reason given')}"), "override"
        elif k.tier == Tier.C and ov.get("status") in ("pass", "fail"):
            r, src = (
                Result(Status(ov["status"]), f"Judged: {ov.get('reason', 'no reason given')}", ov.get("confidence", "medium")),
                "judged",
            )
        else:
            unmet = next(((d, resolve(d)) for d in k.depends_on if resolve(d).status != Status.PASS), None)
            if unmet:
                d, dr = unmet
                mapped = {"fail": Status.FAIL, "na": Status.NA}.get(k.on_unmet, Status.INCONCLUSIVE)
                r, src = Result(mapped, f"Prerequisite `{d}` is {dr.status.value}: {dr.evidence}", "high"), "prerequisite"
            else:
                try:
                    r, src = k.run(c), "check"
                except Exception as e:  # a crashing check must not look like a pass
                    r, src = Result(Status.INCONCLUSIVE, f"Check error: {type(e).__name__}: {e}", "low"), "error"
                if r.status == Status.INCONCLUSIVE and cid in exceptions.COVERS and exception_verdict and exception_verdict.active:
                    controls = ", ".join(exceptions.COVERS[cid])
                    r = Result(
                        Status.PASS,
                        f"Plan-limit exception, backfilled by guard control(s) {controls}: {exception_verdict.detail}.",
                        "medium",
                    )
                    src = "exception"
        results[cid], sources[cid] = r, src
        return r

    for k in catalogue.CHECKS:
        resolve(k.id)

    outcomes = [Outcome(k, results[k.id]) for k in catalogue.CHECKS]
    gates, figs = compute_level(outcomes)
    level = display_level(gates)
    applicable = [o for o in outcomes if o.result.status != Status.NA]
    passed = sum(1 for o in applicable if o.result.status == Status.PASS)

    return {
        "schema": "agent-readiness/1",
        "repository": c.repo_slug or c.root.name,
        "commit": c.head,
        "scanned_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "kinds": sorted(c.kinds),
        "github_api": c.use_github and c.repo_slug is not None,
        "warnings": warnings,
        "exceptions": (
            [
                {
                    "id": exceptions.KEY,
                    "owner": plan_exception.owner,
                    "reason": plan_exception.reason,
                    "expires": plan_exception.expires.isoformat(),
                    "guard_workflow": plan_exception.guard_workflow,
                    "active": bool(exception_verdict and exception_verdict.active),
                    "detail": exception_verdict.detail if exception_verdict else "",
                    "covers": sorted(exceptions.COVERS),
                }
            ]
            if plan_exception
            else []
        ),
        "level": level,
        "level_name": LEVEL_NAMES[level],
        "gates_cleared": gates,
        "rule": {
            "start": 1,
            "min_coverage": 0.8,
            "max_failure_rate": 0.1,
            "cumulative": True,
            "text": "Start at Level 1. Level n's criteria hold when >= 80% of its applicable checks are decided "
            "and <= 10% fail; holding them moves the repository to Level n+1. Inconclusive counts as undecided.",
        },
        "summary": {
            "checks": len(outcomes),
            "applicable": len(applicable),
            "passed": passed,
            "pass_rate": round(passed / len(applicable), 4) if applicable else None,
            "by_status": {s.value: sum(1 for o in outcomes if o.result.status == s) for s in Status},
            "by_tier": {t.value: sum(1 for o in outcomes if o.check.tier == t) for t in Tier},
        },
        "levels": [
            {
                "level": f.level,
                "name": LEVEL_NAMES[f.level],
                "applicable": f.applicable,
                "decided": f.decided,
                "failed": f.failed,
                "passed": f.passed,
                "coverage": round(f.coverage, 4) if f.coverage is not None else None,
                "failure_rate": round(f.failure_rate, 4) if f.failure_rate is not None else None,
                "verdict": f.verdict,
            }
            for f in figs
        ],
        "checks": [
            {
                "id": o.check.id,
                "category": o.check.category,
                "name": o.check.name,
                "level": o.check.level,
                "tier": o.check.tier.value,
                "statement": o.check.statement,
                "verify": o.check.verify,
                "fix": o.check.fix,
                "depends_on": o.check.depends_on,
                "status": o.result.status.value,
                "evidence": o.result.evidence,
                "confidence": o.result.confidence,
                "source": sources[o.check.id],
            }
            for o in outcomes
        ],
    }
