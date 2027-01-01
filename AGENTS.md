# j.a.r.v.i.s

## Commands

| Task | Command |
|---|---|
| Install the pinned toolchain (from `uv.lock`) | `make bootstrap` |
| Governance checks and acceptance tests (what the Stop hook runs) | `make governance` (same as `bash scripts/check.sh`) |
| Unit tests of the check scripts and work-units model | `make unit` |
| Tests with branch coverage (floor in `pyproject.toml`) | `make cov` |
| Lint, format check, strict types | `make lint` |
| Apply formatting and safe fixes | `make fmt` |
| Security: bandit, secret scan, dependency audit | `make security` |
| Everything the pull-request gate runs | `make check` |

Architecture overview: [docs/architecture.md](docs/architecture.md). Lessons and gotchas: [docs/learnings.md](docs/learnings.md). Agentic-readiness status and the one human step left: [docs/agentic-readiness.md](docs/agentic-readiness.md).

Architecture and design governance lives in [governance/design-architecture/index.md](governance/design-architecture/index.md) (see [governance/design-architecture/AGENTS.md](governance/design-architecture/AGENTS.md)); developer and cloud-session setup is documented in [docs/claude-code-setup.md](docs/claude-code-setup.md).

- Route every addition or edit to rules, decisions, references, work units, or glossary entries through `architecture-design-authoring` so sequential IDs, bidirectional links, and `index.md`/`log.md` stay in sync; use `architecture-design-knowledge-explorer` for read-only Q&A.
- Write failing acceptance tests under `tests/acceptance/` before implementing new behavior, because those tests define what done means and are protected by `CODEOWNERS`.
- Run `make check` (or `bash scripts/check.sh` plus `ruff check .` and `ruff format --check .` via the `verify` skill) before pushing or opening a PR; `.claude/settings.json` deny rules, the Stop hook, and CI enforce these gates, while this file is guidance.
- After pushing to a branch or updating a PR, verify that GitHub Actions CI (`Required checks`) is green on the head commit (`gh run list --branch <branch> --workflow CI` and `gh run watch <run-id> --exit-status`; inspect failures with `gh run view <run-id> --log-failed`). Fix any failing job and re-push until green before declaring work done or asking for review.
- Run a fresh-context pre-PR review (`review-pr` skill against [REVIEW.md](REVIEW.md)) and confirm CI is green on the final commit before asking a human to merge; always work on a branch and open a PR rather than pushing to `main`.

## Development, Testing & Review Workflow

Technical and operational rules live in [governance/design-architecture/index.md](governance/design-architecture/index.md) (`AR`/`DR` rules and `ADR`/`DDR` decisions) and incidents in [docs/learnings.md](docs/learnings.md) — never duplicate them here. Follow this workflow for every change:

1. **Check rules & prior decisions before changing code:** Use `architecture-design-knowledge-explorer` to check relevant `AR`/`DR` rules and `ADR`/`DDR` decisions (including *Alternatives considered*). If your planned change would break a rule or revisit an already-rejected option, **stop and raise it explicitly** with the user to either honor the decision or propose superseding it via `architecture-design-authoring` — never silently work around a rule.
2. **Develop with tests and reusable packaging:** Work on a feature branch (never push to `main`). Write failing acceptance tests under `tests/acceptance/` before implementing new behavior, package runtime changes as versioned code/scripts/skills (not ad-hoc manual processes), and never commit or log secrets, keys, or certificates.
3. **Validate locally in a die-and-retry loop (`verify` skill):**
   - Run `make check` (via the `verify` skill) and `bash scripts/check.sh` locally.
   - For changes touching the AI SDLC workflow skills (`plan`, `design`, `build`, `review-artifact`), governance checks, or platform services, run end-to-end smoke checks against real artifacts and observe exact exit codes/outputs — fix root causes and retry until verified.
4. **Reinforce knowledge, review, and land:** After each resolved failure or surprise, feed the transferable lesson back into the right durable layer — deterministic regression test, reusable `SKILL.md` procedure, `docs/learnings.md`, and `governance/design-architecture/` (`AR`/`DR`/`ADR`/`DDR`/`WU-*` via `architecture-design-authoring`) — so skills and checks compound over time. Run a **fixed 3-round** fresh-context pre-PR review loop (`review-pr` skill against [REVIEW.md](REVIEW.md)), fixing verified findings between rounds, and confirm GitHub Actions CI (`Required checks`) is green on the final commit before asking a human to merge.
