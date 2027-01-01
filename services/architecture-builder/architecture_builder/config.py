"""The repository declarations: which work-units folders to load, and with which credentials.

Credentials are only ever referenced (environment variable or mounted file), never written in the
configuration, so the file can be committed or put in a ConfigMap.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

DEFAULT_API_URL = "https://api.github.com"
DEFAULT_WEB_URL = "https://github.com"
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_REPOSITORY_KEYS = {"name", "repo", "path", "ref", "api_url", "web_url", "token_env", "token_file"}


class ConfigError(ValueError):
    """The configuration cannot be used."""


@dataclass(frozen=True)
class Repository:
    name: str
    repo: str
    path: str
    ref: str = "HEAD"
    api_url: str = DEFAULT_API_URL
    web_url: str = DEFAULT_WEB_URL
    token_env: str | None = None
    token_file: str | None = None

    def token(self) -> str | None:
        value = self._read_token()
        # Anything else is not a token, and `http.client` would quote it back in its error.
        if value is not None and not all("!" <= char <= "~" for char in value):
            raise ConfigError(f"{self.name}: the token contains spaces or non-ASCII characters")
        return value

    def _read_token(self) -> str | None:
        """Read at every refresh, so that a rotated secret is picked up without a restart.

        A declared credential that is missing is an error: never fall back to anonymous access.
        """
        if self.token_env:
            value = os.environ.get(self.token_env, "").strip()
            if not value:
                raise ConfigError(f"environment variable {self.token_env} is not set")
            return value
        if self.token_file:
            try:
                value = Path(self.token_file).read_text(encoding="utf-8").strip()
            except (OSError, UnicodeDecodeError) as error:
                raise ConfigError(f"cannot read token_file {self.token_file}") from error
            if not value:
                raise ConfigError(f"token_file {self.token_file} is empty")
            return value
        return None


@dataclass(frozen=True)
class Config:
    repositories: tuple[Repository, ...]
    refresh_seconds: int = 300


def _url(value: str, key: str) -> str:
    parts = urlsplit(value)
    local = parts.hostname in {"localhost", "127.0.0.1"}
    if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise ConfigError(f"{key} must be an https URL, got {value!r}")
    return value.rstrip("/")


def _repository(raw: dict[str, Any]) -> Repository:
    unknown = sorted(set(raw) - _REPOSITORY_KEYS)
    if unknown:
        hint = " (use token_env or token_file)" if "token" in unknown else ""
        raise ConfigError(f"unknown repository key(s): {', '.join(unknown)}{hint}")
    if not all(isinstance(value, str) and value for value in raw.values()):
        raise ConfigError("every repository value must be a non-empty string")
    for key in ("name", "repo", "path"):
        if key not in raw:
            raise ConfigError(f"a repository is missing `{key}`")
    if not _NAME.match(raw["name"]):
        raise ConfigError(f"name {raw['name']!r} must be lowercase kebab-case")
    if not _REPO.match(raw["repo"]) or ".." in raw["repo"]:
        raise ConfigError(f"repo {raw['repo']!r} must be owner/name")
    path = raw["path"].strip("/")
    if ".." in path.split("/"):
        raise ConfigError(f"path {raw['path']!r} must stay inside the repository")
    if "token_env" in raw and "token_file" in raw:
        raise ConfigError(f"{raw['name']}: set token_env or token_file, not both")
    return Repository(
        name=raw["name"],
        repo=raw["repo"],
        path="" if path == "." else path,
        ref=raw.get("ref", "HEAD"),
        api_url=_url(raw.get("api_url", DEFAULT_API_URL), "api_url"),
        web_url=_url(raw.get("web_url", DEFAULT_WEB_URL), "web_url"),
        token_env=raw.get("token_env"),
        token_file=raw.get("token_file"),
    )


def load_config(path: Path) -> Config:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ConfigError(f"cannot read {path}: {error}") from error
    entries = data.get("repositories")
    if not isinstance(entries, list) or not entries:
        raise ConfigError("declare at least one [[repositories]] entry")
    repositories = tuple(_repository(entry) for entry in entries)
    names = [repository.name for repository in repositories]
    if len(set(names)) != len(names):
        raise ConfigError("repository names must be unique")
    refresh = data.get("refresh_seconds", 300)
    if not isinstance(refresh, int) or refresh < 30:
        raise ConfigError("refresh_seconds must be an integer of at least 30")
    return Config(repositories=repositories, refresh_seconds=refresh)
