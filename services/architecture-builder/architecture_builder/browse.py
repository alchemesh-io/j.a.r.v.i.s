"""What the repository picker offers: the repositories, branches and folders a user's token reaches.

Everything is read from GitHub with that token, so the picker can never show more than GitHub would.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any
from urllib.parse import quote

from .config import Repository, Settings
from .github import GitHubError, api_get, resolve_sha

PER_PAGE = 100
MAX_PAGES = 10
MAX_INSTALLATIONS = 20
MAX_FOLDERS = 2000


def _json(token: str, url: str, what: str, limit: int = 2 * 1024 * 1024) -> Any:
    try:
        return json.loads(api_get(token, url, what, limit))
    except (ValueError, RecursionError):
        raise GitHubError(f"GitHub sent an unexpected answer for {what}") from None


def _pages(token: str, url: str, what: str, key: str = "") -> list[dict[str, Any]]:
    """The items of a paginated list, up to MAX_PAGES. `key` names the list inside an object."""
    items: list[dict[str, Any]] = []
    separator = "&" if "?" in url else "?"
    for page in range(1, MAX_PAGES + 1):
        answer = _json(token, f"{url}{separator}per_page={PER_PAGE}&page={page}", what)
        batch = answer.get(key) if key and isinstance(answer, dict) else answer
        if not isinstance(batch, list):
            raise GitHubError(f"GitHub sent an unexpected answer for {what}")
        items.extend(item for item in batch if isinstance(item, dict))
        if len(batch) < PER_PAGE:
            break
    return items


def list_repositories(settings: Settings, token: str) -> list[dict[str, Any]]:
    """For a GitHub App token, the repositories the app is installed on and the user can read;
    GitHub refuses that question to other tokens, which get the user's repositories instead."""
    what = "your repositories"
    try:
        installations = _pages(
            token, f"{settings.api_url}/user/installations", what, "installations"
        )
        found = [
            repo
            for installation in installations[:MAX_INSTALLATIONS]
            if isinstance(installation.get("id"), int)
            for repo in _pages(
                token,
                f"{settings.api_url}/user/installations/{installation['id']}/repositories",
                what,
                "repositories",
            )
        ]
    except GitHubError as error:
        if error.status not in {403, 404}:
            raise
        found = _pages(token, f"{settings.api_url}/user/repos?sort=pushed", what)
    return [
        {
            "repo": repo["full_name"],
            "default_branch": str(repo.get("default_branch") or ""),
            "private": bool(repo.get("private")),
        }
        for repo in sorted(found, key=lambda r: str(r.get("full_name", "")).lower())
        if isinstance(repo.get("full_name"), str)
    ]


def list_branches(repository: Repository) -> list[str]:
    url = f"{repository.api_url}/repos/{repository.repo}/branches"
    return [
        branch["name"]
        for branch in _pages(repository.token, url, repository.repo)
        if isinstance(branch.get("name"), str)
    ]


def list_folders(repository: Repository) -> tuple[list[dict[str, Any]], bool]:
    """Every folder holding markdown somewhere below it, likely work-units folders first, and
    whether GitHub cut the tree short."""
    sha = resolve_sha(repository)
    url = f"{repository.api_url}/repos/{repository.repo}/git/trees/{quote(sha)}?recursive=1"
    answer = _json(repository.token, url, repository.repo, 16 * 1024 * 1024)
    tree = answer.get("tree") if isinstance(answer, dict) else None
    if not isinstance(tree, list):
        raise GitHubError(f"GitHub sent an unexpected answer for {repository.repo}")
    counts: Counter[str] = Counter()
    for entry in tree:
        path = entry.get("path") if isinstance(entry, dict) else None
        if not isinstance(path, str) or entry.get("type") != "blob":
            continue
        parts = path.split("/")
        if not parts[-1].lower().endswith(".md") or len(parts) > 12:
            continue
        counts.update("/".join(parts[:depth]) for depth in range(len(parts)))
    ordered = sorted(counts, key=lambda p: (not p.lower().endswith("work-units"), p.lower()))
    folders = [{"path": path, "files": counts[path]} for path in ordered[:MAX_FOLDERS]]
    return folders, bool(answer.get("truncated")) or len(ordered) > MAX_FOLDERS
