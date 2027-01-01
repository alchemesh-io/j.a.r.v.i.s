"""A local stand-in for the two GitHub REST endpoints the builder calls."""

from __future__ import annotations

import io
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def tarball(files: dict[str, bytes], prefix: str = "owner-repo-abc123") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, content in files.items():
            info = tarfile.TarInfo(f"{prefix}/{path}")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


class FakeGitHub:
    """`repos` maps `owner/name` to `{"token": str, "sha": str, "files": {path: bytes}}`."""

    def __init__(self, repos: dict[str, dict[str, Any]]) -> None:
        self.repos = repos
        self.requests: list[tuple[str, str | None]] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                auth = self.headers.get("Authorization")
                fake.requests.append((self.path, auth))
                parts = self.path.strip("/").split("/")
                repo = fake.repos.get("/".join(parts[1:3]))
                if repo is None or auth != f"Bearer {repo['token']}":
                    self.send_error(404)
                    return
                body = repo["sha"].encode() if parts[3] == "commits" else tarball(repo["files"])
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def unit(kind: str, name: str, extra: str = "") -> bytes:
    return (
        f'---\ntype: "Work Unit"\nkind: {kind}\nmetadata:\n  name: {name}\n'
        f'title: "{name.title()}"\ndescription: "About {name}."\n{extra}---\n'
    ).encode()
