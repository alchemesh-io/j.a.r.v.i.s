"""Unit tests for the OKF work-units frontmatter parser and validator."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from workunits.frontmatter import FrontmatterError, parse_frontmatter
from workunits.model import WorkUnitKind, load_work_units, validate_work_units

VALID_WU_001 = """---
type: WorkUnit
id: WU-001
kind: service
title: Workflow Engine
description: Core AI SDLC workflow orchestration service.
tags: [work-unit, service, ai-sdlc]
generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }
status: draft
owner: "team:jarvis-platform"
repo_path: "services/workflow-engine"
runtime_tier: control-plane
---

## Summary
Orchestrates intent, design, build, and review workflows.
"""


def _scaffold_kinds(root: Path) -> None:
    for kind in WorkUnitKind:
        (root / kind.value).mkdir(parents=True, exist_ok=True)


def _write_unit(folder: Path, name: str, content: str) -> None:
    (folder / name).write_text(content, encoding="utf-8")


class TestFrontmatterParser(unittest.TestCase):
    def test_parses_flow_and_block_structures(self) -> None:
        doc = """---
type: WorkUnit
tags: [a, b]
generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }
---
Body
"""
        data, body = parse_frontmatter(doc)
        assert data is not None
        self.assertEqual(data["type"], "WorkUnit")
        self.assertEqual(data["tags"], ["a", "b"])
        self.assertEqual(data["generated"], {"by": "human:erdrix", "at": "2027-01-01T19:00:00Z"})
        self.assertEqual(body.strip(), "Body")

    def test_preserves_utf8_in_double_quoted_strings(self) -> None:
        doc = '---\ntitle: "Écosystème J.A.R.V.I.S"\n---\n'
        data, _ = parse_frontmatter(doc)
        assert data is not None
        self.assertEqual(data["title"], "Écosystème J.A.R.V.I.S")

    def test_apostrophes_in_unquoted_flow_scalars(self) -> None:
        doc = "---\ntags: [agent's-choice, ok]\n---\n"
        data, _ = parse_frontmatter(doc)
        assert data is not None
        self.assertEqual(data["tags"], ["agent's-choice", "ok"])

    def test_block_scalar_preserves_hashes_indentation_and_blank_lines(self) -> None:
        doc = "---\ndescription: |\n  line 1 # keep\n\n    line 2\n---\n"
        data, _ = parse_frontmatter(doc)
        assert data is not None
        self.assertEqual(data["description"], "line 1 # keep\n\n  line 2\n")

    def test_rejects_duplicate_keys(self) -> None:
        doc = "---\ntype: WorkUnit\ntype: Other\n---\n"
        with self.assertRaises(FrontmatterError):
            parse_frontmatter(doc)


class TestWorkUnitsModel(unittest.TestCase):
    def test_repo_work_units_pass(self) -> None:
        work_units_dir = Path(__file__).resolve().parent.parent
        errors = validate_work_units(work_units_dir)
        self.assertEqual(errors, [])

    def test_detects_kind_folder_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _scaffold_kinds(root)
            _write_unit(root / "library", "WU-001-wrong-folder.md", VALID_WU_001)
            errors = validate_work_units(root)
            self.assertTrue(any("lives in `library/`" in e for e in errors), errors)

    def test_detects_id_sequence_gap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _scaffold_kinds(root)
            _write_unit(root / "service", "WU-001-workflow.md", VALID_WU_001)
            wu_003 = VALID_WU_001.replace("WU-001", "WU-003")
            _write_unit(root / "service", "WU-003-gap.md", wu_003)
            errors = validate_work_units(root)
            self.assertTrue(any("gap" in e.lower() for e in errors), errors)

    def test_detects_duplicate_numeric_id_with_different_padding(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _scaffold_kinds(root)
            _write_unit(root / "service", "WU-001-workflow.md", VALID_WU_001)
            wu_0001 = VALID_WU_001.replace("WU-001", "WU-0001")
            _write_unit(root / "service", "WU-0001-dup.md", wu_0001)
            errors = validate_work_units(root)
            self.assertTrue(any("duplicate" in e.lower() for e in errors), errors)

    def test_detects_stray_work_unit_file_at_root(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _scaffold_kinds(root)
            _write_unit(root, "WU-001-stray.md", VALID_WU_001)
            errors = validate_work_units(root)
            self.assertTrue(
                any("place WorkUnit files inside a kind folder" in e for e in errors), errors
            )

    def test_valid_product_service_feature_hierarchy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _scaffold_kinds(root)
            product = """---
type: WorkUnit
id: WU-001
kind: product
title: J.A.R.V.I.S Platform
description: All-in-one AI SDLC framework platform.
tags: [work-unit, product]
generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }
status: draft
owner: "team:jarvis-platform"
repo_path: "."
runtime_tier: control-plane
---
"""
            service = VALID_WU_001.replace("WU-001", "WU-002").replace(
                "runtime_tier: control-plane\n",
                "runtime_tier: control-plane\nparent: WU-001\n",
            )
            feature = """---
type: WorkUnit
id: WU-003
kind: feature
title: Intent Planner
description: Generates structured intent.md artifacts.
tags: [work-unit, feature]
generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }
status: draft
owner: "team:jarvis-platform"
repo_path: "plugins/ai-sdlc-workflow/skills/plan"
runtime_tier: control-plane
parent: WU-002
---
"""
            _write_unit(root / "product", "WU-001-platform.md", product)
            _write_unit(root / "service", "WU-002-workflow.md", service)
            _write_unit(root / "feature", "WU-003-planner.md", feature)
            errors = validate_work_units(root)
            self.assertEqual(errors, [])
            units, load_errors = load_work_units(root)
            self.assertEqual(load_errors, [])
            self.assertEqual(len(units), 3)

    def test_detects_dependency_cycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _scaffold_kinds(root)
            wu1 = VALID_WU_001.replace(
                "runtime_tier: control-plane\n",
                "runtime_tier: control-plane\ndepends_on: [WU-002]\n",
            )
            wu2 = VALID_WU_001.replace("WU-001", "WU-002").replace(
                "runtime_tier: control-plane\n",
                "runtime_tier: control-plane\ndepends_on: [WU-001]\n",
            )
            _write_unit(root / "service", "WU-001-a.md", wu1)
            _write_unit(root / "service", "WU-002-b.md", wu2)
            errors = validate_work_units(root)
            self.assertTrue(any("cyclic" in e.lower() for e in errors), errors)

    def test_detects_edge_dependency_on_non_edge_unit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _scaffold_kinds(root)
            edge = VALID_WU_001.replace(
                "runtime_tier: control-plane\n",
                "runtime_tier: edge\ndepends_on: [WU-002]\n",
            )
            backend = VALID_WU_001.replace("WU-001", "WU-002").replace(
                "runtime_tier: control-plane\n",
                "runtime_tier: backend\n",
            )
            _write_unit(root / "service", "WU-001-edge.md", edge)
            _write_unit(root / "service", "WU-002-backend.md", backend)
            errors = validate_work_units(root)
            self.assertTrue(any("non-edge" in e.lower() for e in errors), errors)

    def test_technology_logo_must_exist_and_be_under_logos(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _scaffold_kinds(root)
            (root / "logos").mkdir()
            (root / "logos" / "x.svg").write_text("<svg/>", encoding="utf-8")
            good = VALID_WU_001.replace("kind: service", "kind: technology").replace(
                "runtime_tier: control-plane", "runtime_tier: backend"
            )
            _write_unit(
                root / "technology",
                "WU-001-a.md",
                good.replace(
                    "---\n\n## Summary",
                    'logo: "/governance/design-architecture/architecture/work-units/logos/x.svg"\n---\n\n## Summary',
                    1,
                ),
            )
            _write_unit(
                root / "technology",
                "WU-002-b.md",
                good.replace("id: WU-001", "id: WU-002").replace(
                    "---\n\n## Summary",
                    'logo: "/governance/design-architecture/architecture/work-units/logos/missing.svg"\n---\n\n## Summary',
                    1,
                ),
            )
            _write_unit(
                root / "service",
                "WU-003-c.md",
                VALID_WU_001.replace("id: WU-001", "id: WU-003").replace(
                    "---\n\n## Summary",
                    'logo: "/governance/design-architecture/architecture/work-units/logos/x.svg"\n---\n\n## Summary',
                    1,
                ),
            )
            errors = validate_work_units(root)
        self.assertTrue(any("does not exist" in e for e in errors), errors)
        self.assertTrue(any("only `technology` work units" in e for e in errors), errors)
        self.assertFalse(any("WU-001" in e for e in errors), errors)

    def test_validates_core_and_secondary_technologies(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _scaffold_kinds(root)
            tech = """---
type: WorkUnit
id: WU-001
kind: technology
title: Python 3.12
description: Primary runtime for governance checks and services.
tags: [work-unit, technology]
generated: { by: "human:erdrix", at: "2027-01-01T19:00:00Z" }
status: draft
owner: "team:jarvis-platform"
repo_path: "."
runtime_tier: control-plane
---
"""
            svc = VALID_WU_001.replace("WU-001", "WU-002").replace(
                "runtime_tier: control-plane\n",
                "runtime_tier: control-plane\ncore_technology: WU-001\nsecondary_technologies: [WU-001]\n",
            )
            _write_unit(root / "technology", "WU-001-python.md", tech)
            _write_unit(root / "service", "WU-002-svc.md", svc)
            errors = validate_work_units(root)
            self.assertTrue(any("duplicate `core_technology`" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
