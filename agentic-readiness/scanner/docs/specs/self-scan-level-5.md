# Spec: the scanner reaches Level 5 on its own scan

## Requirement
The scanner, scanned as a project, reaches Level 5. Every check the code and repository files control passes; two items need a person.

## Status
| Item | Who | Effect |
|---|---|---|
| Everything in the repository (config, CI, docs, templates, hooks, deny rules, tests, coverage) | done | `MIN_LEVEL=4` in the Makefile |
| `Required checks` (the `all-greens` job of `.github/workflows/ci.yml`, over the scanner workflow) made the **required status check** on `main` via `doctolib/github-workspaces` | maintainer | closes `ci-gate-tests` and `ci-gate-lint`: Level 4 |
| Tier-C judgment `ctx-judgment-quality` reviewed by Alexandre Guitton on 2026-12-20, recorded in `.agent-readiness.json` | done | Level 4 criteria all hold once the gate above is closed |

An agent does not change repository settings and does not record a review nobody did.

## Acceptance criteria
1. `make check` passes: ruff, ruff format, mypy --strict, branch coverage at or above the floor, bandit, secret scan, dependency audit.
2. `make scan` exits 0 at `MIN_LEVEL` (4). After the required check is set, set `MIN_LEVEL ?= 5`.
3. No scanner check is inconclusive in CI: the workflow provides a read token and `GITHUB_REPOSITORY`.

## Out of scope
Raising the coverage floor beyond the measured value; adding checks.
