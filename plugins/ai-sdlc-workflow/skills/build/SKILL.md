---
name: build
description: Provides the Build-stage plan.md template asset used by lint_templates.py and test_render_review.py in the ai-sdlc-workflow plugin.
metadata:
  version: "0.1.0"
---

# Build Stage (`plan.md` Template Asset)

Holds `assets/plan.md`, the Build-stage plan template validated by `../plan/scripts/lint_templates.py` and `../review-artifact/scripts/test_render_review.py`.

## Usage
- Lint a plan:
  ```bash
  python3 plugins/ai-sdlc-workflow/skills/plan/scripts/lint_templates.py --doc plan=path/to/plan.md
  ```
- Render a plan review page (optionally with a task graph):
  ```bash
  python3 plugins/ai-sdlc-workflow/skills/review-artifact/scripts/render_review.py path/to/plan.md --graph path/to/graph.json -o /tmp/review/plan.html
  ```
