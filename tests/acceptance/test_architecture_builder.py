"""Contract of the standalone architecture builder: it serves work units read from several GitHub
repositories, each with its own credentials, and never from its own filesystem."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "services" / "architecture-builder"
sys.path.insert(0, str(SERVICE / "tests"))

from fake_github import FakeGitHub, unit  # noqa: E402


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
    return port


class ArchitectureBuilderContract(unittest.TestCase):
    def test_ships_its_own_image_definition(self) -> None:
        self.assertTrue((SERVICE / "Dockerfile").is_file())

    def test_serves_units_from_several_authenticated_repositories(self) -> None:
        github = FakeGitHub(
            {
                "acme/platform": {
                    "token": "token-a",
                    "sha": "a" * 40,
                    "files": {"arch/work-units/service/api.md": unit("Service", "api")},
                },
                "acme/data": {
                    "token": "token-b",
                    "sha": "b" * 40,
                    "files": {
                        "units/technology/queue.md": unit("Technology", "queue"),
                        "elsewhere/service/ignored.md": unit("Service", "ignored"),
                    },
                },
            }
        )
        self.addCleanup(github.close)
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "repositories.toml"
            config.write_text(
                "".join(
                    f'[[repositories]]\nname = "{name}"\nrepo = "acme/{name}"\npath = "{path}"\n'
                    f'api_url = "{github.url}"\ntoken_env = "{env}"\n'
                    for name, path, env in (
                        ("platform", "arch/work-units", "TOKEN_A"),
                        ("data", "units", "TOKEN_B"),
                    )
                ),
                encoding="utf-8",
            )
            port = free_port()
            process = subprocess.Popen(
                [sys.executable, "-m", "architecture_builder", "--config", str(config),
                 "--port", str(port)],
                cwd=SERVICE,
                env={**os.environ, "TOKEN_A": "token-a", "TOKEN_B": "token-b"},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )  # fmt: skip
            self.addCleanup(process.wait)
            self.addCleanup(process.terminate)
            base = f"http://127.0.0.1:{port}"
            self._wait_ready(base)
            with urllib.request.urlopen(f"{base}/api/units", timeout=5) as response:
                data = json.load(response)
            self.assertEqual(
                sorted(f"{u['kind']}:{u['name']}" for u in data["units"]),
                ["Service:api", "Technology:queue"],
            )
            with urllib.request.urlopen(f"{base}/", timeout=5) as response:
                page = response.read().decode()
            self.assertIn('id="bb-app"', page)
            self.assertNotIn("token-a", page + json.dumps(data))

    def _wait_ready(self, base: str) -> None:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(f"{base}/readyz", timeout=1):
                    return
            except (urllib.error.URLError, OSError):
                time.sleep(0.1)
        self.fail("the service never became ready")


if __name__ == "__main__":
    unittest.main()
