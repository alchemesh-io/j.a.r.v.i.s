"""Two inputs: the settings of the service, from its environment, and the repositories a signed-in
user asks for, sent by their browser.

The GitHub hosts are settings only: a browser must never choose where a user's token is sent.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

MAX_REPOSITORIES = 10
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_REPO = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}$")
_REPOSITORY_KEYS = {"name", "repo", "path", "ref"}


class ConfigError(ValueError):
    """A setting or a declaration cannot be used."""


@dataclass(frozen=True)
class Settings:
    public_url: str
    client_id: str = ""  # of the GitHub App; empty: sign in with a personal access token only
    client_secret: str = field(default="", repr=False)
    github_url: str = "https://github.com"
    api_url: str = "https://api.github.com"
    scope: str = (
        ""  # empty for a GitHub App; an OAuth App needs `repo` to read private repositories
    )

    @property
    def origin(self) -> str:
        """As a browser writes it: lowercase host, no default port."""
        parts = urlsplit(self.public_url)
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"  # IPv6
        default = {"https": 443, "http": 80}.get(parts.scheme)
        port = f":{parts.port}" if parts.port and parts.port != default else ""
        return f"{parts.scheme}://{host}{port}"

    @property
    def has_app(self) -> bool:
        return bool(self.client_id)

    @property
    def secure(self) -> bool:
        return self.public_url.startswith("https://")


@dataclass(frozen=True)
class Repository:
    name: str
    repo: str
    path: str
    ref: str = "HEAD"
    api_url: str = "https://api.github.com"
    web_url: str = "https://github.com"
    token: str = field(default="", repr=False)


def _url(value: str, key: str) -> str:
    parts = urlsplit(value)
    local = parts.hostname in {"localhost", "127.0.0.1"}
    if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and local)):
        raise ConfigError(f"{key} must be an https URL (http only on localhost), got {value!r}")
    return value.rstrip("/")


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env

    client_id = env.get("BUILDER_GITHUB_CLIENT_ID", "").strip()
    secret_file = env.get("BUILDER_GITHUB_CLIENT_SECRET_FILE", "")
    if secret_file:
        try:
            secret = Path(secret_file).read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as error:
            raise ConfigError(f"cannot read {secret_file}") from error
    else:
        secret = env.get("BUILDER_GITHUB_CLIENT_SECRET", "").strip()
    if bool(client_id) != bool(secret):
        raise ConfigError("set both the GitHub App client ID and secret, or neither")
    public_url = env.get("BUILDER_PUBLIC_URL", "").strip() or "http://localhost:8080"
    return Settings(
        public_url=_url(public_url, "BUILDER_PUBLIC_URL"),
        client_id=client_id,
        client_secret=secret,
        github_url=_url(env.get("BUILDER_GITHUB_URL") or Settings.github_url, "BUILDER_GITHUB_URL"),
        api_url=_url(
            env.get("BUILDER_GITHUB_API_URL") or Settings.api_url, "BUILDER_GITHUB_API_URL"
        ),
        scope=env.get("BUILDER_GITHUB_SCOPE", "").strip(),
    )


def _repository(raw: object, settings: Settings, token: str) -> Repository:
    if not isinstance(raw, dict) or set(raw) - _REPOSITORY_KEYS:
        raise ConfigError(f"a repository has only: {', '.join(sorted(_REPOSITORY_KEYS))}")
    if not all(isinstance(value, str) and len(value) <= 300 for value in raw.values()):
        raise ConfigError("every repository value must be a short string")
    name, repo = raw.get("name", ""), raw.get("repo", "")
    path = raw.get("path", "").strip("/")
    ref = raw.get("ref") or "HEAD"
    if not _NAME.match(name):
        raise ConfigError(f"name {name!r} must be lowercase kebab-case")
    if not _REPO.match(repo) or ".." in repo:
        raise ConfigError(f"repo {repo!r} must be owner/name")
    if ".." in path.split("/") or not path.isprintable() or not ref.isprintable() or ".." in ref:
        raise ConfigError(f"{name}: invalid path or ref")
    return Repository(
        name=name,
        repo=repo,
        path="" if path == "." else path,
        ref=ref,
        api_url=settings.api_url,
        web_url=settings.github_url,
        token=token,
    )


def parse_repositories(raw: object, settings: Settings, token: str) -> tuple[Repository, ...]:
    if not isinstance(raw, list) or len(raw) > MAX_REPOSITORIES:
        raise ConfigError(f"send a list of at most {MAX_REPOSITORIES} repositories")
    repositories = tuple(_repository(entry, settings, token) for entry in raw)
    names = [repository.name for repository in repositories]
    if len(set(names)) != len(names):
        raise ConfigError("repository names must be unique")
    return repositories
