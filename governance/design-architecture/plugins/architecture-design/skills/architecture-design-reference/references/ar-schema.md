# Architecture Rule (`AR`) Schema

- **Folder**: `governance/design-architecture/architecture/rules/`
- **Filename**: `AR-XXX-slug.md` (zero-padded sequential ID, lowercase kebab-case slug)
- **Meaning**: Standing architecture principle (the *what* — technology-agnostic).

## Front Matter

```yaml
---
id: AR-001
type: AR
title: "<Concise rule title>"
description: "<One-sentence summary, <= 1,024 chars.>"
tags: [architecture, <domain>]
generated: { by: "<actor>", at: "2026-12-20T20:45:00Z" }
status: under_discussion   # under_discussion | active | deprecated | superseded
owner: "team:<slug>"
established_by: [ADR-001]  # Inverse of ADR.produces
satisfied_by: [DR-001]     # Inverse of DR.implements (empty flagged by CI)
forcing_functions: [FF-1]  # Every FF-N heading under ## Forcing functions
supersedes: []             # Optional: [AR-XXX]
superseded_by: []          # Optional: [AR-YYY] (set only when status: superseded)
---
```

## Required Body Structure (Exact Headings)

An `AR` body MUST contain **exact** top-level `##` sections in this order:

1. `## Rule` — At most **two sentences** stating the invariant clearly (use RFC 2119 MUST/MUST NOT).
2. `## Rationale` — Why this principle exists and what failure modes it prevents.
3. `## Forcing functions` — Either `_None yet — <reason>_` (only valid when `status: under_discussion` and `forcing_functions: []`), or one `### FF-N — <deterministic|llm> — <name>` entry per mechanism followed by a `forcing:deterministic` or `forcing:llm` fenced block.
4. `## Exceptions` — Explicit conditions and governance path for granted exceptions (or `None.`).
