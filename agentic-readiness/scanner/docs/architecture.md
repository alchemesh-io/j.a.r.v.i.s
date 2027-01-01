# Architecture

```
repository ──► Context ──► checks (CHECKS) ──► runner ──► JSON report ──► render ──► HTML dashboard
 (read-only)   files, git,   one function per    relevance,    schema          template + embedded
               gh api        check, pure          overrides,    agent-readiness/1  report JSON
                                                  prerequisites
                                                  level rule (model.py)
```

## Components

| Module | Responsibility | Depends on |
|---|---|---|
| `model.py` | `Status`, `Tier`, `Check`, `Result`, `Outcome`; the level rule (`compute_level`, `display_level`). Pure, no I/O. | stdlib |
| `context.py` | Read-only view of the scanned project: tracked files (`git ls-files`), file contents, git history, GitHub API through `gh`. Handles a project that lives inside a larger repository (scope). | `model` (types only) |
| `checks.py` | The catalogue. One function per check, registered with `@check`. Returns `Result`. | `context`, `model` |
| `runner.py` | Resolves each check: relevance by repository kind, overrides, prerequisites, then runs it. Builds the report. | all above |
| `render.py` + `dashboard.html` | Embeds the report in a self-contained page. The page re-runs the level rule only for the what-if ladder. | `runner` output |
| `__main__.py` | CLI, exit codes (0 ok, 1 below `--min-level`, 2 bad path). | `runner`, `render` |

## Invariants

1. A crashing check is recorded as `inconclusive`, never as `pass`.
2. Inconclusive and not-automated checks count as undecided: they lower coverage.
3. A level holds when at least 80% of its applicable checks are decided and at most 10% fail; levels are cumulative.
4. Overrides can mark a check not applicable (with a reason) or supply a judged result for a tier-C check. They cannot flip a deterministic result.
5. The scanner never writes to the scanned repository.

## Trust boundaries

Input is untrusted: repository contents (file names, YAML, JSON) and GitHub API responses. Nothing from them is executed or passed to a shell. Report data is embedded in HTML as JSON with `</` escaped, and rendered with `textContent`/escaped templates.
