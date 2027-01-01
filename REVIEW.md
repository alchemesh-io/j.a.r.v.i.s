# PR Review Guide

This guide tells automated PR reviewers (fresh-context Claude/Antigravity review sessions) and human reviewers what matters in `j.a.r.v.i.s`.

## What Failure Looks Like Here (Always `Important`)

Flag these immediately with `file:line` evidence:

1. **Governance bypass or weakened checks**: Weakening `.github/scripts/`, `.github/workflows/`, `scripts/check.sh`, `.claude/hooks/`, `.claude/settings.json`, or `.github/CODEOWNERS` so broken rules or tests pass silently.
2. **Architecture/design layer leakage**: Technology-specific frameworks, vendors, or protocols leaking into `ADR`, `AREF`, architecture diagrams, or normative `AR` `## Rule` text instead of staying in `DR`/`DDR`/`DREF` (clearly labeled non-normative concrete examples in `AR` `## Rationale` paired with an abstract example are allowed per Authoring Principle #5).
3. **Mutable history or silent drops**: Editing a `superseded` record in place, or dropping a requirement silently instead of documenting the gap.
4. **Secret or credential exposure**: Committing `.env` files, tokens, SSH keys, or widening network/permission scope unnecessarily.
5. **Governance, Work Unit, or learnings drift**: Adding or changing platform components, SDLC skills, integrations, or deployment topology without updating affected `AR`/`DR`/`ADR`/`DDR`/`AREF`/`DREF` records, registering missing Work Units (`WU-*`), or recording new operational gotchas in `docs/learnings.md`.
6. **Non-deterministic or unverified SDLC workflow claims**: Changes to AI SDLC skills (`plugins/ai-sdlc-workflow/`), readiness checks (`agentic-readiness/`), or verification scripts that rely solely on mocks/assumptions instead of deterministic checks and verbatim command outputs.

## Review Output Rules

- Start the summary with a count by severity: `Important`, `Nit`, `Pre-existing`.
- Every behavioral claim requires exact `file:line` evidence.
- When a defect reflects a repeating pattern, flag the whole class of bug so every instance is fixed in one pass.
- **Skip what CI already verifies**: OKF frontmatter syntax, sequential IDs, bidirectional link resolution, `index.md` / `log.md` sync, description length, work-unit schema, and plugin manifest checks. Also skip vendored specs (`references/okf.md`) and lockfiles.
- **Cap style and naming comments (`Nit`) at 5 per review.**

## Convergence Rules (Fixed 3-Round Review Loop)

- Every PR review runs a **fixed 3-round loop** (do not stop early after round 1):
  - **Round 1:** Review the full PR diff against this guide.
  - **Round 2:** Fix verified findings from Round 1, then review the new diff (never repeat an already-addressed finding).
  - **Round 3:** Fix any remaining verified findings from Round 2 and run a final verification pass confirming zero regressions.
- If `Important` issues still persist after **Round 3**, stop nitpicking and ask the author to step back and reconsider the overall approach.

## Human Approval Risk Tiers

An agent review never replaces a required human approval. The changed paths set the tier:

- **High risk (human approval required)**: `.github/`, `.claude/`, `.claude-plugin/`, `.agents/`, `scripts/check.sh`, `REVIEW.md`, `tests/acceptance/`, `AR`/`ADR` status promotions to `active`/`accepted`.
- **Standard risk (1 human reviewer)**: reusable libraries, AI SDLC workflow plugins (`plugins/`), readiness scanner (`agentic-readiness/`), `DR`/`DDR`, `WorkUnit` changes.
- **Low risk (fast path once CI + fresh-context review are green)**: draft glossary terms, diagrams, typos, non-normative documentation.
