---
id: WU-001
type: WorkUnit
kind: service
title: "Architecture Builder"
description: "Standalone diagram editor whose building blocks are work units loaded from one or several authenticated remote source repositories."
tags: [work-unit, service]
generated: { by: "agent:claude-code", at: "2027-01-01T20:50:40Z" }
status: draft
owner: "team:jarvis-platform"
repo_path: "services/architecture-builder"
runtime_tier: control-plane
depends_on: []
governed_by: []
---

## Purpose

Serves the diagram editor and the read-only catalog of work units of the declared repositories. It does not own or modify work units, stores no diagram server-side and does not authenticate its users.

## Interfaces

HTTP, read only: the editor page, the catalog, the state of each source, liveness and readiness. The source repositories are declared in a configuration file that references credentials without containing them.

## Verification

`tests/acceptance/test_architecture_builder.py` and `services/architecture-builder/tests/`.
