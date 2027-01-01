"""Unit tests for the CI check scripts' pure functions, run in-process so coverage sees them.

The scripts are also run end to end by scripts/check.sh; these tests pin the rules they enforce on
small synthetic inputs, so a regression in a rule fails here before it reaches CI.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / ".github" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import check_description_limits as desc  # noqa: E402
import check_forcing_functions as forcing  # noqa: E402
import check_index_log_freshness as freshness  # noqa: E402
import check_link_integrity as links  # noqa: E402
import check_okf_frontmatter as okf  # noqa: E402
import check_plugin_integrity as plugin  # noqa: E402
from _common import as_list, split_sentences  # noqa: E402


class DescriptionLimits(unittest.TestCase):
    def test_accepts_one_sentence(self) -> None:
        self.assertEqual(desc._check_description("x", "A short sentence."), [])

    def test_rejects_empty_multiline_and_long(self) -> None:
        self.assertTrue(desc._check_description("x", "   "))
        self.assertTrue(desc._check_description("x", "one\ntwo"))
        self.assertTrue(desc._check_description("x", "a" * (desc.MAX_DESCRIPTION_LEN + 1)))
        self.assertTrue(desc._check_description("x", 42))


class Helpers(unittest.TestCase):
    def test_as_list_normalises(self) -> None:
        self.assertEqual(as_list(None), [])
        self.assertEqual(as_list("a"), ["a"])
        self.assertEqual(as_list(["a", "b"]), ["a", "b"])

    def test_split_sentences(self) -> None:
        self.assertEqual(len(split_sentences("One. Two.")), 2)


class OkfSections(unittest.TestCase):
    BODY = "# Title\n\nIntro.\n\n## Rule\n\nThe rule.\n\n## Rationale\n\nWhy.\n"

    def test_extracts_h2_headings(self) -> None:
        self.assertEqual(okf._extract_h2_headings(self.BODY), ["Rule", "Rationale"])

    def test_extracts_section_text(self) -> None:
        self.assertIn("The rule.", okf._extract_section_text(self.BODY, "Rule"))
        self.assertNotIn("Why.", okf._extract_section_text(self.BODY, "Rule"))


class ForcingFunctions(unittest.TestCase):
    def test_extracts_forcing_section_only(self) -> None:
        body = "## Rule\nx\n\n## Forcing functions\n\nblock\n\n## Other\ny\n"
        section = forcing._extract_forcing_section(body)
        self.assertIn("block", section)
        self.assertNotIn("Other", section)


class PluginIntegrity(unittest.TestCase):
    def test_run_check_is_callable_on_an_empty_tree(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertIsInstance(plugin.run_check(repo_root=root, gov_root=root), list)


REPO_ROOT = Path(__file__).resolve().parents[2]


class RealRepositoryIsHealthy(unittest.TestCase):
    """Every check passes on this repository: the same assertion scripts/check.sh makes, measured in-process."""

    def test_description_limits(self) -> None:
        self.assertEqual(desc.run_check(), [])

    def test_okf_frontmatter(self) -> None:
        self.assertEqual(okf.run_check(), [])

    def test_forcing_functions(self) -> None:
        self.assertEqual(forcing.run_check(repo_root=REPO_ROOT), [])

    def test_plugin_integrity(self) -> None:
        self.assertEqual(plugin.run_check(), [])


class BrokenTreesAreRejected(unittest.TestCase):
    """The checks must fail on a violation, not only pass on a clean tree."""

    def _bundle(self, files: dict[str, str]) -> Path:
        import tempfile

        root = Path(tempfile.mkdtemp()) / "design-architecture"
        for rel, text in files.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return root

    def test_bundle_without_okf_metadata_fails(self) -> None:
        root = self._bundle({"index.md": "# no frontmatter\n"})
        self.assertTrue(okf.run_check(gov_root=root))

    def test_description_that_is_too_long_fails(self) -> None:
        long_desc = "a" * (desc.MAX_DESCRIPTION_LEN + 5)
        root = self._bundle(
            {
                "index.md": '---\nokf_version: "0.3"\ndescription: "ok"\n---\n# x\n',
                "architecture/rules/AR-001-x.md": f"---\nid: AR-001\ntype: AR\ndescription: {long_desc}\n---\n# x\n",
            }
        )
        self.assertTrue(desc.run_check(gov_root=root))


class LinkIntegrity(unittest.TestCase):
    def test_strips_fenced_and_inline_code(self) -> None:
        text = "see [a](x.md)\n```\n[b](y.md)\n```\nand `[c](z.md)` here"
        cleaned = links._strip_code_blocks(text)
        self.assertIn("[a](x.md)", cleaned)
        self.assertNotIn("y.md", cleaned)
        self.assertNotIn("z.md", cleaned)

    def test_link_regex_ignores_images(self) -> None:
        self.assertEqual(links.MD_LINK_RE.findall("![img](a.png) [t](b.md)"), ["b.md"])

    def test_real_repository_has_no_errors(self) -> None:
        errors, _warnings = links.run_check()
        self.assertEqual(errors, [])


class IndexLogFreshness(unittest.TestCase):
    def test_normalize_target_strips_markers(self) -> None:
        self.assertEqual(freshness._normalize_target("./a.md"), freshness._normalize_target("a.md"))

    def test_real_repository_is_fresh(self) -> None:
        self.assertEqual(freshness.run_check(), [])


class Entrypoints(unittest.TestCase):
    """Each script's main() returns 0 on this repository and 1 when its rule is violated."""

    def _run(self, module: object, argv: list[str]) -> int:
        import contextlib
        import io

        old = sys.argv
        sys.argv = ["x", *argv]
        try:
            with (
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                return int(module.main())  # type: ignore[attr-defined]
        finally:
            sys.argv = old

    def test_main_passes_on_this_repository(self) -> None:
        for module in (desc, okf, links, freshness, forcing, plugin):
            with self.subTest(module=module.__name__):
                self.assertEqual(self._run(module, []), 0)

    def test_main_fails_on_a_broken_bundle(self) -> None:
        import tempfile

        root = Path(tempfile.mkdtemp())
        (root / "index.md").write_text("# no frontmatter\n", encoding="utf-8")
        self.assertEqual(self._run(okf, ["--gov-root", str(root)]), 1)


class SkipConditionRule(unittest.TestCase):
    """Required workflows may not skip; the one exception is `if: always()` on an all-greens aggregator job."""

    AGGREGATOR = (
        "jobs:\n"
        "  required-checks:\n"
        "    name: Required checks\n"
        "    if: always()\n"
        "    needs: [a]\n"
        "    steps:\n"
        "      - uses: ./.github/actions/all-greens\n"
    )

    def test_always_on_an_all_greens_job_is_allowed(self) -> None:
        self.assertEqual(plugin._skip_condition_errors("ci.yml", self.AGGREGATOR), [])

    def test_always_on_a_job_without_all_greens_is_rejected(self) -> None:
        text = "jobs:\n  build:\n    if: always()\n    steps:\n      - run: echo hi\n"
        self.assertTrue(plugin._skip_condition_errors("ci.yml", text))

    def test_other_conditions_stay_rejected_even_on_the_aggregator(self) -> None:
        for cond in (
            "if: github.event_name == 'push'",
            "if: success()",
            "if: always() && github.ref == 'x'",
        ):
            with self.subTest(cond=cond):
                text = self.AGGREGATOR.replace("if: always()", cond)
                self.assertTrue(plugin._skip_condition_errors("ci.yml", text))

    def test_paths_filters_stay_rejected(self) -> None:
        text = "on:\n  pull_request:\n    paths:\n      - 'a/**'\n"
        self.assertTrue(plugin._skip_condition_errors("ci.yml", text))

    def test_a_second_job_does_not_borrow_the_aggregators_exemption(self) -> None:
        text = self.AGGREGATOR + "  other:\n    if: always()\n    steps:\n      - run: echo hi\n"
        errors = plugin._skip_condition_errors("ci.yml", text)
        self.assertEqual(len(errors), 1)


class WorkUnitsCli(unittest.TestCase):
    """`python3 -m workunits` check and list, on this repository and on a broken tree."""

    WU_ROOT = REPO_ROOT / "governance" / "design-architecture" / "architecture" / "work-units"

    def _main(self, argv: list[str]) -> tuple[int, str, str]:
        import contextlib
        import io

        if str(self.WU_ROOT) not in sys.path:
            sys.path.insert(0, str(self.WU_ROOT))
        from workunits.__main__ import main

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_check_passes_on_this_repository(self) -> None:
        code, out, _ = self._main(["check"])
        self.assertEqual(code, 0)
        self.assertIn("OK: validated", out)

    def test_list_prints_one_line_per_unit(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for kind in ("product", "library", "service", "feature", "ui", "technology"):
                (root / kind).mkdir()
            (root / "service" / "WU-001-workflow.md").write_text(
                "---\n"
                "type: WorkUnit\n"
                "id: WU-001\n"
                "kind: service\n"
                "title: Workflow Engine\n"
                "description: Core AI SDLC workflow service.\n"
                "tags: [work-unit, service]\n"
                'generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }\n'
                "status: draft\n"
                'owner: "team:jarvis-platform"\n'
                'repo_path: "services/workflow"\n'
                "runtime_tier: control-plane\n"
                "---\n",
                encoding="utf-8",
            )
            code, out, _ = self._main(["list", "--root", str(root)])
            self.assertEqual(code, 0)
            self.assertIn("WU-001", out)

    def test_check_fails_on_a_broken_tree(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "service").mkdir()
            (root / "service" / "WU-001-x.md").write_text(
                "---\nid: WU-001\n---\n", encoding="utf-8"
            )
            code, _, err = self._main(["check", "--root", str(root)])
            self.assertEqual(code, 1)
            self.assertIn("ERROR", err)


class SyntheticBundleCoverage(unittest.TestCase):
    def _build_bundle(self, root: Path) -> Path:
        gov = root / "governance" / "design-architecture"
        for rel in (
            "architecture/rules",
            "architecture/decisions",
            "architecture/references",
            "architecture/diagrams",
            "architecture/work-units/product",
            "architecture/work-units/library",
            "architecture/work-units/service",
            "architecture/work-units/feature",
            "architecture/work-units/ui",
            "architecture/work-units/technology",
            "design/rules",
            "design/decisions",
            "design/references",
            "design/diagrams",
            "knowledge-catalog/ai-sdlc",
        ):
            d = gov / rel
            d.mkdir(parents=True, exist_ok=True)
            (d / "index.md").write_text("# Index\n\nEmpty.\n", encoding="utf-8")
            (d / "log.md").write_text(
                "# Directory Update Log\n\n## 2027-01-01\n* **Init**: initialized.\n",
                encoding="utf-8",
            )

        (gov / "index.md").write_text(
            "---\nokf_version: '0.3'\ntitle: Test\ndescription: Test bundle.\nlicense: Apache-2.0\n---\n\n"
            "* [Architecture](architecture/)\n* [Design](design/)\n* [Knowledge Catalog](knowledge-catalog/)\n",
            encoding="utf-8",
        )
        (gov / "log.md").write_text(
            "# Directory Update Log\n\n## 2027-01-01\n* **Init**: initialized.\n",
            encoding="utf-8",
        )
        (gov / "architecture" / "index.md").write_text(
            "# Architecture\n\n* [Rules](rules/)\n* [Decisions](decisions/)\n* [References](references/)\n* [Diagrams](diagrams/)\n* [Work Units](work-units/)\n",
            encoding="utf-8",
        )
        (gov / "architecture" / "log.md").write_text(
            "# Directory Update Log\n\n## 2027-01-01\n* **Init**: ok.\n",
            encoding="utf-8",
        )
        (gov / "design" / "index.md").write_text(
            "# Design\n\n* [Rules](rules/)\n* [Decisions](decisions/)\n* [References](references/)\n* [Diagrams](diagrams/)\n",
            encoding="utf-8",
        )
        (gov / "design" / "log.md").write_text(
            "# Directory Update Log\n\n## 2027-01-01\n* **Init**: ok.\n",
            encoding="utf-8",
        )
        (gov / "architecture" / "work-units" / "index.md").write_text(
            "# Work Units\n\n* [Product](product/)\n* [Library](library/)\n* [Service](service/)\n* [Feature](feature/)\n* [Ui](ui/)\n* [Technology](technology/)\n",
            encoding="utf-8",
        )
        (gov / "architecture" / "work-units" / "log.md").write_text(
            "# Directory Update Log\n\n## 2027-01-01\n* **Init**: ok.\n",
            encoding="utf-8",
        )

        # Valid AR-001 with forcing functions
        (gov / "architecture" / "rules" / "AR-001-deterministic-gates.md").write_text(
            "---\n"
            "type: AR\n"
            "id: AR-001\n"
            "title: Deterministic Verification Gates\n"
            "description: All changes must pass deterministic checks before merge.\n"
            "tags: [rule, governance]\n"
            'generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }\n'
            "status: under_discussion\n"
            'owner: "team:jarvis-platform"\n'
            "decisions: [ADR-001]\n"
            "satisfied_by: [DR-001]\n"
            "forcing_functions: [FF-1]\n"
            "---\n\n"
            "## Rule\n\nEvery change MUST pass automated checks.\n\n"
            "## Rationale\n\nPrevents silent regressions.\n\n"
            "## Forcing functions\n\n"
            "### FF-1 — deterministic — check-runner\n\n"
            "- **Status:** draft\n\n"
            "```forcing:deterministic\n"
            "python3 -c \"print('ok')\"\n"
            "```\n\n"
            "## Exceptions\n\nNone.\n",
            encoding="utf-8",
        )
        (gov / "architecture" / "rules" / "index.md").write_text(
            "# Rules\n\n* [AR-001](AR-001-deterministic-gates.md) - Deterministic gates.\n",
            encoding="utf-8",
        )
        (gov / "architecture" / "rules" / "log.md").write_text(
            "# Directory Update Log\n\n## 2027-01-01\n* **Add**: AR-001-deterministic-gates.md\n",
            encoding="utf-8",
        )

        # Valid ADR-001
        (gov / "architecture" / "decisions" / "ADR-001-okf-referential.md").write_text(
            "---\n"
            "type: ADR\n"
            "id: ADR-001\n"
            "title: OKF Referential\n"
            "description: Store governance records in OKF format.\n"
            "tags: [decision, governance]\n"
            'generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }\n'
            "status: proposed\n"
            'owner: "team:jarvis-platform"\n'
            'decision_makers: ["human:erdrix"]\n'
            "rules: [AR-001]\n"
            "---\n\n"
            "## Context\n\nNeed structured governance.\n\n"
            "## Decision\n\nUse OKF v0.3 markdown records.\n\n"
            "## Alternatives considered\n\nAd-hoc wiki pages.\n\n"
            "## Consequences\n\nCI validates every record.\n",
            encoding="utf-8",
        )
        (gov / "architecture" / "decisions" / "index.md").write_text(
            "# Decisions\n\n* [ADR-001](ADR-001-okf-referential.md) - OKF referential.\n",
            encoding="utf-8",
        )
        (gov / "architecture" / "decisions" / "log.md").write_text(
            "# Directory Update Log\n\n## 2027-01-01\n* **Add**: ADR-001-okf-referential.md\n",
            encoding="utf-8",
        )

        # Valid DR-001
        (gov / "design" / "rules" / "DR-001-check-runner.md").write_text(
            "---\n"
            "type: DR\n"
            "id: DR-001\n"
            "title: Single Check Runner\n"
            "description: Route all checks through one script.\n"
            "tags: [design-rule, ci]\n"
            'generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }\n'
            "status: under_discussion\n"
            'owner: "team:jarvis-platform"\n'
            "implements: [AR-001]\n"
            "forcing_functions: []\n"
            "---\n\n"
            "## Rule\n\nRun checks through scripts/check.sh.\n\n"
            "## Rationale\n\nSame checks locally and in CI.\n\n"
            "## Forcing functions\n\n"
            "_None yet — under discussion._\n\n"
            "## Exceptions\n\nNone.\n",
            encoding="utf-8",
        )
        (gov / "design" / "rules" / "index.md").write_text(
            "# Design Rules\n\n* [DR-001](DR-001-check-runner.md) - Check runner.\n",
            encoding="utf-8",
        )
        (gov / "design" / "rules" / "log.md").write_text(
            "# Directory Update Log\n\n## 2027-01-01\n* **Add**: DR-001-check-runner.md\n",
            encoding="utf-8",
        )

        # Valid glossary
        (gov / "knowledge-catalog" / "index.md").write_text(
            "# Knowledge Catalog\n\n* [Glossary](glossary.md)\n* [AI SDLC](ai-sdlc/)\n",
            encoding="utf-8",
        )
        (gov / "knowledge-catalog" / "log.md").write_text(
            "# Directory Update Log\n\n## 2027-01-01\n* **Add**: glossary.md\n",
            encoding="utf-8",
        )
        (gov / "knowledge-catalog" / "glossary.md").write_text(
            "---\n"
            "type: Glossary\n"
            "title: Glossary\n"
            "description: Domain vocabulary.\n"
            "tags: [glossary]\n"
            'generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }\n'
            "status: draft\n"
            'owner: "team:jarvis-platform"\n'
            "---\n\n"
            "## Purpose\n\nShared terms.\n\n"
            "## Categories\n\n- [AI SDLC](ai-sdlc/category.md)\n",
            encoding="utf-8",
        )
        (gov / "knowledge-catalog" / "ai-sdlc" / "index.md").write_text(
            "# AI SDLC\n\n* [Category](category.md)\n",
            encoding="utf-8",
        )
        (gov / "knowledge-catalog" / "ai-sdlc" / "log.md").write_text(
            "# Directory Update Log\n\n## 2027-01-01\n* **Add**: category.md\n",
            encoding="utf-8",
        )
        (gov / "knowledge-catalog" / "ai-sdlc" / "category.md").write_text(
            "---\n"
            "type: Category\n"
            "title: AI SDLC\n"
            "description: AI SDLC category.\n"
            "tags: [category]\n"
            'generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }\n'
            "status: draft\n"
            'owner: "team:jarvis-platform"\n'
            "---\n\n"
            "## Scope\n\nLifecycle terms.\n",
            encoding="utf-8",
        )
        return gov

    def test_synthetic_bundle_passes_checks(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            gov = self._build_bundle(root)
            self.assertEqual(okf.run_check(gov), [])
            self.assertEqual(links.run_check(gov)[0], [])
            self.assertEqual(forcing.run_check(gov, run_drafts=True), [])
            self.assertEqual(freshness.run_check(gov), [])
            self.assertEqual(desc.run_check(gov), [])

    def test_check_work_units_entrypoint(self) -> None:
        import contextlib
        import io

        import check_work_units

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check_work_units.main()
        self.assertEqual(code, 0, err.getvalue())


if __name__ == "__main__":
    unittest.main()
