"""Turn the markdown files of several repositories into the data the editor reads.

The parsing is deliberately lenient about the model: repositories do not share one set of kinds.
A work unit is a markdown file with a `kind` in its front matter. References are read from
`{ kind, name }` mappings, and from values that are the `id` of another unit of the same repository.
"""

from __future__ import annotations

import posixpath
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from workunits.frontmatter import FrontmatterError

from .config import Repository
from .github import logo_path, read_front_matter

MAX_LOGO_BYTES = 4 * 1024 * 1024  # held by every session that shows them
RESERVED_FILES = {"index.md", "log.md", "readme.md"}
CONTENT_TYPES = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
PALETTE = (
    ("#ffd8a8", "#e8590c"), ("#b2f2bb", "#2f9e44"), ("#a5d8ff", "#1971c2"), ("#cdbfff", "#5f3dc4"),
    ("#ffec99", "#f08c00"), ("#99e9f2", "#0c8599"), ("#fcc2d7", "#c2255c"), ("#d8f5a2", "#5c940d"),
    ("#e9ecef", "#343a40"),
)  # fmt: skip


@dataclass(frozen=True)
class Snapshot:
    """What was read from one repository at one commit."""

    repository: Repository
    sha: str
    files: dict[str, bytes]


@dataclass(frozen=True)
class Catalog:
    data: dict[str, Any]
    logos: dict[str, tuple[str, bytes]]
    warnings: list[str]


def _text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return value.encode("utf-8", "replace").decode("utf-8")  # lone surrogates cannot be served


def _units(snapshot: Snapshot, warnings: list[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    prefix = f"{snapshot.repository.path}/" if snapshot.repository.path else ""
    for path, content in sorted(snapshot.files.items()):
        if not path.startswith(prefix) or not path.lower().endswith(".md"):
            continue
        if posixpath.basename(path).lower() in RESERVED_FILES:
            continue
        try:
            front = read_front_matter(content)
        except (ValueError, RecursionError, FrontmatterError) as error:
            warnings.append(f"{snapshot.repository.name}: {path}: {error}")
            continue
        kind_of_document = _text((front or {}).get("type")).replace(" ", "").lower()
        if front and ":" in _text(front.get("kind")):
            warnings.append(f"{snapshot.repository.name}: {path}: a kind cannot contain `:`")
        elif front and _text(front.get("kind")) and kind_of_document in {"", "workunit"}:
            yield path, front


def _name(path: str, front: dict[str, Any]) -> str:
    metadata = front.get("metadata")
    declared = _text(metadata.get("name")) if isinstance(metadata, dict) else ""
    return declared or _text(posixpath.splitext(posixpath.basename(path))[0])


def _refs(front: dict[str, Any], by_id: dict[str, tuple[str, str]]) -> list[dict[str, str]]:
    refs: list[dict[str, str]] = []
    for field, value in front.items():
        if field in {"id", "metadata", "generated", "tags"}:
            continue
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict) and _text(item.get("kind")) and _text(item.get("name")):
                refs.append(
                    {
                        "field": _text(field),
                        "kind": _text(item["kind"]),
                        "name": _text(item["name"]),
                    }
                )
            elif isinstance(item, str) and item in by_id:
                kind, name = by_id[item]
                refs.append({"field": field, "kind": kind, "name": name})
    return refs


def _colors(kind: str) -> dict[str, str]:
    fill, stroke = PALETTE[zlib.crc32(kind.lower().encode()) % len(PALETTE)]
    return {"fill": fill, "stroke": stroke}


def _logo(
    snapshot: Snapshot, unit_path: str, value: str, logos: dict[str, tuple[str, bytes]]
) -> str:
    """Repository images only: an external URL would make every viewer call a third party."""
    if not value:
        return ""
    path = logo_path(unit_path, value)
    content = snapshot.files.get(path)
    content_type = CONTENT_TYPES.get(posixpath.splitext(path)[1].lower())
    if content is None or content_type is None:
        return ""
    url = f"logos/{snapshot.repository.name}/{quote(path)}"
    if url not in logos and sum(len(c) for _, c in logos.values()) + len(content) > MAX_LOGO_BYTES:
        return ""
    logos[url] = (content_type, content)
    return url


def build_catalog(snapshots: list[Snapshot]) -> Catalog:
    """Merge the repositories, in declaration order: the first one to define a unit wins."""
    warnings: list[str] = []
    logos: dict[str, tuple[str, bytes]] = {}
    items: dict[tuple[str, str], dict[str, Any]] = {}
    for snapshot in snapshots:
        repository = snapshot.repository
        units = list(_units(snapshot, warnings))
        by_id = {
            front["id"]: (_text(front["kind"]), _name(path, front))
            for path, front in units
            if _text(front.get("id"))
        }
        for path, front in units:
            kind, name = _text(front["kind"]), _name(path, front)
            if (kind, name) in items:
                warnings.append(f"{repository.name}: {kind}:{name} is already defined, skipped")
                continue
            items[(kind, name)] = {
                "kind": kind,
                "name": name,
                "title": _text(front.get("title")) or name,
                "description": _text(front.get("description")),
                "logo": _logo(snapshot, path, _text(front.get("logo")), logos),
                "href": f"{repository.web_url}/{repository.repo}/blob/{snapshot.sha}/{quote(path)}",
                "refs": _refs(front, by_id),
                "source": repository.name,
            }
    ordered = sorted(items.values(), key=lambda u: (u["kind"].lower(), u["title"].lower()))
    kinds = list(dict.fromkeys(u["kind"] for u in ordered))
    data = {"units": ordered, "kinds": kinds, "colors": {kind: _colors(kind) for kind in kinds}}
    return Catalog(data=data, logos=logos, warnings=warnings)
