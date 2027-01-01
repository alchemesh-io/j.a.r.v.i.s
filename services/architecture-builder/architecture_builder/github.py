"""The GitHub calls the builder needs (sign-in and repository reads), with the standard library only."""

from __future__ import annotations

import http.client
import io
import json
import posixpath
import tarfile
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPMessage
from typing import IO
from urllib.parse import quote, urlencode, urlsplit

from .config import Repository, Settings
from .diagrams import MAX_DIAGRAM_BYTES, MAX_REPOSITORY_BYTES, SUFFIXES
from .documents import Documents, parse_documents

IMAGE_SUFFIXES = (".svg", ".png", ".jpg", ".jpeg", ".webp")
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
MAX_UNPACKED_BYTES = 512 * 1024 * 1024
MAX_MARKDOWN_BYTES = 1024 * 1024
MAX_IMAGE_BYTES = 512 * 1024
MAX_KEPT_BYTES = 16 * 1024 * 1024
MAX_UNITS = 3000
MAX_PATH_CHARS = 300


def logo_path(unit_path: str, value: str) -> str:
    """Where a `logo` points in the repository: from its root if absolute, else from the unit."""
    if value.startswith("/"):
        return posixpath.normpath(value.lstrip("/"))
    return posixpath.normpath(posixpath.join(posixpath.dirname(unit_path), value))


class GitHubError(RuntimeError):
    """GitHub could not be read. The message never contains a credential."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class _SameOriginAuth(urllib.request.HTTPRedirectHandler):
    """urllib forwards every header on redirect: keep the token on the host it was meant for."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            old, target = urlsplit(req.full_url), urlsplit(new.full_url)
            if (old.scheme, old.netloc) != (target.scheme, target.netloc):
                new.remove_header("Authorization")
        return new


_OPENER = urllib.request.build_opener(_SameOriginAuth)


def _open(request: urllib.request.Request, what: str, token: str, limit: int) -> bytes:
    request.add_header("User-Agent", "architecture-builder")
    try:
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        with _OPENER.open(request, timeout=60) as response:
            body: bytes = response.read(limit + 1)
    except urllib.error.HTTPError as error:
        raise GitHubError(f"GitHub answered {error.code} for {what}", error.code) from error
    except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
        raise GitHubError(f"cannot reach GitHub for {what}") from error
    except ValueError:  # not chained: the message may quote a request header
        raise GitHubError(f"cannot build the request for {what}") from None
    if len(body) > limit:
        raise GitHubError(f"{what}: response larger than {limit} bytes")
    return body


def api_get(token: str, url: str, what: str, limit: int) -> bytes:
    """A read of the GitHub API with a user's token. `url` starts with the configured API host."""
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})  # noqa: S310
    return _open(request, what, token, limit)


def _get(repository: Repository, suffix: str, accept: str, limit: int) -> bytes:
    request = urllib.request.Request(  # noqa: S310 - config.py only accepts http(s) URLs
        f"{repository.api_url}/repos/{repository.repo}/{suffix}", headers={"Accept": accept}
    )
    return _open(request, repository.repo, repository.token, limit)


def exchange_code(settings: Settings, code: str, verifier: str) -> str:
    form = {
        "client_id": settings.client_id,
        "client_secret": settings.client_secret,
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": f"{settings.public_url}/auth/callback",
    }
    request = urllib.request.Request(  # noqa: S310
        f"{settings.github_url}/login/oauth/access_token",
        data=urlencode(form).encode(),
        headers={"Accept": "application/json"},
    )
    answer = json.loads(_open(request, "the sign-in", "", 10_000))
    token = answer.get("access_token") if isinstance(answer, dict) else None
    if not isinstance(token, str) or not token or not all("!" <= c <= "~" for c in token):
        raise GitHubError("GitHub refused the sign-in")
    return token


def fetch_login(settings: Settings, token: str) -> str:
    request = urllib.request.Request(  # noqa: S310
        f"{settings.api_url}/user", headers={"Accept": "application/vnd.github+json"}
    )
    answer = json.loads(_open(request, "the signed-in user", token, 100_000))
    login = answer.get("login") if isinstance(answer, dict) else None
    if not isinstance(login, str) or not login:
        raise GitHubError("GitHub did not name the user")
    return login


def resolve_sha(repository: Repository) -> str:
    body = _get(
        repository, f"commits/{quote(repository.ref, safe='')}", "application/vnd.github.sha", 100
    )
    sha = body.decode("ascii", "replace").strip()
    if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
        raise GitHubError(f"{repository.repo}: unexpected answer when resolving the ref")
    return sha


def fetch_archive(repository: Repository, sha: str) -> bytes:
    return _get(repository, f"tarball/{sha}", "application/vnd.github+json", MAX_ARCHIVE_BYTES)


def _read(
    archive: bytes,
    repository: Repository,
    wanted: Callable[[str], int],
    counted: Callable[[str, int], None] = lambda path, size: None,
) -> dict[str, bytes]:
    """Read into memory the members `wanted` gives a size limit: nothing is written to disk."""
    files: dict[str, bytes] = {}
    kept = unpacked = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r|gz") as tar:
            for member in tar:
                unpacked += member.size  # skipping a member still decompresses it
                if unpacked > MAX_UNPACKED_BYTES:
                    raise GitHubError(f"{repository.repo}: the archive is too large once unpacked")
                path = member.name.partition("/")[2]  # drop the `owner-repo-sha/` folder
                if not member.isfile() or ".." in path.split("/"):
                    continue
                if member.size > wanted(path) or not path.isprintable():
                    continue
                kept += member.size
                counted(path, member.size)
                if kept > MAX_KEPT_BYTES:
                    raise GitHubError(f"{repository.repo}: too much content to load")
                handle = tar.extractfile(member)
                if handle is not None:
                    files[path] = handle.read()
    except (tarfile.TarError, EOFError, OSError, zlib.error) as error:
        raise GitHubError(f"{repository.repo}: invalid archive") from error
    return files


@dataclass(frozen=True)
class Download:
    files: dict[str, bytes]
    documents: Documents


def extract(archive: bytes, repository: Repository) -> Download:
    """The work units first, then only the images they reference."""
    prefix = f"{repository.path}/" if repository.path else ""

    def unit(path: str) -> int:
        return (
            MAX_MARKDOWN_BYTES if path.startswith(prefix) and path.lower().endswith(".md") else -1
        )

    files = _read(archive, repository, unit)
    if len(files) > MAX_UNITS:
        raise GitHubError(f"{repository.repo}: more than {MAX_UNITS} markdown files under the path")
    documents = parse_documents(files)
    logos = {
        logo_path(path, value)
        for path, front in documents.fronts.items()
        if isinstance(value := front.get("logo"), str) and value
    }
    logos = {p for p in logos if p.lower().endswith(IMAGE_SUFFIXES) and len(p) <= MAX_PATH_CHARS}
    if logos:
        files |= _read(archive, repository, lambda path: MAX_IMAGE_BYTES if path in logos else -1)
    return Download(files | _diagrams(archive, repository), documents)


def _diagrams(archive: bytes, repository: Repository) -> dict[str, bytes]:
    """Diagram files anywhere in the repository; past their budget the rest is left out."""
    taken = 0

    def wanted(path: str) -> int:
        nonlocal taken
        if not path.lower().endswith(SUFFIXES) or len(path) > MAX_PATH_CHARS:
            return -1
        return min(MAX_DIAGRAM_BYTES, MAX_REPOSITORY_BYTES - taken)

    def counted(path: str, size: int) -> None:
        nonlocal taken
        taken += size

    return _read(archive, repository, wanted, counted)
