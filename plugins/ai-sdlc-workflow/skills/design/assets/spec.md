# Spec: <feature name>

Author: JARVIS task <id> (Design). Status: draft. Implements [`intent.md`](intent.md) (<task that wrote the intent>, <PR #n, or "no PR" with the reason>).

## 1. Context
<Two to four sentences: what this spec turns into what, for whom, and why now. Then, in one more sentence, what it was checked against (repository and commit, conventions files, rule ids read). With no codebase, say so, and that every file, route and table name below is proposed, not verified.>

## 2. How this spec was produced
Read this first: <one sentence on how far the spec can be trusted, and on which axes>.

| Axis | What was available | What was done | Residual gap |
|---|---|---|---|
| Intent | <the accepted intent.md, and the decisions and constraints it states> | <what was taken from it, where> | <what the intent leaves silent, and which section picks a default> |
| Brand | <skill set name and version, or "No brand skill set is mapped"> | <what was applied, where> | <what a human must still check, and in which section> |
| Security | <...> | <...> | <...> |
| UX | <...> | <...> | <...> |
| Design and architecture | <...> | <...> | <...> |
| Standards | <conventions files, rules and ids read, or "None found"> | <...> | <...> |
| Codebase | <repository and commit read, or "None attached"> | <...> | <...> |

<Shared brain: consulted and what it changed, or not consulted and why.>

## 3. Glossary
Every term cites a repository knowledge-catalog page (`governance/design-architecture/knowledge-catalog/`) or work unit (`governance/design-architecture/architecture/work-units/`), found with `architecture-design-knowledge-explorer`. When neither holds the term, write `Ref: none (checked "<query>")`; a term without a `Ref:` reference is not allowed.
- **<Term>**: <definition> (section <n>). Ref: [<Catalog or Work Unit title>](<repo-relative path>).

## 4. Problems to solve
Priority: MUST (the spec fails without it), SHOULD (needed, a workaround exists), NICE (improves, may be dropped).
- **PB1** <Short description: who is affected, what goes wrong today.> Intent: [<intent section>](intent.md#<anchor>) <short quote or file at the commit read>. Impact: <what happens if it is not solved>. Priority: MUST.

## 5. Scope
### In scope
- <capability from the intent's proposed outcome>.
### Out of scope
- <item>. <Source: the intent's decision or constraint, or "spec choice" with the decision id.>

## 6. Specification constraints
Normative words follow RFC 2119. Each constraint has an id the test plan and the acceptance criteria use. One group per axis that applies; an axis that does not apply is left out and section 2 says why.

### 6.1 <Axis: Functional, Data, Security, UX, Brand, Design and architecture, Operations>
- **R-<AXIS>-1** The system SHALL <one testable claim, with defaults, limits and error codes spelled out; cite the intent decision or design decision it serves>.
- **R-<AXIS>-2** <One-line summary of a constraint that groups several rules.>
  - The system SHALL <one testable claim>.
  - The system SHALL NOT <one testable claim>.

## 7. Design
<How the constraints are met, one group per area that applies, in this order: data model, backend, API and MCP, frontend, UX and brand, reuse, operations. An area that does not apply is left out. Each group holds the decisions to follow (S), then the points the Build phase must still settle (B).>

### 7.1 <Area: Data model, Backend, API and MCP, Frontend, UX and brand, Reuse, Operations>
<One card per decision. Name real files and existing patterns to reuse, or mark names as proposed. Where two stated policies contradict, pick a side, mark it, and name who confirms it; never use `Decided` or `Accepted` in a first draft.>

#### S1. <Decision title>. *<Decision | Contradiction | Cannot fully satisfy | Deviation | Gap | Risk>.*
<Evidence: file paths at the commit read, or the intent's words quoted.>

**Decision:** <what to build or follow, concrete enough that the plan can turn it into files>.

**Because:** <the constraint ids and the policy or evidence behind it>.

**Reuses:** <existing file, component or pattern; "(unverified)" when no code was read; or "nothing: <why>">.

**Needs:** <role who confirms, and before which phase; leave this label out when nobody must act>.

#### B1. <Point title>. *<Open question | Remark | Risk>.*
<Why it matters, in one or two sentences, with the evidence. Open questions and remarks the Build plan must settle; the options are suggestions, never a closed list: the plan makes the choice and records the options it discarded.>

**Options:**
- <Option one, high level>.
- <Option two, high level>.

**Settle by:** <the plan, or the phase before which it must be answered>. **Owner:** <role>.

## 8. Test plan
<One group per kind of test, each test with a name, how it is run and what it checks. A kind that does not apply says "none:" with the reason. Synthetic data only.>

### 8.1 <Kind: Backend unit, Auth, Migration, API and MCP, Frontend and E2E, Security, Data>
- **T1 · <Test name>.** How: <tool, command or file>. What: <the behaviour or property it checks>. Covers: <constraint ids>.

## 9. Acceptance criteria
Given/when/then, at least one per constraint group, including a negative case and an idempotency or retry case. Every constraint is covered by a criterion or a test-plan bullet.

1. **<Name>.** Given <state>, when <action>, then <result>. (<constraint ids>)

## 10. Rollout
Each phase is useful alone and leaves `main` working. Phases are numbered P1, P2, ... (P0 for prerequisites) and each one carries what ships, the steps a human performs, and its own definition of done.

### P1 · <Phase title>
<What ships, with constraint ids.> Depends on: <none, or a phase id>.

**Steps**
1. **<Step, for example "Before merge: add the flag">.** <Action: the flag (default off), the data migration (additive or not, backward compatible or not, how it is tested), the rollback path, docs, config and infra with secret names, never values>. Owner: <role>.

**Definition of done**
- [ ] <constraint ids whose tests pass>.
- [ ] <decision or point that needs a recorded owner answer before this phase merges>.

### All phases
- [ ] Tests above pass in CI.
- [ ] New endpoints are in OpenAPI.
- [ ] Docs and config are updated in the same pull requests.

## 11. Open questions
- **Q1** <question>. Open. Owner: <role>. Blocks: <phase or decision ids, or nothing>.

## 12. Review game
The review page turns this section into a game. Each `A` item is a fact the reviewer learns (with the background needed to understand it) and is later asked to recall, each `K` item a decision the reviewer takes a position on (agree, disagree or defer), and one `F` item, drawn at random each time the page opens, is a question to reflect on. Keep the ids, one line per item, and fill in at least three `F` items.

### Must be aware
- **A1** <One fact the reviewer must know once the review is done, in one sentence>. Context: <Two or three sentences of background a newcomer needs to understand the fact: what the terms mean, what it is compared with, why it matters here>. Check: <The same fact as a question the reviewer should be able to answer without looking>. Where: <section or file that states it>.
- **A2** <...>

### Decisions to take a position on
- **K1** <The decision, as a question the reviewer answers agree, disagree or defer>. Owner: <role who decides if the reviewer defers>.

### Reflect on
- **F1** <A question about a concrete item of this document, naming its id (a decision, constraint, problem or phase), for example "S9 makes .claude/settings.json a session-start dependency: what breaks if it is wrong, and how would you find out?">.
- **F2** <...>
- **F3** <...>
