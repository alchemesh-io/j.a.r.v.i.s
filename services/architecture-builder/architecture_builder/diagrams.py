"""The diagrams a repository holds: builder files (`*.archdiagram.json`) and Excalidraw exports of
the builder, anywhere in it. They are listed so a user can search them and open one in the editor.
"""

from __future__ import annotations

import json
import posixpath
from typing import Any

SUFFIXES = (".archdiagram.json", ".excalidraw")
MAX_DIAGRAM_BYTES = 1024 * 1024
MAX_REPOSITORY_BYTES = 8 * 1024 * 1024
MAX_SEARCH_CHARS = 1000


def _document(data: object) -> dict[str, Any] | None:
    """The builder diagram of a file: the file itself, or the one an Excalidraw export embeds."""
    if not isinstance(data, dict):
        return None
    candidates = [data] + [v for k, v in data.items() if k.endswith("ArchitectureBuilder")]
    for candidate in candidates:
        if (
            isinstance(candidate, dict)
            and str(candidate.get("format", "")).endswith("-architecture-builder")
            and isinstance(candidate.get("nodes"), list)
        ):
            return candidate
    return None


def _clean(value: str) -> str:
    return value.encode("utf-8", "replace").decode("utf-8")  # lone surrogates cannot be served


def describe(path: str, content: bytes) -> dict[str, Any] | None:
    """Name, size and searchable words of a diagram, or None when the file is not one."""
    try:
        document = _document(json.loads(content.decode("utf-8-sig")))
    except (ValueError, RecursionError):
        return None
    if document is None:
        return None
    file_name = posixpath.basename(path)
    for suffix in SUFFIXES:
        file_name = file_name.removesuffix(suffix)
    name = document.get("name")
    words: dict[str, None] = {}
    for node in document["nodes"]:
        if isinstance(node, dict):
            for key in ("label", "sub", "unit", "kind"):
                if isinstance(node.get(key), str) and node[key]:
                    words[node[key][:100]] = None
    return {
        "name": _clean(name[:200] if isinstance(name, str) and name else file_name),
        "blocks": len(document["nodes"]),
        "words": _clean(" ".join(words)[:MAX_SEARCH_CHARS]),
    }
