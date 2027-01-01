"""Build one user's catalog, sharing the downloads between users.

Access is checked on every load: the commit is resolved with the user's own token, and GitHub
refuses it to whoever cannot read the repository. Only then is a cached download reused.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict

from .catalog import Catalog, Snapshot, build_catalog
from .config import Repository
from .github import GitHubError, fetch_files, resolve_sha

LOG = logging.getLogger("architecture_builder")
MAX_CACHE_BYTES = 256 * 1024 * 1024
_Key = tuple[str, str, str]


class Unauthorized(Exception):
    """GitHub no longer accepts the user's token."""


class Loader:
    def __init__(self, parallel: int = 2) -> None:
        self._cache: OrderedDict[_Key, dict[str, bytes]] = OrderedDict()
        self._lock = threading.Lock()
        self._downloads = threading.Semaphore(parallel)  # each one holds an archive in memory

    def _files(self, repository: Repository, sha: str) -> dict[str, bytes]:
        key = (repository.repo.lower(), repository.path, sha)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        with self._downloads:
            files = fetch_files(repository, sha)
        with self._lock:
            self._cache[key] = files
            sizes = {k: sum(map(len, v.values())) for k, v in self._cache.items()}
            total = sum(sizes.values())
            while total > MAX_CACHE_BYTES and len(self._cache) > 1:
                total -= sizes[self._cache.popitem(last=False)[0]]
        return files

    def load(self, repositories: tuple[Repository, ...]) -> tuple[Catalog, list[dict[str, str]]]:
        """A repository that fails is reported and left out; the others load."""
        snapshots: list[Snapshot] = []
        sources: list[dict[str, str]] = []
        for repository in repositories:
            source = {"name": repository.name, "repo": repository.repo, "sha": "", "error": ""}
            try:
                sha = resolve_sha(repository)
                snapshot = Snapshot(repository, sha, self._files(repository, sha))
                build_catalog([snapshot])  # content that cannot be parsed stays out
                snapshots.append(snapshot)
                source["sha"] = sha
            except GitHubError as error:
                if error.status == 401:
                    raise Unauthorized from error
                source["error"] = str(error)
            except Exception as error:  # one repository must never block the others
                # Type only: an unexpected message could quote a request header.
                source["error"] = f"unexpected {type(error).__name__}"
                LOG.error("%s: %s", repository.repo, source["error"])
            sources.append(source)
        return build_catalog(snapshots), sources
