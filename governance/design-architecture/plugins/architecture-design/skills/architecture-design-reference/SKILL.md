---
name: architecture-design-reference
description: Passive reference library for the alchemesh-robotic architecture & design referential. Use when looking up OKF v0.3 rules, front-matter extensions, per-type schemas (AR, DR, ADR, DDR, AREF, DREF, WorkUnit, Glossary), or copy-ready Markdown templates. Never invokes edits on its own.
---

# Architecture & Design Reference

Passive schema, specification, and template catalog for `governance/design-architecture/`.

## Resolving the Repository Clone

Never assume `cwd` is the repository root. Resolve the clone explicitly before reading any repository file:

```bash
REPO_ROOT="${ALCHEMESH_ROBOTIC_ROOT:-$(git rev-parse --show-toplevel 2>/dev/null || true)}"
if [ -z "$REPO_ROOT" ] || [ ! -d "$REPO_ROOT/governance/design-architecture" ]; then
  echo "ERROR: Set ALCHEMESH_ROBOTIC_ROOT to a local clone of alchemesh-io/alchemesh-robotic." >&2
  exit 1
fi
GOV_ROOT="$REPO_ROOT/governance/design-architecture"
REF_DIR="$GOV_ROOT/plugins/architecture-design/skills/architecture-design-reference"
```

## Bundled References (`references/`)

| File | Contents |
|---|---|
| `references/okf.md` | Verbatim vendored Open Knowledge Format (OKF) **v0.3** specification (`open-knowledge-format/open-knowledge-format@527e81a`). Do not hand-edit. |
| `references/frontmatter-extensions.md` | Governance front-matter extensions, actor conventions, lifecycles, bidirectional typed link pairs, and forcing-function rules. |
| `references/ar-schema.md` | Schema for Architecture Rules (`AR-XXX-slug.md`). |
| `references/dr-schema.md` | Schema for Design Rules (`DR-XXX-slug.md`). |
| `references/adr-schema.md` | Schema for Architecture Decision Records (`ADR-XXX-slug.md`). |
| `references/ddr-schema.md` | Schema for Design Decision Records (`DDR-XXX-slug.md`). |
| `references/aref-schema.md` | Schema for Architecture References (`AREF-XXX-slug.md`). |
| `references/dref-schema.md` | Schema for Design References (`DREF-XXX-slug.md`). |
| `references/work-unit-schema.md` | Schema for Work Units (`WU-XXX-slug.md`), backed by the Python `workunits` model. |
| `references/glossary-schema.md` | Schema for Knowledge Catalog (`Glossary`, `Category`, `Term`) with 3-level nesting limit. |

## Bundled Templates (`assets/`)

| Template | Target Folder (relative to `$GOV_ROOT`) |
|---|---|
| `assets/AR_template.md` | `architecture/rules/AR-XXX-slug.md` |
| `assets/DR_template.md` | `design/rules/DR-XXX-slug.md` |
| `assets/ADR_template.md` | `architecture/decisions/ADR-XXX-slug.md` |
| `assets/DDR_template.md` | `design/decisions/DDR-XXX-slug.md` |
| `assets/AREF_template.md` | `architecture/references/AREF-XXX-slug.md` |
| `assets/DREF_template.md` | `design/references/DREF-XXX-slug.md` |
| `assets/WU_template.md` | `architecture/work-units/<kind>/WU-XXX-slug.md` |
| `assets/GLOSSARY_TERM_template.md` | `knowledge-catalog/<category>/<slug>.md` |

## Usage

This skill is **read-only and passive**. To create or modify any record in `governance/design-architecture/`, activate `architecture-design-authoring`. To answer questions across existing records, activate `architecture-design-knowledge-explorer`.
