"""CLI, renderer and GitHub-API paths. `gh` is replaced by a fake executable on PATH: no network, no real repository."""

import contextlib
import io
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from agent_readiness.__main__ import main
from agent_readiness.context import Context
from agent_readiness.render import render_html
from agent_readiness.runner import run

FAKE_GH = """#!/bin/sh
# fake `gh api -i <endpoint>`: answers from $FAKE_GH_DIR/<endpoint with / replaced by _>.txt, else 404
ep="$3"
f="$FAKE_GH_DIR/$(echo "$ep" | tr '/?=&' '____').txt"
if [ -f "$f" ]; then cat "$f"; else printf 'HTTP/2.0 404 Not Found\\r\\n\\r\\n{"message":"Not Found"}'; fi
"""


def make_repo(files: dict[str, str], remote: str = "https://github.com/acme/widget.git") -> Path:
    d = Path(tempfile.mkdtemp())
    for name, text in files.items():
        f = d / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    subprocess.run(["git", "init", "-q"], cwd=d, check=True)
    subprocess.run(["git", "remote", "add", "origin", remote], cwd=d, check=True)
    subprocess.run(["git", "add", "-A"], cwd=d, check=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"], cwd=d, check=True)
    return d


def fake_gh(answers: dict[str, tuple[int, Any]]) -> tuple[Path, dict[str, str]]:
    """Install a fake `gh`; returns (bin dir, env additions). `answers` maps endpoint -> (status, json body)."""
    bindir, datadir = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    exe = bindir / "gh"
    exe.write_text(FAKE_GH)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    for endpoint, (status, body) in answers.items():
        name = endpoint.replace("/", "_").replace("?", "_").replace("=", "_").replace("&", "_")
        (datadir / f"{name}.txt").write_text(f"HTTP/2.0 {status} X\r\n\r\n{json.dumps(body)}")
    return bindir, {"PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "FAKE_GH_DIR": str(datadir)}


class GithubPaths(unittest.TestCase):
    def ctx(self, answers: dict[str, tuple[int, Any]]) -> Context:
        _, env = fake_gh(answers)
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        return Context(make_repo({"README.md": "x"}), use_github=True)

    def test_slug_and_status_parsing(self) -> None:
        c = self.ctx({"repos/acme/widget": (200, {"default_branch": "trunk"})})
        self.assertEqual(c.repo_slug, "acme/widget")
        self.assertEqual(c.gh("repos/{repo}")[0], 200)
        self.assertEqual(c.default_branch, "trunk")

    def test_slug_falls_back_to_github_repository_env(self) -> None:
        repo = make_repo({"a": "x"}, remote="git@gitlab.com:acme/x.git")
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "acme/widget"}):
            self.assertEqual(Context(repo, use_github=True).repo_slug, "acme/widget")
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "not a slug; rm -rf /"}):
            self.assertIsNone(Context(repo, use_github=True).repo_slug)

    def test_gh_not_found_is_status_404(self) -> None:
        c = self.ctx({})
        code, _ = c.gh("repos/{repo}/labels")
        self.assertEqual(code, 404)

    def test_gh_is_cached_per_endpoint(self) -> None:
        c = self.ctx({"repos/acme/widget": (200, {"default_branch": "main"})})
        self.assertEqual(c.repo_slug, "acme/widget")  # resolve the git remote before spying
        with mock.patch("agent_readiness.context.subprocess.run", wraps=subprocess.run) as spy:
            c.gh("repos/{repo}")
            c.gh("repos/{repo}")
        gh_calls = [call for call in spy.call_args_list if call.args[0][0] == "gh"]
        self.assertEqual(len(gh_calls), 1)

    def test_required_checks_from_rulesets_and_protection(self) -> None:
        rules = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "CI / test"}]}}]
        prot = {"contexts": ["legacy"], "checks": [{"context": "lint"}]}
        c = self.ctx(
            {
                "repos/acme/widget": (200, {"default_branch": "main"}),
                "repos/acme/widget/rules/branches/main": (200, rules),
                "repos/acme/widget/branches/main/protection/required_status_checks": (200, prot),
            }
        )
        self.assertEqual(c.required_checks, ["CI / test", "legacy", "lint"])

    def test_required_checks_unknown_when_nothing_readable(self) -> None:
        self.assertIsNone(self.ctx({}).required_checks)

    def test_no_github_without_remote_or_flag(self) -> None:
        c = Context(make_repo({"a": "x"}, remote="git@gitlab.com:acme/x.git"), use_github=True)
        self.assertEqual(c.gh("repos/{repo}"), (None, None))
        c2 = Context(make_repo({"a": "x"}), use_github=False)
        self.assertEqual(c2.gh("repos/{repo}"), (None, None))

    def test_branch_checks_with_api(self) -> None:
        rules: list[dict[str, Any]] = [{"type": t} for t in ("pull_request", "non_fast_forward", "deletion", "required_signatures")]
        rules[0]["parameters"] = {"required_approving_review_count": 1, "dismiss_stale_reviews_on_push": True}
        _, env = fake_gh({"repos/acme/widget": (200, {"default_branch": "main"}), "repos/acme/widget/rules/branches/main": (200, rules)})
        repo = make_repo({"README.md": "x"})
        with mock.patch.dict(os.environ, env):
            report = run(repo, use_github=True)
        by = {c["id"]: c["status"] for c in report["checks"]}
        self.assertEqual((by["ci-pr-only"], by["ci-review-required"], by["ci-signed-commits"]), ("pass", "pass", "pass"))

    def test_codeowners_validated_by_errors_api(self) -> None:
        files = {".github/CODEOWNERS": "* @acme/team\n"}
        for body, expected in (({"errors": []}, "pass"), ({"errors": [{"line": 1}]}, "fail")):
            _, env = fake_gh({"repos/acme/widget/codeowners/errors": (200, body)})
            with mock.patch.dict(os.environ, env):
                report = run(make_repo(files), use_github=True)
            self.assertEqual(next(c for c in report["checks"] if c["id"] == "sec-codeowners")["status"], expected)


class CliAndRender(unittest.TestCase):
    def test_cli_writes_json_and_html_and_exit_codes(self) -> None:
        repo, out = make_repo({"README.md": "x"}), Path(tempfile.mkdtemp())
        with contextlib.redirect_stdout(io.StringIO()):
            code = main([str(repo), "--no-github", "--json", str(out / "r.json"), "--html", str(out / "r.html")])
        self.assertEqual(code, 0)
        report = json.loads((out / "r.json").read_text())
        self.assertEqual(report["schema"], "agent-readiness/1")
        self.assertIn("<title>Agent Readiness Scan</title>", (out / "r.html").read_text())
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main([str(repo), "--no-github", "--min-level", "5"]), 1)
            self.assertEqual(main(["/nonexistent/dir", "--no-github"]), 2)

    def test_cli_prints_override_warnings(self) -> None:
        repo = make_repo({".agent-readiness.json": "{bad"})
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            main([str(repo), "--no-github"])
        self.assertIn("agent-readiness.json", err.getvalue())

    def test_render_escapes_and_embeds_report(self) -> None:
        report = run(make_repo({"README.md": "x"}), use_github=False)
        report["repository"] = "a</title><script>alert(1)</script>"
        html = render_html(report)
        self.assertNotIn("</title><script>alert(1)", html)
        self.assertEqual(html.count("</script>"), 1)  # only the page's own closing tag: the embedded JSON cannot break out
        self.assertIn("agent-readiness/1", html)


if __name__ == "__main__":
    unittest.main()
