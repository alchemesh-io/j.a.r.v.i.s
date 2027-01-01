# agent-readiness scanner

A deterministic, stdlib-only scanner that rates how ready a repository is for autonomous coding agents, and renders a Factory-style dashboard from its JSON report.

```bash
cd agentic-readiness/scanner
python3 -m agent_readiness /path/to/repo --json report.json --html report.html
python3 -m agent_readiness /path/to/repo --no-github      # offline: API-backed checks become inconclusive
python3 -m agent_readiness . --min-level 2                 # CI gate: exit 1 below Level 2 (exit 2 = bad path)
python3 -m unittest discover -s tests                      # tests
```

Requirements: Python 3.10+, `git`. Optional: `gh` (authenticated) for branch rules, required checks, CODEOWNERS validation, Dependabot, push protection and labels.

## Principles

| Principle | What it means here |
|---|---|
| **Deterministic first** | Tier A checks read files, config and the GitHub API. Tier B applies pattern heuristics over files. Tier C needs judgment and is reported as *not automated*; it is never scored by an LLM in the scan itself. |
| **Statement, verification, fix** | Every check states one invariant, how it is verified, and what to do. The dialog shows all three plus the evidence. |
| **No guessing** | When evidence is unreachable (no API access, ambiguous file), the check is *inconclusive* with the reason. A crashing check is inconclusive, never a pass. |
| **Enforced, not present** | Gating checks read the required status checks on the default branch, not just the workflow files. |
| **Prerequisites** | `depends_on` + `on_unmet` (inconclusive, fail or n/a): a check is not run when its prerequisite does not pass. |
| **Relevance** | Checks declare the repository kinds they apply to (`service`, `web-frontend`, `python`…); kinds are inferred from tracked files. Others are *n/a* with the reason. |
| **Overrides are visible** | `.agent-readiness.json` can mark a check *n/a* (with a reason) or supply a judged result for a tier-C check. It cannot flip a deterministic result. |

## Level rule

Every repository starts at **Level 1**. For each level *n*, among its applicable checks (not *n/a*):

- **coverage** = decided (pass or fail) / applicable must be **≥ 80%** — *inconclusive* and *not automated* count as undecided;
- **failure rate** = failed / applicable must be **≤ 10%**.

When both hold for Level *n* and every lower level, the repository moves to Level *n+1* (max 5). A level with no applicable check is skipped, except Level 1. The overall pass rate is shown on the progress bar but never sets the level.

## Statuses

| Status | Meaning |
|---|---|
| pass / fail | Decided from named evidence. |
| inconclusive | Tried, could not decide; says why. Lowers coverage. |
| n/a | Not relevant for this repository (kind or override); out of the counts. |
| not automated | Needs judgment (tier C). Lowers coverage until a reviewed result is supplied. |

## Overrides: `.agent-readiness.json` at the repository root

```json
{
  "checks": {
    "quality-editorconfig": {"status": "n/a", "reason": "Markdown-only repository"},
    "ctx-judgment-quality": {"status": "pass", "reason": "Reviewed by the team on 2026-12-20", "confidence": "medium"}
  }
}
```

Overrides are validated: an unknown check id, a missing `reason`, a status other than `pass | fail | n/a`, or invalid JSON is reported as a warning (stderr and the dashboard's Method panel) and ignored. A judged `pass`/`fail` only applies to tier-C checks.

## Known limits

- Heuristic checks (tier B, and the YAML-free workflow parsing behind `ci-gate-*`) can miss unusual layouts; their confidence is `medium`.
- The scan reads one repository at a time; a monorepo with deliberately unlocked members (e.g. a lockfile kept out of the repo by policy) should mark that check `n/a` with a reason.
- Without `gh` access, API-backed checks are `inconclusive` and lower coverage rather than pass.

## Adding a check

Add a function to `agent_readiness/checks.py` with the `@check(...)` decorator: `id`, `category`, `name`, `level`, `tier`, `statement`, `verify`, `fix`, optional `depends_on`, `on_unmet`, `kinds`. Return a `Result(status, evidence, confidence)`. Add a test on a synthetic repository in `tests/test_scanner.py`.

## Layout

```
agent_readiness/
  model.py       types, statuses, tiers, the level rule (pure)
  context.py     read-only repo view: tracked files, git, gh api (cached)
  checks.py      the catalogue
  runner.py      relevance, overrides, prerequisites, JSON report
  render.py      JSON -> self-contained HTML (dashboard.html template)
tests/           unittest suite (level rule, resolution, checks on synthetic repos)
```
