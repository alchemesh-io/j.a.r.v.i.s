# Architecture Reference (`AREF`) Schema

- **Folder**: `governance/design-architecture/architecture/references/`
- **Filename**: `AREF-XXX-slug.md`
- **Meaning**: Living target-state architectural vision (technology-agnostic system capabilities, boundaries, and interactions).

## Front Matter

```yaml
---
id: AREF-001
type: AREF
title: "<Target-state vision title>"
description: "<One-sentence summary, <= 1,024 chars.>"
tags: [architecture, reference, <domain>]
generated: { by: "<actor>", at: "2026-12-20T20:45:00Z" }
status: draft                 # draft | active | deprecated
owner: "team:<slug>"
realized_by: [DREF-001]       # Optional: inverse of DREF.realizes
related_rules: [AR-001]       # Optional
related_decisions: [ADR-001]  # Optional
---
```

## Body Sections

- `## Overview` — Scope and system goals.
- `## Target architecture` — Logical building blocks, boundaries, and flows (link to diagrams in `architecture/diagrams/`).
- `## Principles and constraints` — Links to governing `AR` and `ADR` records.
- `## References` — Cross-links to `DREF`, work units, and glossary terms.
