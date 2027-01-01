---
name: architecture-design-knowledge-explorer
description: Read-only Q&A explorer for the alchemesh-robotic architecture & design referential. Use when answering questions about architecture rules (AR), design rules (DR), decisions (ADR/DDR), references (AREF/DREF), work units (WU), glossary terms, forcing functions, or enforcement gaps. Never edits any files.
---

# Architecture & Design Knowledge Explorer (Read-Only)

Answer questions against `governance/design-architecture/` with exact citations to record IDs and repository-relative file paths.

## Hard Constraints

1. **Strictly read-only**: NEVER create, modify, rename, or delete any file. If the user asks to add or change a record, hand off to `architecture-design-authoring`.
2. **Always cite sources**: Every factual claim must cite the record ID and file path (e.g., `AR-001` at `governance/design-architecture/architecture/rules/AR-001-thin-robot-edge-boundary.md`).
3. **Always report enforcement status**: Whenever a question involves an `AR` or `DR`, explicitly state:
   - Its lifecycle `status` (`under_discussion`, `active`, `deprecated`, `superseded`).
   - Every defined forcing function (`FF-N`), its kind (`deterministic` vs `llm`), and what violation it catches.
   - **What is not yet enforced**: call out empty `forcing_functions`, `status: under_discussion` (deterministic blocks not yet gated as active), `llm`-only fallbacks (not executed by CI), or empty `satisfied_by` on an `AR`.

## Step 0: Resolve the Repository Clone Explicitly

This skill may be invoked from another repository or subdirectory. Never assume `cwd` is the `alchemesh-robotic` root. Resolve `REPO_ROOT` first:

```bash
REPO_ROOT="${ALCHEMESH_ROBOTIC_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || true)}"
if [ -z "$REPO_ROOT" ] || [ ! -d "$REPO_ROOT/governance/design-architecture" ]; then
  for candidate in \
    "$HOME/alchemesh-io/alchemesh-robotic" \
    "$HOME/src/alchemesh-robotic" \
    "$(pwd)/../alchemesh-robotic"; do
    if [ -d "$candidate/governance/design-architecture" ]; then
      REPO_ROOT="$(cd "$candidate" && pwd)"
      break
    fi
  done
fi
if [ -z "$REPO_ROOT" ] || [ ! -d "$REPO_ROOT/governance/design-architecture" ]; then
  echo "ERROR: Could not locate alchemesh-robotic clone. Set ALCHEMESH_ROBOTIC_ROOT." >&2
  exit 1
fi
GOV_ROOT="$REPO_ROOT/governance/design-architecture"
```

## Retrieval Method (Fixed 3-Stage Pipeline)

Follow these stages in order — do not blindly read every file in the repository:

### Stage 1: Front-Matter & Index Search
1. Read `$GOV_ROOT/index.md` to identify relevant domain folders (`architecture/rules/`, `design/rules/`, `architecture/decisions/`, `design/decisions/`, `architecture/references/`, `design/references/`, `architecture/work-units/`, `knowledge-catalog/`).
2. Read the relevant folder `index.md` files (progressive disclosure: title + one-sentence `description` per item).
3. Search YAML frontmatter (`id`, `type`, `title`, `description`, `tags`, `status`, `owner`, `scope`) across `$GOV_ROOT` using `rg` (or Python frontmatter inspection):
   ```bash
   rg -n "^(id|type|title|description|tags|status|owner|scope):" "$GOV_ROOT/architecture" "$GOV_ROOT/design" "$GOV_ROOT/knowledge-catalog"
   ```
4. Select the top candidate records and read them in full.

### Stage 2: Follow Typed Bidirectional Links
Starting from candidate records, traverse typed links in frontmatter to assemble complete context:
- **Superseded check first**: If a matched record has `status: superseded` or `superseded_by`, follow `superseded_by` immediately and present the current replacement as authoritative (mentioning the superseded record for historical context).
- **Principle ↔ Mechanism**: Follow `ADR.produces` ↔ `AR.established_by`, `AR.satisfied_by` ↔ `DR.implements`, and `DR.implemented_by` / `DR.deviated_by` ↔ `DDR.implements` / `DDR.deviates_from`.
- **Vision ↔ Implementation**: Follow `AREF.realized_by` ↔ `DREF.realizes`.
- **Component & Terminology context**: Follow `WorkUnit.governed_by`, `WorkUnit.depends_on`, and inline Markdown links to `knowledge-catalog/` terms.

### Stage 3: Knowledge Graph Lookup (Optional Extension)
If a generated knowledge graph index exists at `$GOV_ROOT/.graph/knowledge-graph.json` (not shipped in v1), query it for multi-hop blast-radius or orphan analysis. When absent, Stages 1 and 2 are complete and authoritative.

## Answer Format

Structure every answer concisely:
1. **Direct answer** with inline ID + relative path citations.
2. **Linked chain** (e.g., `ADR-001 → AR-001 → DR-001 → DDR-001 / WU-001`) when traversing layers.
3. **Enforcement & gaps** (required whenever rules are involved): list each `FF-N` (`deterministic` vs `llm`) and explicitly call out anything not yet enforced in CI.
