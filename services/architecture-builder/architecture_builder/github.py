"""The two GitHub REST calls the builder needs, with the standard library only."""

from __future__ import annotations

import http.client
import io
import posixpath
import tarfile
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from http.client import HTTPMessage
from typing import IO
from urllib.parse import quote, urlsplit

from workunits.frontmatter import parse_frontmatter

from .config import Repository

IMAGE_SUFFIXES = (".svg", ".png", ".jpg", ".jpeg", ".webp")
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
MAX_UNPACKED_BYTES = 512 * 1024 * 1024
MAX_MARKDOWN_BYTES = 1024 * 1024
MAX_IMAGE_BYTES = 512 * 1024
MAX_KEPT_BYTES = 64 * 1024 * 1024


def logo_path(unit_path: str, value: str) -> str:
    """Where a `logo` points in the repository: from its root if absolute, else from the unit."""
    if value.startswith("/"):
        return posixpath.normpath(value.lstrip("/"))
    return posixpath.normpath(posixpath.join(posixpath.dirname(unit_path), value))


class GitHubError(RuntimeError):
    """A repository could not be read. The message never contains the credential."""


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


def _get(repository: Repository, suffix: str, accept: str, limit: int) -> bytes:
    request = urllib.request.Request(  # noqa: S310 - config.py only accepts http(s) URLs
        f"{repository.api_url}/repos/{repository.repo}/{suffix}",
        headers={"Accept": accept, "User-Agent": "architecture-builder"},
    )
    token = repository.token()
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with _OPENER.open(request, timeout=60) as response:
            body: bytes = response.read(limit + 1)
    except urllib.error.HTTPError as error:
        raise GitHubError(f"GitHub answered {error.code} for {repository.repo}") from error
    except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
        raise GitHubError(f"cannot reach GitHub for {repository.repo}") from error
    except ValueError:  # not chained: the message may quote a request header
        raise GitHubError(f"cannot build the request for {repository.repo}") from None
    if len(body) > limit:
        raise GitHubError(f"{repository.repo}: response larger than {limit} bytes")
    return body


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


def _logo(content: bytes) -> str:
    """The `logo` of a file, read by the parser that will read the unit."""
    try:
        front, _ = parse_frontmatter(content.decode("utf-8-sig").replace("\r\n", "\n"))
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
    logos = {logo_path(path, value) for path, content in files.items() if (value := _logo(content))}
    logos = {path for path in logos if path.lower().endswith(IMAGE_SUFFIXES)}
    if logos:
        files |= _read(archive, repository, lambda path: MAX_IMAGE_BYTES if path in logos else -1)
    return files
