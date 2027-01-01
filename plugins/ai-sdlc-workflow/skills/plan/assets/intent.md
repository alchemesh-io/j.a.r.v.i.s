# Intent: <feature name>
Author: <originator's name or GitHub login> (<team>). Drafted by: <JARVIS task id> (<stage>). Status: draft.
<Optional line "Source: " naming what triggered the idea (a page, a ticket, the originator's words in the task notes). Never a patient or personal detail.>

## Problem
<One sentence: who has the problem today, in the originator's terms.>
- <One fact per bullet, stated by the originator or shown by a source: what exists today, what is missing, what it costs. A likely but unstated fact goes under Open questions.>

## Proposed outcome
<One sentence: SYSTEM lets WHO do WHAT, through HOW. Then bullets. Group under ### sub-headings only when there are two themes or more; add a Stage, What happens, Artifact, Human gate table only when the outcome has steps; name the role that accepts each step.>
<**Out of scope**: what the originator excluded. Omit the line when nothing was excluded.>

## Affected users and systems
- <**People**: the roles who have the problem, decide, or approve.>
- <**System name**: what changes in it. One bullet per system or team.>

## Constraints
- <One rule per bullet that must stay true for this feature, stated by the originator or imposed by a named source: data, security, authentication, budget, deadline, migration, coexistence. Not a restatement of the outcome, not a rule about writing this document.>
<Optional, only for decisions already taken: a sub-heading "### Decisions taken in review", then "1. **Label**: decision, who took it and when.">

## Open questions
- <One question per bullet, ending with who can answer it (a role from Affected users and systems, or the originator). Unattended run: "Assumed: ANSWER. Confirm with ROLE." Or write "None at this stage.">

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
