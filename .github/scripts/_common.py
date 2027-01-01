"""Shared helpers for governance/design-architecture deterministic CI checks."""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
GOV_ROOT = REPO_ROOT / "governance" / "design-architecture"
WORK_UNITS_PKG = GOV_ROOT / "architecture" / "work-units"

if str(WORK_UNITS_PKG) not in sys.path:
    sys.path.insert(0, str(WORK_UNITS_PKG))

from workunits.frontmatter import FrontmatterError, parse_frontmatter

__all__ = ["FrontmatterError", "parse_frontmatter"]

CONTENT_ROOTS = ("architecture", "design", "knowledge-catalog")
NON_CONTENT_SUBDIRS = {"workunits", "tests", "__pycache__"}
RESERVED_MD = {"index.md", "log.md"}

TYPED_FOLDERS: dict[str, str] = {
    "AR": "architecture/rules",
    "ADR": "architecture/decisions",
    "AREF": "architecture/references",
    "DR": "design/rules",
    "DDR": "design/decisions",
    "DREF": "design/references",
}

LIFECYCLES: dict[str, set[str]] = {
    "AR": {"under_discussion", "active", "deprecated", "superseded"},
    "DR": {"under_discussion", "active", "deprecated", "superseded"},
    "ADR": {"proposed", "accepted", "deprecated", "superseded"},
    "DDR": {"proposed", "accepted", "deprecated", "superseded"},
    "AREF": {"draft", "active", "deprecated"},
    "DREF": {"draft", "active", "deprecated"},
    "WorkUnit": {"draft", "active", "deprecated"},
    "Glossary": {"draft", "stable", "deprecated"},
    "Category": {"draft", "stable", "deprecated"},
    "Term": {"draft", "stable", "deprecated"},
}

ACTOR_RE = re.compile(r"^([a-z][a-z0-9_-]*:[A-Za-z0-9._-]+|[A-Za-z0-9._-]+/[A-Za-z0-9._-]+)$")
OWNER_RE = re.compile(r"^team:[a-z0-9][a-z0-9-]*$")
RFC3339_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")


@dataclass
class ConceptDoc:
    path: Path
    rel_path: str
    frontmatter: dict[str, Any]
    body: str


def iter_content_dirs(gov_root: Path = GOV_ROOT) -> list[Path]:
    """Return every OKF content folder that must maintain index.md and log.md."""
    dirs: list[Path] = [gov_root]
    for root_name in CONTENT_ROOTS:
        root_dir = gov_root / root_name
        if not root_dir.is_dir():
            continue
        stack = [root_dir]
        while stack:
            current = stack.pop(0)
            dirs.append(current)
            for child in sorted(current.iterdir()):
                if (
                    child.is_dir()
                    and not child.name.startswith(".")
                    and child.name not in NON_CONTENT_SUBDIRS
                ):
                    stack.append(child)
    return dirs


def load_all_concepts(gov_root: Path = GOV_ROOT) -> tuple[list[ConceptDoc], list[str]]:
    """Load every concept Markdown file across content folders."""
    docs: list[ConceptDoc] = []
    errors: list[str] = []
    for folder in iter_content_dirs(gov_root):
        if folder == gov_root:
            continue
        for md in sorted(folder.glob("*.md")):
            if md.name in RESERVED_MD:
                continue
            rel = md.relative_to(gov_root).as_posix()
            try:
                fm, body = parse_frontmatter(md.read_text(encoding="utf-8"))
            except FrontmatterError as exc:
                errors.append(f"{rel}: {exc}")
                continue
            if fm is None:
                errors.append(f"{rel}: missing YAML frontmatter.")
                continue
            docs.append(ConceptDoc(path=md, rel_path=rel, frontmatter=fm, body=body))
    return docs, errors


def as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, list):
        return [str(v) for v in value]
    return []


def split_sentences(text: str) -> list[str]:
    """Split prose into sentences while ignoring code spans, versions, and common abbreviations."""
    cleaned = re.sub(r"`[^`]*`", "CODE", text.strip())
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\b(e\.g|i\.e|vs|etc)\.", r"\1<DOT>", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bv\d+\.\d+(?:\.\d+)?\b", "VER", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9`\"'(])", cleaned)
    return [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]


def git_read_file(repo_root: Path, ref: str, rel_to_repo: str) -> str | None:
    """Return file contents at `ref`, or None if file did not exist at `ref`."""
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "show", f"{ref}:{rel_to_repo}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout


def git_merge_base(repo_root: Path, base_ref: str) -> str:
    """Return merge-base SHA between `base_ref` and `HEAD`, falling back to `base_ref`."""
    mb = subprocess.run(
        ["git", "-C", str(repo_root), "merge-base", base_ref, "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if mb.returncode == 0 and mb.stdout.strip():
        return mb.stdout.strip()
    return base_ref


def git_changed_files(repo_root: Path, base_ref: str) -> list[str]:
    """Return repo-relative paths changed relative to `base_ref` (committed, staged, unstaged, untracked)."""
    changed: set[str] = set()
    base_sha = git_merge_base(repo_root, base_ref)
    diff = subprocess.run(
        ["git", "-C", str(repo_root), "diff", "--name-only", base_sha, "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if diff.returncode == 0:
        changed.update(line.strip() for line in diff.stdout.splitlines() if line.strip())
    # Working tree + staged changes
    wt = subprocess.run(
        ["git", "-C", str(repo_root), "diff", "--name-only", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if wt.returncode == 0:
        changed.update(line.strip() for line in wt.stdout.splitlines() if line.strip())
    # Untracked working tree files
    untracked = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if untracked.returncode == 0:
        changed.update(line.strip() for line in untracked.stdout.splitlines() if line.strip())
    return sorted(changed)


def resolve_base_ref(repo_root: Path, explicit: str | None = None) -> str | None:
    """Resolve an available git base ref for delta checks, or None if unavailable."""
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    candidates.extend(["origin/main", "main"])
    for ref in candidates:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--verify", "--quiet", ref],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if proc.returncode == 0:
            return ref
    return None
