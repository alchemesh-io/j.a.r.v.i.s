# Knowledge Catalog (Glossary) Schema

- **Folder**: `governance/design-architecture/knowledge-catalog/`
- **Concept Types**: `Glossary`, `Category`, `Term`
- **Nesting Limit**: Category folders under `knowledge-catalog/` MUST nest **at most 3 levels** deep (e.g. `knowledge-catalog/<lvl1>/<lvl2>/<lvl3>/`).

## File Layout

- `knowledge-catalog/glossary.md` — Root glossary concept (`type: Glossary`).
- `knowledge-catalog/<category>/category.md` — Category descriptor (`type: Category`).
- `knowledge-catalog/<category>/<term-slug>.md` — Individual term definition (`type: Term`).
- Every folder has `index.md` and `log.md`.

## Front Matter

```yaml
---
type: Term                    # Glossary | Category | Term
title: "<Canonical Term Name>"
description: "<One-sentence definition, <= 1,024 chars.>"
tags: [glossary, <domain>]
generated: { by: "<actor>", at: "2026-12-20T20:45:00Z" }
status: draft                 # draft | stable | deprecated
owner: "team:<slug>"
aliases: []                   # Optional list of synonyms
---
```

## Authoring Rules

- Define each shared domain concept **once** here and link to it from rules, decisions, and references.
- Terminology is load-bearing: never introduce a synonym for an existing canonical term without updating `aliases` or creating a distinct term.
