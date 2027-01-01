# Agentic readiness

Measured with the agent-readiness scanner vendored at
[`agentic-readiness/scanner/`](../agentic-readiness/scanner/README.md), copied from `alchemesh-io/alchemesh-robotic`
(`agentic-readiness/scanner`), which rates a repository with deterministic checks. Run it with
`make scan SCANNER=agentic-readiness/scanner` (or run `make test` inside the scanner directory).

## What is in place

Agent context (`AGENTS.md`, `CLAUDE.md`), a Makefile and `make.ps1` entry point, a pinned toolchain configuration,
strict lint and types, branch coverage with a floor, security checks (bandit, secret baseline, dependency audit),
pinned actions with least-privilege permissions, a single `Required checks` aggregator, Dependabot, issue and PR
templates, agent deny rules, a Stop hook, CODEOWNERS and a devcontainer.

## What must be configured in GitHub

Because `alchemesh-io/j.a.r.v.i.s` is a **public** repository, GitHub rulesets and branch protection are available.
To reach Level 5:

1. Create a ruleset on `main` that requires a pull request with one approval, blocks force-push and deletion,
   requires signed commits and requires the **`Required checks`** status check.
2. Raise the default `MIN_LEVEL` to 5 in `scan()` of `scripts/tasks.py`.
3. Remove any temporary exceptions in `.agent-readiness.json` (currently empty).
