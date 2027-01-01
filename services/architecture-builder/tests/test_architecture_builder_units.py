"""Unit tests of the architecture builder."""

from __future__ import annotations

import json
import socket
import tempfile
import threading
import unittest
import urllib.request
from http.client import HTTPMessage
from io import BytesIO
from pathlib import Path
from unittest import mock

import helpers  # noqa: F401
from architecture_builder import crd as crd_module
from architecture_builder.auth import Sessions
from architecture_builder.browse import list_branches, list_repositories
from architecture_builder.catalog import Snapshot, build_catalog
from architecture_builder.config import (
    ConfigError,
    Repository,
    load_settings,
    parse_repositories,
)
from architecture_builder.documents import parse_documents
from architecture_builder.github import (
    GitHubError,
    _SameOriginAuth,
    extract,
)
from architecture_builder.loader import Busy, Loader, Unauthorized
from architecture_builder.server import BuilderServer
from fake_github import CLIENT_ID, CLIENT_SECRET, Browser, FakeGitHub, tarball, unit

LOGO = b'<svg xmlns="http://www.w3.org/2000/svg"/>'


ENV = {
    "BUILDER_PUBLIC_URL": "https://builder.example.com/",
    "BUILDER_GITHUB_CLIENT_ID": CLIENT_ID,
    "BUILDER_GITHUB_CLIENT_SECRET": CLIENT_SECRET,
}
SETTINGS = load_settings(ENV)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
    return port


def declared(**values: object) -> dict[str, object]:
    return {"name": "a", "repo": "o/r", "path": "units", **values}


def snapshot(files: dict[str, bytes], name: str = "a") -> Snapshot:
    return Snapshot(Repository(name, "o/r", "units"), "c" * 40, files, parse_documents(files))


class ConfigTests(unittest.TestCase):
    def test_reads_settings_without_showing_the_secret(self) -> None:
        self.assertEqual(SETTINGS.public_url, "https://builder.example.com")
        self.assertTrue(SETTINGS.secure)
        self.assertNotIn(CLIENT_SECRET, repr(SETTINGS))

    def test_reads_the_secret_from_a_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "s").write_text("from-file\n", encoding="utf-8")
            env = {**ENV, "BUILDER_GITHUB_CLIENT_SECRET_FILE": f"{tmp}/s"}
            self.assertEqual(load_settings(env).client_secret, "from-file")

    def test_refuses_unsafe_settings(self) -> None:
        for env in (
            {},
            {**ENV, "BUILDER_PUBLIC_URL": "http://builder.example.com"},
            {**ENV, "BUILDER_GITHUB_API_URL": "ftp://x"},
            {**ENV, "BUILDER_GITHUB_CLIENT_SECRET_FILE": "/nonexistent"},
        ):
            with self.subTest(env=env), self.assertRaises(ConfigError):
                load_settings(env)

    def test_a_declaration_uses_the_hosts_of_the_service(self) -> None:
        (repository,) = parse_repositories([declared(path="/units/")], SETTINGS, "tok")
        self.assertEqual((repository.path, repository.ref), ("units", "HEAD"))
        self.assertEqual(repository.api_url, SETTINGS.api_url)
        self.assertNotIn("tok", repr(repository))

    def test_refuses_unsafe_declarations(self) -> None:
        for raw in (
            "not a list",
            [declared(api_url="https://evil.test")],
            [declared(token="x")],
            [declared(repo="o")],
            [declared(repo="o/..")],
            [declared(repo="o/.")],
            [declared(path="a/../..")],
            [declared(ref="a..b")],
            [declared(name="Not Valid")],
            [declared(ref=1)],
            [declared(), declared()],
            [declared(name=f"n{i}") for i in range(11)],
        ):
            with self.subTest(raw=raw), self.assertRaises(ConfigError):
                parse_repositories(raw, SETTINGS, "tok")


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
        self.assertEqual(sorted(files.files), ["assets/logo.svg", "units/service/a.md"])

    def test_finds_logos_as_the_parser_reads_them(self) -> None:
        archive = tarball(
            {"units/a.md": b'---\n"logo": my logo.svg\n---\n', "units/my logo.svg": LOGO}
        )
        files = extract(archive, Repository("a", "o/r", "units")).files
        self.assertIn("units/my logo.svg", files)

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

    def test_colours_and_order_follow_the_model(self) -> None:
        files = {
            "units/a.md": unit("Technology", "a"),
            "units/b.md": unit(
                "CloudProvider", "b", "technologyRef: { kind: Technology, name: a }\n"
            ),
            "units/c.md": unit("library", "c"),
            "units/d.md": unit("Service", "d"),
        }
        catalog = build_catalog([snapshot(files)])
        self.assertEqual(
            catalog.data["kinds"], ["CloudProvider", "Service", "Technology", "library"]
        )
        self.assertEqual(
            catalog.data["colors"]["CloudProvider"], {"fill": "#93f2d6", "stroke": "#0b8a63"}
        )
        logos = {u["name"]: u["logo"] for u in catalog.data["units"]}
        self.assertEqual(
            logos["b"], logos["a"]
        )  # a cloud provider without a logo mirrors its technology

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
        self.assertIn("ok", [u["name"] for u in catalog.data["units"]])
        self.assertNotIn("a:b", catalog.data["kinds"])


class BrowseTests(unittest.TestCase):
    def test_follows_pages(self) -> None:
        pages = [[{"name": f"b{i}"} for i in range(100)], [{"name": "last"}]]
        with mock.patch("architecture_builder.browse.api_get") as api_get:
            api_get.side_effect = [json.dumps(page).encode() for page in pages]
            branches = list_branches(Repository("a", "o/r", ""))
        self.assertEqual((len(branches), branches[-1]), (101, "last"))

    def test_other_tokens_get_the_repositories_of_their_user(self) -> None:
        def answer(token: str, url: str, what: str, limit: int) -> bytes:
            if "installations" in url:
                raise GitHubError("refused", 403)
            return b'[{"full_name": "o/r", "default_branch": "main"}]'

        with mock.patch("architecture_builder.browse.api_get", answer):
            found = list_repositories(SETTINGS, "t")
        self.assertEqual(found, [{"repo": "o/r", "default_branch": "main", "private": False}])


CRD = """apiVersion: apiextensions.k8s.io/v1
kind: CustomResourceDefinition
metadata: { name: things.example.com }
spec:
  group: example.com
  names: { kind: Thing, plural: things }
  scope: Namespaced
  versions:
    - name: v1
      served: true
      storage: true
      schema:
        openAPIV3Schema:
          type: object
          properties:
            spec:
              type: object
              required: [name]
              properties:
                name: { type: string }
                size: { type: integer }
                limits:
                  type: object
                  properties:
                    cpu: { type: string }
                tags: { type: array, items: { type: string } }
                labels: { type: object, additionalProperties: { type: string } }
                count: { x-kubernetes-int-or-string: true }
            status:
              type: object
              properties:
                ready: { type: boolean }
"""


@unittest.skipUnless(crd_module.summarize(CRD), "PyYAML is not installed")
class CrdTests(unittest.TestCase):
    def test_block_shows_the_api_and_the_fields_of_spec_and_status(self) -> None:
        api, rows = crd_module.block_data(CRD)
        self.assertEqual(api, {"kind": "Thing", "group": "example.com", "version": "v1"})
        self.assertEqual(
            [(r["name"], r["depth"], r["type"], r["required"], r["kids"]) for r in rows],
            [
                ("fields", 0, "", False, 7),
                ("name", 1, "string", True, 0),
                ("size", 1, "integer", False, 0),
                ("limits", 1, "object", False, 1),
                ("cpu", 2, "string", False, 0),
                ("tags", 1, "array of string", False, 0),
                ("labels", 1, "map of string", False, 0),
                ("count", 1, "int or string", False, 0),
                ("status", 0, "", False, 1),
                ("ready", 1, "boolean", False, 0),
            ],
        )

    def test_aliases_cannot_expand_without_limit(self) -> None:
        bomb = "".join(
            f"x{i}: &a{i} {{ type: object, properties: {{ {', '.join(f'p{j}: *a{i - 1}' for j in range(8))} }} }}\n"
            for i in range(1, 10)
        )
        text = (
            "x0: &a0 { type: string }\n" + bomb + "kind: CustomResourceDefinition\n"
            "spec: { group: g, names: { kind: K }, versions: [ { name: v1, storage: true, schema: "
            "{ openAPIV3Schema: { properties: { spec: *a9 } } } } ] }\n"
        )
        _, rows = crd_module.block_data(text)
        self.assertLessEqual(len(rows), crd_module.MAX_FIELDS + 2)

    def test_a_templated_crd_keeps_its_kind_and_group(self) -> None:
        api, rows = crd_module.block_data("  kind: HelmThing\n  group: helm.example.com\n")
        self.assertEqual((api, rows), ({"kind": "HelmThing", "group": "helm.example.com"}, []))

    def test_an_interface_block_carries_its_crd(self) -> None:
        files = {
            "units/interface/thing.md": unit(
                "Interface",
                "thing",
                "customResourceDefinitionRef: https://github.com/o/c/blob/main/crd.yaml\n",
            )
        }
        resolver = crd_module.Resolver("https://api.example.com", "https://github.com", "t")
        with mock.patch("architecture_builder.crd.api_get") as api_get:
            import base64

            api_get.return_value = json.dumps(
                {"encoding": "base64", "content": base64.b64encode(CRD.encode()).decode()}
            ).encode()
            catalog = build_catalog([snapshot(files)], resolver)
            build_catalog([snapshot(files)], resolver)
        self.assertEqual(api_get.call_count, 1)  # once per URL for the load
        (thing,) = catalog.data["units"]
        self.assertEqual(thing["title"], "Thing")
        self.assertEqual(thing["api"], {"kind": "Thing", "group": "example.com", "version": "v1"})
        self.assertEqual(thing["fields"][0]["kids"], 7)
        self.assertIn("/repos/o/c/contents/crd.yaml?ref=main", api_get.call_args[0][1])


class LimitTests(unittest.TestCase):
    def test_one_account_cannot_push_others_out(self) -> None:
        sessions = Sessions()
        alice = sessions.create("alice", "t")
        bobs = [sessions.create("bob", "t") for _ in range(600)]
        self.assertIsNotNone(sessions.get(alice))
        self.assertEqual(sum(sessions.get(key) is not None for key in bobs), 3)

    def test_costly_front_matter_is_not_parsed(self) -> None:
        files = {
            "nested.md": b"---\nkind: a\nx: " + b"[" * 400 + b"\n---\n",
            "long.md": b"---\nkind: a\nx: " + b"y" * 40_000 + b"\n---\n",
        }
        documents = parse_documents(files)
        self.assertEqual((documents.fronts, len(documents.problems)), ({}, 2))

    def test_the_front_matter_of_a_repository_has_a_total_budget(self) -> None:
        files = {
            f"{i:03}.md": b"---\nkind: a\nx: " + b"y" * 30_000 + b"\n---\n" for i in range(100)
        }
        documents = parse_documents(files)
        self.assertLess(len(documents.fronts), 70)
        self.assertIn("too much front matter", documents.problems[0])

    def test_reserved_files_are_not_parsed_and_parsed_memory_is_counted(self) -> None:
        documents = parse_documents({"a/README.md": b"---\nx: [\n---\n", "a/u.md": unit("K", "u")})
        self.assertEqual((list(documents.fronts), documents.problems), (["a/u.md"], []))
        self.assertGreater(documents.size, 1000)

    def test_empty_logos_are_bounded_too(self) -> None:
        files = {f"units/{i}.md": unit("K", f"u{i}", f"logo: {i}.png\n") for i in range(600)}
        files |= {f"units/{i}.png": b"" for i in range(600)}
        self.assertEqual(len(build_catalog([snapshot(files)]).logos), 500)

    def test_one_load_at_a_time_per_account(self) -> None:
        loader = Loader()
        loader._users["alice"] = lock = threading.Lock()
        with lock, mock.patch("architecture_builder.loader.BUSY_SECONDS", 0.01):
            with self.assertRaises(Busy):
                loader.load((), "alice")
            loader.load((), "bob")

    def test_logos_of_a_catalog_are_bounded(self) -> None:
        files = {f"units/{i}.md": unit("K", f"u{i}", f"logo: {i}.png\n") for i in range(10)}
        files |= {f"units/{i}.png": bytes(500 * 1024) for i in range(10)}
        self.assertEqual(len(build_catalog([snapshot(files)]).logos), 8)

    def test_the_origin_is_the_one_a_browser_sends(self) -> None:
        env = {**ENV, "BUILDER_PUBLIC_URL": "https://B.Example.com:443/"}
        self.assertEqual(load_settings(env).origin, "https://b.example.com")


class LoaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.github = FakeGitHub(
            {"ta": "alice", "tb": "bob"},
            {
                "o/r": {
                    "readers": {"alice"},
                    "sha": "a" * 40,
                    "files": {"units/a.md": unit("K", "a", "logo: l.svg\n"), "units/l.svg": LOGO},
                }
            },
        )
        self.addCleanup(self.github.close)
        self.loader = Loader()

    def repository(self, token: str, name: str = "a", repo: str = "o/r") -> Repository:
        return Repository(name, repo, "units", api_url=self.github.url, token=token)

    def downloads(self) -> int:
        return sum("tarball" in path for path, _ in self.github.requests)

    def test_shares_a_download_without_sharing_access(self) -> None:
        alice, _ = self.loader.load((self.repository("ta"),), "u")
        again, _ = self.loader.load((self.repository("ta"),), "u")
        bob, sources = self.loader.load((self.repository("tb"),), "u")
        self.assertEqual((len(alice.data["units"]), len(again.data["units"])), (1, 1))
        self.assertEqual((bob.data["units"], bob.logos), ([], {}))
        self.assertIn("404", sources[0]["error"])
        self.assertEqual(self.downloads(), 1)
        self.github.repos["o/r"]["sha"] = "b" * 40
        self.loader.load((self.repository("ta"),), "u")
        self.assertEqual(self.downloads(), 2)

    def test_a_revoked_token_is_unauthorized(self) -> None:
        with self.assertRaises(Unauthorized):
            self.loader.load((self.repository("revoked"),), "u")

    def test_one_repository_cannot_block_the_others(self) -> None:
        self.github.repos["o/bad"] = {"readers": {"alice"}, "sha": "d" * 40, "files": {}}
        real = build_catalog

        def explode(snapshots: list[Snapshot], crd: object = None) -> object:
            if [s.repository.name for s in snapshots] == ["bad"]:
                raise RuntimeError("secret in message")
            return real(snapshots)

        with (
            mock.patch("architecture_builder.loader.build_catalog", explode),
            self.assertLogs("architecture_builder", "ERROR") as logs,
        ):
            catalog, sources = self.loader.load(
                (self.repository("ta", "bad", "o/bad"), self.repository("ta")), "u"
            )
        self.assertEqual(len(catalog.data["units"]), 1)
        self.assertEqual(sources[0]["error"], "unexpected RuntimeError")
        self.assertNotIn("secret", "".join(logs.output))


class ServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.github = FakeGitHub(
            {"ta": "alice"},
            {
                "o/r": {
                    "readers": {"alice"},
                    "sha": "a" * 40,
                    "files": {"units/a.md": unit("K", "a", "logo: l.svg\n"), "units/l.svg": LOGO},
                }
            },
        )
        self.addCleanup(self.github.close)
        port = free_port()
        self.base = f"http://127.0.0.1:{port}"
        settings = load_settings(
            {
                **ENV,
                "BUILDER_PUBLIC_URL": self.base,
                "BUILDER_GITHUB_URL": self.github.url,
                "BUILDER_GITHUB_API_URL": self.github.url,
            }
        )
        server = BuilderServer(("127.0.0.1", port), settings)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.browser = Browser(self.base)
        self.body = {"repositories": [declared()]}

    def status(self, path: str, body: object = None, **headers: str) -> int:
        return self.browser.request(path, body, headers)[0]

    def test_the_page_is_public_and_the_data_is_not(self) -> None:
        for path in ("/", "/healthz", "/static/boot.js", "/static/builder.js"):
            self.assertEqual(self.status(path), 200, path)
        self.assertEqual(self.status("/api/me"), 401)
        self.assertEqual(self.status("/api/catalog", self.body), 401)
        for path in ("/logos/a/units/l.svg", "/static/../server.py", "/nope"):
            self.assertEqual(self.status(path), 404, path)

    def test_sign_in_load_and_sign_out(self) -> None:
        with self.assertLogs("architecture_builder", "INFO") as logs:
            self.assertEqual(self.status("/auth/login"), 200)
            self.assertEqual(self.status("/api/me"), 200)
            self.assertEqual(self.status("/api/catalog", self.body), 200)
        self.assertNotIn("code=", "".join(logs.output))
        self.assertEqual(self.status("/logos/a/units/l.svg"), 200)
        self.assertEqual(self.status("/logos/a/units/a.md"), 404)
        self.assertEqual(Browser(self.base).request("/logos/a/units/l.svg")[0], 404)
        self.assertEqual(self.status("/api/catalog", {"nope": 1}), 400)
        self.assertEqual(self.status("/api/catalog", {"repositories": [declared(repo="o")]}), 400)
        self.assertEqual(self.status("/auth/logout", {}), 200)
        self.assertEqual(self.status("/api/me"), 401)

    def test_another_applications_cookie_does_not_end_the_session(self) -> None:
        self.status("/auth/login")
        session = next(c for c in self.browser.jar if c.name == "session")
        cookie = f'other={{"a": 1}}; session={session.value}'
        self.assertEqual(Browser(self.base).request("/api/me", headers={"Cookie": cookie})[0], 200)

    def test_another_site_cannot_post(self) -> None:
        self.status("/auth/login")
        for path in ("/api/catalog", "/auth/logout"):
            self.assertEqual(self.status(path, self.body, Origin="https://evil.test"), 403)
        self.assertEqual(self.status("/api/me"), 200)

    def test_a_callback_this_browser_did_not_start_is_refused(self) -> None:
        with self.assertLogs("architecture_builder", "WARNING"):
            _, page = self.browser.request("/auth/callback?code=ta&state=forged")
        self.assertIn(b'id="gh-gate"', page)
        self.assertEqual(self.status("/api/me"), 401)

    def test_a_token_revoked_later_ends_the_session(self) -> None:
        self.status("/auth/login")
        del self.github.users["ta"]
        self.assertEqual(self.status("/api/catalog", self.body), 401)
        self.assertEqual(self.status("/api/me"), 401)


if __name__ == "__main__":
    unittest.main()
