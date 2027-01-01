import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import render_review as R

SKILLS = Path(__file__).resolve().parents[2]
TEMPLATES = [
    SKILLS / "plan/assets/intent.md",
    SKILLS / "design/assets/spec.md",
    SKILLS / "build/assets/plan.md",
]
DOC = """# Spec: Demo

Author: someone. Status: draft.

## 3. Requirements
### 3.1 Intents
- **R-DEMO-1** The system SHALL work. See Q1.

| Need | Reused |
|---|---|
| a | b |

### C1. A concern. *Risk.*
Evidence `x < y`. **Spec choice:** pick a side. **Needs:** a lead. and <script>alert(1)</script> [bad](javascript:alert(1)).

```text
# not a heading
```
"""


def page(text):
    return R.render(R.parse(text))


class Render(unittest.TestCase):
    def test_bold_may_wrap_code_and_text_is_not_capped_to_a_narrow_column(self):
        out = R.inline("**Keep `main` green** and `a**b` stays code")
        self.assertIn("<strong>Keep <code>main</code> green</strong>", out)
        self.assertIn("<code>a**b</code>", out)
        self.assertNotIn("**", out.replace("a**b", ""))
        self.assertNotIn("68ch", R.CSS)

    PLAN_FILES = """# Plan: Demo (from intent.md 2026-01-01)

Author: JARVIS task 1 (build).

## Files that change

Paths are relative to the repository root.

### F1. One reason

**Why:** S1, R-ENV-1. **Built by:** P1.1.

| File | Action | What changes |
|---|---|---|
| `a.py` | create | New module. |
| `b.md` → `c.md` | rename | Moves. |
| `d.txt` | delete | Gone. |

### Shared files

Never edited by two items at once: `a.py`.

## Order of work

### P1. First

1. **P1.1** Make it. Check: ok.
2. **P1.2** Then more. Check: ok. After: P1.1.

## Proof

### Acceptance criteria

| Criterion | Owned by | Checked by |
|---|---|---|
| 1 · works | P1.1 | T1 |

### Done per phase

- **P1:** T1 passes.
"""

    def test_files_are_cards_per_reason_with_coloured_actions(self):
        out = R.render(R.parse(self.PLAN_FILES))
        self.assertIn('class="fchange"', out)
        self.assertIn('<span class="act act-create">create</span>', out)
        self.assertIn('<span class="act act-rename">rename</span>', out)
        self.assertIn("3 files", out)
        self.assertIn("Why:", out)
        self.assertNotIn(
            "Shared files</h3></header>", out
        )  # the shared-files heading is not a reason card

    def test_proof_facets_are_cards_and_phase_done_has_a_badge(self):
        out = R.render(R.parse(self.PLAN_FILES))
        self.assertIn('class="proof pf-accept"', out)
        self.assertIn('class="proof pf-done"', out)
        self.assertIn('<li class="pd ph1"><span class="tl-dot">P1</span>', out)

    def test_decision_and_file_cards_start_collapsed_and_the_panel_sits_beside_the_graph(self):
        doc = self.PLAN_FILES.replace(
            "## Order of work",
            "## Decisions and technical specification\n\n### S1. Pick one\n\n**Selected:** The first.\n\n**Discarded:** none.\n\n## Order of work",
        )
        out = R.render(R.parse(doc))
        self.assertIn('<details class="fold"><summary><h3>', out)
        self.assertIn('<span class="peek">The first.</span>', out)
        self.assertIn('<article class="fchange"><details class="fold">', out)
        self.assertNotIn('<details class="fold" open', out)
        self.assertIn('class="dag-main"', out)
        self.assertLess(out.index('class="graph"'), out.index('class="dag-detail"'))

    def test_graphs_run_top_to_bottom(self):
        out = R.render(R.parse(self.PLAN_FILES))
        self.assertIn("top to bottom in dependency order", out)
        self.assertNotIn("left to right", out)
        pos, _w, _h = R.vertical_layout({0: ["a"], 1: ["b"]}, 100, 40)
        self.assertLess(pos["a"][1], pos["b"][1])
        self.assertEqual(pos["a"][0], pos["b"][0])

    def test_problems_table_with_priority_pills(self):
        doc = (
            "# Spec: X\n\n## 4. Problems to solve\nPriority: MUST, SHOULD, NICE.\n"
            '- **PB1** Agents lack context. Intent: [Problem](intent.md#problem) "no rules". Impact: repeated errors. Priority: MUST.\n'
            "- **PB2** Logs are flat. Intent: [Obs](intent.md#obs). Impact: slow diagnosis. Priority: NICE.\n"
        )
        out = page(doc)
        for needle in (
            "<th>Impact if not solved</th>",
            ">PB1</span>",
            '<span class="sev sev-block">MUST</span>',
            '<span class="sev sev-note">NICE</span>',
            '<a href="intent.md#problem">Problem</a>',
            "repeated errors",
        ):
            self.assertIn(needle, out)
        bad = doc.replace("- **PB2** Logs are flat.", "- Logs are flat.")
        self.assertNotIn("<th>Impact if not solved</th>", page(bad))

    def test_glossary_cards_carry_their_catalog_reference(self):
        doc = (
            "# Spec: D\n\nA.\n\n## 3. Glossary\n- **Gate**: a human decision. Ref: [Robot Bridge](../../governance/design-architecture/knowledge-catalog/robotics/robot-bridge.md).\n"
            '- **Foo**: a thing. Ref: none (checked "foo").\n- **Bar**: no reference.\n'
        )
        out = page(doc)
        self.assertIn(
            '<a class="atlas" href="../../governance/design-architecture/knowledge-catalog/robotics/robot-bridge.md">Ref \u2197 Robot Bridge</a>',
            out,
        )
        self.assertIn(
            '<span class="atlas none" title="checked &quot;foo&quot;">Not in catalog</span>', out
        )
        self.assertIn('<span class="atlas missing">No Ref reference</span>', out)
        self.assertNotIn("Ref: [", out)

    def test_constraints_are_rows_with_marked_words_and_coverage(self):
        out = page(
            self.SPEC.replace(
                "SHALL escape every tag it renders.",
                "SHALL escape every tag it renders and SHALL NOT run scripts. (proposed)",
            )
            + "\n## 12. Extra\n"
        )
        self.assertIn(
            '<ul class="reqs"><li id="R-SEC-1" class="r-not"><span class="id">R-SEC-1</span> ', out
        )
        self.assertIn('<strong class="kw kw-must">SHALL</strong> escape every tag', out)
        self.assertIn('<strong class="kw kw-not">SHALL NOT</strong> run scripts', out)
        self.assertIn('<span class="chip proposed">Proposed</span>', out)
        self.assertIn('<span class="chip c-test">Tested by <span class="id"', out)
        self.assertIn("1 acceptance criterion</span>", out)
        self.assertIn('<span class="summary-note">1 requirement</span>', out)
        # an uncovered constraint says so; keywords inside a tooltip attribute are left alone
        bare = page(
            "# Spec: D\n\nA.\n\n## 6. Specification constraints\n### 6.1 X\n- **R-X-1** The page SHALL load.\n"
        )
        self.assertIn('<span class="chip uncovered">Not covered yet</span>', bare)
        self.assertNotIn('title="The page <strong', out)

    def test_a_constraint_can_group_several_rules(self):
        out = page(
            "# Spec: D\n\nA.\n\n## 6. Specification constraints\n### 6.1 X\n- **R-X-1** Logging.\n  - Each line SHALL be JSON.\n  - It SHALL NOT log secrets.\n"
            "- **R-X-2** The page SHALL load.\n\nSee R-X-1.\n"
        )
        self.assertIn(
            '<li id="R-X-1" class="r-not group"><span class="id">R-X-1</span> <span class="req lead">Logging.</span>',
            out,
        )
        self.assertIn(
            '<ul class="rules"><li>Each line <strong class="kw kw-must">SHALL</strong> be JSON.</li>',
            out,
        )
        self.assertIn(
            '<li>It <strong class="kw kw-not">SHALL NOT</strong> log secrets.</li></ul>', out
        )
        self.assertIn('<span class="summary-note">2 requirements</span>', out)
        self.assertIn('title="Logging."', out)  # the hover text is the group's summary

    def test_link_label_keeps_code_markup(self):
        out = R.inline("See [`intent.md`](intent.md) now")
        self.assertIn("<code>intent.md</code></a>", out)
        self.assertNotIn("`", out)

    def test_reference_layout(self):
        doc = (
            "# Spec: Demo\n\nAuthor: task 9. Status: draft.\n\n> A status note.\n\n## Decisions\n"
            "| ID | Decision | Waits for |\n|---|---|---|\n| Q1 | **Decided** by x | P1 |\n\n"
            "### C1. Name. *Risk.*\nEvidence. **Spec choice:** pick a side. **Needs:** a lead.\n\n"
            "## Checks\n- [x] done\n- [ ] todo\n"
        )
        out = page(doc)
        for needle in (
            '<main class="wrap">',
            '<p class="eyebrow">Spec review \u00b7 task 9</p>',
            "<h1>Demo</h1>",
            '<p class="lede">Author: task 9. Status: draft.</p>',
            '<ul class="index" aria-label="Sections">',
            '<div class="status" role="note">A status note.</div>',
            '<div class="table-wrap"><table>',
            '<tr class="row-decided">',
            '<td class="dep">P1</td>',
            "<dl><dt>Spec choice</dt><dd>pick a side.</dd><dt>Needs</dt><dd>a lead.</dd></dl>",
            '<ul class="checklist"><li class="done">done</li><li>todo</li></ul>',
            "fonts.googleapis.com",
            "<footer>",
            'content: "\\2713"',
        ):
            self.assertIn(needle, out)

    def test_plan_phases_and_risks(self):
        doc = (
            "# Plan: Demo (from intent.md 2026-01-01)\n\nAuthor.\n\n## Order of work\n### P1. Phase one\nIntro.\n"
            "1. **P1.1** Do a thing. Check: it works. After: P0.1. \u2016\n2. **P1.2** Other. Check: ok.\n\n"
            "## Risks\n**What would it break.**\n- *Prompts.* Nothing errors.\n\n**Riskiest step.** P1.2 rewrites rows.\n"
        )
        out = page(doc)
        self.assertIn("<title>Demo (Plan review)</title>", out)
        self.assertIn("<details open><summary>P1. Phase one</summary>", out)
        self.assertIn(
            '<tr><td>P1.1</td><td class="wrap-cell">Do a thing.</td><td class="wrap-cell">it works.</td><td class="dep">P0.1</td><td class="par">\u2016</td></tr>',
            out,
        )
        self.assertIn('<td class="dep">\u2013</td><td class="par">\u2013</td>', out)
        self.assertIn("<h3>What would it break</h3>", out)
        self.assertIn(
            '<article class="concern"><h3>Prompts</h3><p>Nothing errors.</p></article>', out
        )
        self.assertIn(
            '<article class="concern"><h3>Riskiest step</h3><p>P1.2 rewrites rows.</p></article>',
            out,
        )

    def test_label_tags_title_and_eyebrow(self):
        out = R.render(R.parse(DOC), label="TEST")
        self.assertIn("<title>TEST: Demo (Spec review)</title>", out)
        self.assertIn("Spec review \u00b7 TEST</p>", out)

    def test_decision_ids_are_badges_and_undecided_is_not_green(self):
        out = page(
            "# Plan: X\n\nA.\n\n## Risks\nD1 is open; DR-2 and 3D stay as they are.\n\n### C1. T. *Undecided.*\nx. **Needs:** y.\n\n### C2. U. *Not decided.*\nx.\n\n### C3. V. *Decided.*\nx.\n"
        )
        self.assertIn('<span class="id">D1</span>', out)
        self.assertIn('<span class="id">DR-2</span>', out)
        self.assertNotIn('<span class="id">D</span>', out)
        self.assertIn('<span class="sev sev-warn">Undecided</span>', out)
        self.assertIn('<span class="sev sev-warn">Not decided</span>', out)
        self.assertIn('<span class="sev sev-info">Decided</span>', out)

    def test_same_input_same_page(self):
        self.assertEqual(page(DOC), page(DOC))

    def test_templates_parse_empty_and_filled(self):
        for t in TEMPLATES:
            text = t.read_text()
            self.assertIn("<h1>", page(text), t.name)
            self.assertIn("<h1>", page(R.re.sub(r"<[^>\n]*>", "", text)), t.name)

    def test_structure_and_escaping(self):
        out = page(DOC)
        self.assertIn('<article class="concern">', out)
        self.assertIn('<span class="sev sev-warn">Risk</span>C1 \u00b7 A concern', out)
        self.assertIn(
            "<details open><summary>3.1 Intents</summary>" if "### 3.1" in DOC else "<h2", out
        )
        self.assertRegex(out, r'<span class="id"[^>]*>R-DEMO-1</span>')
        self.assertIn("<table>", out)
        self.assertNotIn("<script>alert", out)
        self.assertIn("&lt;script&gt;alert(1)", out)
        self.assertNotIn("javascript:", out)
        self.assertIn("# not a heading", out)

    SPEC = (
        "# Spec: Demo\n\nAuthor: task 9.\n\n## 3. Glossary\n- **Gate**: a human decision (section 7).\n\n"
        "## 5. Scope\n### In scope\n- Drafts.\n### Out of scope\n- Threads.\n\n"
        "## 6. Specification constraints\n### 6.1 Security\n- **R-SEC-1** The page SHALL escape every tag it renders.\n\n"
        "## 7. Design\n### 7.1 Backend\n#### S1. Render. *Decision.*\nEvidence.\n\n"
        "**Options:**\n- One.\n- Two.\n\n**Needs:** a lead.\n\n#### B1. Cache. *Open question.*\nWhy.\n\n"
        "### 7.2 Frontend\n#### S2. Show it. *Decision.*\nBody.\n\n"
        "## 8. Test plan\n### 8.1 Backend unit\n- **T1 \u00b7 Escapes tags.** How: `pytest tests/test_render.py`. What: a tag is escaped. Covers: R-SEC-1.\n\n"
        "## 9. Acceptance criteria\n1. **Escape.** Given a tag, when rendered, then it is escaped. (R-SEC-1)\n"
        "\n"
        "## 10. Rollout\nEach phase is useful alone.\n\n### P1 \u00b7 Renderer\nShip it. Depends on: none.\n\n"
        "**Steps**\n1. **Merge.** Squash the pull request. Owner: lead.\n\n**Definition of done**\n- [ ] Tests pass.\n\n"
        "### All phases\n- [ ] Docs updated.\n\n"
        "## 11. Open questions\n- **Q1** Who confirms S1? Open. Owner: architect. Blocks: P1.\n"
    )

    def test_spec_elements_get_their_own_shape(self):
        out = page(self.SPEC)
        self.assertIn('<dl class="glossary"><div><dt>Gate</dt>', out)
        self.assertIn('<div class="grid-2 scope"><section class="panel scope-in">', out)
        self.assertIn('<section class="panel scope-out">', out)
        self.assertRegex(
            out, r'<span class="sev sev-note">Decision</span><span class="id"[^>]*>S1</span> Render'
        )
        # a label's list stays under that label, in order
        self.assertRegex(
            out,
            r'<div class="fl">Options</div><div class="fv"><ul><li>One.</li><li>Two.</li></ul></div>',
        )
        self.assertIn(
            "<th>Criterion</th><th>Given</th><th>When</th><th>Then</th><th>Covers</th>", out
        )
        self.assertIn(
            '<td class="wrap-cell">a tag</td><td class="wrap-cell">rendered</td><td class="wrap-cell">it is escaped</td>',
            out,
        )
        # one item that is not given/when/then keeps the whole group a plain list
        loose = page(
            "# Spec: D\n\nA.\n\n## 9. Acceptance criteria\n1. **A.** Given a, when b, then c.\n2. **Free form.** Whatever is written here.\n"
        )
        self.assertIn("Whatever is written here.", loose)
        self.assertNotIn("<th>Criterion</th>", loose)
        self.assertIn(
            "<th>ID</th><th>Question</th><th>Status</th><th>Owner</th><th>Blocks</th>", out
        )
        self.assertIn("<td>Open</td>", out.replace(' class="wrap-cell"', ""))

    def test_design_is_grouped_by_area(self):
        out = page(self.SPEC)
        self.assertIn(
            '<details open><summary>7.1 Backend<span class="summary-note">1 decision \u00b7 1 point for Build</span></summary>',
            out,
        )
        self.assertIn("<details open><summary>7.2 Frontend", out)
        # the cards sit inside their area, in order
        self.assertLess(out.index("7.1 Backend"), out.index(" Render</h3>"))
        self.assertLess(out.index(" Cache</h3>"), out.index("7.2 Frontend"))

    def test_tests_table_has_name_how_what(self):
        out = page(self.SPEC)
        self.assertIn("<th>Test</th><th>How</th><th>What it checks</th><th>Covers</th>", out)
        self.assertIn("<strong>Escapes tags</strong>", out)
        self.assertIn("<code>pytest tests/test_render.py</code>", out)
        self.assertIn("a tag is escaped", out)

    def test_each_phase_carries_its_steps_and_definition_of_done(self):
        out = page(self.SPEC)
        self.assertIn(
            '<article class="phase ph1"><header><span class="tl-dot">P1</span><h3>Renderer</h3><span class="chip c-dep">Depends on: none</span></header>',
            out,
        )
        self.assertIn('<h4>Steps</h4><ol class="timeline">', out)
        self.assertIn('<span class="chip c-owner">Owner: lead</span>', out)
        self.assertIn(
            '<section class="dod"><h4>Definition of done</h4><ul class="checklist"><li>Tests pass.</li></ul></section>',
            out,
        )
        # the shared bar stays a plain checklist, with no dedicated per-phase section
        self.assertIn('<h3>All phases</h3><ul class="checklist"><li>Docs updated.</li></ul>', out)

    def test_ids_show_their_description_on_hover(self):
        out = page(self.SPEC)
        self.assertIn('title="The page SHALL escape every tag it renders."', out)
        self.assertIn('title="Render"', out)  # S1, cited by Q1
        self.assertIn('title="Escapes tags"', out)
        self.assertIn("<script>(function(){", out)
        self.assertIn("textContent", out)
        # an id nobody defined stays a plain badge
        self.assertIn('<span class="id">R-NOPE-9</span>', page("# Spec: D\n\nSee R-NOPE-9.\n"))
        # descriptions are escaped
        evil = page(
            '# Spec: D\n\n## 6. Specification constraints\n### 6.1 X\n- **R-X-1** The page SHALL not run <img onerror=1> or "quotes".\n\nSee R-X-1.\n'
        )
        self.assertNotIn("<img onerror", evil)

    PLAN = (
        "# Plan: Demo\n\nAuthor.\n\n## Decisions and technical specification\n### S1. Render\n**Selected:** a script.\n\n"
        "**Discarded:**\n- A bundle. Rejected because nothing external.\n\n"
        "## Order of work\n### P1. One\nIntro.\n1. **P1.1** Parse. Check: tests.\n"
        "2. **P1.2** Draw. Check: snapshot. After: P1.1. \u2016\n3. **P1.3** Docs. Check: review. After: P1.2, P9.9.\n"
        "### P2. Two\n1. **P2.1** Skills. Check: lint. After: P1.\n"
    )

    def test_order_of_work_is_an_interactive_graph(self):
        out = page(self.PLAN)
        self.assertIn('<div class="dag" id="dag">', out)
        self.assertIn('data-from="P1.1" data-to="P1.2"', out)
        self.assertIn(
            'data-from="P1.3" data-to="P2.1"', out
        )  # a bare phase id waits for that phase's last item
        self.assertNotIn(
            "P9.9", out.split('id="dag-data"')[1].split("</script>")[0]
        )  # an unknown id draws no edge
        self.assertEqual(out.count('class="node ph'), 4)
        self.assertIn('tabindex="0" role="button"', out)
        self.assertIn("addEventListener('keydown'", out)
        self.assertLess(
            out.index('id="dag"'), out.index("<details open>")
        )  # the graph comes before the phase tables
        self.assertIn("<table>", out)  # the table view stays

    def test_a_cycle_leaves_only_the_table(self):
        out = page(
            "# Plan: X\n\nA.\n\n## Order of work\n### P1. One\n1. **P1.1** A. Check: x. After: P1.2.\n2. **P1.2** B. Check: y. After: P1.1.\n"
        )
        self.assertNotIn('id="dag"', out)
        self.assertIn("<table>", out)

    def test_plan_decision_card_keeps_lists_under_their_label(self):
        out = page(self.PLAN)
        self.assertIn('<span class="id">S1</span> Render</h3>', out)
        self.assertRegex(out, r'<div class="fl">Discarded</div><div class="fv"><ul><li>A bundle')

    def test_script_json_cannot_close_the_script(self):
        out = page(
            "# Plan: X\n\nA.\n\n## Order of work\n### P1. One\n1. **P1.1** A </script><b>. Check: x.\n2. **P1.2** B. Check: y. After: P1.1.\n"
        )
        data = out.split('id="dag-data">')[1].split("</script>")[0]
        self.assertNotIn("</", data)

    def test_unclosed_fence_names_section(self):
        with self.assertRaisesRegex(R.ParseError, r"Spec: Demo > 2\. Part"):
            page("# Spec: Demo\n\n## 2. Part\n```\ncode\n")

    def test_bad_table_names_section(self):
        with self.assertRaisesRegex(R.ParseError, "table row 2 has 1 cells"):
            page("# T\n\n## S\n| a | b |\n|---|---|\n| x |\n")

    def test_text_before_heading_and_no_title(self):
        with self.assertRaises(R.ParseError):
            page("stray\n\n# T\n")
        with self.assertRaises(R.ParseError):
            page("## only h2\n")

    def test_cli_fails_loudly_and_writes_nothing(self):
        d = Path(tempfile.mkdtemp())
        (d / "bad.md").write_text("# T\n\n## S\n```\n")
        r = subprocess.run(
            [sys.executable, R.__file__, str(d / "bad.md"), "-o", str(d / "out.html")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 2)
        self.assertIn("unparseable section", r.stderr)
        self.assertFalse((d / "out.html").exists())

    GRAPH = (
        '{"nodes": [{"id": "P4.1", "title": "Plan session", "state": "passed", "files": ["a.py"]},'
        ' {"id": "P4.2", "title": "Relations <b>", "after": ["P4.1"]},'
        ' {"id": "P4.3", "title": "Guards", "state": "failed", "after": ["P4.1", "P4.2"]}]}'
    )

    def test_task_graph_section(self):
        g = R.parse_graph(self.GRAPH)
        out = R.render(R.parse(DOC), graph=g)
        self.assertEqual(out, R.render(R.parse(DOC), graph=R.parse_graph(self.GRAPH)))
        for needle in (
            '<h2 id="task-graph">Task graph</h2>',
            '<a href="#task-graph">Task graph</a>',
            'class="node st-passed"',
            'class="node st-failed"',
            'class="node st-pending"',
            "Relations &lt;b&gt;",
            "<code>a.py</code>",
        ):
            self.assertIn(needle, out)
        self.assertEqual(out.count('class="edge"'), 3)
        self.assertNotIn("task-graph", page(DOC))

    def test_bad_graph_is_named(self):
        for bad, why in (
            ("nope", "not valid JSON"),
            ("{}", "non-empty 'nodes'"),
            ('{"nodes": [{"id": "a", "title": "t", "after": ["b"]}]}', "unknown node 'b'"),
            (
                '{"nodes": [{"id": "a", "title": "t"}, {"id": "a", "title": "u"}]}',
                "duplicate node id 'a'",
            ),
            ('{"nodes": [{"id": "a", "title": "t", "state": "done"}]}', "state 'done'"),
            (
                '{"nodes": [{"id": "a", "title": "t", "after": ["b"]}, {"id": "b", "title": "u", "after": ["a"]}]}',
                "dependency cycle",
            ),
        ):
            with self.assertRaisesRegex(
                R.ParseError, rf"unparseable section 'task graph': .*{why}"
            ):
                R.parse_graph(bad)

    def test_cli_graph_and_rerun_identical(self):
        d = Path(tempfile.mkdtemp())
        (d / "plan.md").write_text(DOC)
        (d / "g.json").write_text(self.GRAPH)
        outs = []
        for n in (1, 2):
            r = subprocess.run(
                [
                    sys.executable,
                    R.__file__,
                    str(d / "plan.md"),
                    "--graph",
                    str(d / "g.json"),
                    "-o",
                    str(d / f"{n}.html"),
                ]
            )
            self.assertEqual(r.returncode, 0)
            outs.append((d / f"{n}.html").read_bytes())
        self.assertEqual(outs[0], outs[1])
        (d / "g.json").write_text("{}")
        r = subprocess.run(
            [
                sys.executable,
                R.__file__,
                str(d / "plan.md"),
                "--graph",
                str(d / "g.json"),
                "-o",
                str(d / "3.html"),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 2)
        self.assertIn("unparseable section 'task graph'", r.stderr)
        self.assertFalse((d / "3.html").exists())

    GAME = """# Intent: Demo

Author: someone. Status: draft.

## Problem
Something.

## Review game
Intro line.

### Must be aware
- **A1** Reads are capped at 10 per day. Where: Constraints. Context: Quota rules protect the API. Check: How many reads per day are allowed?
- **A2** <script>alert(1)</script> is shown as text.

### Decisions to take a position on
- **K1** Do we cap reads at 10? Owner: product lead.

### Reflect on
- **F1** What assumption would break first?
- **F2** Which constraint would you miss if it were gone?
- **F3** Who is hurt if this is wrong, and how would they know?
"""

    def test_review_game_lives_in_its_own_tab_with_score_levels_and_badges(self):
        html_ = page(self.GAME)
        # two tabs; the game is hidden until selected, the document is the default
        self.assertIn('role="tablist"', html_)
        self.assertIn(
            'id="tab-doc" aria-controls="panel-doc" aria-selected="true">Document</button>', html_
        )
        self.assertIn(
            'id="tab-game" aria-controls="panel-game" aria-selected="false">Review game', html_
        )
        self.assertIn('<div class="tabpanel" role="tabpanel" id="panel-doc"', html_)
        self.assertIn(
            '<div class="tabpanel" role="tabpanel" id="panel-game" aria-labelledby="tab-game" hidden><section class="game" id="review-game" data-doc="">',
            html_,
        )
        # quest framing: intro with Start, board hidden until started, sequential unlocks, feedback elements
        self.assertIn('id="game-intro"', html_)
        self.assertIn('id="game-start">Start the quest<', html_)
        self.assertIn('<div id="game-board" hidden>', html_)
        self.assertIn('id="step-1"', html_)
        self.assertIn('id="step-2"', html_)
        self.assertIn('id="step-3"', html_)
        self.assertIn("Unlocks when every fact is ticked.", html_)
        # learning phase for readers who have not read the document: one lesson per fact, with source buttons and a skip
        self.assertIn('id="step-0"', html_)
        self.assertEqual(html_.count('<li class="lesson" data-id='), 2)
        self.assertIn(
            '<button type="button" class="source" data-ref="Constraints">Constraints', html_
        )
        self.assertIn('id="lesson-next"', html_)
        self.assertIn('id="lesson-skip"', html_)
        self.assertIn("Unlocks when you finish the lessons, or skip them.", html_)
        self.assertIn('data-badge="scholar"', html_)
        self.assertIn('id="game-back" hidden', html_)
        # a Source button opens a popup with the matching section, not the Document tab
        self.assertIn(
            '<div class="modal" id="source-modal" hidden role="dialog" aria-modal="true"', html_
        )
        self.assertIn('id="modal-close"', html_)
        self.assertIn('id="modal-open-doc"', html_)
        self.assertIn('id="modal-body"', html_)
        self.assertIn('id="game-toast"', html_)
        self.assertIn('id="game-confetti"', html_)
        self.assertIn('id="game-reset"', html_)
        self.assertIn("localStorage", html_)
        self.assertNotIn("Review game</h2>", html_)  # no document heading, no index entry
        self.assertNotIn('#review-game"', html_.split('<div class="tabpanel"')[0])
        # game HUD: score out of the weighted total (2*10 + 1*20 + 3*15 = 85), level, bar, badges
        self.assertIn(
            '<span id="game-points">0</span> / <span id="game-total">85</span> pts', html_
        )
        self.assertIn('id="game-level">Curious<', html_)
        self.assertIn('id="game-bar"', html_)
        for b in ("eagle", "arbiter", "mirror", "champion"):
            self.assertIn(f'data-badge="{b}"', html_)
        self.assertIn("Review champion", html_)
        # items
        self.assertEqual(html_.count('type="checkbox" data-game="aware"'), 2)
        for v in ("agree", "disagree", "defer"):
            self.assertIn(f'name="game-K1" value="{v}"', html_)
        pool = json.loads(R.re.search(r'id="reflect-items">(.*?)</script>', html_, R.re.S)[1])
        self.assertEqual([x["id"] for x in pool], ["F1", "F2", "F3"])
        self.assertIn("Math.random", html_)  # the draw happens when the page opens, not at render
        self.assertIn('id="game-finish"', html_)
        # Where:/Owner: split into a muted meta line, id badges kept on one line, per-section counters
        self.assertIn("<b>Where</b> Constraints.", html_)
        self.assertIn("<b>Owner</b> product lead.", html_)
        self.assertNotIn("Reads are capped at 10 per day. Where", html_)
        self.assertIn('id="count-aware">0/2<', html_)
        self.assertIn('id="count-pos">0/1<', html_)
        self.assertIn('id="count-reflect">0/3<', html_)
        self.assertIn('id="game-copy"', html_)

    def test_lessons_link_each_referenced_id_to_the_document(self):
        doc = self.GAME.replace("Where: Constraints.", "Where: S13, R-FUN-7.")
        html_ = page(doc)
        self.assertIn('data-ref="S13"', html_)
        self.assertIn('data-ref="R-FUN-7"', html_)

    def test_documents_without_a_review_game_have_no_tabs(self):
        html_ = page(self.GAME.split("## Review game")[0])
        self.assertNotIn('role="tablist"', html_)
        self.assertNotIn('id="panel-game"', html_)

    def test_review_game_text_is_escaped_and_pool_cannot_close_its_script(self):
        doc = self.GAME.replace("What assumption would break first?", "</script><b>x</b>")
        html_ = page(doc)
        self.assertNotIn("</script><b>", html_)
        self.assertIn("\\u003c/script\\u003e", html_)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_)

    def test_review_game_is_the_only_place_its_items_are_drawn(self):
        html_ = page(self.GAME)
        doc_part, game_part = html_.split('id="panel-game"')
        self.assertNotIn("Reads are capped at 10 per day", doc_part)  # not in the document tab
        self.assertEqual(
            game_part.count("Reads are capped at 10 per day"), 2
        )  # the lesson and the hidden answer
        # the lesson teaches with context; the check asks the question and hides the answer behind a reveal button
        self.assertIn('<p class="lesson-context">Quota rules protect the API.</p>', game_part)
        self.assertIn('<span class="text q">How many reads per day are allowed?</span>', game_part)
        self.assertIn(
            '<button type="button" class="reveal" aria-expanded="false" aria-controls="chk-A1">Show answer</button>',
            game_part,
        )
        self.assertIn('<span class="answer" id="chk-A1" hidden>', game_part)
        self.assertNotIn("Position on", page(self.GAME.split("## Review game")[0]))

    def test_templates_carry_the_review_game_section(self):
        for t in TEMPLATES:
            self.assertIn(
                "## " + ("12. " if t.parents[1].name == "design" else "") + "Review game",
                t.read_text(),
                t.name,
            )


if __name__ == "__main__":
    unittest.main()


class ProfileResponsibility(unittest.TestCase):
    def test_each_profile_has_its_own_coloured_badge(self):
        spec = page(
            "# Spec: Demo\n\n## 9. Acceptance criteria\n\n- [ ] done\n\n## 7. Design\n\n### S1. A choice. *Decision.*\nText.\n"
        )
        self.assertIn(
            '<span class="profile profile--pm">Product Manager (PM)</span><span class="profile profile--em">Engineering Manager (EM) \u00b7 Definition of Done</span><span class="profile profile--tl">Tech Lead \u00b7 Definition of Done</span>',
            spec,
        )
        self.assertIn(
            '<span class="profile profile--em">Engineering Manager (EM)</span><span class="profile profile--tl">Tech Lead</span><span class="profile profile--dev">Developers (sizing)</span>',
            spec,
        )
        intent = page("# Intent: Demo\n\n## Problem\n\nA problem.\n")
        self.assertIn('<span class="profile profile--pm">Product Manager (PM)</span>', intent)
        plan = page("# Plan: Demo\n\n## Files that change\n\n### F1. A reason\n\n**Why:** S1.\n")
        self.assertIn(
            '<span class="profile profile--em">Engineering Manager (EM)</span><span class="profile profile--tl">Tech Lead</span><span class="profile profile--dev">Developers (sizing)</span>',
            plan,
        )

    def test_an_unknown_section_or_document_has_no_badge(self):
        out = page(
            "# Spec: Demo\n\n## Something else\n\nText.\n\n## Review game\n\n### Must be aware\n- **A1** Fact. Context: c. Check: q. Where: s.\n"
        )
        self.assertNotIn('class="profile ', out)
        self.assertNotIn('class="profile ', page("# Document: Demo\n\n## Problem\n\nText.\n"))

    def test_the_templates_carry_no_profile_line(self):
        for t in TEMPLATES:
            self.assertNotIn("Profile responsibility", t.read_text())


class MermaidDiagrams(unittest.TestCase):
    FLOW = """# Spec: Flow

## 1. Architecture

```mermaid
flowchart LR
  subgraph Ext["External Clients"]
    A["Client\\n(192.168.1.10)"]
  end
  subgraph Core["Core Services"]
    B["Bridge"]
    C["Backend"]
  end
  A -->|HTTPS| B --> C
```
"""

    SEQ = """# Spec: Sequence

## 2. Flow

```mermaid
sequenceDiagram
  autonumber
  actor User
  participant HA as Home Assistant
  participant Bot as PiCrawler
  User->>HA: "Ok Google"
  HA->>Bot: POST /action
  Bot-->>HA: 200 OK
```
"""

    def test_flowchart_renders_inline_svg_with_collapsible_source(self):
        out = page(self.FLOW)
        self.assertIn('<figure class="diagram">', out)
        self.assertIn('<svg role="img" aria-label="Flowchart diagram:', out)
        self.assertIn("External Clients", out)
        self.assertIn("Core Services", out)
        self.assertIn("HTTPS", out)
        self.assertIn('<details class="diagram-src"><summary>Mermaid source</summary>', out)
        self.assertNotIn("cdn.jsdelivr", out)

    def test_sequence_diagram_renders_inline_svg_with_autonumber(self):
        out = page(self.SEQ)
        self.assertIn('<svg role="img" aria-label="Sequence diagram:', out)
        self.assertIn("Home Assistant", out)
        self.assertIn("PiCrawler", out)
        self.assertIn('class="mmd-msg-num"', out)
        self.assertIn("mmd-edge-dashed", out)

    def test_mermaid_escapes_html_and_is_deterministic(self):
        doc = """# Spec: XSS

```mermaid
flowchart TD
  A["<script>alert(1)</script>"] -->|"<img src=x>"| B["OK"]
```
"""
        one = page(doc)
        two = page(doc)
        self.assertEqual(one, two)
        self.assertNotIn("<script>alert(1)</script>", one)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", one)

    def test_unsupported_mermaid_falls_back_to_pre(self):
        doc = """# Spec: Pie

```mermaid
pie title Pets
  "Dogs" : 50
  "Cats" : 50
```
"""
        out = page(doc)
        self.assertIn('<pre class="mermaid">', out)
        self.assertNotIn('<figure class="diagram">', out)
        self.assertIn("Dogs", out)
