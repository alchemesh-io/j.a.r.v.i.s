#!/usr/bin/env python3
"""Check 7: Plugin and skill integrity.

Validates:
- `.claude-plugin/marketplace.json` exists and every registered plugin resolves
- Every `plugin.json` lists only skills that exist, and every skill directory is listed
- Each skill's `SKILL.md` frontmatter `name` equals its directory name
- Each skill directory contains a `Dockerfile`
- Each `SKILL.md` is strictly under 500 lines
- No unused `arctl init skill` boilerplate remains (`hello_world.py`, `README_ASSETS.md`, `example_guide.md`)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import GOV_ROOT, REPO_ROOT, FrontmatterError, parse_frontmatter

MAX_SKILL_LINES = 500
DISALLOWED_BOILERPLATE = {"hello_world.py", "README_ASSETS.md", "example_guide.md"}


def _marketplace_manifests(repo_root: Path) -> list[Path]:
    """Return plugin.json paths for plugins registered in `.claude-plugin/marketplace.json`."""
    path = repo_root / ".claude-plugin" / "marketplace.json"
    try:
        entries = json.loads(path.read_text(encoding="utf-8")).get("plugins", [])
    except (OSError, json.JSONDecodeError, AttributeError):
        return []
    found: list[Path] = []
    for entry in entries:
        src = entry.get("source") if isinstance(entry, dict) else None
        if isinstance(src, str) and src:
            manifest = (repo_root / src).resolve() / ".claude-plugin" / "plugin.json"
            if manifest.is_file():
                found.append(manifest)
    return found


def run_check(repo_root: Path = REPO_ROOT, gov_root: Path = GOV_ROOT) -> list[str]:
    errors: list[str] = []

    marketplace_path = repo_root / ".claude-plugin" / "marketplace.json"
    if not marketplace_path.is_file():
        errors.append("Missing `.claude-plugin/marketplace.json`.")
    else:
        try:
            mp = json.loads(marketplace_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f".claude-plugin/marketplace.json: invalid JSON: {exc}")
        else:
            plugins_list = mp.get("plugins")
            if not isinstance(plugins_list, list) or not plugins_list:
                errors.append(
                    ".claude-plugin/marketplace.json: `plugins` must be a non-empty list."
                )
            else:
                for entry in plugins_list:
                    src = entry.get("source") if isinstance(entry, dict) else None
                    if not isinstance(src, str) or not src:
                        errors.append(
                            f".claude-plugin/marketplace.json: plugin entry missing `source`: {entry!r}."
                        )
                        continue
                    plugin_dir = (repo_root / src).resolve()
                    if not (plugin_dir / ".claude-plugin" / "plugin.json").is_file():
                        errors.append(
                            f".claude-plugin/marketplace.json: source `{src}` missing `.claude-plugin/plugin.json`."
                        )

    plugins_root = gov_root / "plugins"
    if not plugins_root.is_dir():
        errors.append("Missing `governance/design-architecture/plugins/` directory.")
        return errors

    plugin_manifests = sorted(plugins_root.glob("*/.claude-plugin/plugin.json"))
    # Plugins registered in the marketplace outside the governance tree (e.g. `plugins/`)
    # get the same skill, Dockerfile, name and line-limit checks.
    known = {m.resolve() for m in plugin_manifests}
    for extra in _marketplace_manifests(repo_root):
        if extra.resolve() not in known:
            plugin_manifests.append(extra)
            known.add(extra.resolve())
    if not plugin_manifests:
        errors.append(
            "No plugin manifests found under `governance/design-architecture/plugins/*/.claude-plugin/plugin.json`."
        )
        return errors

    for manifest_path in plugin_manifests:
        plugin_dir = manifest_path.parent.parent
        rel_plugin = plugin_dir.relative_to(repo_root).as_posix()
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{rel_plugin}/.claude-plugin/plugin.json: invalid JSON: {exc}")
            continue

        declared_skills = manifest.get("skills")
        if not isinstance(declared_skills, list) or not declared_skills:
            errors.append(f"{rel_plugin}: `plugin.json` must declare a non-empty `skills` list.")
            continue

        skills_dir = plugin_dir / "skills"
        if not skills_dir.is_dir():
            errors.append(f"{rel_plugin}: missing `skills/` directory.")
            continue

        declared_dirs: set[Path] = set()
        for skill_rel in declared_skills:
            if not isinstance(skill_rel, str):
                errors.append(f"{rel_plugin}: non-string skill entry {skill_rel!r}.")
                continue
            sdir = (plugin_dir / skill_rel).resolve()
            if not sdir.is_dir():
                errors.append(
                    f"{rel_plugin}: `plugin.json` lists `{skill_rel}`, which does not exist."
                )
                continue
            declared_dirs.add(sdir)

        actual_dirs = {
            d.resolve() for d in skills_dir.iterdir() if d.is_dir() and not d.name.startswith(".")
        }

        unregistered = sorted(actual_dirs - declared_dirs)
        for u in unregistered:
            errors.append(
                f"{rel_plugin}: skill directory `{u.name}` exists in `skills/` but is not listed in `plugin.json`."
            )

        for sdir in sorted(declared_dirs):
            srel = sdir.relative_to(repo_root).as_posix()
            skill_md = sdir / "SKILL.md"
            dockerfile = sdir / "Dockerfile"

            if not dockerfile.is_file():
                errors.append(f"{srel}: missing required `Dockerfile`.")

            if not skill_md.is_file():
                errors.append(f"{srel}: missing required `SKILL.md`.")
            else:
                text = skill_md.read_text(encoding="utf-8")
                line_count = len(text.splitlines())
                if line_count >= MAX_SKILL_LINES:
                    errors.append(
                        f"{srel}/SKILL.md: {line_count} lines (must be strictly under {MAX_SKILL_LINES})."
                    )
                try:
                    fm, _ = parse_frontmatter(text)
                except FrontmatterError as exc:
                    errors.append(f"{srel}/SKILL.md: {exc}")
                else:
                    if not fm:
                        errors.append(f"{srel}/SKILL.md: missing YAML frontmatter.")
                    else:
                        if fm.get("name") != sdir.name:
                            errors.append(
                                f"{srel}/SKILL.md: frontmatter `name` ({fm.get('name')!r}) "
                                f"must equal directory name ({sdir.name!r})."
                            )
                        desc = fm.get("description")
                        if not isinstance(desc, str) or not desc.strip():
                            errors.append(f"{srel}/SKILL.md: missing non-empty `description`.")

            for p in sdir.rglob("*"):
                if p.is_file() and p.name in DISALLOWED_BOILERPLATE:
                    errors.append(
                        f"{p.relative_to(repo_root).as_posix()}: remove unused boilerplate file."
                    )

    # Validate repo-level Claude Code & Antigravity harness configuration
    errors.extend(_check_agent_harness(repo_root))

    return errors


REQUIRED_DENY_RULES = {
    "Read(/.env)",
    "Read(.env)",
    "Bash(git * --hard*)",
    "Bash(git push --force*)",
    "Bash(git push * --force*)",
    "Bash(git push -f)",
    "Bash(git push -f *)",
    "Bash(git push * -f)",
    "Bash(git push * -f *)",
    "Bash(gh pr merge *)",
    "Edit(/.claude/hooks/**)",
    "Write(/.claude/hooks/**)",
    "Edit(/.claude/settings*.json)",
    "Write(/.claude/settings*.json)",
    "Edit(/scripts/check.sh)",
    "Write(/scripts/check.sh)",
    "Edit(/scripts/cloud-setup.sh)",
    "Write(/scripts/cloud-setup.sh)",
    "Edit(/.github/scripts/**)",
    "Write(/.github/scripts/**)",
    "Edit(/.github/workflows/**)",
    "Write(/.github/workflows/**)",
    "Edit(/REVIEW.md)",
    "Write(/REVIEW.md)",
    "Edit(/.github/CODEOWNERS)",
    "Write(/.github/CODEOWNERS)",
}


ALL_GREENS_RE = re.compile(r"uses:\s*\S*all-greens\b")
ALWAYS_RE = re.compile(r"^if:\s*always\(\)\s*$")


def _skip_condition_errors(wf_rel: str, text: str) -> list[str]:
    """Reject skip conditions in required workflows.

    The one exception is `if: always()` on a job that uses the all-greens action: the aggregator must run
    even when a dependency failed, otherwise GitHub skips it and a skipped required check counts as passed.
    Any other `if:` (a path, branch or event condition) and any `paths:` filter stays forbidden.
    """
    errors: list[str] = []
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith(("if:", "paths:", "paths-ignore:")):
            continue
        if ALWAYS_RE.match(stripped) and _job_uses_all_greens(lines, idx):
            continue
        errors.append(
            f"{wf_rel}: do not add `{stripped.split(':')[0]}:` skip conditions to required CI workflows "
            "(skipped jobs count as passed in branch protection; only `if: always()` on an all-greens job is allowed)."
        )
    return errors


def _job_uses_all_greens(lines: list[str], idx: int) -> bool:
    """True when the job that owns line `idx` (same 4-space job indent) has a step using all-greens."""
    indent = len(lines[idx]) - len(lines[idx].lstrip())
    start = idx
    while start > 0 and not (
        lines[start - 1].strip() and len(lines[start - 1]) - len(lines[start - 1].lstrip()) < indent
    ):
        start -= 1
    end = idx + 1
    while end < len(lines) and (
        not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) >= indent
    ):
        end += 1
    return any(ALL_GREENS_RE.search(ln) for ln in lines[start:end])


def _is_executable(repo_root: Path, script_rel: str) -> bool:
    if os.name != "nt":
        return bool((repo_root / script_rel).stat().st_mode & 0o111)
    # Windows has no executable bit on disk: read the mode recorded in git.
    staged = subprocess.run(
        ["git", "ls-files", "--stage", "--", script_rel],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return staged.stdout.startswith("100755 ")


def _check_agent_harness(repo_root: Path) -> list[str]:
    errors: list[str] = []

    for script_rel in ("scripts/check.sh", "scripts/cloud-setup.sh", ".claude/hooks/stop-check.sh"):
        script_path = repo_root / script_rel
        if not script_path.is_file():
            errors.append(f"Missing `{script_rel}`.")
        elif not _is_executable(repo_root, script_rel):
            errors.append(f"`{script_rel}` must be executable (`chmod +x`).")

    review_md = repo_root / "REVIEW.md"
    if not review_md.is_file():
        errors.append("Missing root `REVIEW.md`.")

    acceptance_dir = repo_root / "tests" / "acceptance"
    if not acceptance_dir.is_dir() or not list(acceptance_dir.glob("test_*.py")):
        errors.append("Missing acceptance tests under `tests/acceptance/test_*.py`.")

    workflows_dir = repo_root / ".github" / "workflows"
    ci_yml = workflows_dir / "ci.yml"
    if not ci_yml.is_file():
        errors.append("Missing `.github/workflows/ci.yml`.")
    else:
        ci_text = ci_yml.read_text(encoding="utf-8")
        if "scripts/check.sh" not in ci_text:
            errors.append(".github/workflows/ci.yml: must run `scripts/check.sh`.")

    required_workflows = [ci_yml, *sorted(workflows_dir.glob("check-*.yml"))]
    for wf in required_workflows:
        if not wf.is_file():
            continue
        wf_rel = wf.relative_to(repo_root).as_posix()
        errors.extend(_skip_condition_errors(wf_rel, wf.read_text(encoding="utf-8")))

    claude_skills_dir = repo_root / ".claude" / "skills"
    if not claude_skills_dir.is_dir():
        errors.append("Missing `.claude/skills/` directory.")
    else:
        for req_skill in ("verify", "review-pr"):
            sdir = claude_skills_dir / req_skill
            skill_md = sdir / "SKILL.md"
            if not skill_md.is_file():
                errors.append(f"Missing `.claude/skills/{req_skill}/SKILL.md`.")
                continue
            text = skill_md.read_text(encoding="utf-8")
            if len(text.splitlines()) >= MAX_SKILL_LINES:
                errors.append(
                    f".claude/skills/{req_skill}/SKILL.md: exceeds {MAX_SKILL_LINES} lines."
                )
            try:
                fm, _ = parse_frontmatter(text)
            except FrontmatterError as exc:
                errors.append(f".claude/skills/{req_skill}/SKILL.md: {exc}")
            else:
                if not fm or fm.get("name") != req_skill:
                    errors.append(
                        f".claude/skills/{req_skill}/SKILL.md: frontmatter `name` must equal `{req_skill}`."
                    )
                if (
                    not fm
                    or not isinstance(fm.get("description"), str)
                    or not fm["description"].strip()
                ):
                    errors.append(
                        f".claude/skills/{req_skill}/SKILL.md: missing non-empty `description`."
                    )

    settings_path = repo_root / ".claude" / "settings.json"
    if not settings_path.is_file():
        errors.append("Missing `.claude/settings.json`.")
    else:
        try:
            settings = json.loads(settings_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f".claude/settings.json: invalid JSON: {exc}")
        else:
            if "sandbox" in settings:
                errors.append(
                    ".claude/settings.json: do not declare `sandbox` in repo settings "
                    "(it can override or loosen a developer's personal ~/.claude/settings.json sandbox)."
                )
            perms = settings.get("permissions") or {}
            if perms.get("ask"):
                errors.append(
                    ".claude/settings.json: do not put `permissions.ask` in repo settings "
                    "(cloud sessions hang waiting for interactive approval)."
                )
            deny = set(perms.get("deny") or [])
            missing_deny = sorted(REQUIRED_DENY_RULES - deny)
            if missing_deny:
                errors.append(
                    f".claude/settings.json: missing required deny rules: {missing_deny}."
                )
            stop_hooks = ((settings.get("hooks") or {}).get("Stop")) or []
            if not stop_hooks:
                errors.append(".claude/settings.json: missing `hooks.Stop` verification hook.")

    agents_skills = repo_root / ".agents" / "skills.json"
    if not agents_skills.is_file():
        errors.append("Missing `.agents/skills.json` for native Antigravity skill discovery.")
    else:
        try:
            cfg = json.loads(agents_skills.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f".agents/skills.json: invalid JSON: {exc}")
        else:
            entries = cfg.get("entries")
            if not isinstance(entries, list) or not entries:
                errors.append(".agents/skills.json: `entries` must be a non-empty list.")
            else:
                for entry in entries:
                    p = entry.get("path") if isinstance(entry, dict) else None
                    if not isinstance(p, str) or not (repo_root / p).is_dir():
                        errors.append(f".agents/skills.json: entry path `{p}` does not exist.")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate plugin, skill, and agent harness integrity."
    )
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--gov-root", type=Path, default=GOV_ROOT)
    args = parser.parse_args()

    errors = run_check(args.repo_root, args.gov_root)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print(
        "OK: plugin manifests, skill names, Dockerfiles, SKILL.md line limits, "
        "and agent harness setup are valid."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
