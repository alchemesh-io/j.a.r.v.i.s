# ai-sdlc-workflow plugin

AI SDLC workflow skills for drafting, linting, rendering, and publishing reviewable `intent.md` and `spec.md` artifacts on pull requests.

| Skill | Purpose |
|---|---|
| `plan` | Drafts `intent.md` (Plan stage) and lints templates/documents with `scripts/lint_templates.py`. |
| `design` | Drafts `spec.md` (Design stage) from an accepted `intent.md`. |
| `build` | Provides the Build-stage `assets/plan.md` template validated by `lint_templates.py` and `test_render_review.py`. |
| `review-artifact` | Renders `intent.md`, `spec.md`, or `plan.md` into a deterministic self-contained HTML review page via `scripts/render_review.py` and publishes it to the pull request via GitHub Pull Request Artifacts (`gh pr-artifact publish`). |

Register via `.claude-plugin/marketplace.json` (plugin `ai-sdlc-workflow`).
