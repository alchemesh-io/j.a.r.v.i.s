---
id: AR-XXX
type: AR
title: "<Concise architecture rule title>"
description: "<One-sentence summary of the standing principle (<= 1,024 chars).>"
tags: [architecture, <domain>]
generated: { by: "<actor>", at: "YYYY-MM-DDTHH:MM:SSZ" }
status: under_discussion
owner: "team:<slug>"
established_by: [ADR-XXX]
satisfied_by: []
forcing_functions: [FF-1]
---

## Rule

<One to two sentences stating the standing architecture principle using MUST / MUST NOT.>

## Rationale

<Why this rule exists. Give an abstract example first, then concrete examples from alchemesh-robotic.>

## Forcing functions

### FF-1 — deterministic — <what it checks>
<One line describing the violation this check catches.>

```forcing:deterministic
# runnable from the repo root; exit 0 = compliant, non-zero = violation
python3 -c "import sys; sys.exit(0)"
```

## Exceptions

<Documented governance path for exceptions, or None.>
