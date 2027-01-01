# Architecture & Design Referential

OKF v0.3 referential for `j.a.r.v.i.s` (rules, decisions, references, work units, glossary). Start from [index.md](index.md).

- Do not hand-author or hand-edit rules, decisions, references, work units, or glossary items; route every write through `architecture-design-authoring` (`plugins/architecture-design/skills/architecture-design-authoring/SKILL.md`), because it enforces folder placement, sequential IDs, front matter, bidirectional links, and `index.md`/`log.md` sync.
- Use `architecture-design-knowledge-explorer` (`plugins/architecture-design/skills/architecture-design-knowledge-explorer/SKILL.md`) for read-only Q&A so answers include record citations and enforcement gaps.
- Run `bash scripts/check.sh` from the repository root to execute all seven deterministic CI checks locally (or run any single script under `.github/scripts/`). CI, `.claude/settings.json` deny rules, and the Stop hook are the real gates; this file is guidance.
- `CLAUDE.md` imports `@AGENTS.md` so Claude Code shares this file; `GEMINI.md` is omitted because Google Antigravity reads `AGENTS.md` natively.
