# Plan: <feature name> (from intent.md <date>, spec.md <date, or drop "spec.md" if you had none>)

Author: JARVIS task <id> (build). Status: draft. Implements <[spec.md](spec.md) (PR #n), or the source you actually had> and <[intent.md](intent.md) (PR #n)>. Code: <spot-checked at main <commit>, or "not read; paths are proposals">. No patient, health or personal data, and no secrets.

**<Standing rule, one sentence: what must keep working for existing users. Drop this line if there is none.>**

## Decisions and technical specification
<One card per design decision of the spec (S<n>) and per point the spec left for the Build phase (B<n>), in the spec's order. A decision first taken in this plan gets D<n>. Say which item of the order of work builds it.>

### <S1>. <Decision title>
**Selected:** <the choice, in one or two sentences>.

**Technical specification:**
- <What is built, concrete enough to review: tables and fields, routes and status codes, components, configuration with defaults, failure and retry behaviour. Real file names, or marked as proposed>.

**Discarded:**
- <High-level option not chosen>. Rejected because <reason>.

**Built by:** <item ids>. **Spec:** <constraint ids and decision or point id>.

## Files that change

Paths are relative to `<folder>`. One block per reason for change; each file has an action: create, update, rename or delete. Names of new files are proposals.

### F<n>. <Reason for the change, e.g. One root toolchain file>

**Why:** <S1, R-ENV-1>. **Built by:** <P1.1>.

| File | Action | What changes |
|---|---|---|
| `<path>` | <create, update or delete> | <what is added, changed or removed, in one sentence> |
| `<old path>` → `<new path>` | rename | <what moves and what changes inside> |

### Shared files

Never edited by two items at once: `<path>`, `<path>`<, and the migration chain if there is one>.

## Order of work
Each item is one future task: what it produces, the check that gates it, and what it waits for. Items marked ‖ touch no file that another item open at the same time touches. The review page draws the items as a graph, so every `After:` names real item ids. Every pull request is a draft with signed commits; no worker merges.

### P<n>. <Phase title>
<One sentence: how this phase ships, and what it waits for if not the previous phase's docs item.>
1. **P<n>.1** <What it produces, naming any shared file it edits>. Check: <how it is verified: test, command, screenshot>. After: <item ids; leave out "After:" only if it can start as soon as the Build gate passes>. <‖ only if parallel>
2. **P<n>.2** <Docs for this phase>. Check: <how it is reviewed>. After: <the items above>.

## Risks
The backend reads this block (P4.1, R-STG-7).
```
Impact: <low | high>
Rules challenged: <AR/DR ids, or none found>
Unknown decisions: <ids, or none>
Sign-off required: <engineer | decision authority (technical lead and architect)>
```
<Which AR/DR rules were read in full and which by title only; or "No AR/DR rules were available, so 'none found' is unchecked." Unknown decisions lists only open decisions an item depends on; any listed id, or any rule challenged, makes Impact high and Sign-off decision authority.>

**What would it break.**
- *<What breaks.>* <Why nothing errors when it does, and which item handles it.>

**Riskiest step.** <Item ids>: <why it is the riskiest>. Mitigations: <…>.

**Option not chosen.** <The option>. Rejected because <…>. Also not chosen: <…>.

**Decisions.**

| Id | Decision | Confirmed by | Status |
|---|---|---|---|
| <spec id S/B/Q<n>, or D<n> if new here> | <decision> | <name, date; or none yet> | <Open, Proposed, Out of scope, or Confirmed> |

Not checked: <what was not verified, including any missing source: no spec, no code, no rules>.

## Proof

### Acceptance criteria

| Criterion | Owned by | Checked by |
|---|---|---|
| <what must hold, or an R- id> | <P1.2, P1.4> | <test id or command> |

### Tests

| Kind | What it checks | Items | Run by |
|---|---|---|---|
| <unit, workflow, render or manual> | <what, with synthetic data only> | <P1.3> | <CI or a role> |

### Must keep working

| Flow | Guarded by |
|---|---|
| <existing flow> | <the test or item that shows it still works> |

### Rollout

- <order, flags, what stays off until when>.

### Done per phase

- **P<n>:** <what must be true before the next phase starts>.

## Review game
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
