---
id: WU-001
type: WorkUnit
kind: service
title: "Architecture Builder"
description: "Standalone diagram editor whose building blocks are work units that each signed-in user loads from the remote source repositories their own account can read."
tags: [work-unit, service]
generated: { by: "agent:claude-code", at: "2027-01-01T21:21:01Z" }
status: draft
owner: "team:jarvis-platform"
repo_path: "services/architecture-builder"
runtime_tier: control-plane
depends_on: []
governed_by: []
---

## Purpose

Serves the diagram editor and the read-only catalog of work units of the declared repositories. It does not own or modify work units, and stores neither diagrams nor repository lists server-side. It authenticates users through the source host and delegates authorization to it.

## Interfaces

HTTP: the editor page, sign-in and sign-out, the catalog of the repositories a browser declares, and liveness. Sessions and user tokens are held in memory only.

## Verification

`tests/acceptance/test_architecture_builder.py` and `services/architecture-builder/tests/`.
