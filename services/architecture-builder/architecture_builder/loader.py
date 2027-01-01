"""Build one user's catalog, sharing the downloads between users.

Access is checked on every load: the commit is resolved with the user's own token, and GitHub
refuses it to whoever cannot read the repository. Only then is a cached download reused.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager

from .catalog import Catalog, Snapshot, build_catalog
from .config import Repository
from .crd import Resolver
from .github import Download, GitHubError, extract, fetch_archive, resolve_sha

LOG = logging.getLogger("architecture_builder")
MAX_CACHE_BYTES = 256 * 1024 * 1024
BUSY_SECONDS = 30
_Key = tuple[str, str, str]


class Unauthorized(Exception):
    """GitHub no longer accepts the user's token."""


class Busy(Exception):
    """This account already has a load running."""


class Loader:
    def __init__(self, parallel: int = 4) -> None:
        self._cache: OrderedDict[_Key, Download] = OrderedDict()
        self._lock = threading.Lock()
        self._downloads = threading.Semaphore(parallel)  # each one holds an archive in memory
        self._users: dict[str, threading.Lock] = {}  # one load at a time per account

    def _download(self, repository: Repository, sha: str) -> Download:
        key = (repository.repo.lower(), repository.path, sha)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        with self._downloads:  # held until the archive is released; parsing is budgeted
            download = extract(fetch_archive(repository, sha), repository)
        with self._lock:
            self._cache[key] = download
            sizes = {
                k: v.documents.size + sum(map(len, v.files.values()))
                for k, v in self._cache.items()
            }
            total = sum(sizes.values())
            while total > MAX_CACHE_BYTES and len(self._cache) > 1:
                total -= sizes[self._cache.popitem(last=False)[0]]
        return download

    def load(
        self, repositories: tuple[Repository, ...], login: str
    ) -> tuple[Catalog, list[dict[str, str]]]:
        """A repository that fails is reported and left out; the others load."""
        with self.exclusive(login):
            return self._load(repositories)

    @contextmanager
    def exclusive(self, key: str) -> Iterator[None]:
        """One piece of work at a time for a key, or Busy."""
        with self._lock:
            lock = self._users.setdefault(key, threading.Lock())
        if not lock.acquire(timeout=BUSY_SECONDS):
            raise Busy
        try:
            yield
        finally:
            lock.release()

    def _load(self, repositories: tuple[Repository, ...]) -> tuple[Catalog, list[dict[str, str]]]:
        snapshots: list[Snapshot] = []
        sources: list[dict[str, str]] = []
        for repository in repositories:
            source = {"name": repository.name, "repo": repository.repo, "sha": "", "error": ""}
            try:
                sha = resolve_sha(repository)
                download = self._download(repository, sha)
                snapshot = Snapshot(repository, sha, download.files, download.documents)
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
        # CRDs are read with this user's token, once per URL, for the final catalog only.
        resolver = (
            Resolver(repositories[0].api_url, repositories[0].web_url, repositories[0].token)
            if repositories
            else None
        )
        if resolver:
            resolver.prefetch(
                [
                    url
                    for snapshot in snapshots
                    for front in snapshot.documents.fronts.values()
                    if front.get("kind") == "Interface"
                    and isinstance(url := front.get("customResourceDefinitionRef"), str)
                ]
            )
        return build_catalog(snapshots, resolver), sources
