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

from .config import Repository
from .diagrams import SUFFIXES as DIAGRAM_SUFFIXES
from .diagrams import describe
from .documents import Documents
from .github import logo_path

MAX_LOGO_BYTES = 4 * 1024 * 1024  # held by every session that shows them, URLs included
MAX_LOGOS = 500
MAX_DIAGRAMS = 200
MAX_DIAGRAMS_BYTES = 4 * 1024 * 1024  # held by every session that lists them
CONTENT_TYPES = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
# The colours of the original builder (site/build.py WU_COLORS), by kind; other kinds get one of
# PALETTE, always the same for a kind.
CURATED_COLORS = {
    "team": ("#ebbffa", "#9c36b5"), "stream": ("#ebbffa", "#9c36b5"), "productsolution": ("#cdbfff", "#5f3dc4"),
    "platform": ("#e8dcd5", "#795548"), "cloudprovider": ("#93f2d6", "#0b8a63"), "appcluster": ("#ffc9c9", "#e03131"),
    "service": ("#ffd8a8", "#e8590c"), "interface": ("#b2f2bb", "#2f9e44"), "consumer": ("#ffec99", "#f08c00"),
    "cell": ("#a5d8ff", "#1971c2"), "sharedservice": ("#99e9f2", "#0c8599"), "region": ("#fcc2d7", "#c2255c"),
    "technology": ("#e9ecef", "#343a40"), "feature": ("#d8f5a2", "#5c940d"), "architecturequantum": ("#d0ebff", "#1864ab"),
}  # fmt: skip
# The order of the kinds in the palette: the model's (workunits.describe()), then the other kinds.
KIND_ORDER = list(CURATED_COLORS)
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
    documents: Documents


class _Logos:
    def __init__(self) -> None:
        self.urls: dict[str, tuple[str, bytes]] = {}
        self.size = 0

    def __contains__(self, url: str) -> bool:
        return url in self.urls

    def add(self, url: str, content_type: str, content: bytes, size: int) -> None:
        self.urls[url] = (content_type, content)
        self.size += size


@dataclass(frozen=True)
class Catalog:
    data: dict[str, Any]
    logos: dict[str, tuple[str, bytes]]
    warnings: list[str]
    diagrams: dict[str, tuple[str, bytes]]


def _text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return value.encode("utf-8", "replace").decode("utf-8")  # lone surrogates cannot be served


def _units(snapshot: Snapshot, warnings: list[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    prefix = f"{snapshot.repository.path}/" if snapshot.repository.path else ""
    warnings.extend(f"{snapshot.repository.name}: {p}" for p in snapshot.documents.problems)
    for path, front in snapshot.documents.fronts.items():
        if not path.startswith(prefix):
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
    fill, stroke = (
        CURATED_COLORS.get(kind.lower())
        or PALETTE[zlib.crc32(kind.lower().encode()) % len(PALETTE)]
    )
    return {"fill": fill, "stroke": stroke}


def _kind_rank(kind: str) -> tuple[int, str]:
    lower = kind.lower()
    return (KIND_ORDER.index(lower) if lower in KIND_ORDER else len(KIND_ORDER), lower)


def _logo(snapshot: Snapshot, unit_path: str, value: str, logos: _Logos) -> str:
    """Repository images only: an external URL would make every viewer call a third party."""
    if not value:
        return ""
    path = logo_path(unit_path, value)
    content = snapshot.files.get(path)
    content_type = CONTENT_TYPES.get(posixpath.splitext(path)[1].lower())
    if content is None or content_type is None:
        return ""
    url = f"logos/{snapshot.repository.name}/{quote(path)}"
    if url not in logos:
        size = len(url) + len(content)
        if len(logos.urls) >= MAX_LOGOS or logos.size + size > MAX_LOGO_BYTES:
            return ""
        logos.add(url, content_type, content, size)
    return url


def _diagrams(
    snapshots: list[Snapshot],
) -> tuple[list[dict[str, Any]], dict[str, tuple[str, bytes]]]:
    """The diagrams of the repositories, as the editor lists them, and what serves each one."""
    listed: list[dict[str, Any]] = []
    served: dict[str, tuple[str, bytes]] = {}
    total = 0
    for snapshot in snapshots:
        repository = snapshot.repository
        for path, content in sorted(snapshot.files.items()):
            if not path.lower().endswith(DIAGRAM_SUFFIXES):
                continue
            found = describe(path, content)
            url = f"diagrams/{repository.name}/{quote(path)}"
            size = len(url) + len(content)
            if found and len(listed) < MAX_DIAGRAMS and total + size <= MAX_DIAGRAMS_BYTES:
                total += size
                served[url] = ("application/json", content)
                listed.append(
                    {
                        **found,
                        "source": repository.name,
                        "repo": repository.repo,
                        "path": path,
                        "url": url,
                    }
                )
    return sorted(listed, key=lambda d: (d["name"].lower(), d["path"])), served


def build_catalog(snapshots: list[Snapshot]) -> Catalog:
    """Merge the repositories, in declaration order: the first one to define a unit wins."""
    warnings: list[str] = []
    logos = _Logos()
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
    ordered = sorted(items.values(), key=lambda u: (_kind_rank(u["kind"]), u["title"].lower()))
    kinds = sorted(dict.fromkeys(u["kind"] for u in ordered), key=_kind_rank)
    # A cloud provider without a logo of its own shows the one of the technology it mirrors.
    for unit in ordered:
        if unit["kind"].lower() == "cloudprovider" and not unit["logo"]:
            ref = next((r for r in unit["refs"] if r["field"] == "technologyRef"), None)
            technology = items.get((ref["kind"], ref["name"])) if ref else None
            if technology:
                unit["logo"] = technology["logo"]
    data = {"units": ordered, "kinds": kinds, "colors": {kind: _colors(kind) for kind in kinds}}
    data["diagrams"], diagrams = _diagrams(snapshots)
    return Catalog(data=data, logos=logos.urls, warnings=warnings, diagrams=diagrams)
