# j.a.r.v.i.s

J.A.R.V.I.S — an all-in-one AI SDLC framework platform.

## Overview

- **AI SDLC Workflow Engine**: structured skills and pipelines for planning (`intent.md`), designing (`spec.md`), building (`plan.md`), verifying, and reviewing changes with deterministic HTML review artifacts.
- **OKF v0.3 Governance Referential**: architecture and design rules (`AR`/`DR`), decisions (`ADR`/`DDR`), references (`AREF`/`DREF`), work units (`WU-*`), and a canonical domain glossary validated by CI.
- **Agentic Readiness & Harness**: deterministic readiness scanner, Claude Code / Antigravity deny rules, Stop hook, fresh-context pre-PR review loop, and strict quality/security gates.
- **Development Best Practices**: reusable agent skills and templates enforcing typed contracts, test-first development, and reproducible packaging.

## Architecture & Design Governance

All architecture and design rules, decisions, references, work units, and glossary terms live under [`governance/design-architecture/`](governance/design-architecture/index.md) in [Open Knowledge Format (OKF) v0.3](governance/design-architecture/plugins/architecture-design/skills/architecture-design-reference/references/okf.md).

## Architecture builder

A standalone diagram editor, with GitHub sign-in, built from the work units of your repositories: see
[services/architecture-builder](services/architecture-builder/README.md).

## Development

```bash
make bootstrap   # install the pinned toolchain (uv, Python 3.12)
make check       # lint, strict types, coverage, security and the governance checks
```

On Windows, `.\make.ps1 <task>` replaces `make <task>`, after the one-time setup in
[docs/claude-code-setup.md](docs/claude-code-setup.md#windows-native).

`make check` is what CI runs. The single required status check is `Required checks`, an `all-greens` job over every
CI job: add a job to `.github/workflows/ci.yml` and list it in that job's `needs`. See [AGENTS.md](AGENTS.md) for every
command, [docs/architecture.md](docs/architecture.md) for how the pieces fit and
[docs/agentic-readiness.md](docs/agentic-readiness.md) for the readiness status.
