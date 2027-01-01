"""The custom resource definition (CRD) behind an `Interface`: the repository keeps only its GitHub
reference, and the interface block shows the kind, group, version and the `spec` fields of the CRD.

The text is read from GitHub with the user's token, for the repositories that user can read, and
never cached across users. A file that cannot be read keeps its link; the block shows no schema.
"""

from __future__ import annotations

import base64
import json
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

from .github import GitHubError, api_get

MAX_CRD_CHARS = 1024 * 1024
MAX_DEPTH = 12
MAX_FIELDS = 2000  # YAML aliases let a small file describe an exponential tree
MAX_CRDS = 200
PARALLEL = 8


def parse_ref(url: str, web_url: str) -> tuple[str, str, str] | None:
    """(`owner/repo`, ref, path) of a GitHub file URL, or None."""
    match = re.match(
        rf"^{re.escape(web_url)}/(?P<repo>[\w.-]+/[\w.-]+)/blob/(?P<ref>[^/]+)/(?P<path>.+)$", url
    )
    return (match["repo"], match["ref"], match["path"]) if match else None


def _type_label(prop: dict[str, Any]) -> str:
    kind = prop.get("type") or ""
    if prop.get("x-kubernetes-int-or-string"):
        return "int or string"
    if kind == "array":
        found = prop.get("items")
        items: dict[str, Any] = found if isinstance(found, dict) else {}
        inner = items.get("type") or ("object" if items.get("properties") else "")
        return f"array of {inner}" if inner else "array"
    additional = prop.get("additionalProperties")
    if kind == "object" and not prop.get("properties") and isinstance(additional, dict):
        return f"map of {additional.get('type') or 'object'}"
    return str(kind or ("enum" if prop.get("enum") else ""))


def _fields(
    node: dict[str, Any], budget: list[int], depth: int = 0, prefix: str = ""
) -> list[dict[str, Any]]:
    """The properties of an object schema, each with its `children`: an object's properties, an
    array's item properties, a map's value properties."""
    required = set(node.get("required") or [])
    out: list[dict[str, Any]] = []
    properties = node.get("properties") or {}
    for name, prop in properties.items() if isinstance(properties, dict) else ():
        if budget[0] <= 0:
            break
        if not isinstance(prop, dict):
            continue
        budget[0] -= 1
        inner = prop
        if isinstance(prop.get("items"), dict):
            inner = prop["items"]
        elif isinstance(prop.get("additionalProperties"), dict) and not prop.get("properties"):
            inner = prop["additionalProperties"]
        path = f"{prefix}{name}"
        out.append(
            {
                "name": str(name),
                "path": path,
                "type": _type_label(prop),
                "required": name in required,
                "children": _fields(inner, budget, depth + 1, path + "/")
                if depth < MAX_DEPTH and inner.get("properties")
                else [],
            }
        )
    return out


def flatten(fields: list[dict[str, Any]], depth: int = 0) -> list[tuple[int, dict[str, Any]]]:
    """(depth, field) in reading order: a field, then its children."""
    out: list[tuple[int, dict[str, Any]]] = []
    for field in fields:
        out.append((depth, field))
        out.extend(flatten(field["children"], depth + 1))
    return out


def summarize(text: str) -> dict[str, Any] | None:
    """kind, group, versions and the `spec` and `status` fields of a CRD; None when the text is not
    a plain CRD (e.g. a templated Helm file), or PyYAML is not installed."""
    try:
        import yaml  # type: ignore[import-untyped]
    except ModuleNotFoundError:
        return None
    try:
        docs = [d for d in yaml.safe_load_all(text) if isinstance(d, dict)]
    except Exception:  # any YAML error means "not a plain CRD" for our purpose
        return None
    for doc in docs:
        if doc.get("kind") != "CustomResourceDefinition":
            continue
        spec = doc.get("spec") or {}
        names = spec.get("names") or {}
        versions = [v for v in spec.get("versions") or [] if isinstance(v, dict)]
        latest = next(
            (v for v in reversed(versions) if v.get("storage")), versions[-1] if versions else {}
        )
        schema = ((latest.get("schema") or {}).get("openAPIV3Schema")) or {}
        props = schema.get("properties") or {}
        budget = [MAX_FIELDS]
        return {
            "kind": str(names.get("kind", "")),
            "group": str(spec.get("group", "")),
            "versions": [
                {"name": str(v.get("name", "")), "storage": bool(v.get("storage"))}
                for v in versions
            ],
            "fields": _fields(props.get("spec") or {}, budget, 0, "@spec/"),
            "status": _fields(props.get("status") or {}, budget, 0, "@status/"),
        }
    return None


def describe(text: str) -> dict[str, str] | None:
    """kind and group, even when the file is a templated Helm file that does not parse as YAML."""
    summary = summarize(text)
    if summary:
        return {"kind": summary["kind"], "group": summary["group"]}
    kind = re.search(r"(?m)^\s{2,}kind:\s*([A-Za-z0-9]+)\s*$", text)
    group = re.search(r"(?m)^\s{2}group:\s*(\S+)\s*$", text)
    if not kind:
        return None
    return {"kind": kind.group(1), "group": group.group(1) if group else ""}


def block_data(text: str) -> tuple[dict[str, str] | None, list[dict[str, Any]]]:
    """What the interface block shows: `api` (kind, group, storage version) and the flat field rows
    of the whole schema, a section row per spec and status then every field with its depth."""
    summary = summarize(text)
    if not summary:
        return (describe(text), [])
    versions = summary["versions"]
    version = next(
        (v["name"] for v in versions if v["storage"]), versions[-1]["name"] if versions else ""
    )
    api = {"kind": summary["kind"], "group": summary["group"], "version": version}
    rows: list[dict[str, Any]] = []
    for section in ("fields", "status"):
        flat = flatten(summary[section])
        if not flat:
            continue
        rows.append(
            {
                "name": section,
                "path": "@" + section,
                "type": "",
                "required": False,
                "depth": 0,
                "kids": len(flat),
                "section": True,
            }
        )
        rows += [
            {
                "name": f["name"],
                "path": f["path"],
                "type": f["type"],
                "required": f["required"],
                "depth": depth + 1,
                "kids": len(f["children"]),
            }
            for depth, f in flat
        ]
    return (api, rows)


class Resolver:
    """Reads and summarizes CRDs for one load, with the token of the user it loads for."""

    def __init__(self, api_url: str, web_url: str, token: str) -> None:
        self.api_url = api_url
        self.web_url = web_url
        self.token = token
        self._memo: dict[str, tuple[dict[str, str] | None, list[dict[str, Any]]]] = {}

    def prefetch(self, urls: list[str]) -> None:
        """Read several at once: a catalog can reference dozens."""
        with ThreadPoolExecutor(PARALLEL) as pool:
            list(pool.map(self.block, list(dict.fromkeys(urls))[:MAX_CRDS]))

    def block(self, url: str) -> tuple[dict[str, str] | None, list[dict[str, Any]]]:
        if url not in self._memo:
            if len(self._memo) >= MAX_CRDS:
                return (None, [])
            text = self._text(url)
            try:
                found = block_data(text) if text is not None else (None, [])
            except Exception:  # a malformed definition only costs that block its schema
                found = (None, [])
            self._memo[url] = found
        return self._memo[url]

    def _text(self, url: str) -> str | None:
        ref = parse_ref(url, self.web_url)
        if ref is None:
            return None
        repo, rev, path = ref
        contents = f"{self.api_url}/repos/{repo}/contents/{quote(path)}?ref={quote(rev)}"
        try:
            answer = json.loads(api_get(self.token, contents, repo, 4 * 1024 * 1024))
            if not isinstance(answer, dict) or answer.get("encoding") != "base64":
                return None
            text = base64.b64decode(answer.get("content", "")).decode("utf-8")
        except (GitHubError, ValueError, RecursionError):
            return None
        return text if len(text) <= MAX_CRD_CHARS else None
