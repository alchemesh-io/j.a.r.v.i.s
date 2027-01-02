"""The HTTP surface: the editor page and its assets for anyone, the catalog for signed-in users."""

from __future__ import annotations

import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import browse
from .auth import SESSION_SECONDS, Session, Sessions, finish_sign_in, start_sign_in, token_sign_in
from .config import ConfigError, Settings, parse_repositories
from .github import GitHubError
from .loader import Busy, Loader, Unauthorized

LOG = logging.getLogger("architecture_builder")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    **{
        f"/static/{name}": (name, "text/javascript; charset=utf-8")
        for name in ("boot.js", "builder.js", "icons.js")
    },
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
}
MAX_BODY_BYTES = 16 * 1024
PAGE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'"
)
# A logo is repository content: opened on its own, an SVG must not run scripts on this origin.
LOGO_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"


class Handler(BaseHTTPRequestHandler):
    server: BuilderServer
    server_version = "architecture-builder"
    sys_version = ""
    timeout = 30

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        # Without the query string: the sign-in callback carries a one-time code.
        LOG.info("%s %s %s", self.command, urlsplit(self.path).path, int(code))

    # ------------------------------------------------------------------ cookies and sessions
    def _cookie_name(self, name: str) -> str:
        # `__Host-` makes the browser refuse a cookie set by another subdomain.
        return f"__Host-{name}" if self.server.settings.secure else name

    def _cookie(self, name: str) -> str:
        # Read by hand: `SimpleCookie` drops everything after another application's odd cookie.
        wanted = self._cookie_name(name)
        for pair in self.headers.get("Cookie", "").split(";"):
            key, _, value = pair.strip().partition("=")
            if key == wanted and value.isascii():
                return value
        return ""

    def _set_cookie(self, name: str, value: str, max_age: int) -> tuple[str, str]:
        secure = "; Secure" if self.server.settings.secure else ""
        return (
            "Set-Cookie",
            f"{self._cookie_name(name)}={value}; Path=/; Max-Age={max_age}; HttpOnly; "
            f"SameSite=Lax{secure}",
        )

    def _session(self) -> Session | None:
        return self.server.sessions.get(self._cookie("session"))

    def _signed_out(self) -> None:
        # `app` tells the page whether to offer "Sign in with GitHub" beside the token.
        app = self.server.settings.has_app
        self._json({"error": "sign in with GitHub", "app": app}, HTTPStatus.UNAUTHORIZED)

    # ------------------------------------------------------------------ routes
    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        path = url.path
        if path in ASSETS:
            name, content_type = ASSETS[path]
            self._send((STATIC_DIR / name).read_bytes(), content_type)
        elif path == "/auth/login" and self.server.settings.has_app:
            location, pending = start_sign_in(self.server.settings)
            self._redirect(location, [self._set_cookie("signin", pending, 600)])
        elif path == "/auth/callback" and self.server.settings.has_app:
            self._callback(parse_qs(url.query))
        elif path == "/healthz":
            self._json({"status": "ok"})
        elif path == "/api/me":
            session = self._session()
            if session:
                self._json({"login": session.login})
            else:
                self._signed_out()
        elif path in {"/api/repos", "/api/branches", "/api/folders"}:
            self._browse(path, parse_qs(url.query))
        elif path.startswith(("/logos/", "/diagrams/")):
            # Only what the user's own load listed, looked up by exact URL.
            session = self._session()
            held = (session.logos | session.diagrams) if session else {}
            content = held.get(path[1:])
            if content:
                self._send(content[1], content[0], csp=LOGO_CSP)
            else:
                self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        else:
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        # A browser always says where a POST comes from: refuse any other site.
        if self.headers.get("Origin") != self.server.settings.origin:
            self._json({"error": "cross-origin request"}, HTTPStatus.FORBIDDEN)
            return
        path = urlsplit(self.path).path
        if path == "/auth/token":
            self._token_sign_in()
        elif path == "/auth/logout":
            self.server.sessions.delete(self._cookie("session"))
            self._json({}, headers=[self._set_cookie("session", "", 0)])
        elif path == "/api/catalog":
            self._catalog()
        else:
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def _callback(self, query: dict[str, list[str]]) -> None:
        settings = self.server.settings
        try:
            login, token = finish_sign_in(
                settings,
                self._cookie("signin"),
                query.get("code", [""])[0],
                query.get("state", [""])[0],
            )
        except GitHubError as error:
            LOG.warning("sign-in failed: %s", error)
            self._redirect(f"{settings.public_url}/?signin=failed", [])
            return
        self.server.sessions.delete(self._cookie("session"))
        LOG.info("%s signed in", login)
        self._redirect(
            f"{settings.public_url}/",
            [
                self._set_cookie(
                    "session", self.server.sessions.create(login, token), SESSION_SECONDS
                ),
                self._set_cookie("signin", "", 0),
            ],
        )

    def _token_sign_in(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", ""))
            if not 0 < length <= MAX_BODY_BYTES:
                raise ValueError
            value = json.loads(self.rfile.read(length))["token"]
        except (ValueError, KeyError, TypeError, RecursionError):
            self._json({"error": "expected {token}"}, HTTPStatus.BAD_REQUEST)
            return
        try:
            login, token = token_sign_in(self.server.settings, value)
        except GitHubError as error:
            # A refused token is the user's to fix, not a failure: say so, keep nothing.
            self._json({"error": str(error)}, HTTPStatus.UNAUTHORIZED)
            return
        self.server.sessions.delete(self._cookie("session"))
        LOG.info("%s signed in with a token", login)
        session = self.server.sessions.create(login, token)
        self._json(
            {"login": login}, headers=[self._set_cookie("session", session, SESSION_SECONDS)]
        )

    def _browse(self, path: str, query: dict[str, list[str]]) -> None:
        """The lists behind the repository picker, one request at a time per account."""
        session = self._session()
        if not session:
            self._signed_out()
            return
        settings = self.server.settings
        try:
            with self.server.loader.exclusive(f"browse:{session.login}"):
                if path == "/api/repos":
                    repositories = browse.list_repositories(settings, session.token)
                    self._json({"repositories": repositories})
                    return
                raw = {
                    "name": "browse",
                    "repo": query.get("repo", [""])[0],
                    "path": "",
                    "ref": query.get("ref", [""])[0],
                }
                (repository,) = parse_repositories([raw], settings, session.token)
                if path == "/api/branches":
                    self._json({"branches": browse.list_branches(repository)})
                else:
                    folders, truncated = browse.list_folders(repository)
                    self._json({"folders": folders, "truncated": truncated})
        except ConfigError as error:
            self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
        except Busy:
            self._json({"error": "still loading, try again"}, HTTPStatus.TOO_MANY_REQUESTS)
        except GitHubError as error:
            if error.status == 401:
                self.server.sessions.delete(self._cookie("session"))
                self._signed_out()
                return
            self._json({"error": str(error)}, HTTPStatus.BAD_GATEWAY)

    def _catalog(self) -> None:
        session = self._session()
        if not session:
            self._signed_out()
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
            if not 0 < length <= MAX_BODY_BYTES:
                raise ValueError
            body = json.loads(self.rfile.read(length))
            declared = body["repositories"]
            repositories = parse_repositories(declared, self.server.settings, session.token)
        except ConfigError as error:
            self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
            return
        except (ValueError, KeyError, TypeError, RecursionError):
            self._json({"error": "expected {repositories: [...]}"}, HTTPStatus.BAD_REQUEST)
            return
        try:
            catalog, sources = self.server.loader.load(repositories, session.login)
        except Busy:
            self._json(
                {"error": "your repositories are already loading"}, HTTPStatus.TOO_MANY_REQUESTS
            )
            return
        except Unauthorized:
            self.server.sessions.delete(self._cookie("session"))
            self._signed_out()
            return
        session.logos = catalog.logos
        session.diagrams = catalog.diagrams
        self._json({**catalog.data, "sources": sources, "warnings": catalog.warnings[:50]})

    # ------------------------------------------------------------------ responses
    def _redirect(self, location: str, headers: list[tuple[str, str]]) -> None:
        self._send(b"", "text/plain", HTTPStatus.FOUND, headers=[("Location", location), *headers])

    def _json(
        self,
        value: object,
        status: HTTPStatus = HTTPStatus.OK,
        headers: list[tuple[str, str]] | None = None,
    ) -> None:
        self._send(json.dumps(value).encode(), "application/json", status, headers=headers)

    def _send(
        self,
        body: bytes,
        content_type: str,
        status: HTTPStatus = HTTPStatus.OK,
        csp: str = PAGE_CSP,
        headers: list[tuple[str, str]] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "private, no-store")
        for name, value in headers or []:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


class BuilderServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], settings: Settings) -> None:
        super().__init__(address, Handler)
        self.settings = settings
        self.sessions = Sessions()
        self.loader = Loader()
