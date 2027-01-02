"""Contract of the standalone architecture builder: users sign in with GitHub, choose repositories in
their own browser, and see only the work units their own GitHub account can read."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "services" / "architecture-builder"
sys.path.insert(0, str(SERVICE / "tests"))

from fake_github import CLIENT_ID, CLIENT_SECRET, Browser, FakeGitHub, unit  # noqa: E402

REPOSITORIES = [
    {"name": "platform", "repo": "acme/platform", "path": "arch/work-units"},
    {"name": "data", "repo": "acme/data", "path": "units"},
]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
    return port


class ArchitectureBuilderContract(unittest.TestCase):
    def setUp(self) -> None:
        self.github = FakeGitHub(
            {"token-alice": "alice", "token-bob": "bob"},
            {
                "acme/platform": {
                    "readers": {"alice", "bob"},
                    "sha": "a" * 40,
                    "files": {"arch/work-units/service/api.md": unit("Service", "api")},
                },
                "acme/data": {
                    "readers": {"alice"},
                    "sha": "b" * 40,
                    "files": {"units/technology/queue.md": unit("Technology", "queue")},
                },
            },
        )
        self.addCleanup(self.github.close)
        port = free_port()
        self.base = f"http://127.0.0.1:{port}"
        process = subprocess.Popen(
            [sys.executable, "-m", "architecture_builder", "--port", str(port)],
            cwd=SERVICE,
            env={
                **os.environ,
                "BUILDER_PUBLIC_URL": self.base,
                "BUILDER_GITHUB_CLIENT_ID": CLIENT_ID,
                "BUILDER_GITHUB_CLIENT_SECRET": CLIENT_SECRET,
                "BUILDER_GITHUB_URL": self.github.url,
                "BUILDER_GITHUB_API_URL": self.github.url,
            },
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(process.wait)
        self.addCleanup(process.terminate)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                Browser(self.base).request("/healthz")
                return
            except OSError:
                time.sleep(0.1)
        self.fail("the service never started")

    def units_seen_by(self, token: str) -> list[str]:
        self.github.signing_in = token
        browser = Browser(self.base)
        browser.request("/auth/login")
        status, body = browser.request("/api/catalog", {"repositories": REPOSITORIES})
        self.assertEqual(status, 200, body)
        self.assertNotIn(token.encode(), body)
        return sorted(f"{u['kind']}:{u['name']}" for u in json.loads(body)["units"])

    def test_ships_its_own_image_definition(self) -> None:
        self.assertTrue((SERVICE / "Dockerfile").is_file())

    def test_nothing_is_readable_without_signing_in(self) -> None:
        browser = Browser(self.base)
        self.assertEqual(browser.request("/api/me")[0], 401)
        self.assertEqual(browser.request("/api/catalog", {"repositories": REPOSITORIES})[0], 401)

    def test_a_user_picks_among_the_repositories_branches_and_folders_they_can_read(self) -> None:
        self.github.signing_in = "token-bob"
        browser = Browser(self.base)
        self.assertEqual(browser.request("/api/repos")[0], 401)
        browser.request("/auth/login")

        def get(path: str, key: str) -> object:
            status, body = browser.request(path)
            self.assertEqual(status, 200, body)
            return json.loads(body)[key]

        self.assertEqual(
            get("/api/repos", "repositories"),
            [{"repo": "acme/platform", "default_branch": "main", "private": True}],
        )
        self.assertEqual(get("/api/branches?repo=acme/platform", "branches"), ["main"])
        folders = get("/api/folders?repo=acme/platform&ref=main", "folders")
        assert isinstance(folders, list)
        self.assertIn({"path": "arch/work-units", "files": 1}, folders)
        self.assertEqual(browser.request("/api/branches?repo=acme/data")[0], 502)

    def test_a_user_can_sign_in_with_a_personal_access_token_instead(self) -> None:
        browser = Browser(self.base)
        self.assertEqual(browser.request("/auth/token", {"token": "not-a-token"})[0], 401)
        self.assertEqual(browser.request("/api/me")[0], 401)
        status, body = browser.request("/auth/token", {"token": "token-bob"})
        self.assertEqual((status, json.loads(body)), (200, {"login": "bob"}))
        status, body = browser.request("/api/catalog", {"repositories": REPOSITORIES})
        self.assertEqual(status, 200, body)
        self.assertEqual([u["name"] for u in json.loads(body)["units"]], ["api"])
        self.assertNotIn(b"token-bob", body)

    def test_diagrams_of_the_repositories_are_found_and_opened(self) -> None:
        diagram = {
            "format": "jarvis-architecture-builder",
            "name": "Ingestion flow",
            "nodes": [{"id": "n1", "type": "unit", "kind": "Service", "unit": "api"}],
            "links": [],
        }
        self.github.repos["acme/data"]["files"]["docs/schemas/flow.archdiagram.json"] = json.dumps(
            diagram
        ).encode()
        self.github.signing_in = "token-alice"
        alice = Browser(self.base)
        alice.request("/auth/login")
        status, body = alice.request("/api/catalog", {"repositories": REPOSITORIES})
        self.assertEqual(status, 200, body)
        (found,) = json.loads(body)["diagrams"]
        self.assertEqual(
            (found["name"], found["source"], found["path"], found["blocks"]),
            ("Ingestion flow", "data", "docs/schemas/flow.archdiagram.json", 1),
        )
        status, body = alice.request("/" + found["url"])
        self.assertEqual((status, json.loads(body)), (200, diagram))
        self.assertEqual(Browser(self.base).request("/" + found["url"])[0], 404)

    def test_each_user_sees_what_their_github_account_can_read(self) -> None:
        self.assertEqual(self.units_seen_by("token-alice"), ["Service:api", "Technology:queue"])
        self.assertEqual(self.units_seen_by("token-bob"), ["Service:api"])


if __name__ == "__main__":
    unittest.main()
