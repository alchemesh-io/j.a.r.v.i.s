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

    def test_each_user_sees_what_their_github_account_can_read(self) -> None:
        self.assertEqual(self.units_seen_by("token-alice"), ["Service:api", "Technology:queue"])
        self.assertEqual(self.units_seen_by("token-bob"), ["Service:api"])


if __name__ == "__main__":
    unittest.main()
