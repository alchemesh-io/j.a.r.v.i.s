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
from http.client import HTTPMessage
from typing import IO, Any
from urllib.parse import quote, urlencode, urlsplit

from workunits.frontmatter import parse_frontmatter, split_frontmatter

from .config import Repository, Settings

IMAGE_SUFFIXES = (".svg", ".png", ".jpg", ".jpeg", ".webp")
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
MAX_UNPACKED_BYTES = 512 * 1024 * 1024
MAX_MARKDOWN_BYTES = 1024 * 1024
MAX_IMAGE_BYTES = 512 * 1024
MAX_KEPT_BYTES = 16 * 1024 * 1024
MAX_UNITS = 3000
MAX_FRONT_MATTER_CHARS = 32 * 1024
MAX_BRACKETS_PER_LINE = 64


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


def fetch_files(repository: Repository, sha: str) -> dict[str, bytes]:
    """The markdown files under the work-units folder, and the images they use as logos."""
    archive = _get(repository, f"tarball/{sha}", "application/vnd.github+json", MAX_ARCHIVE_BYTES)
    return extract(archive, repository)


def _read(archive: bytes, repository: Repository, wanted: Callable[[str], int]) -> dict[str, bytes]:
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
                if kept > MAX_KEPT_BYTES:
                    raise GitHubError(f"{repository.repo}: too much content to load")
                handle = tar.extractfile(member)
                if handle is not None:
                    files[path] = handle.read()
    except (tarfile.TarError, EOFError, OSError, zlib.error) as error:
        raise GitHubError(f"{repository.repo}: invalid archive") from error
    return files


def read_front_matter(content: bytes) -> dict[str, Any] | None:
    """The parser's time grows with nesting depth times length: anyone who owns a repository
    chooses both, so they are bounded before it runs. Raises ValueError."""
    text = content.decode("utf-8-sig").replace("\r\n", "\n")
    raw, _ = split_frontmatter(text)
    if raw is not None and (
        len(raw) > MAX_FRONT_MATTER_CHARS
        or any(
            line.count("[") + line.count("{") > MAX_BRACKETS_PER_LINE for line in raw.split("\n")
        )
    ):
        raise ValueError("front matter too large or too deeply nested")
    return parse_frontmatter(text)[0]


def _logo(content: bytes) -> str:
    """The `logo` of a file, read by the parser that will read the unit."""
    try:
        front = read_front_matter(content)
    except (ValueError, RecursionError):  # reported when the catalog is built
        return ""
    value = (front or {}).get("logo")
    return value if isinstance(value, str) else ""


def extract(archive: bytes, repository: Repository) -> dict[str, bytes]:
    """The work units first, then only the images they reference."""
    prefix = f"{repository.path}/" if repository.path else ""

    def unit(path: str) -> int:
        return (
            MAX_MARKDOWN_BYTES if path.startswith(prefix) and path.lower().endswith(".md") else -1
        )

    files = _read(archive, repository, unit)
    if len(files) > MAX_UNITS:
        raise GitHubError(f"{repository.repo}: more than {MAX_UNITS} markdown files under the path")
    logos = {logo_path(path, value) for path, content in files.items() if (value := _logo(content))}
    logos = {path for path in logos if path.lower().endswith(IMAGE_SUFFIXES)}
    if logos:
        files |= _read(archive, repository, lambda path: MAX_IMAGE_BYTES if path in logos else -1)
    return files
