# Design Decision Record (`DDR`) Schema

- **Folder**: `governance/design-architecture/design/decisions/`
- **Filename**: `DDR-XXX-slug.md`
- **Meaning**: Technology- and component-scoped design decision that implements or explicitly deviates from a Design Rule (`DR`).

## Front Matter

```yaml
---
id: DDR-001
type: DDR
title: "<Component design decision title>"
description: "<One-sentence summary of the decision, <= 1,024 chars.>"
tags: [design, decision, <component>]
generated: { by: "<actor>", at: "2026-12-20T20:45:00Z" }
status: proposed                 # proposed | accepted | deprecated | superseded
owner: "team:<slug>"
decision_makers: ["human:<id>"]
scope: "<component-or-work-unit>"
implements: [DR-001]             # Inverse of DR.implemented_by
deviates_from: []                # Inverse of DR.deviated_by
supersedes: []                   # Optional: [DDR-XXX]
superseded_by: []                # Optional: [DDR-YYY]
---
```

## Body Sections

- `## Context` — Component constraints, hardware/runtime limits, and goals.
- `## Decision` — Concrete mechanism, interfaces, and protocols chosen for `scope`.
- `## Consequences` — Implementation trade-offs, operational impact, and migration notes.
- `## Alternatives considered` — Concrete alternatives evaluated and why they were rejected.
