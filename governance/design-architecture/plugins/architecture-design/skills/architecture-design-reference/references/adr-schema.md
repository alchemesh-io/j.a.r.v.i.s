# Architecture Decision Record (`ADR`) Schema

- **Folder**: `governance/design-architecture/architecture/decisions/`
- **Filename**: `ADR-XXX-slug.md`
- **Meaning**: Platform-wide, technology-agnostic architectural decision that establishes principles (and typically produces `AR` records).

## Front Matter

```yaml
---
id: ADR-001
type: ADR
title: "<Decision title>"
description: "<One-sentence summary of the decision, <= 1,024 chars.>"
tags: [architecture, decision, <domain>]
generated: { by: "<actor>", at: "2026-12-20T20:45:00Z" }
status: proposed                 # proposed | accepted | deprecated | superseded
owner: "team:<slug>"             # Single accountable team for ongoing stewardship
decision_makers: ["human:<id>"]  # Actors who made/approved the decision (distinct from owner)
produces: [AR-001]               # Inverse of AR.established_by
supersedes: []                   # Optional: [ADR-XXX]
superseded_by: []                # Optional: [ADR-YYY]
---
```

## Body Sections

- `## Context` — Problem statement, constraints, and forces.
- `## Decision` — Technology-agnostic principle chosen (mechanisms belong in `DR`/`DDR`).
- `## Consequences` — Positive outcomes, trade-offs, and follow-up obligations.
- `## Alternatives considered` — Rejected options and why they were not chosen.
