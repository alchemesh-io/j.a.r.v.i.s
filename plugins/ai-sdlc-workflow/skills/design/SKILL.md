---
name: design
description: Use when drafting or revising a spec.md document (Design stage of the AI SDLC) from an accepted intent.md, covering context, glossary, problems, scope, RFC 2119 constraints, design decisions, build points, test plan, acceptance criteria, rollout phases, open questions, and review game. Uses assets/spec.md and references/design-prompt.md.
metadata:
  version: "0.1.0"
---

# Design Stage (`spec.md` Writer)

Draft `intents/<feature>/spec.md` from an accepted `intent.md` following the AI SDLC workflow.

## Assets and References
- Template: `assets/spec.md`
- Design prompt: `references/design-prompt.md`
- Linter: `../plan/scripts/lint_templates.py`

## Inputs
Ask for what is missing and needed; never invent it:
- The accepted `intent.md` (required). If none is provided, say so and stop.
- Optional: codebase access or files (with repository and commit); standards for brand, security, UX, design and architecture; repository conventions and rule ids (`AR-`/`DR-`); knowledge catalog (`governance/design-architecture/knowledge-catalog/`) and work units (`governance/design-architecture/architecture/work-units/`).

## Rules
- **Data:** No patient, health, or personal data and no secrets in the conversation or in the file. Check every line before delivery for e-mail addresses (except `example.com`), phone numbers, national ids, IBAN/card numbers, dates of birth, patient/record ids, private keys, and tokens.
- **No fabrication:** Never invent a fact, a person, a job title, a URL, a commit, a rule id, an approval, or a decision.
- **No self-approval:** Gates are human decisions. Never use `Decided` or `Accepted` as a decision kind in a first draft.
- **Missing inputs:**
  - No codebase: write `None attached` in section 2, state in section 1 that file/route/table names are proposed (not verified).
  - No standard for an axis: state it once in section 2 and once in the closing report.
  - No knowledge catalog or work-unit match: write `Ref: none (checked knowledge-catalog & work-units)` for that glossary term (never invent paths or URLs).
  - Contradictions between policies: pick a side, mark `Contradiction` or `Cannot fully satisfy`, quote both sources, and name who confirms it.
- **Template headings:** Keep every heading from `assets/spec.md` in order and remove every `<...>`.

## Process
`plan` -> `intent.md` (draft) -> human review in a pull request, merged, and Plan gate approved by a product manager -> `design` -> `spec.md` (draft) -> human review in a pull request, approved by a product manager AND (an engineering manager or a tech lead).

Do not start `design` until the person confirms `intent.md` was merged and the Plan gate approved (if explicitly asked to proceed anyway, record both statuses in section 1).

## Workflow
1. Read `intent.md`, `references/design-prompt.md`, and available repo standards/governance records.
2. Draft `intents/<feature>/spec.md` from `assets/spec.md` with status `draft`. Every id cited (`R-<AXIS>-<n>`, `PB<n>`, `S<n>`, `B<n>`, `T<n>`, `Q<n>`) must be defined in the document.
3. **Lint:** Run `python3 plugins/ai-sdlc-workflow/skills/plan/scripts/lint_templates.py --doc intent=<path/to/intent.md> --doc spec=<path/to/spec.md>` and fix any reported issue in the Markdown until it exits `0`.
4. **Render & publish review artifact:** Invoke the `review-artifact` skill to render `spec.md` to HTML and publish it to the PR via GitHub Pull Request Artifacts (`gh pr-artifact publish`).
