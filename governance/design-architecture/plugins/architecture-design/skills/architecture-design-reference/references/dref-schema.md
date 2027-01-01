# Design Reference (`DREF`) Schema

- **Folder**: `governance/design-architecture/design/references/`
- **Filename**: `DREF-XXX-slug.md`
- **Meaning**: Living implementation reference describing concrete components, interfaces, protocols, and end-to-end pipelines.

## Front Matter

```yaml
---
id: DREF-001
type: DREF
title: "<Implementation reference title>"
description: "<One-sentence summary, <= 1,024 chars.>"
tags: [design, reference, <domain>]
generated: { by: "<actor>", at: "2026-12-20T20:45:00Z" }
status: draft                 # draft | active | deprecated
owner: "team:<slug>"
realizes: [AREF-001]          # Optional: inverse of AREF.realized_by
related_rules: [DR-001]       # Optional
related_decisions: [DDR-001]  # Optional
---
```

## Body Sections

- `## Overview` — Concrete use case and scope.
- `## Component design` — Abstract pattern first, then concrete modules and hardware/software bindings.
- `## Interfaces and contracts` — Message schemas, transports, and adaptation boundaries.
- `## References` — Cross-links to `AREF`, `DDR`, work units, diagrams, and glossary terms.
