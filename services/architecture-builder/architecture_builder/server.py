"""The HTTP surface: the editor page, its assets, the logos and the catalog. Read only."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .store import Store

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
ASSETS = {
    "/static/builder.js": ("builder.js", "text/javascript; charset=utf-8"),
    "/static/icons.js": ("icons.js", "text/javascript; charset=utf-8"),
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
}
DATA_MARKER = "__BUILDER_DATA__"
PAGE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'"
)
# A logo is repository content: opened on its own, an SVG must not run scripts on this origin.
LOGO_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"


def render_page(data: dict[str, Any]) -> bytes:
    embedded = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    return page.replace(DATA_MARKER, embedded).encode("utf-8", "replace")


class Handler(BaseHTTPRequestHandler):
    server: BuilderServer
    server_version = "architecture-builder"
    sys_version = ""
    timeout = 30

    def do_GET(self) -> None:
        self._route()

    def do_HEAD(self) -> None:
        self._route()

    def _route(self) -> None:
        path = urlsplit(self.path).path
        store = self.server.store
        catalog = store.catalog
        if path in {"/", "/index.html"}:
            self._send(render_page(catalog.data), "text/html; charset=utf-8")
        elif path in ASSETS:
            name, content_type = ASSETS[path]
            self._send((STATIC_DIR / name).read_bytes(), content_type)
        elif path[1:] in catalog.logos:  # only what a unit references, looked up by exact URL
            content_type, content = catalog.logos[path[1:]]
            self._send(content, content_type, csp=LOGO_CSP)
        elif path == "/api/units":
            self._json(catalog.data)
        elif path == "/api/sources":
            self._json(store.sources())
        elif path == "/healthz":
            self._json({"status": "ok"})
        elif path == "/readyz":
            status = HTTPStatus.OK if store.ready else HTTPStatus.SERVICE_UNAVAILABLE
            self._json({"ready": store.ready}, status)
        else:
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    def _json(self, value: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        self._send(json.dumps(value).encode(), "application/json", status)

    def _send(
        self,
        body: bytes,
        content_type: str,
        status: HTTPStatus = HTTPStatus.OK,
        csp: str = PAGE_CSP,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


class BuilderServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], store: Store) -> None:
        super().__init__(address, Handler)
        self.store = store
