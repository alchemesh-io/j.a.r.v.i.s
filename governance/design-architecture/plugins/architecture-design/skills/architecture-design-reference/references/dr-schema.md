# Design Rule (`DR`) Schema

- **Folder**: `governance/design-architecture/design/rules/`
- **Filename**: `DR-XXX-slug.md`
- **Meaning**: Concrete implementation pattern (the *how*) that satisfies one or more Architecture Rules.

## Front Matter

```yaml
---
id: DR-001
type: DR
title: "<Concise design rule title>"
description: "<One-sentence summary, <= 1,024 chars.>"
tags: [design, <domain>]
generated: { by: "<actor>", at: "2026-12-20T20:45:00Z" }
status: under_discussion   # under_discussion | active | deprecated | superseded
owner: "team:<slug>"
implements: [AR-001]       # Inverse of AR.satisfied_by (required, non-empty)
implemented_by: [DDR-001]  # Optional: inverse of DDR.implements
deviated_by: []            # Optional: inverse of DDR.deviates_from
forcing_functions: [FF-1]  # Every FF-N heading under ## Forcing functions
supersedes: []             # Optional: [DR-XXX]
superseded_by: []          # Optional: [DR-YYY]
---
```

## Required Body Structure (Exact Headings)

A `DR` body MUST contain **exact** top-level `##` sections in this order:

1. `## Rule` — At most **two sentences** stating the concrete pattern or contract.
2. `## Rationale` — Why this mechanism satisfies the parent `AR` (start with an abstract example, then concrete ones).
3. `## Forcing functions` — Same contract as `AR`: `### FF-N — <deterministic|llm> — <name>` + fenced `forcing:deterministic` / `forcing:llm` block, or `_None yet — <reason>_` while `under_discussion`.
4. `## Exceptions` — Conditions under which a `DDR` may record `deviates_from`.
