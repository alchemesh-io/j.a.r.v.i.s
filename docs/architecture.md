# Architecture of the repository tooling

This is the structure of the code and checks in this repository. The J.A.R.V.I.S AI SDLC framework platform
itself is described by the governance referential, starting at
[governance/design-architecture/index.md](../governance/design-architecture/index.md).

```
governance/design-architecture/   OKF v0.3 records: rules, decisions, references, work units, glossary, plugins
        |  parsed by
        v
workunits (Python model)  ->  .github/scripts/check_*.py  ->  scripts/check.sh  ->  CI job `Governance checks`
        ^                                                          ^
tests/acceptance (protected)                              .claude/hooks/stop-check.sh (cloud sessions)
```

## Components

| Path | Responsibility |
|---|---|
| `governance/design-architecture/architecture/work-units/workunits/` | Python model of work units: frontmatter parser, typed model, validator, `python3 -m workunits check` |
| `.github/scripts/` | Seven deterministic governance checks (OKF frontmatter, link integrity, forcing functions, index/log freshness, descriptions, work units, plugins) |
| `scripts/check.sh` | Runs every check and the acceptance tests; the single command for local, cloud and CI |
| `tests/acceptance/` | Contract tests for the Stop hook, deny rules and CODEOWNERS; protected by CODEOWNERS |
| `tests/unit/` | Unit tests of the check scripts and the work-units CLI, run in-process so coverage measures them |
| `.github/actions/all-greens/` | Vendored aggregator action behind the `Required checks` job |
| `plugins/ai-sdlc-workflow/` | AI SDLC workflow skills: `plan`, `design`, `build`, `review-artifact` |
| `plugins/dev-best-practices/` | Reusable development best-practice skills |
| `plugins/local-dev/` | Local toolchain doctor and dev environment helpers |
| `services/architecture-builder/` | Standalone work-unit diagram editor with its own image; GitHub sign-in, reads work units with each user's own access ([README](../services/architecture-builder/README.md)) |
| `agentic-readiness/scanner/` | Vendored deterministic agent-readiness scanner |
| `Makefile`, `make.ps1`, `pyproject.toml` | One entry point, strict tooling configuration and the dev toolchain |

## Invariants

1. A change to a governance record goes through the `architecture-design-authoring` skill, never by hand.
2. `Required checks` is the only job required on `main`; it passes only when every job in its `needs` passed.
3. Third-party actions are pinned to a full commit SHA; the vendored action is changed only by re-copying it.
4. The check scripts, hooks, deny rules, `scripts/check.sh`, `REVIEW.md` and CODEOWNERS are protected from agent edits.
5. Runtime dependencies stay empty at the repository root; tooling lives in the `dev` dependency group.
