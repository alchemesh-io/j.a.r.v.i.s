"""A local stand-in for the GitHub endpoints the builder calls: OAuth sign-in and repository reads."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import tarfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

CLIENT_ID, CLIENT_SECRET = "client-id", "client-secret"


def tarball(files: dict[str, bytes], prefix: str = "owner-repo-abc123") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, content in files.items():
            info = tarfile.TarInfo(f"{prefix}/{path}")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


class FakeGitHub:
    """`users` maps a token to a login. `repos` maps `owner/name` to
    `{"readers": {login}, "sha": str, "files": {path: bytes}}`. Whoever authorizes is `signing_in`."""

    def __init__(self, users: dict[str, str], repos: dict[str, dict[str, Any]]) -> None:
        self.users = users
        self.repos = repos
        self.signing_in = next(iter(users))
        self.requests: list[tuple[str, str | None]] = []
        self.challenges: dict[str, str] = {}
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass

            def _send(self, body: bytes) -> None:
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
                form = {key: values[0] for key, values in parse_qs(raw).items()}
                digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
                challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
                token = form.get("code", "")
                if (
                    form.get("client_id") != CLIENT_ID
                    or form.get("client_secret") != CLIENT_SECRET
                    or fake.challenges.pop(token, None) != challenge
                ):
                    self._send(b'{"error": "bad_verification_code"}')
                    return
                self._send(json.dumps({"access_token": token}).encode())

            def do_GET(self) -> None:
                url = urlsplit(self.path)
                if url.path == "/login/oauth/authorize":
                    query = {key: values[0] for key, values in parse_qs(url.query).items()}
                    fake.challenges[fake.signing_in] = query["code_challenge"]
                    back = urlencode({"code": fake.signing_in, "state": query["state"]})
                    self.send_response(302)
                    self.send_header("Location", f"{query['redirect_uri']}?{back}")
                    self.end_headers()
                    return
                auth = self.headers.get("Authorization")
                fake.requests.append((self.path, auth))
                login = fake.users.get((auth or "").removeprefix("Bearer "))
                if login is None:
                    self.send_error(401)
                    return
                if url.path == "/user":
                    self._send(json.dumps({"login": login}).encode())
                    return
                readable = [
                    {"full_name": name, "default_branch": "main", "private": True}
                    for name, repo in fake.repos.items()
                    if login in repo["readers"]
                ]
                if url.path == "/user/installations":
                    self._send(json.dumps({"installations": [{"id": 1}]}).encode())
                    return
                if url.path == "/user/installations/1/repositories":
                    self._send(json.dumps({"repositories": readable}).encode())
                    return
                parts = url.path.strip("/").split("/")
                repo = fake.repos.get("/".join(parts[1:3]))
                if repo is None or login not in repo["readers"]:
                    self.send_error(404)
                    return
                if parts[3] == "branches":
                    names = repo.get("branches", ["main"])
                    self._send(json.dumps([{"name": name} for name in names]).encode())
                elif parts[3] == "git":
                    tree = [{"path": path, "type": "blob"} for path in repo["files"]]
                    self._send(json.dumps({"tree": tree, "truncated": False}).encode())
                else:
                    sha = repo["sha"].encode()
                    self._send(sha if parts[3] == "commits" else tarball(repo["files"]))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class Browser:
    """Cookies and redirects, as much of a browser as the sign-in needs."""

    def __init__(self, base: str) -> None:
        import http.cookiejar
        import urllib.request

        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def request(
        self, path: str, body: object = None, headers: dict[str, str] | None = None
    ) -> tuple[int, bytes]:
        import urllib.error
        import urllib.request

        data = None if body is None else json.dumps(body).encode()
        sent = {"Origin": self.base, "Content-Type": "application/json"} if data else {}
        request = urllib.request.Request(
            self.base + path, data=data, headers={**sent, **(headers or {})}
        )
        try:
            with self.opener.open(request, timeout=10) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()


def unit(kind: str, name: str, extra: str = "") -> bytes:
    return (
        f'---\ntype: "Work Unit"\nkind: {kind}\nmetadata:\n  name: {name}\n'
        f'title: "{name.title()}"\ndescription: "About {name}."\n{extra}---\n'
    ).encode()
