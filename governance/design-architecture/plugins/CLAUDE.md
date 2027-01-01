# Plugin Tooling Rules

Conventions for plugins under `governance/design-architecture/plugins/`, enforced by `python3 .github/scripts/check_plugin_integrity.py`:

- Keep `.claude-plugin/plugin.json` in exact sync with directories under `skills/`, and match each `SKILL.md` frontmatter `name` to its directory name.
- Keep every `SKILL.md` under 500 lines (move detailed schemas to `references/` and templates to `assets/`) and include a `Dockerfile` per skill for OCI packaging.
- Write each `SKILL.md` `description` as trigger conditions ("Use before..." / "Use when...") and resolve the `alchemesh-robotic` clone root explicitly rather than assuming `cwd` is the repo root.
- Keep `architecture-design-reference` passive, `architecture-design-authoring` as the sole write workflow, and `architecture-design-knowledge-explorer` strictly read-only.
- Do not hand-edit `architecture-design-reference/references/okf.md`; update it only by re-vendoring upstream `open-knowledge-format/open-knowledge-format/SPEC.md` and updating its header.
