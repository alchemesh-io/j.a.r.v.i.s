"""Unit tests of the architecture builder."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.client import HTTPMessage
from io import BytesIO
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401
from architecture_builder.catalog import Snapshot, build_catalog
from architecture_builder.config import Config, ConfigError, Repository, load_config
from architecture_builder.github import GitHubError, _SameOriginAuth, extract
from architecture_builder.server import BuilderServer, render_page
from architecture_builder.store import Store
from fake_github import FakeGitHub, tarball, unit

LOGO = b'<svg xmlns="http://www.w3.org/2000/svg"/>'


def load(text: str) -> Config:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "repositories.toml"
        path.write_text(text, encoding="utf-8")
        return load_config(path)


def entry(**values: str) -> str:
    merged = {"name": "a", "repo": "o/r", "path": "units", **values}
    return "[[repositories]]\n" + "".join(f'{k} = "{v}"\n' for k, v in merged.items())


def snapshot(files: dict[str, bytes], name: str = "a") -> Snapshot:
    return Snapshot(Repository(name, "o/r", "units"), "c" * 40, files)


class ConfigTests(unittest.TestCase):
    def test_reads_a_declaration(self) -> None:
        repository = load(entry(path="/units/", ref="main")).repositories[0]
        self.assertEqual((repository.path, repository.ref), ("units", "main"))

    def test_refuses_unsafe_declarations(self) -> None:
        for text in (
            "",
            entry(token="secret"),
            entry(repo="o"),
            entry(path="a/../.."),
            entry(api_url="http://example.com"),
            entry(name="Not Valid"),
            entry(token_env="A", token_file="b"),
            entry() + entry(),
            "refresh_seconds = 1\n" + entry(),
        ):
            with self.subTest(text=text), self.assertRaises(ConfigError):
                load(text)

    def test_a_declared_credential_must_exist(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True), self.assertRaises(ConfigError):
            Repository("a", "o/r", "", token_env="MISSING").token()
        with self.assertRaises(ConfigError):
            Repository("a", "o/r", "", token_file="/nonexistent").token()

    def test_reads_a_token_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "t").write_text("abc\n", encoding="utf-8")
            self.assertEqual(
                Repository("a", "o/r", "", token_file=f"{tmp}/t").token(),
                "abc",
            )


class GitHubTests(unittest.TestCase):
    def test_the_token_does_not_follow_a_redirect_to_another_host(self) -> None:
        request = urllib.request.Request("https://api.github.com/x")
        request.add_header("Authorization", "Bearer secret")
        for url, kept in (
            ("https://codeload.github.com/x", False),
            ("http://api.github.com/x", False),
            ("https://api.github.com/y", True),
        ):
            new = _SameOriginAuth().redirect_request(
                request, BytesIO(), 302, "Found", HTTPMessage(), url
            )
            assert new is not None
            self.assertEqual(new.has_header("Authorization"), kept, url)

    def test_keeps_only_work_units_and_images(self) -> None:
        archive = tarball(
            {
                "units/service/a.md": b"---\nlogo: /assets/logo.svg\n---\n",
                "other/b.md": b"x",
                "assets/logo.svg": LOGO,
                "docs/unused-screenshot.png": LOGO,
                "units/code.py": b"x",
                "units/../escape.md": b"x",
            }
        )
        files = extract(archive, Repository("a", "o/r", "units"))
        self.assertEqual(sorted(files), ["assets/logo.svg", "units/service/a.md"])

    def test_finds_logos_as_the_parser_reads_them(self) -> None:
        archive = tarball(
            {"units/a.md": b'---\n"logo": my logo.svg\n---\n', "units/my logo.svg": LOGO}
        )
        self.assertIn("units/my logo.svg", extract(archive, Repository("a", "o/r", "units")))

    def test_bounds_what_an_archive_unpacks_to(self) -> None:
        archive = tarball({"big.bin": b"0" * 2048})
        with (
            mock.patch("architecture_builder.github.MAX_UNPACKED_BYTES", 1024),
            self.assertRaises(GitHubError),
        ):
            extract(archive, Repository("a", "o/r", ""))


class CatalogTests(unittest.TestCase):
    def test_references_by_kind_and_name_and_by_id(self) -> None:
        catalog = build_catalog(
            [
                snapshot(
                    {
                        "units/service/api.md": unit(
                            "Service", "api", "dependsOnRefs:\n  - { kind: Technology, name: q }\n"
                        ),
                        "units/service/WU-001-x.md": b"---\ntype: WorkUnit\nid: WU-001\n"
                        b"kind: service\ntitle: X\n---\n",
                        "units/feature/WU-002-y.md": b"---\ntype: WorkUnit\nid: WU-002\n"
                        b"kind: feature\ntitle: Y\nparent: WU-001\n---\n",
                        "units/index.md": b"# not a unit",
                        "units/notes.md": b"# no front matter",
                        "units/broken.md": b"---\nkind: a\nkind: b\n---\n",
                    }
                )
            ]
        )
        refs = {u["name"]: u["refs"] for u in catalog.data["units"]}
        self.assertEqual(
            refs["api"], [{"field": "dependsOnRefs", "kind": "Technology", "name": "q"}]
        )
        self.assertEqual(
            refs["WU-002-y"], [{"field": "parent", "kind": "service", "name": "WU-001-x"}]
        )
        self.assertEqual(len(catalog.warnings), 1)

    def test_the_first_repository_wins_a_duplicate(self) -> None:
        files = {"units/service/api.md": unit("Service", "api")}
        catalog = build_catalog([snapshot(files, "one"), snapshot(files, "two")])
        self.assertEqual([u["source"] for u in catalog.data["units"]], ["one"])
        self.assertIn("already defined", catalog.warnings[0])

    def test_logos_are_served_only_from_the_repository(self) -> None:
        files = {
            "units/a.md": unit("K", "a", "logo: /assets/l.svg\n"),
            "units/b.md": unit("K", "b", "logo: ../assets/l.svg\n"),
            "units/c.md": unit("K", "c", 'logo: "javascript:alert(1)"\n'),
            "units/d.md": unit("K", "d", 'logo: "https://example.com/l.svg"\n'),
            "assets/l.svg": LOGO,
        }
        catalog = build_catalog([snapshot(files)])
        self.assertEqual(
            [u["logo"] for u in catalog.data["units"]],
            ["logos/a/assets/l.svg", "logos/a/assets/l.svg", "", ""],
        )

    def test_hostile_content_costs_only_its_own_file(self) -> None:
        catalog = build_catalog(
            [
                snapshot(
                    {
                        "units/ok.MD": unit("K", "ok"),
                        "units/deep.md": b"---\nkind: a\nx: " + b"[" * 5000 + b"\n---\n",
                        "units/surrogate.md": b'---\nkind: "\\ud800"\nlogo: l.svg\n---\n',
                        "units/colon.md": unit('"a:b"', "c"),
                    }
                )
            ]
        )
        json.dumps(catalog.data, ensure_ascii=False).encode()
        render_page(catalog.data)
        self.assertIn("ok", [u["name"] for u in catalog.data["units"]])
        self.assertNotIn("a:b", catalog.data["kinds"])


class StoreAndServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.github = FakeGitHub(
            {
                "o/r": {
                    "token": "t",
                    "sha": "a" * 40,
                    "files": {
                        "units/a.md": unit("K", "a", "logo: l.svg\n"),
                        "units/l.svg": LOGO,
                    },
                }
            }
        )
        self.addCleanup(self.github.close)
        patcher = mock.patch.dict(os.environ, {"T": "t"})
        patcher.start()
        self.addCleanup(patcher.stop)
        repository = Repository("a", "o/r", "units", api_url=self.github.url, token_env="T")
        self.store = Store(Config((repository,)))

    def test_downloads_again_only_when_the_commit_moves(self) -> None:
        self.store.refresh()
        self.store.refresh()
        self.assertEqual(sum("tarball" in path for path, _ in self.github.requests), 1)
        self.github.repos["o/r"]["sha"] = "b" * 40
        self.store.refresh()
        self.assertEqual(self.store.sources()[0]["sha"], "b" * 40)

    def test_a_failing_repository_keeps_its_last_content(self) -> None:
        self.store.refresh()
        os.environ["T"] = "revoked"
        with self.assertLogs("architecture_builder", "WARNING"):
            self.store.refresh()
        self.assertEqual(len(self.store.catalog.data["units"]), 1)
        self.assertIn("404", self.store.sources()[0]["error"])
        self.assertNotIn("revoked", json.dumps(self.store.sources()))

    def test_one_repository_cannot_block_the_others(self) -> None:
        self.github.repos["o/bad"] = {"token": "t", "sha": "d" * 40, "files": {}}
        bad = Repository("bad", "o/bad", "", api_url=self.github.url, token_env="T")
        store = Store(Config((bad, *self.store.config.repositories)))
        real = build_catalog

        def explode(snapshots: list[Snapshot]) -> object:
            if [s.repository.name for s in snapshots] == ["bad"]:
                raise RuntimeError("secret in message")
            return real(snapshots)

        with (
            mock.patch("architecture_builder.store.build_catalog", explode),
            self.assertLogs("architecture_builder", "ERROR") as logs,
        ):
            store.refresh()
        self.assertEqual(len(store.catalog.data["units"]), 1)
        self.assertEqual(store.sources()[0]["error"], "unexpected RuntimeError")
        self.assertNotIn("secret", "".join(logs.output))

    def test_a_malformed_token_is_never_logged(self) -> None:
        os.environ["T"] = "ghp_first\nghp_second"
        with self.assertLogs("architecture_builder", "WARNING") as logs:
            self.store.refresh()
        self.assertNotIn("ghp_", "".join(logs.output) + json.dumps(self.store.sources()))

    def test_routes(self) -> None:
        server = BuilderServer(("127.0.0.1", 0), self.store)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def status(path: str) -> int:
            try:
                with urllib.request.urlopen(base + path, timeout=5) as response:
                    return int(response.status)
            except urllib.error.HTTPError as error:
                return int(error.code)

        with mock.patch.object(BuilderServer, "handle_error"):
            self.assertEqual(status("/readyz"), 503)
            self.store.refresh()
            for path in ("/", "/readyz", "/healthz", "/api/sources", "/static/builder.js"):
                self.assertEqual(status(path), 200, path)
            self.assertEqual(status("/logos/a/units/l.svg"), 200)
            for path in ("/logos/a/units/a.md", "/static/../server.py", "/nope"):
                self.assertEqual(status(path), 404, path)
        with urllib.request.urlopen(base + "/logos/a/units/l.svg", timeout=5) as response:
            self.assertIn("sandbox", response.headers["Content-Security-Policy"])

    def test_unit_text_cannot_leave_the_data_script(self) -> None:
        page = render_page({"units": [{"title": "</script><script>x"}]}).decode()
        self.assertNotIn("<script>x", page)


if __name__ == "__main__":
    unittest.main()
