---
name: plan
description: Use when drafting or revising an intent.md document (Plan stage of the AI SDLC) describing a feature's problem, proposed outcome, affected users and systems, constraints, open questions, and review game. Uses assets/intent.md and scripts/lint_templates.py.
metadata:
  version: "0.1.0"
---

# Plan Stage (`intent.md` Writer)

Draft `intents/<feature>/intent.md` for one feature following the AI SDLC workflow.

## Assets and Scripts
- Template: `assets/intent.md`
- Linter: `scripts/lint_templates.py`

## Inputs
Ask for what is missing and needed; never invent it:
- Feature name, originator (name or login, team).
- Optional source (a page, a ticket, a diagram, or the originator's words).

## Rules
- **Data:** No patient, health, or personal data and no secrets in the conversation or in the file. Use synthetic or generalised examples only. Check every line for e-mail addresses (except `example.com`), phone numbers, national ids, IBAN/card numbers, dates of birth, patient/record ids, private keys, and tokens.
- **No fabrication:** Never invent a fact, a person, a job title, a URL, a commit, a rule id, an approval, or a decision.
- **No self-approval:** Gates are human decisions. Never approve anything.
- **Template headings:** Keep every heading from `assets/intent.md` in order and remove every `<...>`. Keep the `## Review game` section compatible with the review page.

## Process
`plan` -> `intent.md` (draft) -> human review in a pull request, merged, and Plan gate approved by a product manager -> `design` -> `spec.md` (draft).

One stage per run. Do not start `design` until the person confirms that `intent.md` was merged and the Plan gate approved (or explicitly instructs you to proceed anyway, in which case record both statuses in section 1 of the spec).

## Workflow
1. **Listen.** Let the originator describe the problem in their own words. Restate it in one or two sentences and ask whether you got it right.
2. **Brainstorm until concrete.** Ask a few analyst questions at a time covering scope, users/systems, constraints, success criteria, current cost/state, and existing decisions.
3. **Track unanswered items.** Every unanswered item becomes an Open question or `Assumed: <answer>. Confirm with <role>.` (never invent a job title).
4. **Unattended runs.** Do not simulate the originator. Make the first Open question `Restatement not confirmed by the originator (no person available). Confirm with the originator.` Keep assumptions out of `## Problem`, `## Proposed outcome`, and `## Constraints`.
5. **Write `intent.md`** from `assets/intent.md` with status `draft`.
6. **Lint:** Run `python3 plugins/ai-sdlc-workflow/skills/plan/scripts/lint_templates.py --doc intent=<path/to/intent.md>` and fix any reported issue in the Markdown until it exits `0`.
7. **Render & publish review artifact:** Invoke the `review-artifact` skill to render `intent.md` to HTML and publish it to the PR via GitHub Pull Request Artifacts (`gh pr-artifact publish`).
