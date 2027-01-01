# ADR-002: Checks are deterministic; judgment is never auto-scored

- Status: accepted
- Context: an LLM-scored readiness number is not reproducible, cannot be gated in CI, and cannot be argued with. The Doctolib Agentic Readiness Model reaches the same conclusion with execution tiers.
- Decision: tier A reads facts (files, config, API); tier B applies pattern heuristics; tier C needs judgment and is reported as `not-automated`, which counts as undecided, until a reviewed result is supplied in `.agent-readiness.json` with a reason.
- Consequences: some questions (is the documentation accurate?) are not answered by the score. Coverage is part of the level rule, so unanswered questions cost a level instead of being ignored.
