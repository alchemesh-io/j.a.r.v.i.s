# agent-readiness scanner

Deterministic, stdlib-only scanner that rates a repository's readiness for autonomous coding agents and renders a dashboard. Architecture: [`docs/architecture.md`](docs/architecture.md). Decisions: [`docs/adr/`](docs/adr/). Lessons and gotchas: [`docs/learnings.md`](docs/learnings.md).

## Commands

| Task | Command |
|---|---|
| Install (pinned, from `uv.lock`) | `make bootstrap` |
| Unit tests | `make test` |
| Tests with branch coverage (floor 80%) | `make cov` |
| Lint, format check, strict types | `make lint` |
| Apply formatting and safe fixes | `make fmt` |
| Security: bandit, secret scan, dependency audit | `make security` |
| Everything the PR gate runs | `make check` |
| Scan this project with itself (target Level 5, enforced floor `MIN_LEVEL`) | `make scan` |

## Rules

- **Stdlib only at runtime.** `dependencies = []` in `pyproject.toml`. Dev tools go in the `dev` group. See [ADR-001](docs/adr/ADR-001-stdlib-only.md).
- **Deterministic checks.** A check returns pass or fail only on evidence it can name; otherwise `inconclusive` with the reason. Tier C is never auto-scored. See [ADR-002](docs/adr/ADR-002-deterministic-checks.md).
- **Add a check** in `agent_readiness/checks.py` with `@check(...)`: `id`, `category`, `name`, `level`, `tier`, `statement`, `verify`, `fix`. Add a test on a synthetic repository in `tests/`. Keep check ids stable: reports and `.agent-readiness.json` refer to them.
- **The level rule lives only in `model.py`.** The dashboard re-implements it for the what-if ladder; change both and `tests/test_scanner.py`.
- **Typing is strict** (`mypy --strict`). No `# type: ignore` without a reason in the same line.
- **Read-only.** The scanner never writes to the repository it scans.
- **Subprocess**: fixed argument lists, never a shell.

## Layout

`agent_readiness/` (`model.py` types and level rule, `context.py` read-only repository view, `checks.py` catalogue, `runner.py` resolution and report, `render.py` + `dashboard.html` page), `tests/`, `docs/`.
