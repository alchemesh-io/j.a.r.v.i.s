"""The two GitHub REST calls the builder needs, with the standard library only."""

from __future__ import annotations

import io
import tarfile
import urllib.error
import urllib.request
from http.client import HTTPMessage
from typing import IO
from urllib.parse import quote, urlsplit

from .config import Repository

IMAGE_SUFFIXES = (".svg", ".png", ".jpg", ".jpeg", ".webp")
MAX_ARCHIVE_BYTES = 200 * 1024 * 1024
MAX_MARKDOWN_BYTES = 1024 * 1024
MAX_IMAGE_BYTES = 512 * 1024
MAX_KEPT_BYTES = 64 * 1024 * 1024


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
    except (urllib.error.URLError, OSError) as error:
        raise GitHubError(f"cannot reach GitHub for {repository.repo}") from error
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
    """The markdown files under the work-units folder, and the images a unit may use as its logo."""
    archive = _get(repository, f"tarball/{sha}", "application/vnd.github+json", MAX_ARCHIVE_BYTES)
    return extract(archive, repository)


def extract(archive: bytes, repository: Repository) -> dict[str, bytes]:
    """Read members into memory: nothing is written to disk, so no member name can escape."""
    prefix = f"{repository.path}/" if repository.path else ""
    files: dict[str, bytes] = {}
    kept = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r|gz") as tar:
            for member in tar:
                path = member.name.partition("/")[2]  # drop the `owner-repo-sha/` folder
                if not member.isfile() or ".." in path.split("/"):
                    continue
                lower = path.lower()
                if lower.endswith(".md") and path.startswith(prefix):
                    limit = MAX_MARKDOWN_BYTES
                elif lower.endswith(IMAGE_SUFFIXES):
                    limit = MAX_IMAGE_BYTES
                else:
                    continue
                if member.size > limit:
                    continue
                kept += member.size
                if kept > MAX_KEPT_BYTES:
                    raise GitHubError(f"{repository.repo}: too much content to load")
                handle = tar.extractfile(member)
                if handle is not None:
                    files[path] = handle.read()
    except tarfile.TarError as error:
        raise GitHubError(f"{repository.repo}: invalid archive") from error
    return files
