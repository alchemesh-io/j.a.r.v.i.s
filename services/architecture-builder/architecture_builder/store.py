"""Keeps the latest catalog, and refreshes it when a repository moves."""

from __future__ import annotations

import logging
import threading

from .catalog import Catalog, Snapshot, build_catalog
from .config import Config, ConfigError
from .github import GitHubError, fetch_files, resolve_sha

LOG = logging.getLogger("architecture_builder")


class Store:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.catalog: Catalog = build_catalog([])
        self.errors: dict[str, str] = {}
        self._snapshots: dict[str, Snapshot] = {}

    @property
    def ready(self) -> bool:
        return bool(self._snapshots)

    def sources(self) -> list[dict[str, str]]:
        """The state of each repository, for operators."""
        result = []
        for repository in self.config.repositories:
            snapshot = self._snapshots.get(repository.name)
            result.append(
                {
                    "name": repository.name,
                    "repo": repository.repo,
                    "sha": snapshot.sha if snapshot else "",
                    "error": self.errors.get(repository.name, ""),
                }
            )
        return result

    def refresh(self) -> None:
        """A repository that fails keeps its last good content."""
        changed = False
        errors: dict[str, str] = {}
        snapshots = dict(self._snapshots)
        for repository in self.config.repositories:
            try:
                sha = resolve_sha(repository)
                known = snapshots.get(repository.name)
                if known is None or known.sha != sha:
                    snapshot = Snapshot(repository, sha, fetch_files(repository, sha))
                    build_catalog([snapshot])  # content that cannot be parsed stays out
                    snapshots[repository.name] = snapshot
                    changed = True
            except (GitHubError, ConfigError) as error:
                errors[repository.name] = str(error)
                LOG.warning("%s: %s", repository.name, error)
            except Exception as error:  # one repository must never block the others
                # Type only: an unexpected message could quote a request header.
                errors[repository.name] = f"unexpected {type(error).__name__}"
                LOG.error("%s: %s", repository.name, errors[repository.name])
        if changed:
            catalog = build_catalog(
                [snapshots[r.name] for r in self.config.repositories if r.name in snapshots]
            )
            for warning in catalog.warnings:
                LOG.warning("%s", warning)
            LOG.info("loaded %d work units", len(catalog.data["units"]))
            # Each attribute is replaced as a whole, so request threads never see a partial state.
            self.catalog, self._snapshots = catalog, snapshots
        self.errors = errors

    def run(self, stop: threading.Event) -> None:
        while True:
            try:
                self.refresh()
            except Exception:
                LOG.exception("refresh failed")
            if stop.wait(self.config.refresh_seconds if self.ready else 30):
                return
