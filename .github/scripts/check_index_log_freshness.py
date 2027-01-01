#!/usr/bin/env python3
"""Check 4: Index and log freshness across all content folders.

Validates:
- Every content folder has both `index.md` and `log.md`
- Subdirectory `index.md` files and all `log.md` files have no frontmatter (OKF v0.3 §§8-9)
- Each folder's `index.md` lists exact direct child content files and direct child content folders
- Each folder's `log.md` uses newest-first `## YYYY-MM-DD` date headings and records every file present
  (plus every changed file in the current diff when a git base ref is present)
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import (
    CONTENT_ROOTS,
    GOV_ROOT,
    NON_CONTENT_SUBDIRS,
    REPO_ROOT,
    RESERVED_MD,
    FrontmatterError,
    git_changed_files,
    iter_content_dirs,
    parse_frontmatter,
    resolve_base_ref,
)

LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
DATE_H2_RE = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})$")


def _expected_index_targets(folder: Path, gov_root: Path) -> set[str]:
    targets: set[str] = set()
    if folder == gov_root:
        for name in CONTENT_ROOTS:
            if (folder / name).is_dir():
                targets.add(f"{name}/")
        return targets

    for child in sorted(folder.iterdir()):
        if child.name.startswith("."):
            continue
        if child.is_dir():
            if child.name in NON_CONTENT_SUBDIRS:
                continue
            targets.add(f"{child.name}/")
        elif child.is_file():
            if child.name in RESERVED_MD:
                continue
            targets.add(child.name)
    return targets


def _normalize_target(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if cleaned.endswith("/index.md"):
        cleaned = cleaned[: -len("index.md")]
    return cleaned


def run_check(gov_root: Path = GOV_ROOT, base_ref: str | None = None) -> list[str]:
    errors: list[str] = []
    content_dirs = iter_content_dirs(gov_root)

    for folder in content_dirs:
        rel_dir = "." if folder == gov_root else folder.relative_to(gov_root).as_posix()
        index_path = folder / "index.md"
        log_path = folder / "log.md"

        # index.md checks
        if not index_path.is_file():
            errors.append(f"{rel_dir}: missing `index.md`.")
        else:
            raw_idx = index_path.read_text(encoding="utf-8")
            try:
                fm, body = parse_frontmatter(raw_idx)
            except FrontmatterError as exc:
                errors.append(f"{rel_dir}/index.md: {exc}")
                body = raw_idx
                fm = None

            if folder != gov_root and fm is not None:
                errors.append(
                    f"{rel_dir}/index.md: subdirectory index.md must not have frontmatter (OKF v0.3 §8)."
                )
            elif folder == gov_root and fm is None:
                errors.append(
                    "index.md: bundle-root index.md must include OKF bundle metadata frontmatter."
                )

            listed = {_normalize_target(t) for t in LINK_RE.findall(body)}
            expected = _expected_index_targets(folder, gov_root)

            missing = sorted(expected - listed)
            stale = sorted(listed - expected)
            if missing:
                errors.append(f"{rel_dir}/index.md: missing entries for present items: {missing}.")
            if stale:
                errors.append(
                    f"{rel_dir}/index.md: stale or unexpected entries not present in folder: {stale}."
                )

        # log.md checks
        if not log_path.is_file():
            errors.append(f"{rel_dir}: missing `log.md`.")
        else:
            raw_log = log_path.read_text(encoding="utf-8")
            try:
                log_fm, _ = parse_frontmatter(raw_log)
            except FrontmatterError as exc:
                errors.append(f"{rel_dir}/log.md: {exc}")
                log_fm = None

            if log_fm is not None:
                errors.append(f"{rel_dir}/log.md: log.md must not have frontmatter (OKF v0.3 §9).")

            dates: list[str] = []
            for line in raw_log.splitlines():
                if line.startswith("## "):
                    m = DATE_H2_RE.match(line.strip())
                    if not m:
                        errors.append(
                            f"{rel_dir}/log.md: invalid date heading {line!r}; expected `## YYYY-MM-DD`."
                        )
                    else:
                        date_str = m.group(1)
                        try:
                            from datetime import date as _date

                            _date.fromisoformat(date_str)
                        except ValueError:
                            errors.append(
                                f"{rel_dir}/log.md: non-existent calendar date `{date_str}`."
                            )
                        else:
                            dates.append(date_str)
            if not dates:
                errors.append(f"{rel_dir}/log.md: must contain at least one `## YYYY-MM-DD` entry.")
            elif dates != sorted(dates, reverse=True):
                errors.append(
                    f"{rel_dir}/log.md: date headings must be ordered newest-first, found {dates}."
                )

            # Every direct content file in this folder must be mentioned in log.md
            expected_files = [
                t for t in _expected_index_targets(folder, gov_root) if not t.endswith("/")
            ]
            for fname in sorted(expected_files):
                if fname not in raw_log:
                    errors.append(f"{rel_dir}/log.md: no log entry referencing `{fname}`.")

    # For PR diffs, ensure changed content folders also updated their log.md
    resolved_base = resolve_base_ref(REPO_ROOT, base_ref)
    if resolved_base and gov_root == GOV_ROOT:
        changed_set = set(git_changed_files(REPO_ROOT, resolved_base))
        touched_dirs: set[Path] = set()
        for rel_repo in changed_set:
            if not rel_repo.startswith("governance/design-architecture/"):
                continue
            p = REPO_ROOT / rel_repo
            if p.name in RESERVED_MD or "/plugins/" in rel_repo:
                continue
            if p.parent in content_dirs and p.parent != gov_root:
                touched_dirs.add(p.parent)
        for d in sorted(touched_dirs):
            log_rel = (d / "log.md").relative_to(REPO_ROOT).as_posix()
            if log_rel not in changed_set:
                errors.append(
                    f"{log_rel}: files in this folder changed since `{resolved_base}` without updating `log.md`."
                )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate index.md and log.md freshness.")
    parser.add_argument("--gov-root", type=Path, default=GOV_ROOT)
    parser.add_argument("--base-ref", default=os.environ.get("GITHUB_BASE_REF") or None)
    args = parser.parse_args()

    base_ref = args.base_ref
    if base_ref and not base_ref.startswith("origin/") and os.environ.get("GITHUB_ACTIONS"):
        base_ref = f"origin/{base_ref}"

    errors = run_check(args.gov_root, base_ref=base_ref)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("OK: all index.md and log.md files are present, formatted, and fresh.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
