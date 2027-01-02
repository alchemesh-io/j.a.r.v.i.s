# Work Unit (`WorkUnit`) Schema

- **Folder**: `governance/design-architecture/architecture/work-units/<kind>/`
- **Filename**: `WU-XXX-slug.md`
- **Single Source of Truth**: The Python model in `governance/design-architecture/architecture/work-units/workunits/model.py` defines valid `kind` values, statuses, and validation rules.

## Kinds (One Folder per Kind)

| `kind` | Folder | Purpose |
|---|---|---|
| `library` | `architecture/work-units/library/` | Hardware-agnostic reusable capability library (e.g., spatial scanning, voice command, movement, LLM bridge). |
| `bridge` | `architecture/work-units/bridge/` | Thin robot-specific hardware adapter translating generic contracts to a physical robot (e.g., `pycrawler-bridge`). |
| `service` | `architecture/work-units/service/` | Remote control-plane module, 3D generator backend, or MCP server. |
| `ui` | `architecture/work-units/ui/` | Operator or monitoring user interface. |
| `technology` | `architecture/work-units/technology/` | Core infrastructure, security, messaging, domotic, or IoT technology adopted by the platform. |

## Front Matter

```yaml
---
id: WU-001
type: WorkUnit
kind: bridge                  # library | bridge | service | ui | technology (MUST match parent folder)
title: "<Work unit display name>"
description: "<One-sentence summary, <= 1,024 chars.>"
tags: [work-unit, <kind>]
generated: { by: "<actor>", at: "2026-12-20T20:45:00Z" }
status: draft                 # draft | active | deprecated
owner: "team:<slug>"
repo_path: "bridges/pycrawler"
runtime_tier: edge            # edge | control-plane | backend | client
logo: "/governance/design-architecture/architecture/work-units/logos/x.svg"  # technology only: an image under logos/
depends_on: []                # Optional list of WU-XXX IDs
core_technology: WU-019       # Optional single WU-XXX ID of kind `technology`
secondary_technologies: []    # Optional list of WU-XXX IDs of kind `technology`
governed_by: [AR-001, DR-001] # Optional list of AR/DR/ADR/DDR/AREF/DREF IDs
---
```

## Logos

A `technology` may declare a `logo`: an image under `work-units/logos/` (`.svg`, `.png`, `.jpg`, `.jpeg` or `.webp`), written from the repository root. `check` fails if the file does not exist. Record where each logo comes from and its licence in `logos/SOURCES.txt`: prefer the owner's official brand asset or an open icon set (SVG Logos, Simple Icons CC0; selfh.st CC BY 4.0; Coolicons MIT). Logos are trademarks of their owners, used only to identify the technology.

## Validation

Run from repository root:

```bash
PYTHONPATH=governance/design-architecture/architecture/work-units python3 -m workunits check
```
