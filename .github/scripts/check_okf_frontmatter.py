#!/usr/bin/env python3
"""Check 1: OKF v0.3 & front-matter validation.

Validates:
- Bundle-root index.md has okf_version: "0.3"
- Required common frontmatter fields, actors, timestamps, and lifecycle enums
- ID matches filename prefix, folder matches type, and ID sequences have no gaps/duplicates
- Rule (AR/DR) bodies have exact required headings and <= 2 sentences in ## Rule
- generated.at is bumped when existing concept content changes relative to base ref
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import (
    ACTOR_RE,
    GOV_ROOT,
    LIFECYCLES,
    OWNER_RE,
    REPO_ROOT,
    RFC3339_RE,
    TYPED_FOLDERS,
    FrontmatterError,
    git_changed_files,
    git_merge_base,
    git_read_file,
    load_all_concepts,
    parse_frontmatter,
    resolve_base_ref,
    split_sentences,
)
from workunits import WorkUnitKind

REQUIRED_RULE_SECTIONS = ["Rule", "Rationale", "Forcing functions", "Exceptions"]
ID_TYPES = set(TYPED_FOLDERS.keys()) | {"WorkUnit"}
GLOSSARY_TYPES = {"Glossary", "Category", "Term"}
WORK_UNIT_FOLDERS = {f"architecture/work-units/{k.value}" for k in WorkUnitKind}


def _extract_h2_headings(body: str) -> list[str]:
    headings: list[str] = []
    in_fence = False
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence and line.startswith("## "):
            headings.append(line[3:].strip())
    return headings


def _extract_section_text(body: str, heading: str) -> str:
    lines = body.splitlines()
    in_fence = False
    capturing = False
    captured: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
        if not in_fence and line.startswith("## "):
            if capturing:
                break
            if line[3:].strip() == heading:
                capturing = True
                continue
        if capturing:
            captured.append(line)
    return "\n".join(captured).strip()


def run_check(gov_root: Path = GOV_ROOT, base_ref: str | None = None) -> list[str]:
    errors: list[str] = []

    # 1. Bundle root index.md must declare okf_version: "0.3"
    root_index = gov_root / "index.md"
    if not root_index.is_file():
        errors.append("Missing bundle-root index.md.")
    else:
        try:
            root_fm, _ = parse_frontmatter(root_index.read_text(encoding="utf-8"))
        except FrontmatterError as exc:
            errors.append(f"index.md: {exc}")
        else:
            if not root_fm:
                errors.append(
                    "index.md: bundle-root index.md must include OKF bundle metadata frontmatter."
                )
            elif str(root_fm.get("okf_version", "")) != "0.3":
                errors.append(
                    f'index.md: expected okf_version "0.3", got {root_fm.get("okf_version")!r}.'
                )

    docs, load_errors = load_all_concepts(gov_root)
    errors.extend(load_errors)

    seen_ids: dict[str, list[str]] = defaultdict(list)
    seen_nums: dict[tuple[str, int], list[str]] = defaultdict(list)
    seq_by_prefix: dict[str, list[int]] = defaultdict(list)

    for doc in docs:
        fm = doc.frontmatter
        rel = doc.rel_path
        rec_type = fm.get("type")

        if not isinstance(rec_type, str) or rec_type not in LIFECYCLES:
            errors.append(f"{rel}: unknown or missing `type` {rec_type!r}.")
            continue

        # Common required fields
        for req_field in ("title", "description", "tags", "generated", "status", "owner"):
            if req_field not in fm or fm[req_field] is None:
                errors.append(f"{rel}: missing required frontmatter field `{req_field}`.")

        title = fm.get("title")
        if not isinstance(title, str) or not title.strip():
            errors.append(f"{rel}: `title` must be a non-empty string.")

        tags = fm.get("tags")
        if (
            not isinstance(tags, list)
            or not tags
            or not all(isinstance(t, str) and t.strip() for t in tags)
        ):
            errors.append(f"{rel}: `tags` must be a non-empty list of strings.")

        status = fm.get("status")
        if not isinstance(status, str) or status not in LIFECYCLES[rec_type]:
            errors.append(
                f"{rel}: invalid `status` {status!r} for type `{rec_type}`; "
                f"allowed: {sorted(LIFECYCLES[rec_type])}."
            )

        owner = fm.get("owner")
        if not isinstance(owner, str) or not OWNER_RE.match(owner):
            errors.append(f"{rel}: `owner` must be a single accountable team (`team:<slug>`).")

        gen = fm.get("generated")
        if not isinstance(gen, dict):
            errors.append(f"{rel}: `generated` must be a mapping `{'{by, at}'}`.")
        else:
            gen_by = str(gen.get("by", ""))
            gen_at = str(gen.get("at", ""))
            if not ACTOR_RE.match(gen_by):
                errors.append(f"{rel}: invalid `generated.by` actor {gen_by!r}.")
            if not RFC3339_RE.match(gen_at):
                errors.append(
                    f"{rel}: `generated.at` must be an RFC 3339 date-time with explicit offset."
                )

        # Folder & ID checks
        parent_rel = Path(rel).parent.as_posix()
        if rec_type in TYPED_FOLDERS:
            expected_folder = TYPED_FOLDERS[rec_type]
            if parent_rel != expected_folder:
                errors.append(
                    f"{rel}: type `{rec_type}` must live in `{expected_folder}/`, found `{parent_rel}/`."
                )
        elif rec_type == "WorkUnit" and parent_rel not in WORK_UNIT_FOLDERS:
            errors.append(
                f"{rel}: type `WorkUnit` must live in one of {sorted(WORK_UNIT_FOLDERS)}, "
                f"found `{parent_rel}/`."
            )

        if rec_type in ID_TYPES:
            rec_id = fm.get("id")
            prefix = "WU" if rec_type == "WorkUnit" else rec_type
            pattern = re.compile(rf"^{prefix}-(\d{{3,}})$")
            match = pattern.match(rec_id) if isinstance(rec_id, str) else None
            if not match or not isinstance(rec_id, str):
                errors.append(f"{rel}: invalid or missing `id` (expected `{prefix}-NNN`).")
            else:
                num = int(match.group(1))
                canonical = f"{prefix}-{num:03d}"
                if rec_id != canonical:
                    errors.append(f"{rel}: non-canonical ID `{rec_id}`; expected `{canonical}`.")
                if not doc.path.name.startswith(f"{rec_id}-"):
                    errors.append(f"{rel}: filename `{doc.path.name}` must start with `{rec_id}-`.")
                seen_ids[rec_id].append(rel)
                seen_nums[(prefix, num)].append(f"{rec_id} ({rel})")
                seq_by_prefix[prefix].append(num)

        if rec_type in GLOSSARY_TYPES and not rel.startswith("knowledge-catalog/"):
            errors.append(
                f"{rel}: glossary type `{rec_type}` must live under `knowledge-catalog/`."
            )

        # Decision-specific checks
        if rec_type in {"ADR", "DDR"}:
            makers = fm.get("decision_makers")
            if (
                not isinstance(makers, list)
                or not makers
                or not all(isinstance(m, str) and ACTOR_RE.match(m) for m in makers)
            ):
                errors.append(
                    f"{rel}: `{rec_type}` requires non-empty `decision_makers` list of valid OKF actors."
                )
            if rec_type == "DDR":
                scope = fm.get("scope")
                if not isinstance(scope, str) or not scope.strip():
                    errors.append(f"{rel}: `DDR` requires a non-empty `scope` field.")

        # Rule body checks (AR, DR)
        if rec_type in {"AR", "DR"}:
            headings = _extract_h2_headings(doc.body)
            if headings != REQUIRED_RULE_SECTIONS:
                errors.append(
                    f"{rel}: rule body must have exact `##` headings {REQUIRED_RULE_SECTIONS}, "
                    f"found {headings}."
                )
            rule_text = _extract_section_text(doc.body, "Rule")
            sentences = split_sentences(rule_text)
            if not sentences:
                errors.append(f"{rel}: `## Rule` section must not be empty.")
            elif len(sentences) > 2:
                errors.append(
                    f"{rel}: `## Rule` must be at most 2 sentences, found {len(sentences)}."
                )

    # Duplicate IDs (exact & numeric) and contiguous sequences starting at 001
    for rec_id, paths in sorted(seen_ids.items()):
        if len(paths) > 1:
            errors.append(f"Duplicate ID `{rec_id}` across files: {paths}.")

    for (prefix, num), entries in sorted(seen_nums.items()):
        if len(entries) > 1:
            errors.append(f"Duplicate numeric ID `{prefix}-{num:03d}` across files: {entries}.")

    for prefix, nums in sorted(seq_by_prefix.items()):
        unique = sorted(set(nums))
        expected = list(range(1, len(unique) + 1))
        if unique != expected:
            errors.append(
                f"ID sequence for `{prefix}` has gaps or does not start at {prefix}-001: "
                f"found {[f'{prefix}-{n:03d}' for n in unique]}."
            )

    # Check generated.at bumped when an existing concept file changed meaningfully
    resolved_base = resolve_base_ref(REPO_ROOT, base_ref)
    if resolved_base and gov_root == GOV_ROOT:
        merge_base = git_merge_base(REPO_ROOT, resolved_base)
        for changed in git_changed_files(REPO_ROOT, resolved_base):
            if not changed.startswith("governance/design-architecture/") or not changed.endswith(
                ".md"
            ):
                continue
            p = REPO_ROOT / changed
            if not p.is_file() or p.name in {
                "index.md",
                "log.md",
                "AGENTS.md",
                "CLAUDE.md",
                "SKILL.md",
            }:
                continue
            if "/plugins/" in changed:
                continue
            old_text = git_read_file(REPO_ROOT, merge_base, changed)
            if old_text is None:
                continue  # newly added file
            try:
                old_fm, old_body = parse_frontmatter(old_text)
                new_fm, new_body = parse_frontmatter(p.read_text(encoding="utf-8"))
            except FrontmatterError:
                continue
            if not old_fm or not new_fm:
                continue
            link_only_keys = {
                "generated",
                "satisfied_by",
                "established_by",
                "implemented_by",
                "deviated_by",
                "realized_by",
            }
            old_core = {k: v for k, v in old_fm.items() if k not in link_only_keys}
            new_core = {k: v for k, v in new_fm.items() if k not in link_only_keys}
            if old_body.strip() != new_body.strip() or old_core != new_core:
                old_gen = old_fm.get("generated")
                new_gen = new_fm.get("generated")
                old_at = old_gen.get("at") if isinstance(old_gen, dict) else None
                new_at = new_gen.get("at") if isinstance(new_gen, dict) else None
                if old_at is not None and old_at == new_at:
                    errors.append(
                        f"{changed}: content changed since `{resolved_base}` without bumping `generated.at`."
                    )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate OKF v0.3 frontmatter and structure.")
    parser.add_argument("--gov-root", type=Path, default=GOV_ROOT)
    parser.add_argument(
        "--base-ref",
        default=os.environ.get("GITHUB_BASE_REF") or None,
        help="Git base ref for generated.at bump checks.",
    )
    args = parser.parse_args()

    base_ref = args.base_ref
    if base_ref and not base_ref.startswith("origin/") and os.environ.get("GITHUB_ACTIONS"):
        base_ref = f"origin/{base_ref}"

    errors = run_check(args.gov_root, base_ref=base_ref)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("OK: OKF v0.3 frontmatter, ID sequences, and rule structures are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
