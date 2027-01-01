"""Unit tests: the level rule, prerequisites/relevance resolution, and checks on synthetic repositories.
Run: python3 -m unittest discover -s tests (from the scanner folder)."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any

from agent_readiness import checks as catalogue
from agent_readiness.context import Context
from agent_readiness.model import Check, Outcome, Result, Status, Tier, compute_level, display_level
from agent_readiness.runner import run


def outcome(level: int, status: str) -> Outcome:
    k = Check(
        id=f"x{level}{status}",
        category="c",
        name="n",
        level=level,
        tier=Tier.A,
        statement="",
        verify="",
        fix="",
        run=lambda c: Result(Status.PASS, ""),
    )
    return Outcome(k, Result(Status(status), ""))


class LevelRule(unittest.TestCase):
    def test_all_pass_reaches_top(self) -> None:
        oc = [outcome(lv, "pass") for lv in range(1, 6)]
        gates, _ = compute_level(oc)
        self.assertEqual((gates, display_level(gates)), (5, 5))

    def test_failure_rate_boundary(self) -> None:
        # 10 applicable, 1 failed = 10% -> holds; 2 failed = 20% -> does not
        ok = [outcome(1, "pass")] * 9 + [outcome(1, "fail")]
        self.assertEqual(compute_level(ok)[1][0].verdict, "reached")
        bad = [outcome(1, "pass")] * 8 + [outcome(1, "fail")] * 2
        self.assertEqual(compute_level(bad)[1][0].verdict, "too many failures")

    def test_inconclusive_lowers_coverage(self) -> None:
        # 5 applicable, 3 decided = 60% < 80%
        oc = [outcome(1, "pass")] * 3 + [outcome(1, "inconclusive")] * 2
        self.assertEqual(compute_level(oc)[1][0].verdict, "not enough coverage")

    def test_na_excluded(self) -> None:
        oc = [outcome(1, "pass")] * 4 + [outcome(1, "n/a")] * 10
        self.assertEqual(compute_level(oc)[1][0].applicable, 4)

    def test_cumulative_and_empty_level_skipped(self) -> None:
        oc = [outcome(1, "pass"), outcome(3, "pass"), outcome(2, "fail")]
        gates, figs = compute_level(oc)
        self.assertEqual(gates, 1)
        self.assertEqual(figs[2].verdict, "lower level not reached")
        oc = [outcome(1, "pass"), outcome(3, "pass")]  # L2 empty: skipped
        self.assertEqual(compute_level(oc)[0], 3)

    def test_level_one_failing_stays_level_one(self) -> None:
        oc = [outcome(1, "fail"), outcome(2, "pass")]
        self.assertEqual(display_level(compute_level(oc)[0]), 1)


def make_repo(files: dict[str, str]) -> Path:
    d = Path(tempfile.mkdtemp())
    for p, txt in files.items():
        f = d / p
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(txt)
    subprocess.run(["git", "init", "-q"], cwd=d, check=True)
    subprocess.run(["git", "add", "-A"], cwd=d, check=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"], cwd=d, check=True)
    return d


def result(repo: Path, cid: str) -> dict[str, Any]:
    rep = run(repo, use_github=False)
    found: dict[str, Any] = next(c for c in rep["checks"] if c["id"] == cid)
    return found


class Checks(unittest.TestCase):
    def test_root_instructions_case_sensitive(self) -> None:
        self.assertEqual(result(make_repo({"CLAUDE.MD": "x"}), "ctx-root-instructions")["status"], "fail")
        self.assertEqual(result(make_repo({"AGENTS.md": "x"}), "ctx-root-instructions")["status"], "pass")

    def test_instruction_case_ignores_lowercase_documents(self) -> None:
        r = make_repo({"AGENTS.md": "x", "docs/tech/claude.md": "a page about Claude", "pkg/CLAUDE.MD": "x"})
        c = result(r, "ctx-instructions-case")
        self.assertEqual(c["status"], "fail")
        self.assertIn("pkg/CLAUDE.MD", c["evidence"])
        self.assertNotIn("docs/tech/claude.md", c["evidence"])

    def test_prerequisite_fail_propagates(self) -> None:
        c = result(make_repo({"README.md": "x"}), "ctx-instructions-fresh")
        self.assertEqual((c["status"], c["source"]), ("fail", "prerequisite"))

    def test_lockfile_workspace_member(self) -> None:
        r = make_repo({"package.json": '{"workspaces":["packages/*"]}', "package-lock.json": "{}", "packages/a/package.json": "{}"})
        self.assertEqual(result(r, "env-lockfile")["status"], "pass")

    def test_lockfile_missing(self) -> None:
        self.assertEqual(result(make_repo({"pyproject.toml": "[project]"}), "env-lockfile")["status"], "fail")

    def test_toolchain_mise_tools(self) -> None:
        self.assertEqual(result(make_repo({"mise.toml": "[hooks]\nx=1"}), "env-toolchain-pinned")["status"], "fail")
        self.assertEqual(result(make_repo({"mise.toml": "[tools]\npython='3.13'"}), "env-toolchain-pinned")["status"], "pass")

    def test_actions_pinning(self) -> None:
        wf = "on: pull_request\npermissions: {}\njobs:\n  a:\n    runs-on: x\n    steps:\n      - uses: actions/checkout@v4\n"
        self.assertEqual(result(make_repo({".github/workflows/a.yml": wf}), "ci-actions-pinned")["status"], "fail")
        wf2 = wf.replace("@v4", "@" + "a" * 40)
        self.assertEqual(result(make_repo({".github/workflows/a.yml": wf2}), "ci-actions-pinned")["status"], "pass")

    def test_api_checks_inconclusive_offline(self) -> None:
        self.assertEqual(result(make_repo({"README.md": "x"}), "ci-pr-only")["status"], "inconclusive")

    def test_relevance_na(self) -> None:
        # docs-only repo: service checks are not applicable
        self.assertEqual(result(make_repo({"README.md": "x"}), "obs-tracing")["status"], "n/a")

    def test_override_na_and_judged(self) -> None:
        cfg = json.dumps(
            {
                "checks": {
                    "quality-editorconfig": {"status": "n/a", "reason": "single-language docs repo"},
                    "ctx-judgment-quality": {"status": "pass", "reason": "reviewed 2026-12-20"},
                }
            }
        )
        r = make_repo({".agent-readiness.json": cfg, "AGENTS.md": "x"})
        self.assertEqual(result(r, "quality-editorconfig")["status"], "n/a")
        j = result(r, "ctx-judgment-quality")
        self.assertEqual((j["status"], j["source"]), ("pass", "judged"))

    def test_override_cannot_flip_deterministic(self) -> None:
        cfg = json.dumps({"checks": {"quality-editorconfig": {"status": "pass"}}})
        self.assertEqual(result(make_repo({".agent-readiness.json": cfg}), "quality-editorconfig")["status"], "fail")

    def test_malformed_overrides_warn_and_do_not_crash(self) -> None:
        for cfg in (
            "{not json",
            '{"checks": []}',
            '{"checks": {"quality-editorconfig": "n/a"}}',
            '{"checks": {"nope": {"status": "n/a", "reason": "x"}}}',
            '{"checks": {"quality-editorconfig": {"status": "n/a"}}}',
        ):
            rep = run(make_repo({".agent-readiness.json": cfg}), use_github=False)
            self.assertTrue(rep["warnings"], cfg)
            ed = next(c for c in rep["checks"] if c["id"] == "quality-editorconfig")
            self.assertEqual(ed["status"], "fail", cfg)

    def test_missing_path_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            run(Path("/nonexistent/xyz"), use_github=False)

    def test_layered_ignores_documentation_folders(self) -> None:
        files = {"AGENTS.md": "x"}
        files.update({f"docs/d{i}.md": "x" for i in range(80)})
        self.assertEqual(result(make_repo(files), "ctx-layered")["status"], "n/a")

    def test_coverage_in_test_config(self) -> None:
        wf = "on: pull_request\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: make test-backend\n"
        base = {"test_a.py": "def test(): pass", ".github/workflows/ci.yml": wf}
        self.assertEqual(result(make_repo(base), "test-coverage-in-ci")["status"], "fail")
        cfg = dict(base, **{"pyproject.toml": '[tool.pytest.ini_options]\naddopts = "--cov=app"\n'})
        self.assertEqual(result(make_repo(cfg), "test-coverage-in-ci")["status"], "pass")

    def test_tracing_ddtrace_auto(self) -> None:
        files = {"Dockerfile": 'FROM x\nCMD ["python", "app/main.py"]\n', "app/main.py": "import ddtrace.auto\n"}
        self.assertEqual(result(make_repo(files), "obs-tracing")["status"], "pass")
        files = {"Dockerfile": 'FROM x\nCMD ["python", "app/main.py"]\n', "app/main.py": "# opentelemetry-api only\nimport logging\n"}
        self.assertEqual(result(make_repo(files), "obs-tracing")["status"], "fail")

    def test_aggregator_required_check_follows_needs_and_reusable_workflows(self) -> None:
        # synthetic context: required check "Required checks" needs "suite" which calls a local reusable workflow
        wf_ci = (
            "name: CI\non: pull_request\npermissions: {}\njobs:\n"
            "  suite:\n    uses: ./.github/workflows/suite.yml\n"
            "  lint:\n    uses: ./.github/workflows/lint.yml\n"
            "  required:\n    name: Required checks\n    needs: [suite, lint]\n    runs-on: x\n    steps:\n      - run: echo ok\n"
        )
        wf_suite = "name: Suite\non: workflow_call\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: pytest -q\n"
        wf_lint = "name: Lint\non: workflow_call\njobs:\n  l:\n    runs-on: x\n    steps:\n      - run: ruff check .\n"
        repo = make_repo(
            {
                ".github/workflows/ci.yml": wf_ci,
                ".github/workflows/suite.yml": wf_suite,
                ".github/workflows/lint.yml": wf_lint,
                "test_a.py": "def test(): pass",
            }
        )
        c = Context(repo, use_github=False)
        from agent_readiness.checks import LINT_CMD, TEST_CMD, _gates

        self.assertTrue(_gates(c, ["Required checks"], TEST_CMD)[0])
        self.assertTrue(_gates(c, ["Required checks"], LINT_CMD)[0])
        self.assertFalse(_gates(c, ["Required checks"], r"\bcodeql\b")[0])

    def test_ci_runs_tests_through_make_targets(self) -> None:
        wf = "on: pull_request\npermissions: {}\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: make check\n"
        mk = "check: lint cov\n\nlint:\n\truff check .\n\ncov:\n\tcoverage run -m pytest\n\tcoverage report\n"
        repo = make_repo({".github/workflows/ci.yml": wf, "Makefile": mk, "test_a.py": "def test(): pass"})
        self.assertEqual(result(repo, "test-in-ci")["status"], "pass")
        self.assertEqual(result(repo, "test-coverage-in-ci")["status"], "pass")
        no_make = make_repo({".github/workflows/ci.yml": wf, "test_a.py": "def test(): pass"})
        self.assertEqual(result(no_make, "test-in-ci")["status"], "fail")

    def test_make_targets_that_launch_a_python_task_runner(self) -> None:
        mk = "lint cov:\n\tuv run python tasks.py $@\n"
        runner = 'def _tool(*c):\n    pass\n\ndef lint():\n    _tool("ruff", "check", ".")\n\ndef cov():\n    lint()\n'
        recipes = Context(make_repo({"Makefile": mk, "tasks.py": runner}), use_github=False).make_recipes
        self.assertIn("ruff check .", recipes["lint"])
        self.assertIn("ruff check .", recipes["cov"])

    def test_make_expansion_terminates_on_cycles(self) -> None:
        repo = make_repo({"Makefile": "a: b\n\tmake b\n\nb: a\n\tmake a\n"})
        text = Context(repo, use_github=False).expand_make("make a")
        self.assertIn("make b", text)

    def test_env_template_ignores_test_files(self) -> None:
        repo = make_repo({"app/main.py": "x = 1\n", "tests/test_env.py": "import os\nos.environ['A']='1'\n"})
        self.assertEqual(result(repo, "env-env-template")["status"], "n/a")
        repo = make_repo({"app/main.py": "import os\nos.environ['A']\n"})
        self.assertEqual(result(repo, "env-env-template")["status"], "fail")

    def test_project_inside_a_repository_uses_repository_governance(self) -> None:
        repo = make_repo(
            {
                ".github/CODEOWNERS": "* @acme/team\n",
                ".github/pull_request_template.md": "x",
                "tool/README.md": "x",
                "tool/pyproject.toml": "[project]\nname='t'\n",
            }
        )
        rep = run(repo / "tool", use_github=False)
        by = {c["id"]: c["status"] for c in rep["checks"]}
        self.assertEqual((by["sec-codeowners"], by["task-pr-template"]), ("pass", "pass"))

    def test_all_greens_aggregator_gates_the_real_job(self) -> None:
        wf = (
            "name: Check\non: pull_request\npermissions:\n  contents: read\njobs:\n"
            "  check:\n    name: Scanner checks\n    runs-on: x\n    steps:\n      - run: make cov\n      - run: make lint\n"
            "  required-checks:\n    name: Required checks\n    if: always()\n    needs:\n      - check\n    runs-on: x\n"
            "    steps:\n      - uses: doctolib/actions/all-greens@" + "a" * 40 + "\n        with:\n          jobs: ${{ toJSON(needs) }}\n"
        )
        repo = make_repo(
            {".github/workflows/ci.yml": wf, "test_a.py": "def test(): pass", "Makefile": "cov:\n\tpytest\nlint:\n\truff check .\n"}
        )
        c = Context(repo, use_github=False)
        from agent_readiness.checks import LINT_CMD, TEST_CMD, _gates

        self.assertTrue(_gates(c, ["Required checks"], TEST_CMD)[0])
        self.assertTrue(_gates(c, ["Required checks"], LINT_CMD)[0])
        self.assertFalse(_gates(c, ["Some other check"], TEST_CMD)[0])

    def test_service_kind_needs_a_server_not_just_a_dockerfile(self) -> None:
        packaging = make_repo({"Dockerfile": "FROM scratch\nCOPY SKILL.md /SKILL.md\n", "tool/main.py": "print(1)\n"})
        self.assertNotIn("service", Context(packaging, use_github=False).kinds)
        image = make_repo({"Dockerfile": 'FROM python:3.13\nCMD ["python", "x.py"]\n'})
        self.assertIn("service", Context(image, use_github=False).kinds)
        web = make_repo({"app.py": "from fastapi import FastAPI\napp = FastAPI()\n"})
        self.assertIn("service", Context(web, use_github=False).kinds)
        self.assertEqual(result(packaging, "obs-health")["status"], "n/a")

    def test_env_template_ignores_platform_and_tooling_variables(self) -> None:
        repo = make_repo(
            {
                ".github/scripts/check.py": "import os\nos.environ.get('GITHUB_BASE_REF')\n",
                "tool.py": "import os\nenv = os.environ.copy()\nos.environ.get('CI')\n",
            }
        )
        self.assertEqual(result(repo, "env-env-template")["status"], "n/a")
        repo = make_repo({"tool.py": "import os\nos.environ['API_URL']\n"})
        self.assertEqual(result(repo, "env-env-template")["status"], "fail")

    def test_service_detection_ignores_framework_names_inside_strings(self) -> None:
        text = 'PATTERN = r"\\b(FastAPI|Flask|Django|uvicorn.run)\\b"\n'
        self.assertNotIn("service", Context(make_repo({"checks.py": text}), use_github=False).kinds)
        real = make_repo({"app.py": "from flask import Flask\napp = Flask(__name__)\n"})
        self.assertIn("service", Context(real, use_github=False).kinds)

    def test_a_scanner_that_names_framework_patterns_is_not_a_service(self) -> None:
        self_describing = 'SERVER = r"@SpringBootApplication\\b|http.ListenAndServe\\("\n'
        self.assertNotIn("service", Context(make_repo({"detector.py": self_describing}), use_github=False).kinds)
        real = make_repo({"Main.java": "@SpringBootApplication\npublic class Main {}\n"})
        self.assertIn("service", Context(real, use_github=False).kinds)

    def test_central_ci_calling_a_project_workflow_covers_the_project(self) -> None:
        proj = "name: Proj\non:\n  workflow_call:\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: make -C tool test\n"
        central = "name: CI\non: pull_request\njobs:\n  p:\n    uses: ./.github/workflows/proj.yml\n"
        other = "name: Other\non: pull_request\njobs:\n  o:\n    runs-on: x\n    steps:\n      - run: echo unrelated\n"
        repo = make_repo(
            {
                ".github/workflows/proj.yml": proj,
                ".github/workflows/ci.yml": central,
                ".github/workflows/other.yml": other,
                "tool/pyproject.toml": "[project]\nname='t'\n",
            }
        )
        scoped = Context(repo / "tool", use_github=False).workflows
        self.assertIn(".github/workflows/ci.yml", scoped)
        self.assertIn(".github/workflows/proj.yml", scoped)
        self.assertNotIn(".github/workflows/other.yml", scoped)
        self.assertEqual(result(repo / "tool", "ci-exists")["status"], "pass")

    def test_catalogue_well_formed(self) -> None:
        ids = [k.id for k in catalogue.CHECKS]
        self.assertEqual(len(ids), len(set(ids)), "duplicate ids")
        for k in catalogue.CHECKS:
            self.assertTrue(k.statement and k.verify and k.fix, k.id)
            self.assertIn(k.level, range(1, 6), k.id)
            for d in k.depends_on:
                self.assertIn(d, ids, f"{k.id} depends on unknown {d}")


if __name__ == "__main__":
    unittest.main()
