#!/usr/bin/env python3
"""Check 2: Link integrity (typed bidirectional links + Markdown links).

Validates:
- Every typed link resolves to an existing record of the expected target type
- Every forward typed link has its exact inverse on the target record
- Empty AR.satisfied_by is flagged (error for active AR, warning for under_discussion)
- Superseded records are never edited in place after being marked superseded
- All local Markdown links inside concepts resolve inside the bundle root
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import (
    GOV_ROOT,
    REPO_ROOT,
    FrontmatterError,
    as_list,
    git_changed_files,
    git_merge_base,
    git_read_file,
    load_all_concepts,
    parse_frontmatter,
    resolve_base_ref,
)

# (source_type, field, target_types, inverse_field)
BIDIRECTIONAL_PAIRS: list[tuple[str, str, set[str], str]] = [
    ("AR", "satisfied_by", {"DR"}, "implements"),
    ("DR", "implements", {"AR"}, "satisfied_by"),
    ("ADR", "produces", {"AR"}, "established_by"),
    ("AR", "established_by", {"ADR"}, "produces"),
    ("DDR", "implements", {"DR"}, "implemented_by"),
    ("DR", "implemented_by", {"DDR"}, "implements"),
    ("DDR", "deviates_from", {"DR"}, "deviated_by"),
    ("DR", "deviated_by", {"DDR"}, "deviates_from"),
    ("AREF", "realized_by", {"DREF"}, "realizes"),
    ("DREF", "realizes", {"AREF"}, "realized_by"),
]

# Unidirectional ID reference fields that still must resolve
UNIDIRECTIONAL_REFS: list[tuple[str, str, set[str]]] = [
    ("AREF", "related_rules", {"AR"}),
    ("AREF", "related_decisions", {"ADR"}),
    ("DREF", "related_rules", {"DR"}),
    ("DREF", "related_decisions", {"DDR"}),
    ("WorkUnit", "depends_on", {"WorkUnit"}),
    ("WorkUnit", "governed_by", {"AR", "DR", "ADR", "DDR", "AREF", "DREF"}),
]

MD_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def _strip_code_blocks(text: str) -> str:
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(re.sub(r"`[^`]*`", "", line))
    return "\n".join(out)


def run_check(
    gov_root: Path = GOV_ROOT,
    base_ref: str | None = None,
    strict_satisfied_by: bool = False,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    docs, load_errors = load_all_concepts(gov_root)
    errors.extend(load_errors)

    by_id = {
        str(doc.frontmatter["id"]): doc
        for doc in docs
        if isinstance(doc.frontmatter.get("id"), str)
    }

    for doc in docs:
        fm = doc.frontmatter
        rel = doc.rel_path
        rec_type = str(fm.get("type", ""))
        rec_id = str(fm.get("id", ""))

        # Check bidirectional typed links
        for src_type, field, target_types, inverse_field in BIDIRECTIONAL_PAIRS:
            if rec_type != src_type:
                continue
            for target_id in as_list(fm.get(field)):
                target = by_id.get(target_id)
                if target is None:
                    errors.append(f"{rel}: `{field}` references unknown ID `{target_id}`.")
                    continue
                target_type = str(target.frontmatter.get("type", ""))
                if target_type not in target_types:
                    errors.append(
                        f"{rel}: `{field}` target `{target_id}` has type `{target_type}`, "
                        f"expected {sorted(target_types)}."
                    )
                    continue
                inverse_vals = as_list(target.frontmatter.get(inverse_field))
                if rec_id not in inverse_vals:
                    errors.append(
                        f"{rel}: `{field}` links to `{target_id}`, but `{target.rel_path}` "
                        f"is missing inverse `{inverse_field}: [{rec_id}]`."
                    )

        # Check supersedes <-> superseded_by
        for target_id in as_list(fm.get("supersedes")):
            target = by_id.get(target_id)
            if target is None:
                errors.append(f"{rel}: `supersedes` references unknown ID `{target_id}`.")
                continue
            if str(target.frontmatter.get("type", "")) != rec_type:
                errors.append(
                    f"{rel}: `supersedes` target `{target_id}` must have the same type `{rec_type}`."
                )
            if rec_id not in as_list(target.frontmatter.get("superseded_by")):
                errors.append(
                    f"{rel}: `supersedes` `{target_id}`, but `{target.rel_path}` is missing "
                    f"`superseded_by: [{rec_id}]`."
                )
            if target.frontmatter.get("status") not in {"superseded", "deprecated"}:
                errors.append(
                    f"{target.rel_path}: superseded by `{rec_id}` but status is `{target.frontmatter.get('status')}` "
                    "(expected `superseded` or `deprecated`)."
                )

        for target_id in as_list(fm.get("superseded_by")):
            target = by_id.get(target_id)
            if target is None:
                errors.append(f"{rel}: `superseded_by` references unknown ID `{target_id}`.")
                continue
            if rec_id not in as_list(target.frontmatter.get("supersedes")):
                errors.append(
                    f"{rel}: `superseded_by` `{target_id}`, but `{target.rel_path}` is missing "
                    f"`supersedes: [{rec_id}]`."
                )

        # Check unidirectional typed references
        for src_type, field, target_types in UNIDIRECTIONAL_REFS:
            if rec_type != src_type:
                continue
            for target_id in as_list(fm.get(field)):
                target = by_id.get(target_id)
                if target is None:
                    errors.append(f"{rel}: `{field}` references unknown ID `{target_id}`.")
                elif str(target.frontmatter.get("type", "")) not in target_types:
                    errors.append(
                        f"{rel}: `{field}` target `{target_id}` has type `{target.frontmatter.get('type')}`, "
                        f"expected {sorted(target_types)}."
                    )

        # Flag empty AR.satisfied_by and enforce required non-empty DR.implements
        if rec_type == "AR" and not as_list(fm.get("satisfied_by")):
            msg = f"{rel}: AR `{rec_id}` has empty `satisfied_by` (no implementing DR)."
            if fm.get("status") == "active" or strict_satisfied_by:
                errors.append(msg)
            else:
                warnings.append(msg)

        if rec_type == "DR" and not as_list(fm.get("implements")):
            errors.append(
                f"{rel}: DR `{rec_id}` requires non-empty `implements` linking to at least one AR."
            )

        # Check local Markdown links resolve inside bundle root
        prose = _strip_code_blocks(doc.body)
        for raw_target in MD_LINK_RE.findall(prose):
            if raw_target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_no_frag = unquote(raw_target.split("#", 1)[0])
            if not target_no_frag:
                continue
            if target_no_frag.startswith("/"):
                resolved = (gov_root / target_no_frag.lstrip("/")).resolve()
            else:
                resolved = (doc.path.parent / target_no_frag).resolve()
            try:
                resolved.relative_to(gov_root.resolve())
            except ValueError:
                errors.append(f"{rel}: Markdown link `{raw_target}` escapes bundle root.")
                continue
            if not resolved.exists():
                errors.append(f"{rel}: broken Markdown link `{raw_target}`.")

    # Never edit an already-superseded record
    resolved_base = resolve_base_ref(REPO_ROOT, base_ref)
    if resolved_base and gov_root == GOV_ROOT:
        merge_base = git_merge_base(REPO_ROOT, resolved_base)
        for changed in git_changed_files(REPO_ROOT, resolved_base):
            if not changed.startswith("governance/design-architecture/") or not changed.endswith(
                ".md"
            ):
                continue
            old_text = git_read_file(REPO_ROOT, merge_base, changed)
            if old_text is None:
                continue
            try:
                old_fm, _ = parse_frontmatter(old_text)
            except FrontmatterError:
                continue
            if old_fm and old_fm.get("status") == "superseded":
                errors.append(
                    f"{changed}: record was already `superseded` in `{resolved_base}` and must never be edited."
                )

    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate bidirectional typed links and Markdown links."
    )
    parser.add_argument("--gov-root", type=Path, default=GOV_ROOT)
    parser.add_argument("--base-ref", default=os.environ.get("GITHUB_BASE_REF") or None)
    parser.add_argument("--strict-satisfied-by", action="store_true")
    args = parser.parse_args()

    base_ref = args.base_ref
    if base_ref and not base_ref.startswith("origin/") and os.environ.get("GITHUB_ACTIONS"):
        base_ref = f"origin/{base_ref}"

    errors, warnings = run_check(
        args.gov_root,
        base_ref=base_ref,
        strict_satisfied_by=args.strict_satisfied_by,
    )
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("OK: all typed bidirectional links and local Markdown links resolve cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
