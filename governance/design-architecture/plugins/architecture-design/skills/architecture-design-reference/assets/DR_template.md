---
id: DR-XXX
type: DR
title: "<Concise design rule title>"
description: "<One-sentence summary of the implementation pattern (<= 1,024 chars).>"
tags: [design, <domain>]
generated: { by: "<actor>", at: "YYYY-MM-DDTHH:MM:SSZ" }
status: under_discussion
owner: "team:<slug>"
implements: [AR-XXX]
implemented_by: []
deviated_by: []
forcing_functions: [FF-1]
---

## Rule

<One to two sentences stating the concrete design pattern or contract using MUST / MUST NOT.>

## Rationale

<Why this pattern satisfies the parent AR. Start with an abstract example, then concrete examples.>

## Forcing functions

### FF-1 — deterministic — <what it checks>
<One line describing the violation this check catches.>

```forcing:deterministic
# runnable from the repo root; exit 0 = compliant, non-zero = violation
python3 -c "import sys; sys.exit(0)"
```

## Exceptions

<Conditions under which a scoped DDR may declare deviates_from, or None.>
