---
name: review-pr
description: Use before asking a human to review or merge a pull request in j.a.r.v.i.s. Runs a fixed 3-round two-stage fresh-context review loop (finder subagent against origin/main:REVIEW.md, then a verifier subagent checking every file:line claim against actual code) with a 5-nit cap.
---

# Fresh-Context Pre-PR Review

Run an independent review in a fresh context window before handing a pull request to a human reviewer, following `REVIEW.md` on the default branch.

## Resolve Repository Root

```bash
REPO_ROOT="${JARVIS_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || true)}"
if [ -z "$REPO_ROOT" ] || [ ! -f "$REPO_ROOT/REVIEW.md" ]; then
  echo "ERROR: Set JARVIS_ROOT to a local clone of alchemesh-io/j.a.r.v.i.s." >&2
  exit 1
fi
cd "$REPO_ROOT"
```

## Two-Stage Review Workflow

1. **Gather the diff and authoritative `REVIEW.md`**:
   ```bash
   BASE_REF="$(git rev-parse --verify --quiet origin/main >/dev/null && echo origin/main || echo main)"
   git show "${BASE_REF}:REVIEW.md"
   git diff "${BASE_REF}...HEAD" --stat
   ```

2. **Stage 1 — Finder (fresh subagent)**:
   Hand the task description, the diff (`git diff "${BASE_REF}...HEAD"`), and `REVIEW.md` from `${BASE_REF}` to a read-only subagent with no prior conversation context. Instruct it to:
   - Start its summary with a severity count (`Important`, `Nit`, `Pre-existing`).
   - Cite exact `file:line` evidence for every finding.
   - Flag the entire class of any repeating bug, not only one occurrence.
   - Look for outdated/contradicted `AR`/`DR`/`ADR`/`DDR`/`AREF`/`DREF` records, missing Work Units (`WU-*`) in `governance/design-architecture/index.md` for new services or integrations, and unrecorded operational gotchas missing from `docs/learnings.md`.
   - Skip checks already enforced by `scripts/check.sh` and vendored files (`references/okf.md`).
   - Cap `Nit` findings at **5**.

3. **Stage 2 — Verifier (second fresh subagent)**:
   Pass the Stage 1 findings to a second independent read-only subagent to verify every claimed defect against the actual repository files and drop any false positives.

4. **Fix & Complete All 3 Rounds (Fixed Loop)**:
   - Execute **all 3 rounds** sequentially — do not stop early after Round 1:
     - **Round 1:** Full diff (`git diff "${BASE_REF}...HEAD"`) through Stage 1 (Finder) → Stage 2 (Verifier) → fix verified findings and re-run `bash scripts/check.sh` (plus `ruff check . && ruff format --check .` when Python files changed).
     - **Round 2:** Review **only the new diff** since Round 1 (never re-report already-addressed findings), verify, fix, and re-run checks.
     - **Round 3:** Final verification pass on the latest diff (and any remaining fixes), confirming all checks pass and zero unaddressed `Important` findings remain.
   - If `Important` issues still persist after **Round 3**, stop and reconsider the approach with the author before opening/merging the PR.

5. **Confirm CI Is Green Before Handoff (REQUIRED)**:
   - After the final push, verify GitHub Actions CI (`Required checks`) passes on the PR head commit:
     ```bash
     BRANCH="$(git branch --show-current)"
     RUN_ID="$(gh run list --branch "$BRANCH" --workflow CI -L 1 --json databaseId -q '.[0].databaseId')"
     gh run watch "$RUN_ID" --exit-status
     ```
   - Never ask a human to review or merge while any CI job is failing; if a job fails, inspect with `gh run view "$RUN_ID" --log-failed`, fix the root cause, push, and re-verify.
   - Remember: green CI and an automated review never replace the human approval tier defined in `REVIEW.md`.
