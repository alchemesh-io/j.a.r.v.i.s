---
name: architecture-design-authoring
description: Use before adding, editing, superseding, or deprecating any architecture rule (AR), design rule (DR), architecture decision (ADR), design decision (DDR), architecture/design reference (AREF/DREF), work unit (WU), or glossary item (Glossary/Category/Term) under governance/design-architecture/. Never hand-author or hand-edit governance records outside this workflow.
---

# Architecture & Design Authoring

Sole governed workflow for creating or modifying OKF v0.3 content in `governance/design-architecture/`.

## Step 0: Resolve the Repository Clone Explicitly

Never assume `cwd` is the repository root. Resolve `REPO_ROOT` first:

```bash
REPO_ROOT="${ALCHEMESH_ROBOTIC_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || true)}"
if [ -z "$REPO_ROOT" ] || [ ! -d "$REPO_ROOT/governance/design-architecture" ]; then
  echo "ERROR: Set ALCHEMESH_ROBOTIC_ROOT to a local clone of alchemesh-io/alchemesh-robotic." >&2
  exit 1
fi
GOV_ROOT="$REPO_ROOT/governance/design-architecture"
REF_DIR="$GOV_ROOT/plugins/architecture-design/skills/architecture-design-reference"
```

Work on a feature branch; never commit directly to `main`.

## Step 1: Decision Point — Route the Request to the Right Record Type

Choose **one** target type based on what the user is authoring:

| Question | Type | Folder (under `$GOV_ROOT`) | Schema | Template |
|---|---|---|---|---|
| Standing technology-agnostic principle (*the what*)? | `AR` | `architecture/rules/` | `ar-schema.md` | `AR_template.md` |
| Concrete implementation pattern (*the how*) satisfying an `AR`? | `DR` | `design/rules/` | `dr-schema.md` | `DR_template.md` |
| Platform-wide, technology-agnostic decision? | `ADR` | `architecture/decisions/` | `adr-schema.md` | `ADR_template.md` |
| Component-scoped design decision implementing/deviating from a `DR`? | `DDR` | `design/decisions/` | `ddr-schema.md` | `DDR_template.md` |
| Living target-state architecture vision? | `AREF` | `architecture/references/` | `aref-schema.md` | `AREF_template.md` |
| Living concrete implementation reference? | `DREF` | `design/references/` | `dref-schema.md` | `DREF_template.md` |
| Owned library, bridge, service, or UI component? | `WorkUnit` | `architecture/work-units/<kind>/` | `work-unit-schema.md` | `WU_template.md` |
| Shared domain vocabulary entry? | `Term` (or `Category`) | `knowledge-catalog/<category>/` | `glossary-schema.md` | `GLOSSARY_TERM_template.md` |

If a request mixes a principle and a concrete mechanism, split it into an `ADR`/`AR` pair and a `DR`/`DDR` pair linked bidirectionally.

## Step 2: Load Schema, Template, and Authoring Principles

Read these files before drafting:
1. `$REF_DIR/references/frontmatter-extensions.md`
2. `$REF_DIR/references/<type>-schema.md`
3. `$REF_DIR/assets/<TYPE>_template.md`
4. `references/authoring-principles.md` (bundled with this skill)

## Step 3: Compute the Next Sequential ID (for ID-bearing Types)

List existing files in the target folder (or across all kind subfolders for `WU`) and assign `max_id + 1` zero-padded to 3 digits (`AR-002`, `DR-002`, etc.) with **no gaps or duplicates**.

- Filename format: `<ID>-<lowercase-kebab-slug>.md` (matching frontmatter `id`).
- For edits to an existing record:
  - **STOP** if `status` is `superseded`: never edit a superseded record; create a new record with `supersedes: [<OLD-ID>]`.
  - Bump `generated.at` to the current UTC RFC 3339 timestamp (`YYYY-MM-DDTHH:MM:SSZ`) whenever content changes meaningfully.

## Step 4: Draft the Record

Enforce every rule while writing:
- `description`: strictly **one sentence**, <= 1,024 characters.
- `owner`: single accountable team (`team:<slug>`), distinct from `decision_makers`.
- For `AR` and `DR`:
  - Body headings MUST be **exact**: `## Rule`, `## Rationale`, `## Forcing functions`, `## Exceptions`.
  - `## Rule` MUST be at most **two sentences**.
  - Prefer `forcing:deterministic` blocks runnable from `$REPO_ROOT` with no network and no LLM.
  - Use `forcing:llm` only with a written reason explaining why a deterministic check is infeasible, plus `prompt` and `rubric` (`pass`/`fail`). When reviewing artifacts against a rule with `forcing:llm` blocks, evaluate the prompt and rubric explicitly and report pass/fail.
  - If no forcing function exists yet, keep `status: under_discussion`, set `forcing_functions: []`, and write `_None yet — <reason>_` under `## Forcing functions`.
  - If promoting to `status: active`, ensure `forcing_functions` is non-empty, every deterministic block passes on `$REPO_ROOT`, and verify the check fails when violated.
- For `Term` / `Category`: ensure category nesting under `knowledge-catalog/` is **at most 3 levels** deep.

## Step 5: Wire Bidirectional Typed Links

Whenever you add a typed link on the new or edited record, update the inverse field on the linked record (pure inverse-link wiring does not require bumping the target's `generated.at`, per OKF v0.3 §5.2; semantic content edits always bump `generated.at`):

- `AR.satisfied_by` ↔ `DR.implements`
- `ADR.produces` ↔ `AR.established_by`
- `DDR.implements` ↔ `DR.implemented_by`
- `DDR.deviates_from` ↔ `DR.deviated_by`
- `AREF.realized_by` ↔ `DREF.realizes`
- `<Record>.supersedes` ↔ `<OldRecord>.superseded_by` (mark `<OldRecord>` `status: superseded` and bump its `generated.at` on that transition; never edit it again afterward)

## Step 6: Sync `index.md` and `log.md`

1. Update the target folder's `index.md` so it lists exact direct child files and subdirectories with each item's `description` (preserve bundle-root `index.md` frontmatter; omit frontmatter on subdirectory `index.md` files).
2. Prepend a dated entry (`## YYYY-MM-DD`, newest first) in the target folder's `log.md` naming each created or modified file.

## Step 7: Run All Deterministic Checks Locally

Run the full check suite from `$REPO_ROOT` before finishing:

```bash
cd "$REPO_ROOT"
bash scripts/check.sh
```

Every check must exit `0` before opening or updating a PR. Before requesting human review, run a fresh-context review against `$REPO_ROOT/REVIEW.md`.
