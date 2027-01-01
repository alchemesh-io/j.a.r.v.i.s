---
name: review-artifact
description: Use when rendering an AI SDLC Markdown document (intent.md, spec.md, or plan.md) into a deterministic self-contained HTML review page with render_review.py and publishing it to the pull request using GitHub Pull Request Artifacts.
metadata:
  version: "0.1.0"
---

# Review Artifact Renderer and PR Publisher

Render `intent.md`, `spec.md`, or `plan.md` as a deterministic, self-contained HTML review page and **publish it to the pull request** using [GitHub Pull Request Artifacts](https://docs.github.com/en/pull-requests/reference/pull-request-artifacts).

## Scripts and References
- Renderer: `scripts/render_review.py` (Python 3 stdlib only, no network)
- Renderer tests: `scripts/test_render_review.py`
- Example task graph: `references/graph.example.json`
- Template linter: `../plan/scripts/lint_templates.py`

## Rules
- **Source of truth:** The Markdown in the pull request stays the source of truth. Never hand-edit the generated HTML; fix the Markdown and regenerate.
- **Data check:** Before rendering or publishing, verify the Markdown contains no patient, health, or personal data and no secrets. If unsure, stop and ask.
- **Mandatory PR publication:** Whenever a pull request exists for the document, you MUST publish the rendered HTML artifact to that pull request using GitHub Pull Request Artifacts (reference: https://docs.github.com/en/pull-requests/reference/pull-request-artifacts).

## Workflow

1. **Lint the Markdown source first:**
   ```bash
   python3 plugins/ai-sdlc-workflow/skills/plan/scripts/lint_templates.py \
     --doc intent=path/to/intent.md \
     --doc spec=path/to/spec.md
   ```
   Fix every reported problem in the Markdown until exit code is `0`.

2. **Render the HTML review page(s):**
   ```bash
   mkdir -p /tmp/review
   python3 plugins/ai-sdlc-workflow/skills/review-artifact/scripts/render_review.py path/to/intent.md -o /tmp/review/intent.html
   python3 plugins/ai-sdlc-workflow/skills/review-artifact/scripts/render_review.py path/to/spec.md -o /tmp/review/spec.html
   ```
   Optional flags: `--graph graph.json` (for Build plans), `--label TEST` (for test renders).
   On exit code `2` (`unparseable section '<path>': <reason>`), fix that section in the Markdown and re-run.

3. **Verify renderer tests when modifying or validating the plugin:**
   ```bash
   (cd plugins/ai-sdlc-workflow/skills/review-artifact/scripts && python3 -m unittest test_render_review)
   ```

4. **Publish the HTML artifact(s) to the pull request (REQUIRED):**
   Use the `gh-pr-artifact` GitHub CLI extension (per https://docs.github.com/en/pull-requests/reference/pull-request-artifacts). Publishing with the same `--name` updates the existing artifact instead of creating a duplicate.
   ```bash
   COMMIT_OID="$(git rev-parse HEAD)"
   gh pr-artifact publish "$PR_URL" \
     --name "intent-review" \
     --commit "$COMMIT_OID" \
     /tmp/review/intent.html
   gh pr-artifact publish "$PR_URL" \
     --name "spec-review" \
     --commit "$COMMIT_OID" \
     /tmp/review/spec.html
   ```
   - Supported arguments of `gh pr-artifact publish`:
     - `PULL-REQUEST-URL` (required positional)
     - `--name NAME` (artifact name to create or update)
     - `--commit COMMIT-OID` (full commit SHA associated with the artifact)
     - `HTML-FILE` (positional HTML file to publish as a rendered report)
     - `--body-file FILE` and `--attach FILE` (for Markdown reports with attachments)
   - If the `gh-pr-artifact` extension is not installed or the GitHub account/repo does not have the Pull Request Artifacts public preview enabled, **report the exact error clearly** in the PR description and closing message, and keep the generated HTML files ready for publication once enabled. Never silently skip publication or claim it succeeded.
