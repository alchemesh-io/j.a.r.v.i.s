---
name: verify
description: Use before declaring any task done or opening a pull request in j.a.r.v.i.s. Runs scripts/check.sh, acceptance tests, work-unit checks, and draft forcing functions, capturing verbatim command outputs for the PR description.
---

# Verify Repository Changes

Prove that changes work by executing real checks and recording verbatim command output rather than summarizing or assuming success.

## Resolve Repository Root

```bash
REPO_ROOT="${JARVIS_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || true)}"
if [ -z "$REPO_ROOT" ] || [ ! -x "$REPO_ROOT/scripts/check.sh" ]; then
  echo "ERROR: Set JARVIS_ROOT to a local clone of alchemesh-io/j.a.r.v.i.s." >&2
  exit 1
fi
cd "$REPO_ROOT"
```

## Verification Steps

1. **Run the full local check suite**:
   ```bash
   bash scripts/check.sh
   ```
   Every check must exit `0`. When Python files changed, also run:
   ```bash
   make check   # or: ruff check . && ruff format --check .
   ```
   Do not skip, mock, weaken failing tests, or add blanket linter exclusions to make them pass unless the file is explicitly vendored and unchanged.

2. **When rules (`AR`/`DR`) changed**, also verify draft deterministic forcing functions:
   ```bash
   python3 .github/scripts/check_forcing_functions.py --run-drafts
   ```

3. **When adding new features**, write failing acceptance tests under `tests/acceptance/` (or unit tests next to the work unit) *first*, confirm they fail before the implementation, then re-run `bash scripts/check.sh` to prove they pass after implementation.

4. **After pushing, confirm GitHub Actions CI is green (REQUIRED)**:
   ```bash
   BRANCH="$(git branch --show-current)"
   RUN_ID="$(gh run list --branch "$BRANCH" --workflow CI -L 1 --json databaseId -q '.[0].databaseId')"
   gh run watch "$RUN_ID" --exit-status
   ```
   - Note: `gh pr checks` may fail with HTTP 403 / GraphQL `checks:read` on fine-grained tokens; prefer `gh run list` / `gh run watch` / `gh run view "$RUN_ID" --log-failed`.
   - If any job fails (including `Lint, types, coverage, security`, `Windows checks (make.ps1)`, or `Required checks`), inspect the failed log, fix the root cause, push, and watch the new run until green.

5. **Capture evidence for the PR**:
   Copy the exact commands run, their real pass/fail output, and the green CI run ID into the `## How This Was Tested` section of the pull request description.
