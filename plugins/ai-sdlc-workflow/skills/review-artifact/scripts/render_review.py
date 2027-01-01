#!/usr/bin/env python3
"""Render an AI SDLC Markdown document (intent.md, spec.md, plan.md) as one
self-contained HTML review page.

Deterministic: the same input bytes always give the same output bytes (no
clock, no randomness, no network, no external resources). A document the
parser cannot read fails with exit status 2 and the section named on stderr;
no partial page is written.

Usage: render_review.py DOC.md -o PAGE.html [--label TEXT] [--graph GRAPH.json]
"""

import argparse
import hashlib
import html
import json
import os
import re
import sys

ID = re.compile(r"\b(R-[A-Z0-9]+-\d+[a-z]?|[AD]R-\d+|PB\d+|T\d+|[BCDQS]\d+[a-z]?)\b")
DESC = {}  # id -> plain description, filled per render; shown on hover
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LIST = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")
SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
INLINE = re.compile(r"(`[^`]+`)")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


class ParseError(Exception):
    def __init__(self, section, message):
        super().__init__(f"unparseable section '{section}': {message}")


def inline(text):
    """Escape, then format links (their label too), code spans, bold, italic and identifiers."""
    out, pos = [], 0
    for m in LINK.finditer(text):
        out.append(inline_plain(text[pos : m.start()]))
        out.append(link(inline_plain(m[1]), m[2]))
        pos = m.end()
    out.append(inline_plain(text[pos:]))
    return "".join(out)


def id_span(i):
    tip = DESC.get(i)
    return (
        f'<span class="id" tabindex="0" title="{html.escape(tip, quote=True)}">{i}</span>'
        if tip
        else f'<span class="id">{i}</span>'
    )


def inline_plain(text):
    """Code spans are set aside first so bold and italics can wrap them (**a `b` c**)."""
    codes = []

    def stash(m):
        codes.append(f"<code>{html.escape(m[1][1:-1])}</code>")
        return f"\x00{len(codes) - 1}\x00"

    s = re.sub(r"(`[^`]+`)", stash, text)
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    s = ID.sub(lambda m: id_span(m[1]), s)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m[1])], s)


def link(label, url):
    if re.match(r"^(https?://|#|[\w./#-]+$)", url):
        return f'<a href="{url}">{label}</a>'
    return label  # unsafe scheme: keep the text, drop the link


def slug(text, seen):
    base = re.sub(r"[^a-z0-9]+", "-", re.sub(r"<[^>]+>", "", text).lower()).strip("-") or "section"
    n, s = 1, base
    while s in seen:
        n += 1
        s = f"{base}-{n}"
    seen.add(s)
    return s


def parse(text):
    """Blocks: ('h', level, title) | ('p', text) | ('ul', [(indent, ordered, text)]) |
    ('table', head, rows) | ('code', lang, body) | ('quote', text); with section paths."""
    lines = text.replace("\r\n", "\n").split("\n")
    blocks, path, i = [], ["(before the first heading)"], 0
    seen_heading = False
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif m := FENCE.match(line):
            marker, lang, body = m[1], line.strip()[len(m[1]) :].strip(), []
            i += 1
            while i < len(lines) and not re.match(
                rf"^\s{{0,3}}{re.escape(marker[0])}{{{len(marker)},}}\s*$", lines[i]
            ):
                body.append(lines[i])
                i += 1
            if i >= len(lines):
                raise ParseError(" > ".join(path), "code fence is never closed")
            i += 1
            blocks.append(("code", lang, "\n".join(body), " > ".join(path)))
        elif m := HEADING.match(line):
            level = len(m[1])
            parents = path[: level - 1] if seen_heading else []
            path = parents + ["(untitled)"] * (level - 1 - len(parents)) + [m[2]]
            seen_heading = True
            blocks.append(("h", level, m[2], " > ".join(path)))
            i += 1
        elif line.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(lines[i])
                i += 1
            where = " > ".join(path)
            if len(rows) < 2 or not SEP.match(rows[1]):
                raise ParseError(where, "table has no header separator row")
            cells = [
                [c.strip() for c in re.split(r"(?<!\\)\|", r.strip().strip("|"))]
                for r in rows
                if not SEP.match(r)
            ]
            width = len(cells[0])
            for n, row in enumerate(cells[1:], 2):
                if len(row) != width:
                    raise ParseError(
                        where, f"table row {n} has {len(row)} cells, header has {width}"
                    )
            blocks.append(("table", cells[0], cells[1:], where))
        elif LIST.match(line):
            items = []
            while i < len(lines) and lines[i].strip():
                m = LIST.match(lines[i])
                if m:
                    items.append([len(m[1].replace("\t", "    ")) // 2, m[2][0].isdigit(), m[3]])
                elif lines[i].startswith((" ", "\t")) and items:
                    items[-1][2] += " " + lines[i].strip()
                else:
                    break
                i += 1
            blocks.append(("ul", items, " > ".join(path)))
        elif line.lstrip().startswith(">"):
            quote = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                quote.append(lines[i].lstrip()[1:].strip())
                i += 1
            blocks.append(("quote", " ".join(quote), " > ".join(path)))
        else:
            para = []
            while (
                i < len(lines)
                and lines[i].strip()
                and not (
                    FENCE.match(lines[i])
                    or HEADING.match(lines[i])
                    or lines[i].lstrip().startswith(("|", ">"))
                    or LIST.match(lines[i])
                )
            ):
                para.append(lines[i].strip())
                i += 1
            if not seen_heading:
                raise ParseError(path[0], "text before the first heading")
            blocks.append(("p", " ".join(para), " > ".join(path)))
    if not any(b[0] == "h" and b[1] == 1 for b in blocks):
        raise ParseError("(document)", "no level 1 heading (title)")
    return blocks


CSS = r"""  /* Review page layout: single reading column, cards for concerns, collapsible groups. */
  :root {
    --bg: #f6f4ef;
    --surface: #ffffff;
    --fg: #1d2330;
    --muted: #5a6275;
    --line: #d9d5cb;
    --accent: #1f5f7a;
    --warn: #8a4b00;
    --warn-bg: #fbeed9;
    --crit: #8c1d18;
    --crit-bg: #f8e1df;
    --ok: #2d6a3e;
    --ok-bg: #e2f1e5;
    --font-display: "Source Serif 4", Georgia, "Times New Roman", serif;
    --font-body: "Source Sans 3", system-ui, -apple-system, "Segoe UI", sans-serif;
    --font-mono: "JetBrains Mono", ui-monospace, Menlo, Consolas, monospace;
    color-scheme: light;
  }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg: #14171f; --surface: #1c212c; --fg: #e8e6e0; --muted: #a4abbb; --line: #343b4a; --accent: #7cc3dd;
      --warn: #f0c27a; --warn-bg: #3a2c16; --crit: #f2a59f; --crit-bg: #3d1f1d; --ok: #8fd19e; --ok-bg: #1d3424;
      color-scheme: dark;
    }
  }
  :root[data-theme="dark"] {
    --bg: #14171f; --surface: #1c212c; --fg: #e8e6e0; --muted: #a4abbb; --line: #343b4a; --accent: #7cc3dd;
    --warn: #f0c27a; --warn-bg: #3a2c16; --crit: #f2a59f; --crit-bg: #3d1f1d; --ok: #8fd19e; --ok-bg: #1d3424;
    color-scheme: dark;
  }

  body {
    margin: 0; background: var(--bg); color: var(--fg); font-family: var(--font-body); font-size: 16px; line-height: 1.6;
    padding-left: max(16px, env(safe-area-inset-left, 0px));
    padding-right: max(16px, env(safe-area-inset-right, 0px));
  }
  .wrap { max-width: 920px; margin: 0 auto; padding-block: 40px 80px; min-width: 0; }
  h1, h2, h3 { font-family: var(--font-display); text-wrap: balance; line-height: 1.2; margin: 0; }
  h1 { font-size: clamp(2rem, 5vw, 2.75rem); font-weight: 700; }
  h2 { font-size: 1.6rem; font-weight: 600; margin-top: 56px; padding-top: 16px; border-top: 1px solid var(--line); }
  .profiles { display: inline-flex; flex-wrap: wrap; gap: 6px; vertical-align: middle; margin-left: 10px; }
  .profile { --pc: var(--muted); display: inline-block; padding: 2px 10px; border-radius: 999px; font-family: var(--font-body); font-size: 0.72rem; font-weight: 600; letter-spacing: 0.02em; white-space: nowrap; color: color-mix(in srgb, var(--pc) 55%, var(--fg)); background: color-mix(in srgb, var(--pc) 14%, var(--surface)); border: 1px solid color-mix(in srgb, var(--pc) 42%, var(--line)); }
  /* Same colours as the JARVIS workflow badges (`wf__badge--<profile>`), wherever a profile appears. */
  .profile--pm { --pc: #f6d27a; }
  .profile--em { --pc: #7fb2ff; }
  .profile--tl { --pc: #ff8fa3; }
  .profile--dev { --pc: #e3cfc4; }
  h3 { font-size: 1.15rem; font-weight: 600; margin-top: 28px; }
  p, li { max-width: none; }
  p { margin: 12px 0; }
  ul, ol { padding-left: 1.2em; margin: 8px 0; }
  li { margin: 4px 0; }
  a { color: var(--accent); }
  a:focus-visible, summary:focus-visible, button:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
  code, .id { font-family: var(--font-mono); font-size: 0.88em; background: var(--surface); border: 1px solid var(--line); border-radius: 4px; padding: 0 4px; overflow-wrap: anywhere; }
  .eyebrow { font-size: 0.8rem; letter-spacing: 0.08em; text-transform: uppercase; color: var(--muted); font-weight: 600; }
  .lede { font-size: 1.15rem; color: var(--muted); margin-top: 16px; }

  .status { margin-top: 28px; background: var(--warn-bg); color: var(--warn); border-radius: 8px; padding: 16px 18px; border-left: 4px solid var(--warn); }
  .status strong { color: var(--fg); }
  .status pre { margin: 10px 0 0; font-family: var(--font-mono); font-size: 0.85rem; color: var(--fg); white-space: pre-wrap; overflow-wrap: anywhere; }

  .index { display: flex; flex-wrap: wrap; gap: 8px 16px; margin-top: 24px; padding: 0; list-style: none; font-size: 0.95rem; }
  .index a { text-decoration: none; }
  .index a:hover { text-decoration: underline; }

  .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 16px; margin-top: 16px; }
  .panel { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 16px 18px; min-width: 0; }
  .panel h3 { margin-top: 0; font-size: 1.05rem; }

  .table-wrap { overflow-x: auto; margin-top: 12px; border: 1px solid var(--line); border-radius: 8px; }
  table { border-collapse: collapse; width: 100%; font-size: 0.95rem; }
  th, td { text-align: left; vertical-align: top; padding: 10px 12px; border-bottom: 1px solid var(--line); }
  th { font-weight: 600; color: var(--muted); font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.04em; background: var(--surface); }
  td { background: var(--surface); }
  tr:last-child td { border-bottom: 0; }
  td:first-child { white-space: nowrap; font-family: var(--font-mono); font-size: 0.85rem; }
  td.wrap-cell { white-space: normal; font-family: var(--font-body); font-size: 0.95rem; }
  td.dep { font-family: var(--font-mono); font-size: 0.82rem; white-space: normal; }
  td.par { font-family: var(--font-mono); font-size: 0.85rem; text-align: center; }

  .sev { display: inline-block; font-size: 0.78rem; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; border-radius: 999px; padding: 2px 10px; margin-right: 6px; }
  .sev-block { background: var(--crit-bg); color: var(--crit); }
  .sev-warn { background: var(--warn-bg); color: var(--warn); }
  .sev-info { background: var(--ok-bg); color: var(--ok); }

  tr.row-decided td { background: var(--ok-bg); }
  tr.row-partial td { background: var(--warn-bg); }
  tr.row-discuss td { background: color-mix(in srgb, var(--accent) 12%, var(--surface)); }

  .legend { display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 0.88rem; color: var(--muted); margin-top: 8px; }
  .legend span::before { content: ""; display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; border: 1px solid var(--line); }
  .legend .l-partial::before { background: var(--warn-bg); }
  .legend .l-decided::before { background: var(--ok-bg); }
  .legend .l-discuss::before { background: color-mix(in srgb, var(--accent) 12%, var(--surface)); }

  .concern { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 18px 20px; margin-top: 16px; min-width: 0; }
  .concern h3 { margin-top: 0; }
  .concern dl { display: grid; grid-template-columns: max-content 1fr; gap: 6px 14px; margin: 12px 0 0; font-size: 0.95rem; }
  .concern dt { color: var(--muted); font-weight: 600; }
  .concern dd { margin: 0; min-width: 0; }
  @media (max-width: 520px) { .concern dl { grid-template-columns: 1fr; } .concern dd { margin-bottom: 6px; } }

  details { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; margin-top: 12px; min-width: 0; }
  details > summary { cursor: pointer; padding: 14px 18px; font-weight: 600; font-family: var(--font-display); font-size: 1.05rem; }
  details[open] > summary { border-bottom: 1px solid var(--line); }
  details > .body { padding: 6px 18px 14px; min-width: 0; }
  details li { font-size: 0.97rem; }
  details .table-wrap { margin-bottom: 6px; }
  .summary-note { font-family: var(--font-body); font-weight: 400; font-size: 0.9rem; color: var(--muted); margin-left: 6px; }

  pre.tpl { background: var(--bg); border: 1px solid var(--line); border-radius: 6px; padding: 12px 14px; overflow-x: auto; font-family: var(--font-mono); font-size: 0.82rem; line-height: 1.5; white-space: pre-wrap; overflow-wrap: anywhere; margin: 8px 0 0; }
  pre.mermaid { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 12px; overflow-x: auto; font-family: var(--font-mono); font-size: 0.82rem; line-height: 1.5; }
  figure.diagram { margin: 16px 0; padding: 0; }
  .diagram-svg { overflow-x: auto; background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 14px; }
  .diagram-svg svg { display: block; max-width: 100%; height: auto; margin: 0 auto; font-family: var(--font-body); }
  .diagram-src { margin-top: 6px; border-radius: 6px; }
  .diagram-src > summary { padding: 6px 12px; font-family: var(--font-body); font-size: 0.84rem; color: var(--muted); }
  .diagram-src > pre.mermaid { margin: 0; border: 0; border-top: 1px solid var(--line); border-radius: 0 0 6px 6px; }
  .mmd-cluster { fill: color-mix(in srgb, var(--bg) 70%, var(--surface)); stroke: var(--line); stroke-width: 1.25; stroke-dasharray: 4 3; }
  .mmd-cluster-title { fill: var(--muted); font-size: 11px; font-weight: 700; letter-spacing: 0.03em; text-transform: uppercase; }
  .mmd-node { fill: var(--surface); stroke: var(--accent); stroke-width: 1.5; }
  .mmd-label { fill: var(--fg); font-size: 12px; font-weight: 500; }
  .mmd-label-sub { fill: var(--muted); font-size: 10.5px; }
  .mmd-edge { fill: none; stroke: var(--muted); stroke-width: 1.4; }
  .mmd-edge-dashed { stroke-dasharray: 5 4; }
  .mmd-edge-label-bg { fill: var(--surface); stroke: var(--line); stroke-width: 0.75; }
  .mmd-edge-label { fill: var(--muted); font-size: 10.5px; font-family: var(--font-mono); }
  .mmd-lifeline { stroke: var(--line); stroke-width: 1.2; stroke-dasharray: 4 4; }
  .mmd-participant { fill: var(--surface); stroke: var(--accent); stroke-width: 1.5; }
  .mmd-actor { fill: none; stroke: var(--accent); stroke-width: 1.6; }
  .mmd-msg-num-bg { fill: var(--accent); }
  .mmd-msg-num { fill: var(--surface); font-size: 10px; font-weight: 700; font-family: var(--font-mono); }
  .mmd-arrow { fill: var(--muted); }

  .checklist { list-style: none; padding-left: 0; }
  .checklist li { padding-left: 28px; position: relative; margin: 10px 0; }
  .checklist li::before { content: ""; position: absolute; left: 0; top: 6px; width: 14px; height: 14px; border: 2px solid var(--accent); border-radius: 3px; }
  .checklist li.done::before { content: "\2713"; background: var(--accent); color: var(--surface); font-size: 12px; line-height: 14px; text-align: center; font-weight: 700; }

  .graph { overflow-x: auto; margin-top: 12px; background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 12px; }
  .graph svg { display: block; min-width: 0; max-width: 100%; height: auto; margin: 0 auto; font-family: var(--font-mono); font-size: 12px; }
  .graph .edge { stroke: var(--muted); fill: none; stroke-width: 1.5; }
  .graph marker path { fill: var(--muted); }
  .graph .node rect { fill: var(--surface); stroke: var(--line); stroke-width: 1.5; }
  .graph .node text { fill: var(--fg); }
  .graph .st-passed rect { fill: var(--ok-bg); stroke: var(--ok); }
  .graph .st-running rect { fill: var(--warn-bg); stroke: var(--warn); }
  .graph .st-failed rect { fill: var(--crit-bg); stroke: var(--crit); }

  .sev-note { background: color-mix(in srgb, var(--accent) 14%, var(--surface)); color: var(--accent); }
  .concern h3 .id { margin-right: 6px; }
  .field { display: grid; grid-template-columns: 9.5rem 1fr; gap: 4px 14px; margin-top: 12px; font-size: 0.95rem; }
  .fl { color: var(--muted); font-weight: 600; font-size: 0.82rem; text-transform: uppercase; letter-spacing: 0.04em; padding-top: 2px; }
  .fv { min-width: 0; }
  .fv p { margin: 0 0 6px; }
  .fv ul { margin: 0; }
  @media (max-width: 560px) { .field { grid-template-columns: 1fr; } }

  .scope .panel h3 { display: flex; align-items: center; gap: 8px; }
  .scope .mark { display: inline-grid; place-items: center; width: 22px; height: 22px; border-radius: 50%; font-size: 0.8rem; font-weight: 700; }
  .scope-in { border-top: 3px solid var(--ok); } .scope-in .mark { background: var(--ok-bg); color: var(--ok); }
  .scope-out { border-top: 3px solid var(--muted); } .scope-out .mark { background: var(--bg); color: var(--muted); border: 1px solid var(--line); }

  .glossary { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; margin: 12px 0 0; }
  .glossary > div { background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; min-width: 0; }
  .glossary dt { font-weight: 600; } .glossary dd { margin: 2px 0 0; color: var(--muted); font-size: 0.93rem; }

  .timeline { list-style: none; margin: 16px 0 0; padding: 0; position: relative; }
  .timeline::before { content: ""; position: absolute; left: 17px; top: 8px; bottom: 8px; width: 2px; background: var(--line); }
  .timeline li { position: relative; display: flex; gap: 14px; margin: 0 0 14px; max-width: none; }
  .tl-dot { flex: none; z-index: 1; min-width: 36px; height: 36px; box-sizing: border-box; padding: 0 6px; display: grid; place-items: center; border-radius: 18px; background: var(--surface); border: 2px solid var(--accent); color: var(--accent); font-family: var(--font-mono); font-size: 0.8rem; font-weight: 600; }
  .tl-body { flex: 1; min-width: 0; background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; }
  .tl-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
  .tl-body p { margin: 6px 0 0; max-width: none; font-size: 0.95rem; }
  .chip { font-size: 0.78rem; color: var(--muted); border: 1px solid var(--line); border-radius: 999px; padding: 1px 9px; background: var(--bg); }

  .checklist-wrap { margin-top: 8px; }

  :root { --ph0: #1f5f7a; --ph1: #2d6a3e; --ph2: #8a4b00; --ph3: #6b3fa0; --ph4: #8c1d18; --ph5: #3f6b6b; }
  @media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --ph0: #7cc3dd; --ph1: #8fd19e; --ph2: #f0c27a; --ph3: #c3a3f0; --ph4: #f2a59f; --ph5: #8fd1d1; } }
  :root[data-theme="dark"] { --ph0: #7cc3dd; --ph1: #8fd19e; --ph2: #f0c27a; --ph3: #c3a3f0; --ph4: #f2a59f; --ph5: #8fd1d1; }
  .dag { margin-top: 12px; }
  .dag-bar { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 16px; align-items: center; font-size: 0.85rem; }
  .dag-legend { display: flex; flex-wrap: wrap; gap: 4px 14px; }
  .dag-legend span::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; background: currentColor; }
  .dag-clear { font: inherit; font-size: 0.82rem; background: var(--surface); color: var(--accent); border: 1px solid var(--line); border-radius: 6px; padding: 3px 10px; cursor: pointer; }
  .dag .graph { margin-top: 8px; }
  .dag .node { cursor: pointer; outline: none; transition: opacity 0.15s; }
  .dag .node rect { stroke-width: 2; }
  .dag .node:focus-visible rect { stroke-width: 4; }
  .dag .node text { font-size: 11px; } .dag .node .nid { font-weight: 700; font-size: 12px; }
  .dag .node.dim, .dag .edge.dim { opacity: 0.22; }
  .dag .node.sel rect { fill: color-mix(in srgb, currentColor 16%, var(--surface)); stroke-width: 4; }
  .dag .node.up rect, .dag .node.down rect { fill: color-mix(in srgb, currentColor 9%, var(--surface)); }
  .dag .edge.on { stroke: var(--fg); stroke-width: 2.5; }
  .dag .ph0 { color: var(--ph0); } .dag .ph1 { color: var(--ph1); } .dag .ph2 { color: var(--ph2); }
  .dag .ph3 { color: var(--ph3); } .dag .ph4 { color: var(--ph4); } .dag .ph5 { color: var(--ph5); }
  .dag .node rect { stroke: currentColor; }
  .dag .node text { fill: var(--fg); }
  .dag-detail { margin-top: 8px; background: var(--surface); border: 1px solid var(--line); border-radius: 8px; padding: 10px 14px; font-size: 0.93rem; color: var(--muted); min-height: 1.6em; }
  .dag-detail div { color: var(--fg); margin: 2px 0; }

  .id[title], .id[data-tip] { cursor: help; }
  .tip { position: fixed; z-index: 20; max-width: min(380px, calc(100vw - 16px)); background: var(--fg); color: var(--bg); font-size: 0.85rem; line-height: 1.4; padding: 8px 11px; border-radius: 6px; box-shadow: 0 4px 16px rgba(0,0,0,0.25); pointer-events: none; }
  .chip.proposed { color: var(--warn); background: var(--warn-bg); border-color: transparent; font-weight: 600; }
  .chip.uncovered { color: var(--crit); background: var(--crit-bg); border-color: transparent; }
  .kw { font-weight: 700; letter-spacing: 0.02em; } .kw-must { color: var(--accent); } .kw-not { color: var(--crit); } .kw-should { color: var(--warn); } .kw-may { color: var(--muted); }
  .glossary dd + dd { margin-top: 6px; }
  .atlas { font-size: 0.8rem; text-decoration: none; border: 1px solid var(--line); border-radius: 999px; padding: 1px 9px; background: var(--bg); display: inline-block; }
  a.atlas { color: var(--accent); } a.atlas:hover { text-decoration: underline; }
  .atlas.none { color: var(--muted); } .atlas.missing { color: var(--crit); background: var(--crit-bg); border-color: transparent; }
  .tests td.how { font-size: 0.88rem; }
  .phase { background: var(--surface); border: 1px solid var(--line); border-top: 3px solid var(--accent); border-radius: 8px; padding: 14px 18px 16px; margin-top: 16px; min-width: 0; }
  .phase header { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; }
  .phase h3 { margin: 0; font-size: 1.1rem; }
  .phase p { margin: 8px 0 0; max-width: none; }
  .phase-cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 8px 24px; margin-top: 10px; }
  .phase-cols h4 { margin: 8px 0 0; font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }
  .phase .dod { border-left: 2px solid var(--line); padding-left: 18px; min-width: 0; }
  .phase .timeline { margin-top: 10px; }
  .phase .timeline::before { left: 13px; }
  .phase .tl-dot { min-width: 28px; height: 28px; border-radius: 14px; font-size: 0.72rem; }
  .phase header .tl-dot { min-width: 36px; height: 36px; border-radius: 18px; font-size: 0.8rem; }
  @media (max-width: 640px) { .phase .dod { border-left: 0; padding-left: 0; } }

  /* colour, hover and layout refinements */
  :root { --c-blue: #2563a8; --c-blue-bg: #e3edf8; --c-purple: #6b3fa0; --c-purple-bg: #eee6f8; --c-teal: #1f7a6f; --c-teal-bg: #dff1ee; }
  @media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --c-blue: #8db8ee; --c-blue-bg: #1c2b40; --c-purple: #c3a3f0; --c-purple-bg: #2b2140; --c-teal: #7fd1c4; --c-teal-bg: #17332f; } }
  :root[data-theme="dark"] { --c-blue: #8db8ee; --c-blue-bg: #1c2b40; --c-purple: #c3a3f0; --c-purple-bg: #2b2140; --c-teal: #7fd1c4; --c-teal-bg: #17332f; }
  h2 { position: relative; border-top: 0; padding: 0 0 0 16px; margin-top: 52px; }
  h2::before { content: ""; position: absolute; left: 0; top: 0.12em; bottom: 0.12em; width: 5px; border-radius: 3px; background: var(--accent); }
  h2:nth-of-type(6n+2)::before { background: var(--ph1); } h2:nth-of-type(6n+3)::before { background: var(--ph2); } h2:nth-of-type(6n+4)::before { background: var(--ph3); }
  h2:nth-of-type(6n+5)::before { background: var(--ph4); } h2:nth-of-type(6n+6)::before { background: var(--ph5); }
  th { background: color-mix(in srgb, var(--accent) 10%, var(--surface)); color: var(--accent); }
  tbody tr { transition: background 0.12s; } tbody tr:hover td { background: color-mix(in srgb, var(--accent) 8%, var(--surface)); }
  .id { transition: background 0.12s, color 0.12s; }
  .id:hover, .id:focus-visible { background: var(--accent); color: var(--surface); border-color: var(--accent); outline: none; }
  details { transition: border-color 0.15s, box-shadow 0.15s; } details:hover { border-color: color-mix(in srgb, var(--accent) 45%, var(--line)); }
  details > summary { transition: background 0.12s; border-radius: 8px; } details > summary:hover { background: color-mix(in srgb, var(--accent) 7%, var(--surface)); }
  details > summary::marker { color: var(--accent); }
  .chip { transition: background 0.12s; }
  .chip.c-owner { color: var(--c-blue); background: var(--c-blue-bg); border-color: transparent; }
  .chip.c-dep { color: var(--warn); background: var(--warn-bg); border-color: transparent; }
  .chip.c-blocks { color: var(--crit); background: var(--crit-bg); border-color: transparent; }
  .chip.c-test { color: var(--c-teal); background: var(--c-teal-bg); border-color: transparent; }
  .chip.proposed { color: var(--warn); background: var(--warn-bg); border-color: transparent; font-weight: 600; }
  .chip.uncovered { color: var(--crit); background: var(--crit-bg); border-color: transparent; font-weight: 600; }

  .concern { transition: box-shadow 0.15s, transform 0.15s, border-color 0.15s; }
  .concern:hover { box-shadow: 0 6px 20px rgba(20, 30, 50, 0.10); border-color: color-mix(in srgb, var(--accent) 40%, var(--line)); }
  .concern.decision { border-left: 5px solid var(--accent); padding: 16px 20px 12px; }
  .concern.k-warn { border-left-color: var(--ph2); } .concern.k-block { border-left-color: var(--crit); } .concern.k-note { border-left-color: var(--accent); } .concern.k-info { border-left-color: var(--ok); }
  .concern.decision > p { color: var(--muted); font-size: 0.93rem; margin: 8px 0 4px; }
  .field { grid-template-columns: 6.5rem 1fr; gap: 2px 16px; margin-top: 0; padding: 9px 0; border-top: 1px dashed var(--line); }
  .concern.decision > h3 + .field, .concern.decision > p + .field { margin-top: 8px; }
  .fl { display: flex; align-items: baseline; gap: 6px; }
  .fl::before { content: ""; flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--muted); transform: translateY(-1px); }
  .f-decision .fl { color: var(--accent); } .f-decision .fl::before { background: var(--accent); }
  .f-because .fl { color: var(--c-purple); } .f-because .fl::before { background: var(--c-purple); }
  .f-reuses .fl { color: var(--c-teal); } .f-reuses .fl::before { background: var(--c-teal); }
  .f-needs .fl { color: var(--warn); } .f-needs .fl::before { background: var(--warn); }
  .f-cannot-satisfy .fl { color: var(--crit); } .f-cannot-satisfy .fl::before { background: var(--crit); }
  .f-options .fl { color: var(--c-blue); } .f-options .fl::before { background: var(--c-blue); }
  .f-decision .fv { font-size: 1rem; }
  .f-because .fv, .f-reuses .fv { font-size: 0.93rem; }

  .reqs { list-style: none; margin: 6px 0 0; padding: 0; }
  .reqs li { position: relative; padding: 8px 10px 8px 26px; margin: 0; max-width: none; border-radius: 6px; transition: background 0.12s; }
  .reqs li:hover { background: color-mix(in srgb, var(--accent) 7%, var(--surface)); }
  .reqs li::before { content: ""; position: absolute; left: 9px; top: 1.1em; width: 8px; height: 8px; border-radius: 50%; background: var(--accent); }
  .reqs li.r-not::before { background: var(--crit); } .reqs li.r-should::before { background: var(--ph2); } .reqs li.r-may::before { background: var(--muted); }
  .reqs .id { margin-right: 4px; }
  .reqs .req.lead { font-weight: 600; }
  .reqs li.group { padding-bottom: 6px; }
  .rules { list-style: none; margin: 6px 0 2px; padding: 0 0 0 4px; border-left: 2px solid color-mix(in srgb, var(--accent) 25%, var(--line)); }
  .rules li { position: relative; padding: 3px 8px 3px 20px; margin: 0; max-width: none; font-size: 0.96rem; border-radius: 4px; }
  .rules li:hover { background: color-mix(in srgb, var(--accent) 6%, var(--surface)); }
  .rules li::before { content: ""; position: absolute; left: 6px; top: 0.85em; width: 5px; height: 5px; border-radius: 50%; background: var(--muted); }
  .reqs li.r-not > .rules li::before { background: var(--crit); } .reqs li.r-should > .rules li::before { background: var(--ph2); }
  .reqs .req { overflow-wrap: anywhere; }
  .req-meta { display: inline-flex; flex-wrap: wrap; gap: 4px 6px; margin-left: 8px; vertical-align: 1px; }
  .req-meta .chip { font-size: 0.72rem; padding: 0 8px; }
  .kw { font-weight: 700; letter-spacing: 0.02em; } .kw-must { color: var(--accent); } .kw-not { color: var(--crit); } .kw-should { color: var(--ph2); } .kw-may { color: var(--muted); }

  .glossary > div { transition: box-shadow 0.15s, border-color 0.15s; border-top: 3px solid var(--ph0); }
  .glossary > div:hover { box-shadow: 0 4px 14px rgba(20, 30, 50, 0.09); }
  .glossary > div:nth-child(6n+2) { border-top-color: var(--ph1); } .glossary > div:nth-child(6n+3) { border-top-color: var(--ph2); } .glossary > div:nth-child(6n+4) { border-top-color: var(--ph3); }
  .glossary > div:nth-child(6n+5) { border-top-color: var(--ph4); } .glossary > div:nth-child(6n+6) { border-top-color: var(--ph5); }
  a.atlas { color: var(--c-blue); background: var(--c-blue-bg); border-color: transparent; } a.atlas:hover { text-decoration: underline; }
  .panel { transition: box-shadow 0.15s; } .panel:hover { box-shadow: 0 4px 14px rgba(20, 30, 50, 0.08); }
  .checklist li.done::before { background: var(--ok); border-color: var(--ok); } .checklist li::before { border-color: var(--c-blue); }

  .phase { --pc: var(--ph0); border-top: 0; border-left: 5px solid var(--pc); background: color-mix(in srgb, var(--pc) 4%, var(--surface)); transition: box-shadow 0.15s; padding: 16px 20px 18px; }
  .phase:hover { box-shadow: 0 6px 20px rgba(20, 30, 50, 0.10); }
  .phase.ph1 { --pc: var(--ph1); } .phase.ph2 { --pc: var(--ph2); } .phase.ph3 { --pc: var(--ph3); } .phase.ph4 { --pc: var(--ph4); } .phase.ph5 { --pc: var(--ph5); }
  .phase header .tl-dot { border-color: var(--pc); color: var(--pc); background: color-mix(in srgb, var(--pc) 12%, var(--surface)); }
  .phase h3 { color: var(--fg); }
  .phase-cols { grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr); gap: 8px 28px; }
  .phase-cols h4 { color: var(--pc); display: flex; align-items: center; gap: 8px; }
  .phase-cols h4::after { content: ""; flex: 1; height: 1px; background: color-mix(in srgb, var(--pc) 30%, var(--line)); }
  .phase .dod { border-left: 0; padding-left: 0; }
  .phase .timeline::before { background: color-mix(in srgb, var(--pc) 35%, var(--line)); }
  .phase .tl-dot { border-color: var(--pc); color: var(--pc); background: var(--surface); }
  .phase .tl-body { background: var(--surface); border-color: transparent; border-left: 3px solid color-mix(in srgb, var(--pc) 45%, var(--line)); border-radius: 4px 8px 8px 4px; padding: 8px 12px; transition: box-shadow 0.12s, border-left-color 0.12s; }
  .phase .tl-body:hover { box-shadow: 0 3px 10px rgba(20, 30, 50, 0.09); border-left-color: var(--pc); }
  .phase .tl-body p { font-size: 0.92rem; color: var(--muted); }
  .phase .checklist li::before { border-color: var(--pc); } .phase .checklist li.done::before { background: var(--pc); }
  @media (max-width: 760px) { .phase-cols { grid-template-columns: 1fr; } }

  footer { margin-top: 64px; color: var(--muted); font-size: 0.9rem; border-top: 1px solid var(--line); padding-top: 16px; }

  @media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }

  /* Files that change: one card per reason, a coloured action per file. Proof: one coloured card per facet. */
  :root { --a-create: var(--c-teal); --a-update: var(--c-blue); --a-rename: var(--c-purple); --a-delete: var(--crit); }
  .fchange, .proof { background: var(--surface); border: 1px solid var(--line); border-left: 5px solid var(--accent); border-radius: 8px; padding: 12px 16px 6px; margin: 14px 0; }
  .fchange header, .proof header { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
  .fchange h3, .proof h3 { margin: 0; font-size: 1.05rem; flex: 1 1 14rem; }
  .fid { font-family: var(--font-mono); font-size: 0.8rem; font-weight: 700; color: var(--accent); background: color-mix(in srgb, var(--accent) 12%, var(--surface)); border-radius: 6px; padding: 2px 8px; }
  .fcount { font-size: 0.78rem; color: var(--muted); }
  .fchips { margin: 8px 0 2px; display: flex; flex-wrap: wrap; gap: 6px; }
  .act { display: inline-block; font-size: 0.74rem; font-weight: 700; letter-spacing: 0.03em; text-transform: uppercase; border-radius: 999px; padding: 1px 9px; color: var(--a); background: color-mix(in srgb, var(--a) 14%, var(--surface)); border: 1px solid color-mix(in srgb, var(--a) 40%, var(--surface)); }
  .act-create { --a: var(--a-create); } .act-update { --a: var(--a-update); } .act-rename { --a: var(--a-rename); } .act-delete { --a: var(--a-delete); }
  table.files td.file { min-width: 14rem; } table.files td:nth-child(2) { white-space: nowrap; }
  .fchange tbody tr:hover td, .proof tbody tr:hover td { background: color-mix(in srgb, var(--accent) 6%, var(--surface)); }
  .proof.pf-accept { border-left-color: var(--c-blue); } .proof.pf-tests { border-left-color: var(--c-teal); } .proof.pf-keep { border-left-color: var(--c-purple); }
  .proof.pf-rollout { border-left-color: var(--warn); } .proof.pf-done { border-left-color: var(--ok); }
  .proof.pf-accept h3 { color: var(--c-blue); } .proof.pf-tests h3 { color: var(--c-teal); } .proof.pf-keep h3 { color: var(--c-purple); } .proof.pf-rollout h3 { color: var(--warn); } .proof.pf-done h3 { color: var(--ok); }
  .proof .table-wrap, .fchange .table-wrap { margin: 10px 0; }
  ul.pdone { list-style: none; padding: 0; margin: 10px 0; }
  .pd { display: flex; gap: 12px; align-items: baseline; padding: 6px 4px; border-top: 1px solid var(--line); max-width: none; }
  .pd:first-child { border-top: 0; }
  .pd .tl-dot { flex: none; min-width: 34px; text-align: center; font-family: var(--font-mono); font-size: 0.8rem; font-weight: 700; border-radius: 999px; padding: 2px 8px; color: var(--pc); background: color-mix(in srgb, var(--pc) 14%, var(--surface)); }
  .pd.ph0 { --pc: var(--ph0); } .pd.ph1 { --pc: var(--ph1); } .pd.ph2 { --pc: var(--ph2); } .pd.ph3 { --pc: var(--ph3); } .pd.ph4 { --pc: var(--ph4); } .pd.ph5 { --pc: var(--ph5); }

  /* Order of work: the selected item's panel sits to the right of the graph, which may use more than the reading column. */
  .dag-main { display: grid; grid-template-columns: minmax(0, 1fr) 17rem; gap: 12px; align-items: start; }
  .dag-main .dag-detail { position: sticky; top: 12px; margin-top: 8px; }
  @media (min-width: 1000px) { .dag { position: relative; left: 50%; transform: translateX(-50%); width: min(1180px, calc(100vw - 32px)); } }
  @media (max-width: 760px) { .dag-main { grid-template-columns: 1fr; } .dag-main .dag-detail { position: static; } }
  /* Collapsible cards: decisions of a plan and the files of a reason start closed. */
  details.fold { border: 0; margin: 0; background: none; border-radius: 0; }
  details.fold > summary { padding: 0; font-family: var(--font-body); font-size: inherit; display: block; cursor: pointer; border-bottom: 0; }
  details.fold > summary:hover { background: none; }
  details.fold > summary { position: relative; padding-left: 1.15rem; list-style: none; }
  details.fold > summary::-webkit-details-marker { display: none; }
  details.fold > summary::before { content: "\25B8"; position: absolute; left: 0; top: 0.05em; color: var(--accent); font-size: 1rem; line-height: 1.5; }
  details.fold[open] > summary::before { content: "\25BE"; }
  .dag-detail { overflow-wrap: anywhere; }
  details.fold > summary h3, details.fold > summary header { display: inline-flex; margin: 0; }
  details.fold > summary header { display: flex; }
  details.fold[open] > summary { margin-bottom: 8px; }
  details.fold > summary .peek { display: block; margin: 4px 0 6px; color: var(--muted); font-weight: 400; font-size: 0.9rem; }
  details.fold[open] > summary .peek { display: none; }
  .concern.decision:has(details.fold:not([open])) { padding-bottom: 10px; }
"""

FONTS = (
    "https://fonts.googleapis.com/css2?family=Source+Serif+4:opsz,wght@8..60,400;8..60,600;8..60,700"
    "&family=Source+Sans+3:wght@400;600&family=JetBrains+Mono:wght@400;500&family=Fredoka:wght@500;600;700&display=swap"
)
KINDS = {"Intent": "Intent", "Spec": "Spec", "Plan": "Plan"}
PROFILE_NAMES = {  # profile key -> badge label, and its colour class (`profile--<key>`)
    "pm": "Product Manager (PM)",
    "em": "Engineering Manager (EM)",
    "tl": "Tech Lead",
    "dev": "Developers (sizing)",
}
PROFILES = {  # document kind -> h2 title (without its number) -> [(profile key, optional note)]
    "Intent": {  # the intent is reviewed by the Product Manager only
        "Problem": [("pm", "")],
        "Proposed outcome": [("pm", "")],
        "Affected users and systems": [("pm", "")],
        "Constraints": [("pm", "")],
        "Open questions": [("pm", "")],
    },
    "Spec": {
        "Context": [("pm", ""), ("em", ""), ("tl", "")],
        "How this spec was produced": [("em", ""), ("tl", "")],
        "Glossary": [("pm", "")],
        "Problems to solve": [("pm", ""), ("em", ""), ("tl", "")],
        "Scope": [("pm", ""), ("em", ""), ("tl", "")],
        "Specification constraints": [("em", ""), ("tl", "")],
        "Design": [("em", ""), ("tl", ""), ("dev", "")],
        "Test plan": [("em", ""), ("tl", "")],
        "Acceptance criteria": [
            ("pm", ""),
            ("em", "Definition of Done"),
            ("tl", "Definition of Done"),
        ],
        "Rollout": [("em", ""), ("tl", ""), ("dev", "")],
        "Open questions": [("em", ""), ("tl", ""), ("pm", "")],
    },
    "Plan": {
        "Decisions and technical specification": [("em", ""), ("tl", "")],
        "Files that change": [("em", ""), ("tl", ""), ("dev", "")],
        "Order of work": [("em", ""), ("tl", ""), ("dev", "")],
        "Risks": [("em", ""), ("tl", "")],
        "Proof": [("em", ""), ("tl", "")],
    },
}


def profile_badges(kind, title):
    """One coloured badge per profile responsible for a section; the page shows them, the Markdown does not carry them."""
    rows = PROFILES.get(kind, {}).get(re.sub(r"^\d+\.\s*", "", title).strip(), [])
    out = []
    for key, note in rows:
        label = PROFILE_NAMES[key] + (f" \u00b7 {note}" if note else "")
        out.append(f'<span class="profile profile--{key}">{html.escape(label, quote=False)}</span>')
    return "".join(out)


GROUPED_H2 = re.compile(
    r"^(\d+\.\s*)?(Requirements|Specification constraints|Order of work)\b", re.I
)  # their h3 groups collapse
CONCERN_H3 = re.compile(r"^C\d+\.")
DECISION_H = re.compile(
    r"^[SBD]\d+[a-z]?\."
)  # a design decision (S), a build point (B) or a plan decision (D)
SCOPE_H = re.compile(r"^(In|Out of) scope", re.I)
CONTEXTS = (  # h2 title -> how its lists are drawn
    ("rollout", re.compile(r"^(\d+\.\s*)?Rollout\b", re.I)),
    ("acceptance", re.compile(r"^(\d+\.\s*)?Acceptance criteria\b", re.I)),
    ("questions", re.compile(r"^(\d+\.\s*)?Open questions\b", re.I)),
    ("glossary", re.compile(r"^(\d+\.\s*)?Glossary\b", re.I)),
    ("scope", re.compile(r"^(\d+\.\s*)?Scope\b", re.I)),
    ("order", re.compile(r"^(\d+\.\s*)?Order of work\b", re.I)),
    ("problems", re.compile(r"^(\d+\.\s*)?Problems\b", re.I)),
    ("design", re.compile(r"^(\d+\.\s*)?Design\b", re.I)),
    ("tests", re.compile(r"^(\d+\.\s*)?Test plan\b", re.I)),
    ("constraints", re.compile(r"^(\d+\.\s*)?Specification constraints\b", re.I)),
    ("files", re.compile(r"^(\d+\.\s*)?Files that change\b", re.I)),
    ("proof", re.compile(r"^(\d+\.\s*)?Proof\b", re.I)),
    ("game", re.compile(r"^(\d+\.\s*)?Review game\b", re.I)),
)
LABEL = re.compile(r"\*\*([^*]+?):\*\*")
SEVERITY = (
    (re.compile(r"block|contradiction|cannot|riskiest", re.I), "sev-block"),
    (re.compile(r"^decision$", re.I), "sev-note"),
    (
        re.compile(r"(?<![A-Za-z])(?<!not )(decided|accepted)|scope|covered|not chosen", re.I),
        "sev-info",
    ),
)
ROW = (
    (re.compile(r"^[^:]{1,40}:\s*approved\b", re.I), "row-decided"),
    (re.compile(r"^\W*(decided|approved|accepted|confirmed)\b", re.I), "row-decided"),
    (re.compile(r"^\W*(partly|partial)\b", re.I), "row-partial"),
    (re.compile(r"^\W*(open|discuss|needs)\b", re.I), "row-discuss"),
)
DONE = re.compile(r"^\[( |x|X)\]\s+")


def plain(text):
    return re.sub(r"[`*_]", "", text)


def severity(kind):
    return next((c for rx, c in SEVERITY if rx.search(kind)), "sev-warn")


def table_html(head, rows, plain_first=False):
    cls = [
        "dep"
        if re.search(r"waits for|depends on|after", h, re.I)
        else "par"
        if h.strip() in ("\u2016", "||")
        else "wrap-cell"
        for h in head
    ]
    out = [
        '<div class="table-wrap"><table><thead><tr>'
        + "".join(f"<th>{inline(h)}</th>" for h in head)
        + "</tr></thead><tbody>"
    ]
    for r in rows:
        rc = next((c for cell in r for rx, c in ROW if rx.match(plain(cell))), "")
        out.append(f'<tr class="{rc}">' if rc else "<tr>")
        for n, cell in enumerate(r):
            out.append(
                f"<td>{inline(cell)}</td>"
                if n == 0 and not plain_first
                else f'<td class="wrap-cell">{inline(cell)}</td>'
                if n == 0
                else f'<td class="{cls[n]}">{inline(cell)}</td>'
            )
        out.append("</tr>")
    out.append("</tbody></table></div>")
    return "".join(out)


def list_html(items, ctx=None):
    drawn = {
        "rollout": timeline_html,
        "acceptance": acceptance_html,
        "questions": questions_html,
        "glossary": glossary_html,
        "problems": problems_html,
        "tests": tests_html,
        "constraints": constraints_html,
    }.get(ctx, lambda _: None)(items)
    if drawn:
        return drawn
    if items and all(DONE.match(t) for _, _, t in items):
        return (
            '<ul class="checklist">'
            + "".join(
                f'<li class="{"done" if DONE.match(t)[1] in "xX" else ""}">{inline(DONE.sub("", t))}</li>'.replace(
                    ' class=""', ""
                )
                for _, _, t in items
            )
            + "</ul>"
        )
    out, tags = [], []
    for indent, ordered, t in items:
        tag = "ol" if ordered else "ul"
        while len(tags) > indent + 1 or (len(tags) == indent + 1 and tags[-1] != tag):
            out.append(f"</{tags.pop()}>")
        while len(tags) < indent + 1:
            tags.append(tag)
            out.append(f"<{tag}>")
        out.append(f"<li>{inline(t)}</li>")
    while tags:
        out.append(f"</{tags.pop()}>")
    return "".join(out)


_MMD_HEADER_FLOW = re.compile(r"^(?:flowchart|graph)\s+(LR|RL|TD|TB|BT)\s*$", re.I)
_MMD_SUBGRAPH = re.compile(r'^subgraph\s+([A-Za-z0-9_.-]+)(?:\s*\[\s*"?([^"\]]*?)"?\s*\])?\s*$')
_MMD_NODE_SHAPES = (
    # (pattern, shape_name)
    (re.compile(r'^([A-Za-z0-9_.-]+)\s*\[\(\s*"?([^")]*?)"?\s*\)\]$'), "rect"),
    (re.compile(r'^([A-Za-z0-9_.-]+)\s*\(\(\s*"?([^")]*?)"?\s*\)\)$'), "circle"),
    (re.compile(r'^([A-Za-z0-9_.-]+)\s*\[\s*"([^"]*)"\s*\]$'), "rect"),
    (re.compile(r"^([A-Za-z0-9_.-]+)\s*\[\s*([^\]]+)\s*\]$"), "rect"),
    (re.compile(r'^([A-Za-z0-9_.-]+)\s*\(\s*"([^"]*)"\s*\)$'), "round"),
    (re.compile(r"^([A-Za-z0-9_.-]+)\s*\(\s*([^)]+)\s*\)$"), "round"),
    (re.compile(r'^([A-Za-z0-9_.-]+)\s*\{\s*"([^"]*)"\s*\}$'), "diamond"),
    (re.compile(r"^([A-Za-z0-9_.-]+)\s*\{\s*([^}]+)\s*\}$"), "diamond"),
    (re.compile(r"^([A-Za-z0-9_.-]+)$"), "rect"),
)
_MMD_EDGE_OP = re.compile(
    r"(<-->|<==>|<\.-\.>|<-.->|-->|==>|-\.->|--->|->|---)"
    r"(?:\s*\|([^|]*)\|)?"
)
_MMD_PARTICIPANT = re.compile(
    r"^(actor|participant)\s+([A-Za-z0-9_.-]+)(?:\s+as\s+(.+))?\s*$", re.I
)
_MMD_MSG = re.compile(
    r"^([A-Za-z0-9_.-]+)\s*(-->>|->>|-->|->|--x|-x)\s*([A-Za-z0-9_.-]+)\s*:\s*(.*)$"
)
_MMD_BR = re.compile(r"(?:\\n|<br\s*/?>)", re.I)


def _mmd_lines(label):
    parts = [p.strip() for p in _MMD_BR.split(label.strip())]
    return [p for p in parts if p] or [label.strip()]


def _mmd_text_width(text, px_per_char=6.6):
    return len(text) * px_per_char


def _mmd_parse_node(token):
    token = token.strip()
    if not token:
        return None
    for pat, shape in _MMD_NODE_SHAPES:
        m = pat.match(token)
        if m:
            nid = m.group(1)
            label = m.group(2) if m.lastindex and m.lastindex >= 2 else nid
            return nid, label.strip(), shape
    return None


def _mmd_split_chain(line):
    """Split a flowchart line like 'A -->|lbl| B --> C' into (nodes, edges)."""
    parts = []
    edges = []
    pos = 0
    for m in _MMD_EDGE_OP.finditer(line):
        # Avoid matching arrows inside quoted labels
        prefix = line[: m.start()]
        if prefix.count('"') % 2 == 1:
            continue
        left = line[pos : m.start()].strip()
        if not left:
            continue
        parts.append(left)
        op = m.group(1)
        label = (m.group(2) or "").strip()
        if len(label) >= 2 and label[0] == '"' and label[-1] == '"':
            label = label[1:-1].strip()
        edges.append((op, label))
        pos = m.end()
    if not edges:
        return None
    tail = line[pos:].strip()
    if not tail:
        return None
    parts.append(tail)
    return parts, edges


def _mmd_svg_escape(text):
    return html.escape(text, quote=True)


def _render_mermaid_flowchart(direction, body_lines, uid):
    """Pure-stdlib deterministic SVG renderer for Mermaid flowchart/graph blocks."""
    direction = direction.upper()
    if direction == "TB":
        direction = "TD"
    horizontal = direction in ("LR", "RL")

    nodes = {}  # id -> {"id", "label", "shape", "cluster"}
    node_order = []
    clusters = {}  # cid -> {"id", "title", "members": []}
    cluster_order = []
    edges = []  # (src, dst, op, label)
    current_cluster = None

    def ensure_node(nid, label=None, shape=None, in_cluster=True):
        if nid not in nodes:
            nodes[nid] = {
                "id": nid,
                "label": label if label is not None else nid,
                "shape": shape or "rect",
                "cluster": current_cluster if in_cluster else None,
            }
            node_order.append(nid)
            if in_cluster and current_cluster is not None:
                clusters[current_cluster]["members"].append(nid)
        else:
            if label is not None and nodes[nid]["label"] == nid:
                nodes[nid]["label"] = label
            if shape is not None:
                nodes[nid]["shape"] = shape
            if in_cluster and current_cluster is not None and nodes[nid]["cluster"] is None:
                nodes[nid]["cluster"] = current_cluster
                clusters[current_cluster]["members"].append(nid)

    for raw in body_lines:
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if line.lower() == "end":
            current_cluster = None
            continue
        if m := _MMD_SUBGRAPH.match(line):
            cid = m.group(1)
            title = (m.group(2) or cid).strip()
            if cid not in clusters:
                clusters[cid] = {"id": cid, "title": title, "members": []}
                cluster_order.append(cid)
            current_cluster = cid
            continue
        chain = _mmd_split_chain(line)
        if chain is not None:
            part_tokens, edge_ops = chain
            parsed_ids = []
            for tok in part_tokens:
                parsed = _mmd_parse_node(tok)
                if parsed is None:
                    return None
                nid, lbl, shp = parsed
                ensure_node(nid, lbl, shp, in_cluster=current_cluster is not None)
                parsed_ids.append(nid)
            for idx, (op, elbl) in enumerate(edge_ops):
                edges.append((parsed_ids[idx], parsed_ids[idx + 1], op, elbl))
            continue
        # Standalone node declaration
        parsed = _mmd_parse_node(line)
        if parsed is not None:
            nid, lbl, shp = parsed
            ensure_node(nid, lbl, shp, in_cluster=current_cluster is not None)
            continue
        # Ignore harmless styling directives if present
        if line.startswith(("classDef ", "class ", "style ", "linkStyle ")):
            continue
        return None

    if not node_order:
        return None

    # Measure node boxes
    node_size = {}
    for nid in node_order:
        lines = _mmd_lines(nodes[nid]["label"])
        max_w = max(_mmd_text_width(ln, 6.8 if i == 0 else 6.1) for i, ln in enumerate(lines))
        w = max(124, min(280, int(max_w) + 28))
        h = max(44, 18 + len(lines) * 16)
        if nodes[nid]["shape"] == "diamond":
            w = max(w, 120)
            h = max(h, 64)
        node_size[nid] = (w, h)

    # Topological rank (longest path from roots, cycle-safe)
    indeg = dict.fromkeys(node_order, 0)
    adj = {nid: [] for nid in node_order}
    for src, dst, _, _ in edges:
        if src != dst and dst not in adj[src]:
            adj[src].append(dst)
            indeg[dst] += 1

    rank = dict.fromkeys(node_order, 0)
    # Deterministic Kahn pass + bounded relaxation for DAG order
    queue = [nid for nid in node_order if indeg[nid] == 0]
    visited = set()
    while queue:
        u = queue.pop(0)
        visited.add(u)
        for v in adj[u]:
            if rank[v] < rank[u] + 1:
                rank[v] = rank[u] + 1
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)

    pos = {}  # nid -> (x, y)
    cluster_boxes = []  # (cid, title, x, y, w, h)
    margin = 28
    node_gap_y = 32
    node_gap_x = 38
    cluster_pad_x = 24
    cluster_pad_top = 40
    cluster_pad_bottom = 24

    def _edge_label_w(lbl):
        return max(32, int(_mmd_text_width(lbl, 6.2)) + 14) if lbl else 0

    def _local_layers(members):
        mem_set = set(members)
        l_indeg = dict.fromkeys(members, 0)
        l_adj = {m: [] for m in members}
        for s, d, _, _ in edges:
            if s in mem_set and d in mem_set and s != d and d not in l_adj[s]:
                l_adj[s].append(d)
                l_indeg[d] += 1
        l_rank = dict.fromkeys(members, 0)
        q = [m for m in members if l_indeg[m] == 0]
        while q:
            u = q.pop(0)
            for v in l_adj[u]:
                if l_rank[v] < l_rank[u] + 1:
                    l_rank[v] = l_rank[u] + 1
                l_indeg[v] -= 1
                if l_indeg[v] == 0:
                    q.append(v)
        max_lr = max(l_rank.values(), default=0)
        layers_out = [[] for _ in range(max_lr + 1)]
        for m in members:
            layers_out[l_rank[m]].append(m)
        if direction in ("RL", "BT"):
            layers_out.reverse()
        return [ly for ly in layers_out if ly]

    def _max_label_between(src_set, dst_set):
        best = 0
        for s, d, _, lbl in edges:
            if not lbl:
                continue
            if (s in src_set and d in dst_set) or (d in src_set and s in dst_set):
                best = max(best, _edge_label_w(lbl))
        return best

    if cluster_order:
        # Order clusters deterministically by average rank of members, then declaration order
        def cluster_key(cid):
            mem = clusters[cid]["members"]
            if not mem:
                return (0.0, cluster_order.index(cid))
            return (sum(rank[m] for m in mem) / len(mem), cluster_order.index(cid))

        ordered_cids = sorted(cluster_order, key=cluster_key)
        unclustered = [n for n in node_order if nodes[n]["cluster"] is None]
        groups = [
            (cid, clusters[cid]["title"], clusters[cid]["members"])
            for cid in ordered_cids
            if clusters[cid]["members"]
        ]
        if unclustered:
            groups.append(("__ungrouped__", "", unclustered))
        if direction in ("RL", "BT"):
            groups.reverse()

        # Precompute inter-cluster gaps based on widest crossing edge label
        cross_gaps = []
        for gi in range(len(groups) - 1):
            w_lbl = _max_label_between(set(groups[gi][2]), set(groups[gi + 1][2]))
            cross_gaps.append(max(92, w_lbl + 44) if w_lbl else 76)

        if horizontal:
            cur_x = margin
            max_h = 0
            temp_boxes = []
            for gi, (cid, title, members) in enumerate(groups):
                sub_layers = _local_layers(members)
                inner_gaps = []
                for li in range(len(sub_layers) - 1):
                    w_lbl = _max_label_between(set(sub_layers[li]), set(sub_layers[li + 1]))
                    inner_gaps.append(max(76, w_lbl + 36) if w_lbl else 48)
                col_widths = [max(node_size[m][0] for m in ly) for ly in sub_layers]
                col_heights = [
                    sum(node_size[m][1] for m in ly) + node_gap_y * max(0, len(ly) - 1)
                    for ly in sub_layers
                ]
                inner_w = sum(col_widths) + sum(inner_gaps)
                if title:
                    inner_w = max(inner_w, int(_mmd_text_width(title, 6.8)) + 20)
                inner_h = max(col_heights, default=0)
                box_w = inner_w + cluster_pad_x * 2
                box_h = inner_h + cluster_pad_top + cluster_pad_bottom
                lx = cur_x + cluster_pad_x + (inner_w - (sum(col_widths) + sum(inner_gaps))) / 2
                for li, ly in enumerate(sub_layers):
                    cw_i = col_widths[li]
                    ch_i = col_heights[li]
                    cur_y = margin + cluster_pad_top + (inner_h - ch_i) / 2
                    for m in ly:
                        nw, nh = node_size[m]
                        pos[m] = (lx + (cw_i - nw) / 2, cur_y)
                        cur_y += nh + node_gap_y
                    lx += cw_i + (inner_gaps[li] if li < len(inner_gaps) else 0)
                temp_boxes.append((cid, title, members, cur_x, margin, box_w, box_h))
                max_h = max(max_h, box_h)
                cur_x += box_w + (cross_gaps[gi] if gi < len(cross_gaps) else 0)
            width = cur_x + margin
            height = max_h + margin * 2
            # Vertically center shorter clusters
            for cid, title, members, cx, cy, cw, ch in temp_boxes:
                shift_y = (max_h - ch) / 2
                for m in members:
                    mx, my = pos[m]
                    pos[m] = (mx, my + shift_y)
                if title:
                    cluster_boxes.append((cid, title, cx, cy + shift_y, cw, ch))
        else:
            cur_y = margin
            max_w = 0
            temp_boxes = []
            for gi, (cid, title, members) in enumerate(groups):
                sub_layers = _local_layers(members)
                row_widths = [
                    sum(node_size[m][0] for m in ly) + node_gap_x * max(0, len(ly) - 1)
                    for ly in sub_layers
                ]
                row_heights = [max(node_size[m][1] for m in ly) for ly in sub_layers]
                inner_gaps = []
                for li in range(len(sub_layers) - 1):
                    w_lbl = _max_label_between(set(sub_layers[li]), set(sub_layers[li + 1]))
                    inner_gaps.append(52 if w_lbl else 40)
                inner_w = max(row_widths, default=0)
                if title:
                    inner_w = max(inner_w, int(_mmd_text_width(title, 6.8)) + 20)
                inner_h = sum(row_heights) + sum(inner_gaps)
                box_w = inner_w + cluster_pad_x * 2
                box_h = inner_h + cluster_pad_top + cluster_pad_bottom
                ly_pos = cur_y + cluster_pad_top
                for li, ly in enumerate(sub_layers):
                    rw_i = row_widths[li]
                    rh_i = row_heights[li]
                    cur_x = margin + cluster_pad_x + (inner_w - rw_i) / 2
                    for m in ly:
                        nw, nh = node_size[m]
                        pos[m] = (cur_x, ly_pos + (rh_i - nh) / 2)
                        cur_x += nw + node_gap_x
                    ly_pos += rh_i + (inner_gaps[li] if li < len(inner_gaps) else 0)
                temp_boxes.append((cid, title, members, margin, cur_y, box_w, box_h))
                max_w = max(max_w, box_w)
                cur_y += box_h + (cross_gaps[gi] if gi < len(cross_gaps) else 0)
            width = max_w + margin * 2
            height = cur_y + margin
            for cid, title, members, cx, cy, cw, ch in temp_boxes:
                shift_x = (max_w - cw) / 2
                for m in members:
                    mx, my = pos[m]
                    pos[m] = (mx + shift_x, my)
                if title:
                    cluster_boxes.append((cid, title, cx + shift_x, cy, cw, ch))
    else:
        # Pure layered layout
        max_rank = max(rank.values())
        layers = [[] for _ in range(max_rank + 1)]
        for nid in node_order:
            layers[rank[nid]].append(nid)
        layers = [ly for ly in layers if ly]
        if direction in ("RL", "BT"):
            layers.reverse()

        layer_gaps = []
        for li in range(len(layers) - 1):
            w_lbl = _max_label_between(set(layers[li]), set(layers[li + 1]))
            layer_gaps.append(max(88, w_lbl + 36) if w_lbl else 64)

        if horizontal:
            cur_x = margin
            max_h = 0
            layer_meta = []
            for li, layer in enumerate(layers):
                lw = max(node_size[m][0] for m in layer)
                lh = sum(node_size[m][1] for m in layer) + node_gap_y * max(0, len(layer) - 1)
                layer_meta.append((cur_x, lw, lh, layer))
                max_h = max(max_h, lh)
                cur_x += lw + (layer_gaps[li] if li < len(layer_gaps) else 0)
            for lx, lw, lh, layer in layer_meta:
                cur_y = margin + (max_h - lh) / 2
                for m in layer:
                    nw, nh = node_size[m]
                    pos[m] = (lx + (lw - nw) / 2, cur_y)
                    cur_y += nh + node_gap_y
            width = cur_x + margin
            height = max_h + margin * 2
        else:
            cur_y = margin
            max_w = 0
            layer_meta = []
            for li, layer in enumerate(layers):
                lw = sum(node_size[m][0] for m in layer) + node_gap_x * max(0, len(layer) - 1)
                lh = max(node_size[m][1] for m in layer)
                layer_meta.append((cur_y, lw, lh, layer))
                max_w = max(max_w, lw)
                cur_y += lh + (layer_gaps[li] if li < len(layer_gaps) else 0)
            for ly_pos, lw, lh, layer in layer_meta:
                cur_x = margin + (max_w - lw) / 2
                for m in layer:
                    nw, nh = node_size[m]
                    pos[m] = (cur_x, ly_pos + (lh - nh) / 2)
                    cur_x += nw + node_gap_x
            width = max_w + margin * 2
            height = cur_y + margin

    width = round(width)
    height = round(height)
    marker_id = f"mmd-arr-{uid}"
    parts = [
        f'<svg role="img" aria-label="Flowchart diagram: {len(node_order)} nodes, {len(edges)} edges" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<defs><marker id="{marker_id}" viewBox="0 0 10 10" refX="9" refY="5" '
        f'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path class="mmd-arrow" d="M 0 1 L 10 5 L 0 9 z"/></marker></defs>',
    ]

    # Clusters behind edges and nodes
    for _, title, cx, cy, cw, ch in cluster_boxes:
        parts.append(
            f'<rect class="mmd-cluster" x="{cx:.1f}" y="{cy:.1f}" '
            f'width="{cw:.1f}" height="{ch:.1f}" rx="10" ry="10"/>'
        )
        parts.append(
            f'<text class="mmd-cluster-title" x="{cx + 12:.1f}" y="{cy + 20:.1f}">'
            f"{_mmd_svg_escape(title)}</text>"
        )

    # Edges
    label_overlays = []
    for src, dst, op, elbl in edges:
        sx, sy = pos[src]
        sw, sh = node_size[src]
        dx, dy = pos[dst]
        dw, dh = node_size[dst]
        scx, scy = sx + sw / 2, sy + sh / 2
        dcx, dcy = dx + dw / 2, dy + dh / 2

        dashed = " mmd-edge-dashed" if "-." in op else ""
        has_arrow = op != "---"
        bidir = op.startswith("<")
        marker_attr = (f' marker-start="url(#{marker_id})"' if bidir else "") + (
            f' marker-end="url(#{marker_id})"' if has_arrow else ""
        )

        if src == dst:
            d = (
                f"M {sx + sw:.1f} {scy - 8:.1f} "
                f"C {sx + sw + 34:.1f} {scy - 28:.1f}, "
                f"{sx + sw + 34:.1f} {scy + 28:.1f}, "
                f"{sx + sw:.1f} {scy + 8:.1f}"
            )
            mx, my = sx + sw + 34, scy
        elif abs(dcx - scx) >= abs(dcy - scy) * 0.85:
            # Side-to-side anchor
            if dcx >= scx:
                x1, x2 = sx + sw, dx
            else:
                x1, x2 = sx, dx + dw
            y1, y2 = scy, dcy
            span = max(32.0, abs(x2 - x1) * 0.45)
            c1x = x1 + span if dcx >= scx else x1 - span
            c2x = x2 - span if dcx >= scx else x2 + span
            d = f"M {x1:.1f} {y1:.1f} C {c1x:.1f} {y1:.1f}, {c2x:.1f} {y2:.1f}, {x2:.1f} {y2:.1f}"
            mx = 0.125 * x1 + 0.375 * c1x + 0.375 * c2x + 0.125 * x2
            my = 0.125 * y1 + 0.375 * y1 + 0.375 * y2 + 0.125 * y2
        else:
            # Top-to-bottom anchor
            if dcy >= scy:
                y1, y2 = sy + sh, dy
            else:
                y1, y2 = sy, dy + dh
            x1, x2 = scx, dcx
            span = max(28.0, abs(y2 - y1) * 0.45)
            c1y = y1 + span if dcy >= scy else y1 - span
            c2y = y2 - span if dcy >= scy else y2 + span
            d = f"M {x1:.1f} {y1:.1f} C {x1:.1f} {c1y:.1f}, {x2:.1f} {c2y:.1f}, {x2:.1f} {y2:.1f}"
            mx = 0.125 * x1 + 0.375 * x1 + 0.375 * x2 + 0.125 * x2
            my = 0.125 * y1 + 0.375 * c1y + 0.375 * c2y + 0.125 * y2

        parts.append(f'<path class="mmd-edge{dashed}" d="{d}"{marker_attr}/>')
        if elbl:
            lw = _edge_label_w(elbl)
            lh = 18
            ly = my - lh / 2
            # Deterministic collision avoidance against already placed label pills
            for pmx, ply, plw, plh, _ in label_overlays:
                if abs(mx - pmx) < (lw + plw) / 2 + 4 and abs(ly - ply) < (lh + plh) / 2 + 2:
                    ly = ply + plh + 4
            label_overlays.append((mx, ly, lw, lh, elbl))

    # Nodes
    for nid in node_order:
        nx, ny = pos[nid]
        nw, nh = node_size[nid]
        shp = nodes[nid]["shape"]
        if shp == "diamond":
            cx, cy = nx + nw / 2, ny + nh / 2
            parts.append(
                f'<polygon class="mmd-node" points="{cx:.1f},{ny:.1f} '
                f'{nx + nw:.1f},{cy:.1f} {cx:.1f},{ny + nh:.1f} {nx:.1f},{cy:.1f}"/>'
            )
        elif shp == "circle":
            cx, cy = nx + nw / 2, ny + nh / 2
            parts.append(
                f'<ellipse class="mmd-node" cx="{cx:.1f}" cy="{cy:.1f}" '
                f'rx="{nw / 2:.1f}" ry="{nh / 2:.1f}"/>'
            )
        elif shp == "round":
            parts.append(
                f'<rect class="mmd-node" x="{nx:.1f}" y="{ny:.1f}" '
                f'width="{nw:.1f}" height="{nh:.1f}" rx="18" ry="18"/>'
            )
        else:
            parts.append(
                f'<rect class="mmd-node" x="{nx:.1f}" y="{ny:.1f}" '
                f'width="{nw:.1f}" height="{nh:.1f}" rx="7" ry="7"/>'
            )
        lines = _mmd_lines(nodes[nid]["label"])
        total_h = len(lines) * 15
        start_y = ny + (nh - total_h) / 2 + 11.5
        for li, ln in enumerate(lines):
            cls = "mmd-label" if li == 0 else "mmd-label-sub"
            parts.append(
                f'<text class="{cls}" x="{nx + nw / 2:.1f}" y="{start_y + li * 15:.1f}" '
                f'text-anchor="middle">{_mmd_svg_escape(ln)}</text>'
            )

    # Edge labels on top so lines never slice through text
    for mx, ly, lw, lh, elbl in label_overlays:
        parts.append(
            f'<rect class="mmd-edge-label-bg" x="{mx - lw / 2:.1f}" y="{ly:.1f}" '
            f'width="{lw:.1f}" height="{lh:.1f}" rx="4" ry="4"/>'
        )
        parts.append(
            f'<text class="mmd-edge-label" x="{mx:.1f}" y="{ly + 12:.1f}" '
            f'text-anchor="middle">{_mmd_svg_escape(elbl)}</text>'
        )

    parts.append("</svg>")
    return "".join(parts)


def _render_mermaid_sequence(body_lines, uid):
    """Pure-stdlib deterministic SVG renderer for Mermaid sequenceDiagram blocks."""
    autonumber = False
    participants = {}  # id -> {"id", "label", "kind"}
    p_order = []
    messages = []  # (src, dst, op, text)

    def ensure_participant(pid, label=None, kind="participant"):
        if pid not in participants:
            participants[pid] = {
                "id": pid,
                "label": (label or pid).strip(),
                "kind": kind.lower(),
            }
            p_order.append(pid)
        elif label:
            participants[pid]["label"] = label.strip()

    for raw in body_lines:
        line = raw.strip()
        if not line or line.startswith("%%"):
            continue
        if line.lower() == "autonumber":
            autonumber = True
            continue
        if m := _MMD_PARTICIPANT.match(line):
            ensure_participant(m.group(2), m.group(3) or m.group(2), m.group(1))
            continue
        if m := _MMD_MSG.match(line):
            src, op, dst, text = m.group(1), m.group(2), m.group(3), m.group(4).strip()
            ensure_participant(src)
            ensure_participant(dst)
            messages.append((src, dst, op, text))
            continue
        if line.lower().startswith("note "):
            continue
        return None

    if not p_order or not messages:
        return None

    box_h = 44
    pad_x = 24
    pad_y = 20
    row_h = 48
    min_col_w = 132

    box_widths = {}
    for pid in p_order:
        lines = _mmd_lines(participants[pid]["label"])
        w = max(min_col_w, int(max(_mmd_text_width(ln, 6.8) for ln in lines)) + 24)
        box_widths[pid] = w

    # Compute column x centers
    col_x = {}
    cur_x = pad_x
    gap = 26
    for pid in p_order:
        bw = box_widths[pid]
        col_x[pid] = cur_x + bw / 2
        cur_x += bw + gap
    width = round(cur_x - gap + pad_x)
    top_box_y = pad_y
    life_start_y = top_box_y + box_h
    life_end_y = life_start_y + 24 + len(messages) * row_h
    height = round(life_end_y + box_h + pad_y)
    marker_id = f"mmd-seq-{uid}"

    parts = [
        f'<svg role="img" aria-label="Sequence diagram: {len(p_order)} participants, {len(messages)} messages" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<defs><marker id="{marker_id}" viewBox="0 0 10 10" refX="9" refY="5" '
        f'markerWidth="7" markerHeight="7" orient="auto">'
        f'<path class="mmd-arrow" d="M 0 1 L 10 5 L 0 9 z"/></marker></defs>',
    ]

    # Lifelines
    for pid in p_order:
        cx = col_x[pid]
        parts.append(
            f'<line class="mmd-lifeline" x1="{cx:.1f}" y1="{life_start_y:.1f}" '
            f'x2="{cx:.1f}" y2="{life_end_y:.1f}"/>'
        )

    # Top and bottom participant boxes
    for box_y in (top_box_y, life_end_y):
        for pid in p_order:
            cx = col_x[pid]
            bw = box_widths[pid]
            bx = cx - bw / 2
            parts.append(
                f'<rect class="mmd-participant" x="{bx:.1f}" y="{box_y:.1f}" '
                f'width="{bw:.1f}" height="{box_h:.1f}" rx="7" ry="7"/>'
            )
            lines = _mmd_lines(participants[pid]["label"])
            total_h = len(lines) * 14
            sy = box_y + (box_h - total_h) / 2 + 10.5
            for li, ln in enumerate(lines):
                parts.append(
                    f'<text class="mmd-label" x="{cx:.1f}" y="{sy + li * 14:.1f}" '
                    f'text-anchor="middle">{_mmd_svg_escape(ln)}</text>'
                )

    # Messages
    for idx, (src, dst, op, text) in enumerate(messages, start=1):
        y = life_start_y + 24 + (idx - 0.5) * row_h
        x1, x2 = col_x[src], col_x[dst]
        dashed = " mmd-edge-dashed" if op.startswith("--") else ""

        if src == dst:
            loop_w = 42
            d = (
                f"M {x1:.1f} {y - 8:.1f} "
                f"L {x1 + loop_w:.1f} {y - 8:.1f} "
                f"L {x1 + loop_w:.1f} {y + 12:.1f} "
                f"L {x1 + 2:.1f} {y + 12:.1f}"
            )
            parts.append(f'<path class="mmd-edge{dashed}" d="{d}" marker-end="url(#{marker_id})"/>')
            lx, ly = x1 + loop_w + 8, y + 6
            anchor = "start"
        else:
            tx2 = x2 - 2 if x2 > x1 else x2 + 2
            parts.append(
                f'<line class="mmd-edge{dashed}" x1="{x1:.1f}" y1="{y:.1f}" '
                f'x2="{tx2:.1f}" y2="{y:.1f}" marker-end="url(#{marker_id})"/>'
            )
            lx, ly = (x1 + x2) / 2, y - 9
            anchor = "middle"

        if text:
            tw = int(_mmd_text_width(text, 6.2)) + 10
            bg_x = lx - tw / 2 if anchor == "middle" else lx - 4
            parts.append(
                f'<rect class="mmd-edge-label-bg" x="{bg_x:.1f}" y="{ly - 12:.1f}" '
                f'width="{tw:.1f}" height="17" rx="4" ry="4"/>'
            )
            parts.append(
                f'<text class="mmd-edge-label" x="{lx:.1f}" y="{ly:.1f}" '
                f'text-anchor="{anchor}">{_mmd_svg_escape(text)}</text>'
            )

        if autonumber:
            parts.append(f'<circle class="mmd-msg-num-bg" cx="{x1:.1f}" cy="{y:.1f}" r="8.5"/>')
            parts.append(
                f'<text class="mmd-msg-num" x="{x1:.1f}" y="{y + 3.5:.1f}" '
                f'text-anchor="middle">{idx}</text>'
            )

    parts.append("</svg>")
    return "".join(parts)


def render_mermaid(source):
    """Render supported Mermaid diagrams to deterministic inline SVG, or None."""
    lines = source.replace("\r\n", "\n").strip("\n").split("\n")
    first_idx = 0
    while first_idx < len(lines) and (
        not lines[first_idx].strip() or lines[first_idx].strip().startswith("%%")
    ):
        first_idx += 1
    if first_idx >= len(lines):
        return None
    header = lines[first_idx].strip()
    body = lines[first_idx + 1 :]
    uid = hashlib.sha1(source.encode("utf-8"), usedforsecurity=False).hexdigest()[:8]
    if m := _MMD_HEADER_FLOW.match(header):
        return _render_mermaid_flowchart(m.group(1), body, uid)
    if header.lower() == "sequencediagram":
        return _render_mermaid_sequence(body, uid)
    return None


def block_html(b, ctx=None):
    kind = b[0]
    if kind == "p":
        return f"<p>{inline(b[1])}</p>"
    if kind == "ul":
        return list_html(b[1], ctx)
    if kind == "table":
        return table_html(b[1], b[2])
    if kind == "quote":
        return f'<div class="status" role="note">{inline(b[1])}</div>'
    if kind == "code":
        if b[1].lower() == "mermaid":
            svg = render_mermaid(b[2])
            if svg is not None:
                return (
                    f'<figure class="diagram">'
                    f'<div class="diagram-svg">{svg}</div>'
                    f'<details class="diagram-src"><summary>Mermaid source</summary>'
                    f'<pre class="mermaid">{html.escape(b[2])}</pre></details>'
                    f"</figure>"
                )
            return f'<pre class="mermaid">{html.escape(b[2])}</pre>'
        if b[2].lstrip().startswith("Impact:"):  # the plan's routing block
            return f'<div class="status" role="note"><strong>Impact routing</strong><pre>{html.escape(b[2])}</pre></div>'
        return f'<pre class="tpl">{html.escape(b[2])}</pre>'
    raise AssertionError(kind)


ITEM = re.compile(r"^\*\*([A-Z]\d*[a-z]?\.\d+[a-z]?)\*\*\s+(.*)$")
RISKS_H2 = re.compile(r"^(\d+\.\s*)?Risks\b", re.I)
LEAD = re.compile(r"^\*\*([^*]+?)\.?\*\*\s*(.*)$", re.S)
EM_LEAD = re.compile(r"^\*([^*]+?)\.?\*\s+(.*)$", re.S)


def work_item_table(items):
    """Numbered items '**P1.2** Output. Check: x. After: y. ‖' as a table, or None."""
    rows = []
    for _, _, text in items:
        it = parse_item(text)
        if not it:
            return None
        rows.append(
            [
                it["id"],
                it["output"],
                it["check"],
                it["after_text"] or "\u2013",
                "\u2016" if it["par"] else "\u2013",
            ]
        )
    return table_html(["ID", "Output", "Check", "Waits for", "\u2016"], rows)


def risk_cards(b):
    """Risks section: bold-lead paragraph or italic-lead bullets become concern cards."""
    if b[0] == "p" and (m := LEAD.match(b[1])):
        if not m[2].strip():
            return f"<h3>{inline(m[1])}</h3>"
        return f'<article class="concern"><h3>{inline(m[1])}</h3><p>{inline(m[2])}</p></article>'
    if b[0] == "ul" and all(EM_LEAD.match(t) for _, _, t in b[1]):
        return "".join(
            f'<article class="concern"><h3>{inline(m[1])}</h3><p>{inline(m[2])}</p></article>'
            for m in (EM_LEAD.match(t) for _, _, t in b[1])
        )
    return None


def concern_html(title, blocks):
    m = re.match(r"^(C\d+)\.\s*(.*?)\s*\*([^*]+?)\.?\*\s*$", title)
    cid, name, kind = (m[1], m[2].rstrip("."), m[3]) if m else (None, title, "Concern")
    head = f'<span class="sev {severity(kind)}">{html.escape(kind)}</span>' + (
        f"{cid} \u00b7 " if cid else ""
    )
    out = [f'<article class="concern"><h3>{head}{inline(name)}</h3>']
    dl = []
    for b in blocks:
        if b[0] != "p":
            out.append(block_html(b))
            continue
        parts = LABEL.split(b[1])
        if parts[0].strip():
            out.append(f"<p>{inline(parts[0].strip())}</p>")
        for label, text in zip(parts[1::2], parts[2::2], strict=False):
            dl.append(f"<dt>{html.escape(label)}</dt><dd>{inline(text.strip())}</dd>")
    if dl:
        out.append("<dl>" + "".join(dl) + "</dl>")
    out.append("</article>")
    return "".join(out)


KEYS = re.compile(r"(?:(?<=\s)|^)(Owner|Depends on|After|Blocks):\s*")
BOLD_LEAD = re.compile(r"^\*\*(.+?)\*\*\s*(.*)$", re.S)


def chip(k, v):
    cls = "c-owner" if k == "Owner" else "c-blocks" if k == "Blocks" else "c-dep"
    return f'<span class="chip {cls}">{html.escape(k)}: {inline(v)}</span>'


def split_keys(text):
    """'body. Owner: a. Depends on: b.' -> ('body.', [('Owner', 'a'), ('Depends on', 'b')])."""
    parts = KEYS.split(text)
    pairs = [
        (parts[i], parts[i + 1].strip().rstrip(".").strip()) for i in range(1, len(parts) - 1, 2)
    ]
    return parts[0].strip(), pairs


def timeline_html(items):
    """Numbered items '**Lead.** text. Owner: x. Depends on: y.' as a vertical timeline, or None."""
    if not items or not all(ordered for _, ordered, _ in items):
        return None
    out = ['<ol class="timeline">']
    for n, (_, _, text) in enumerate(items, 1):
        m = BOLD_LEAD.match(text)
        lead, rest = (m[1].rstrip(".").rstrip(), m[2]) if m else ("", text)
        body, pairs = split_keys(rest)
        dot = re.match(r"^(P\d+)\b", lead)
        chips = "".join(chip(k, v) for k, v in pairs)
        out.append(
            f'<li><span class="tl-dot">{html.escape(dot[1]) if dot else n}</span><div class="tl-body">'
            + (
                f'<div class="tl-head"><strong>{inline(lead)}</strong>{chips}</div>'
                if lead
                else (f'<div class="tl-head">{chips}</div>' if chips else "")
            )
            + (f"<p>{inline(body)}</p>" if body else "")
            + "</div></li>"
        )
    return "".join(out) + "</ol>"


GIVEN = re.compile(r"^Given\s+(.*?),?\s+when\s+(.*?),?\s+then\s+(.*?)\.?$", re.S | re.I)


def acceptance_html(items):
    """'**Name.** Given a, when b, then c. (R-X-1)' as a table, or None when an item does not follow the shape."""
    rows = []
    for _, ordered, text in items:
        m = BOLD_LEAD.match(text)
        if not ordered or not m:
            return None
        rest = m[2].strip()
        cov = re.search(r"\s*\(([^()]*)\)\s*$", rest)
        g = GIVEN.match((rest[: cov.start()] if cov else rest).strip())
        if not g:
            return None
        rows.append(
            [
                m[1].rstrip(".").rstrip(),
                g[1].strip(),
                g[2].strip(),
                g[3].strip(),
                cov[1] if cov else "–",
            ]
        )
    return (
        table_html(["Criterion", "Given", "When", "Then", "Covers"], rows, plain_first=True)
        if rows
        else None
    )


QITEM = re.compile(r"^\*\*(Q\d+[a-z]?)\*\*\s+(.*)$", re.S)


def questions_html(items):
    """'**Q1** question. Open. Owner: x. Blocks: y.' as a table, or None."""
    rows = []
    for _, _, text in items:
        m = QITEM.match(text)
        if not m:
            return None
        body, pairs = split_keys(m[2])
        owner = next((v for k, v in pairs if k == "Owner"), "\u2013")
        blocks = next((v for k, v in pairs if k == "Blocks"), "\u2013")
        status = re.search(r"\s*(Open|Decided by .*?)\.?$", body)
        question = body[: status.start()] if status else body
        rows.append(
            [
                m[1],
                question.rstrip().rstrip("."),
                (status[1] if status else "Open").split(" by ")[0],
                owner,
                blocks,
            ]
        )
    return table_html(["ID", "Question", "Status", "Owner", "Blocks"], rows) if rows else None


PITEM = re.compile(r"^\*\*(PB\d+)\*\*\s+(.*)$", re.S)
PKEYS = re.compile(r"(?:(?<=\s)|^)(Intent|Impact|Priority):\s*")
PRIORITY = {"MUST": "sev-block", "SHOULD": "sev-warn", "NICE": "sev-note"}


def problems_html(items):
    """'**PB1** description. Intent: [s](intent.md#a) quote. Impact: x. Priority: MUST.' as a table, or None."""
    rows = []
    for _, _, text in items:
        m = PITEM.match(text)
        if not m:
            return None
        parts = PKEYS.split(m[2])
        fields = {
            parts[i]: parts[i + 1].strip().rstrip(".").strip() for i in range(1, len(parts) - 1, 2)
        }
        level = fields.get("Priority", "").split()[0].upper() if fields.get("Priority") else ""
        pill = (
            f'<span class="sev {PRIORITY[level]}">{level}</span>'
            if level in PRIORITY
            else html.escape(fields.get("Priority", "\u2013"))
        )
        rows.append(
            (
                m[1],
                parts[0].strip().rstrip("."),
                fields.get("Intent", "\u2013"),
                fields.get("Impact", "\u2013"),
                pill,
            )
        )
    if not rows:
        return None
    out = [
        '<div class="table-wrap"><table><thead><tr>'
        + "".join(
            f"<th>{h}</th>"
            for h in ("ID", "Problem", "In the intent", "Impact if not solved", "Priority")
        )
        + "</tr></thead><tbody>"
    ]
    for pid, desc, intent, impact, pill in rows:
        out.append(
            f'<tr><td>{inline(pid)}</td><td class="wrap-cell">{inline(desc)}</td><td class="wrap-cell">{inline(intent)}</td>'
            f'<td class="wrap-cell">{inline(impact)}</td><td class="wrap-cell">{pill}</td></tr>'
        )
    out.append("</tbody></table></div>")
    return "".join(out)


TITEM = re.compile(r"^\*\*(T\d+)\s*·\s*(.+?)\.?\*\*\s*(.*)$", re.S)
TKEYS = re.compile(r"(?:(?<=\s)|^)(How|What|Covers):\s*")


def tests_html(items):
    """'**T1 · Name.** How: x. What: y. Covers: R-A-1.' as a table (Test, How, What, Covers), or None."""
    rows = []
    for _, _, text in items:
        m = TITEM.match(text)
        if not m:
            return None
        parts = TKEYS.split(m[3])
        f = {
            parts[i]: parts[i + 1].strip().rstrip(".").strip() for i in range(1, len(parts) - 1, 2)
        }
        rows.append((m[1], m[2], f.get("How", "–"), f.get("What", "–"), f.get("Covers", "–")))
    if not rows:
        return None
    out = [
        '<div class="table-wrap"><table class="tests"><thead><tr>'
        + "".join(f"<th>{h}</th>" for h in ("ID", "Test", "How", "What it checks", "Covers"))
        + "</tr></thead><tbody>"
    ]
    for tid, name, how, what, cov in rows:
        out.append(
            f'<tr><td>{inline(tid)}</td><td class="wrap-cell"><strong>{inline(name)}</strong></td><td class="wrap-cell how">{inline(how)}</td>'
            f'<td class="wrap-cell">{inline(what)}</td><td class="dep">{inline(cov)}</td></tr>'
        )
    out.append("</tbody></table></div>")
    return "".join(out)


PHASE_H = re.compile(r"^(P\d+)\s*·\s*(.*)$")
SECTION_LABEL = re.compile(r"^\*\*(Steps|Definition of done)\*\*$", re.I)


def phase_html(title, blocks):
    """A rollout phase: id, title and dependency, then its steps (a timeline) beside its definition of done (a checklist)."""
    m = PHASE_H.match(title)
    pid, name = (m[1], m[2].rstrip(".")) if m else ("", title)
    head, steps, done, cur = [], [], [], None
    for b in blocks:
        if b[0] == "p" and (lab := SECTION_LABEL.match(b[1].strip())):
            cur = steps if lab[1].lower() == "steps" else done
        else:
            (cur if cur is not None else head).append(b)
    chips, intro = "", []
    for b in head:
        if b[0] == "p":
            body, pairs = split_keys(b[1])
            chips += "".join(chip(k, v) for k, v in pairs)
            if body:
                intro.append(f"<p>{inline(body)}</p>")
        else:
            intro.append(block_html(b))
    cols = []
    if steps:
        cols.append(
            "<section><h4>Steps</h4>"
            + "".join(block_html(b, "rollout") for b in steps)
            + "</section>"
        )
    if done:
        cols.append(
            '<section class="dod"><h4>Definition of done</h4>'
            + "".join(block_html(b) for b in done)
            + "</section>"
        )
    return (
        f'<article class="phase ph{int(pid[1:]) % 6 if pid else 0}"><header><span class="tl-dot">{html.escape(pid) if pid else "•"}</span><h3>{inline(name)}</h3>{chips}</header>'
        + "".join(intro)
        + (f'<div class="phase-cols">{"".join(cols)}</div>' if cols else "")
        + "</article>"
    )


FILE_H = re.compile(r"^F\d+\.\s*(.*)$")
FILE_ACTIONS = ("create", "update", "rename", "delete")
WHYKEYS = re.compile(r"\*\*(Why|Built by):\*\*\s*(.+?)(?=\s*\*\*(?:Why|Built by):\*\*|$)")


def files_html(title, blocks):
    """One reason for change: its Why / Built by chips, then a table of files with a coloured action each."""
    m = FILE_H.match(title)
    fid, name = (title.split(".")[0], m[1]) if m else ("", title)
    chips, body, counts = "", [], {}
    for b in blocks:
        if b[0] == "p" and (keys := WHYKEYS.findall(b[1])) and b[1].lstrip().startswith("**"):
            chips += "".join(chip(k, v.strip().rstrip(".")) for k, v in keys)
        elif b[0] == "table" and [h.strip().lower() for h in b[1]] == [
            "file",
            "action",
            "what changes",
        ]:
            out = [
                '<div class="table-wrap"><table class="files"><thead><tr><th>File</th><th>Action</th><th>What changes</th></tr></thead><tbody>'
            ]
            for f, act, what in b[2]:
                a = plain(act).lower()
                counts[a] = counts.get(a, 0) + 1
                pill = (
                    f'<span class="act act-{a}">{html.escape(a)}</span>'
                    if a in FILE_ACTIONS
                    else html.escape(act)
                )
                out.append(
                    f'<tr><td class="wrap-cell file">{inline(f)}</td><td>{pill}</td><td class="wrap-cell">{inline(what)}</td></tr>'
                )
            out.append("</tbody></table></div>")
            body.append("".join(out))
        else:
            body.append(block_html(b, "files"))
    n = sum(counts.values())
    summary = " · ".join(
        f'<span class="act act-{a}">{c} {a}</span>'
        for a, c in sorted(
            counts.items(), key=lambda kv: FILE_ACTIONS.index(kv[0]) if kv[0] in FILE_ACTIONS else 9
        )
    )
    return (
        f'<article class="fchange"><details class="fold"><summary><header><span class="fid">{html.escape(fid)}</span><h3>{inline(name)}</h3>'
        f'<span class="fcount">{n} file{"s" if n != 1 else ""}</span>{summary}</header></summary>'
        + (f'<div class="fchips">{chips}</div>' if chips else "")
        + "".join(body)
        + "</details></article>"
    )


PROOF_KINDS = (
    ("accept", "pf-accept"),
    ("test", "pf-tests"),
    ("keep", "pf-keep"),
    ("rollout", "pf-rollout"),
    ("done", "pf-done"),
)
PDONE = re.compile(r"^\*\*(P\d+):?\*\*:?\s*(.*)$")


def proof_html(title, blocks):
    """A proof facet as a coloured card; tables wrap their first column and 'Done per phase' bullets get a phase badge."""
    cls = next((c for k, c in PROOF_KINDS if k in title.lower()), "pf-other")
    out, n = [], 0
    for b in blocks:
        if b[0] == "table":
            n += len(b[2])
            out.append(table_html(b[1], b[2], plain_first=True))
        elif b[0] == "ul":
            n += len(b[1])
            if all(PDONE.match(x) for _, _, x in b[1]):
                rows = []
                for _, _, x in b[1]:
                    pm = PDONE.match(x)
                    rows.append(
                        f'<li class="pd ph{int(pm[1][1:]) % PHASES}"><span class="tl-dot">{pm[1]}</span><span>{inline(pm[2])}</span></li>'
                    )
                out.append(f'<ul class="pdone">{"".join(rows)}</ul>')
            else:
                out.append(block_html(b, "proof"))
        else:
            out.append(block_html(b, "proof"))
    note = f'<span class="fcount">{n} row{"s" if n != 1 else ""}</span>' if n else ""
    return (
        f'<article class="proof {cls}"><header><h3>{inline(title)}</h3>{note}</header>'
        + "".join(out)
        + "</article>"
    )


def area_html(title, blocks):
    """A design area: a collapsible group, open, holding its decision (S) and build point (B) cards."""
    out, card, n_dec, n_pt = [], None, 0, 0

    def close():
        nonlocal card
        if card:
            out.append(decision_html(card[0], card[1]))
            card = None

    for b in blocks:
        if b[0] == "h" and b[1] == 4 and DECISION_H.match(b[2]):
            close()
            card = (b[2], [])
            if b[2].startswith("B"):
                n_pt += 1
            else:
                n_dec += 1
        elif card:
            card[1].append(b)
        else:
            out.append(block_html(b))
    close()
    note = " · ".join(
        x
        for x in (
            f"{n_dec} decision{'s' if n_dec != 1 else ''}" if n_dec else "",
            f"{n_pt} point{'s' if n_pt != 1 else ''} for Build" if n_pt else "",
        )
        if x
    )
    return (
        f"<details open><summary>{inline(title)}"
        + (f'<span class="summary-note">{note}</span>' if note else "")
        + '</summary><div class="body">'
        + "".join(out)
        + "</div></details>"
    )


def describe(blocks):
    """id -> plain text of what it names, for the hover text: constraints, problems, tests, questions, decisions."""

    def plain_text(s, n=300):
        s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
        s = re.sub(r"[`*]", "", s).strip()
        return s if len(s) <= n else s[: n - 1].rstrip() + "…"

    out = {}
    for b in blocks:
        if b[0] == "h":
            m = re.match(r"^([SBD]\d+[a-z]?)\.\s*(.*?)\s*(?:\*[^*]+\*)?\s*$", b[2])
            if m:
                out[m[1]] = plain_text(m[2].rstrip("."))
        elif b[0] == "ul":
            for n, (_, _, text) in enumerate(b[1]):
                if m := re.match(r"^\*\*(R-[A-Z0-9]+-\d+[a-z]?)\*\*\s*(.*)$", text, re.S):
                    nxt = b[1][n + 1] if n + 1 < len(b[1]) and b[1][n + 1][0] > 0 else None
                    out[m[1]] = plain_text(m[2] or (nxt[2] if nxt else ""))
                elif m := PITEM.match(text):
                    out[m[1]] = plain_text(PKEYS.split(m[2])[0].rstrip("."))
                elif m := TITEM.match(text):
                    out[m[1]] = plain_text(m[2])
                elif m := QITEM.match(text):
                    out[m[1]] = plain_text(re.split(r"\s+(?:Open|Decided)\b", m[2])[0].rstrip("."))
    return out


TIP_JS = r"""(function(){
var tip=document.createElement('div');tip.className='tip';tip.setAttribute('role','tooltip');tip.hidden=true;document.body.appendChild(tip);
Array.prototype.forEach.call(document.querySelectorAll('.id[title]'),function(e){e.setAttribute('data-tip',e.getAttribute('title'));e.removeAttribute('title');});
function target(e){return e.target.closest?e.target.closest('.id[data-tip]'):null;}
function show(e){var el=target(e);if(!el)return;tip.textContent=el.getAttribute('data-tip');tip.hidden=false;
var r=el.getBoundingClientRect(),w=tip.offsetWidth,h=tip.offsetHeight,x=Math.max(8,Math.min(r.left,window.innerWidth-w-8)),y=r.top-h-8;
if(y<8)y=r.bottom+8;tip.style.left=x+'px';tip.style.top=y+'px';}
function hide(e){if(target(e))tip.hidden=true;}
document.addEventListener('mouseover',show);document.addEventListener('mouseout',hide);
document.addEventListener('focusin',show);document.addEventListener('focusout',hide);
document.addEventListener('keydown',function(e){if(e.key==='Escape')tip.hidden=true;});
})();"""


RITEM = re.compile(r"^\*\*(R-[A-Z0-9]+-\d+[a-z]?)\*\*\s+(.*)$", re.S)
KEYWORD = re.compile(r"(<[^>]*>)|\b(SHALL NOT|MUST NOT|SHOULD NOT|SHALL|MUST|SHOULD|MAY)\b")
COVER = {
    "tests": {},
    "criteria": {},
}  # constraint id -> test ids, and -> number of acceptance criteria; filled per render


def keywords(markup):
    """Highlight RFC 2119 words in text nodes only; tags and their attributes are left alone."""

    def one(m):
        if m[1]:
            return m[1]
        w = m[2]
        cls = (
            "kw-not"
            if w.endswith("NOT")
            else "kw-should"
            if w == "SHOULD"
            else "kw-may"
            if w == "MAY"
            else "kw-must"
        )
        return f'<strong class="kw {cls}">{w}</strong>'

    return KEYWORD.sub(one, markup)


def constraints_html(items):
    """A bullet list of constraints. '**R-X-1** text' is one rule; '**R-X-1** summary' followed by indented bullets is a
    constraint that groups several rules, each drawn as a sub-bullet. None when a top-level item has no id."""
    groups = []  # [id, lead, [rule, ...]]
    for indent, _, text in items:
        m = RITEM.match(text)
        if indent == 0 and m:
            groups.append([m[1], m[2].strip(), []])
        elif indent > 0 and groups and not m:
            groups[-1][2].append(text.strip())
        else:
            return None
    rows = []
    for rid, lead, rules in groups:
        proposed = False
        p = re.search(r"\s*\(proposed\)\s*\.?\s*$", lead)
        if p:
            lead, proposed = lead[: p.start()].rstrip(), True
        elif re.search(r"\(proposed\b", lead):
            proposed = True
        chips = ['<span class="chip proposed">Proposed</span>'] if proposed else []
        tests, crit = COVER["tests"].get(rid, []), COVER["criteria"].get(rid, 0)
        if tests:
            chips.append(
                '<span class="chip c-test">Tested by '
                + ", ".join(inline(x) for x in tests)
                + "</span>"
            )
        if crit:
            chips.append(
                f'<span class="chip c-test">{crit} acceptance criteri{"on" if crit == 1 else "a"}</span>'
            )
        if not tests and not crit:
            chips.append('<span class="chip uncovered">Not covered yet</span>')
        everything = " ".join([lead, *rules])
        cls = (
            "r-not"
            if re.search(r"\b(SHALL|MUST|SHOULD) NOT\b", everything)
            else "r-should"
            if re.search(r"\bSHOULD\b", everything)
            else "r-may"
            if re.search(r"\bMAY\b", everything) and not re.search(r"\b(SHALL|MUST)\b", everything)
            else "r-must"
        )
        head = (
            f'<span class="req{" lead" if rules else ""}">{keywords(inline(lead))}</span>'
            if lead
            else ""
        )
        sub = (
            '<ul class="rules">'
            + "".join(f"<li>{keywords(inline(r))}</li>" for r in rules)
            + "</ul>"
            if rules
            else ""
        )
        rows.append(
            f'<li id="{html.escape(rid, quote=True)}" class="{cls}{" group" if rules else ""}"><span class="id">{html.escape(rid)}</span> '
            f'{head}<span class="req-meta">{"".join(chips)}</span>{sub}</li>'
        )
    return '<ul class="reqs">' + "".join(rows) + "</ul>" if rows else None


def coverage(blocks):
    """Which tests (their Covers) and acceptance criteria (their trailing parentheses) cite each constraint."""
    tests, crit = {}, {}
    for b in blocks:
        if b[0] != "ul":
            continue
        for _, ordered, text in b[1]:
            if m := TITEM.match(text):
                parts = TKEYS.split(m[3])
                cov = {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}.get(
                    "Covers", ""
                )
                for rid in re.findall(r"R-[A-Z0-9]+-\d+[a-z]?", cov):
                    tests.setdefault(rid, []).append(m[1])
            elif (
                ordered
                and (m := BOLD_LEAD.match(text))
                and GIVEN.match(re.sub(r"\s*\([^()]*\)\s*$", "", m[2].strip()))
            ):
                tail = re.search(r"\(([^()]*)\)\s*$", m[2].strip())
                for rid in set(re.findall(r"R-[A-Z0-9]+-\d+[a-z]?", tail[1] if tail else "")):
                    crit[rid] = crit.get(rid, 0) + 1
    return tests, crit


TERM = re.compile(r"^\*\*([^*]+?)\*\*\s*:\s*(.*)$", re.S)


CATALOG_REF = re.compile(
    r"\s*Ref:\s*(?:\[([^\]]+)\]\(([^)\s]+)\)|none\b\s*(?:\(([^)]*)\))?)\s*\.?\s*$", re.S
)


def glossary_html(items):
    """'**Term**: definition. Ref: [title](path).' as cards with the catalog/work-unit reference; 'Ref: none (...)' says so."""
    if not items or not all(TERM.match(t) for _, _, t in items):
        return None
    cards = []
    for _, _, text in items:
        m = TERM.match(text)
        body = m[2]
        a = CATALOG_REF.search(body)
        if a:
            body = body[: a.start()]
            ref = (
                f'<a class="atlas" href="{html.escape(a[2], quote=True)}">Ref \u2197 {inline_plain(a[1])}</a>'
                if a[2]
                else f'<span class="atlas none" title="{html.escape(a[3] or "", quote=True)}">Not in catalog</span>'
            )
        else:
            ref = '<span class="atlas missing">No Ref reference</span>'
        cards.append(
            f"<div><dt>{inline(m[1])}</dt><dd>{inline(body.strip())}</dd><dd>{ref}</dd></div>"
        )
    return '<dl class="glossary">' + "".join(cards) + "</dl>"


def panel_html(title, blocks):
    kind = "in" if title.lower().startswith("in") else "out"
    mark = "✓" if kind == "in" else "✕"
    return (
        f'<section class="panel scope-{kind}"><h3><span class="mark" aria-hidden="true">{mark}</span>{inline(title)}</h3>'
        + "".join(block_html(b) for b in blocks)
        + "</section>"
    )


def decision_html(title, blocks, collapsed=False):
    """A design decision (S), build point (B) or plan decision (D): a card whose bold-label paragraphs become fields,
    in order, with any list, table or code block that follows a label kept under it."""
    m = re.match(r"^([SBD]\d+[a-z]?)\.\s*(.*?)\s*(?:\*([^*]+?)\.?\*)?\s*$", title)
    did, name, kind = (m[1], m[2].rstrip("."), m[3]) if m else ("", title, None)
    pill = f'<span class="sev {severity(kind)}">{html.escape(kind)}</span>' if kind else ""
    head = (
        f"<h3>{pill}" + (f'<span class="id">{did}</span> ' if did else "") + f"{inline(name)}</h3>"
    )
    out = [
        f'<article class="concern decision k-{severity(kind)[4:] if kind else "note"}">'
        + ("" if collapsed else head)
    ]
    fields = []  # [label, [html]]

    def add(piece):
        (fields[-1][1] if fields else out).append(piece)

    for b in blocks:
        if b[0] != "p":
            add(block_html(b))
            continue
        parts = LABEL.split(b[1])
        if parts[0].strip():
            add(f"<p>{inline(parts[0].strip())}</p>")
        for label, text in zip(parts[1::2], parts[2::2], strict=False):
            fields.append([label, [f"<p>{inline(text.strip())}</p>"] if text.strip() else []])
    if collapsed:
        sel = next(
            (
                re.sub(r"<[^>]+>", "", "".join(pc))
                for lab, pc in fields
                if lab.lower() == "selected"
            ),
            "",
        )
        sel = html.unescape(sel).strip()
        peek = (
            f'<span class="peek">{html.escape(sel if len(sel) <= 150 else sel[:149].rstrip() + "…")}</span>'
            if sel
            else ""
        )
        out.append(f'<details class="fold"><summary>{head}{peek}</summary>')
    for label, pieces in fields:
        out.append(
            f'<div class="field f-{re.sub(r"[^a-z]+", "-", label.lower()).strip("-")}"><div class="fl">{html.escape(label)}</div><div class="fv">{"".join(pieces)}</div></div>'
        )
    out.append("</details></article>" if collapsed else "</article>")
    return "".join(out)


PHASES = 6


def parse_item(text):
    """'**P1.2** Output. Check: x. After: y. ‖' -> dict(id, output, check, after_text, par), or None."""
    m = ITEM.match(text)
    if not m:
        return None
    body = m[2].strip()
    par = body.endswith("‖")
    body = body.rstrip("‖").rstrip()
    after = re.search(r"\s+After:\s*(.*?)\.?$", body)
    after_text = after[1] if after else ""
    body = body[: after.start()] if after else body
    check = re.search(r"\s+Check:\s*(.*)$", body, re.S)
    return {
        "id": m[1],
        "output": (body[: check.start()] if check else body).strip(),
        "check": check[1].strip() if check else "",
        "after_text": after_text,
        "par": par,
    }


def collect_work_items(blocks):
    """The items of the 'Order of work' section as graph nodes; edges from their 'After:' ids; None if there are
    fewer than two items or the edges form a cycle (the table is then the only view)."""
    items, in_order, phase = [], False, ""
    for b in blocks:
        if b[0] == "h" and b[1] == 2:
            in_order = bool(CONTEXTS[5][1].match(b[2]))
        elif in_order and b[0] == "h" and b[1] == 3:
            phase = b[2]
        elif in_order and b[0] == "ul":
            for _, _, t in b[1]:
                it = parse_item(t)
                if it:
                    items.append({**it, "phase": phase})
    if len(items) < 2:
        return None
    ids = [i["id"] for i in items]
    last_of = {}
    for i in items:
        last_of[i["id"].split(".")[0]] = i["id"]
    for i in items:
        after = []
        for tok in re.findall(r"[A-Z]\d*\.\d+[a-z]?|\b[A-Z]\d+\b", i["after_text"]):
            tok = tok if "." in tok else last_of.get(tok, "")
            if tok in ids and tok != i["id"] and tok not in after:
                after.append(tok)
        i["after"] = after
    return items if graph_layers(items) is not None else None


DAG_JS = r"""(function(){
var root=document.getElementById('dag');if(!root)return;
var data=JSON.parse(document.getElementById('dag-data').textContent);
var by={},down={};data.nodes.forEach(function(n){by[n.id]=n;down[n.id]=[];});
data.nodes.forEach(function(n){n.after.forEach(function(a){down[a].push(n.id);});});
function reach(start,next){var seen={},stack=[start];while(stack.length){var x=stack.pop();next(x).forEach(function(y){if(!seen[y]){seen[y]=1;stack.push(y);}});}return seen;}
var detail=root.querySelector('.dag-detail'),nodes=root.querySelectorAll('.node'),edges=root.querySelectorAll('.edge'),cur=null;
var hint=detail.getAttribute('data-hint');
function line(label,text){var d=document.createElement('div');var b=document.createElement('strong');b.textContent=label+' ';d.appendChild(b);d.appendChild(document.createTextNode(text));detail.appendChild(d);}
function paint(id){cur=id;var up=id?reach(id,function(x){return by[x].after;}):{},dn=id?reach(id,function(x){return down[x];}):{};
nodes.forEach(function(g){var n=g.getAttribute('data-id');g.classList.toggle('sel',n===id);g.classList.toggle('up',!!up[n]);g.classList.toggle('down',!!dn[n]);g.classList.toggle('dim',!!id&&n!==id&&!up[n]&&!dn[n]);g.setAttribute('aria-pressed',n===id?'true':'false');});
edges.forEach(function(e){var f=e.getAttribute('data-from'),t=e.getAttribute('data-to');var on=!!id&&((f===id||up[f])&&(t===id||up[t])||(f===id||dn[f])&&(t===id||dn[t]));e.classList.toggle('on',on);e.classList.toggle('dim',!!id&&!on);});
while(detail.firstChild)detail.removeChild(detail.firstChild);
if(!id){detail.textContent=hint;return;}
var n=by[id];line(n.id+(n.par?' ‖':'')+' ·',n.phase);line('Produces:',n.output);if(n.check)line('Check:',n.check);
line('Waits for:',n.after.length?n.after.join(', '):'nothing, starts at the Build gate');line('Unblocks:',down[id].length?down[id].join(', '):'nothing, last item');}
nodes.forEach(function(g){var id=g.getAttribute('data-id');
g.addEventListener('click',function(){paint(cur===id?null:id);});
g.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();paint(cur===id?null:id);}else if(e.key==='Escape'){paint(null);}});});
root.querySelector('.dag-clear').addEventListener('click',function(){paint(null);});
})();"""


def dag_html(items):
    """The order of work as an interactive graph: nodes in columns by longest upstream chain, coloured by phase;
    selecting a node lights its upstream and downstream items and shows what it produces and checks."""
    layer = graph_layers(items)
    phases = []
    for i in items:
        if i["phase"] not in phases:
            phases.append(i["phase"])
    cols = {}
    for i in items:
        cols.setdefault(layer[i["id"]], []).append(i["id"])
    pos, width, height = vertical_layout(cols, DAG_W, DAG_H)
    svg = [
        f'<svg role="group" aria-label="Order of work: {len(items)} items, top to bottom in dependency order" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        '<defs><marker id="dag-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z"/></marker></defs>'
    ]
    for i in items:
        x2, y2 = pos[i["id"]]
        for dep in i["after"]:
            x1, y1 = pos[dep]
            x1 += DAG_W // 2
            y1 += DAG_H
            x2c = x2 + DAG_W // 2
            mid = (y1 + y2) // 2
            svg.append(
                f'<path class="edge" data-from="{html.escape(dep)}" data-to="{html.escape(i["id"])}" d="M{x1} {y1}C{x1} {mid} {x2c} {mid} {x2c} {y2}" marker-end="url(#dag-arrow)"/>'
            )
    for i in items:
        x, y = pos[i["id"]]
        ph = phases.index(i["phase"]) % PHASES
        label = re.sub(r"[`*]", "", i["output"].split(". ")[0].rstrip("."))
        label = label if len(label) <= 17 else label[:16].rstrip() + "…"
        svg.append(
            f'<g class="node ph{ph}" data-id="{html.escape(i["id"])}" tabindex="0" role="button" aria-pressed="false" aria-label="{html.escape(i["id"])}: {html.escape(label)}">'
            f"<title>{html.escape(i['id'])}: {html.escape(re.sub(r'[`*]', '', i['output']))}</title>"
            f'<rect x="{x}" y="{y}" width="{DAG_W}" height="{DAG_H}" rx="6"/>'
            f'<text class="nid" x="{x + 10}" y="{y + 18}">{html.escape(i["id"])}{" ‖" if i["par"] else ""}</text>'
            f'<text x="{x + 10}" y="{y + 35}">{html.escape(label)}</text></g>'
        )
    svg.append("</svg>")
    legend = "".join(
        f'<span class="ph{n % PHASES}">{inline(p)}</span>' for n, p in enumerate(phases)
    )
    data = json.dumps(
        {
            "nodes": [
                {
                    "id": i["id"],
                    "phase": i["phase"],
                    "output": re.sub(r"[`*]", "", i["output"]),
                    "check": re.sub(r"[`*]", "", i["check"]),
                    "after": i["after"],
                    "par": i["par"],
                }
                for i in items
            ]
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")
    return (
        '<div class="dag" id="dag"><div class="dag-bar"><span class="dag-legend">'
        + legend
        + "</span>"
        '<button type="button" class="dag-clear">Clear selection</button></div>'
        f'<div class="dag-main"><div class="graph">{"".join(svg)}</div>'
        '<aside class="dag-detail" aria-live="polite" data-hint="Select an item to light its upstream and downstream work and see what it produces, its check and what it waits for. ‖ marks items that can run in parallel.">'
        "Select an item to light its upstream and downstream work and see what it produces, its check and what it waits for. ‖ marks items that can run in parallel.</aside></div>"
        f'<script type="application/json" id="dag-data">{data}</script><script>{DAG_JS}</script></div>'
    )


STATES = ("pending", "running", "passed", "failed")
BOX_W, BOX_H, PAD = 132, 40, 12
DAG_W, DAG_H = 132, 46
SIB_GAP, LAYER_GAP = 14, 36  # between nodes of a layer, between layers (graphs run top to bottom)


def parse_graph(text):
    """Task graph: {"nodes": [{"id", "title", "state"?, "files"?, "after"?}]}; returns the node list."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ParseError("task graph", f"not valid JSON ({e})") from e
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if not isinstance(nodes, list) or not nodes:
        raise ParseError("task graph", "expected an object with a non-empty 'nodes' list")
    ids = set()
    for n, node in enumerate(nodes, 1):
        if (
            not isinstance(node, dict)
            or not isinstance(node.get("id"), str)
            or not node["id"].strip()
        ):
            raise ParseError("task graph", f"node {n} has no 'id'")
        if not isinstance(node.get("title"), str) or not node["title"].strip():
            raise ParseError("task graph", f"node '{node['id']}' has no 'title'")
        if node["id"] in ids:
            raise ParseError("task graph", f"duplicate node id '{node['id']}'")
        ids.add(node["id"])
        if node.get("state", "pending") not in STATES:
            raise ParseError(
                "task graph",
                f"node '{node['id']}' has state '{node['state']}', expected one of {', '.join(STATES)}",
            )
        for key in ("after", "files"):
            if not isinstance(node.get(key, []), list) or not all(
                isinstance(x, str) for x in node.get(key, [])
            ):
                raise ParseError(
                    "task graph", f"node '{node['id']}': '{key}' must be a list of strings"
                )
    for node in nodes:
        for dep in node.get("after", []):
            if dep not in ids:
                raise ParseError(
                    "task graph", f"node '{node['id']}' waits for unknown node '{dep}'"
                )
    layers = graph_layers(nodes)
    if layers is None:
        raise ParseError("task graph", "dependency cycle")
    return nodes


def vertical_layout(cols, w, h):
    """Top to bottom: one row per dependency layer, the nodes of a layer side by side and centred.
    Returns ({id: (x, y)}, width, height)."""
    widest = max(len(m) for m in cols.values())
    inner = widest * w + (widest - 1) * SIB_GAP
    pos = {}
    for c, members in cols.items():
        row_w = len(members) * w + (len(members) - 1) * SIB_GAP
        x0 = PAD + (inner - row_w) // 2
        for r, nid in enumerate(members):
            pos[nid] = (x0 + r * (w + SIB_GAP), PAD + c * (h + LAYER_GAP))
    return pos, PAD * 2 + inner, PAD * 2 + len(cols) * h + (len(cols) - 1) * LAYER_GAP


def graph_layers(nodes):
    """Layer of each node = longest chain of upstream nodes; None if there is a cycle."""
    by_id = {n["id"]: n for n in nodes}
    layer, visiting = {}, set()

    def depth(i):
        if i in layer:
            return layer[i]
        if i in visiting:
            raise RecursionError
        visiting.add(i)
        layer[i] = max((depth(d) + 1 for d in by_id[i].get("after", [])), default=0)
        visiting.discard(i)
        return layer[i]

    try:
        for n in nodes:
            depth(n["id"])
    except RecursionError:
        return None
    return layer


def graph_html(nodes):
    layer = graph_layers(nodes)
    cols = {}
    for n in nodes:
        cols.setdefault(layer[n["id"]], []).append(n["id"])
    pos, width, height = vertical_layout(cols, BOX_W, BOX_H)
    svg = [
        f'<svg role="img" aria-label="Task graph: {len(nodes)} nodes, top to bottom in dependency order" width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z"/></marker></defs>'
    ]
    for n in nodes:
        x2, y2 = pos[n["id"]]
        for dep in n.get("after", []):
            x1, y1 = pos[dep]
            x1 += BOX_W // 2
            y1 += BOX_H
            x2c = x2 + BOX_W // 2
            mid = (y1 + y2) // 2
            svg.append(
                f'<path class="edge" d="M{x1} {y1}C{x1} {mid} {x2c} {mid} {x2c} {y2}" marker-end="url(#arrow)"/>'
            )
    for n in nodes:
        x, y = pos[n["id"]]
        st = n.get("state", "pending")
        svg.append(
            f'<g class="node st-{st}"><rect x="{x}" y="{y}" width="{BOX_W}" height="{BOX_H}" rx="6"/>'
            f'<text x="{x + BOX_W // 2}" y="{y + 17}" text-anchor="middle">{html.escape(n["id"][:18])}</text>'
            f'<text x="{x + BOX_W // 2}" y="{y + 32}" text-anchor="middle">{st}</text></g>'
        )
    svg.append("</svg>")
    head = ["ID", "Node", "State", "Waits for", "Files"]
    rows = [
        [
            n["id"],
            n["title"],
            n.get("state", "pending"),
            ", ".join(n.get("after", [])) or "\u2013",
            ", ".join(f"`{f}`" for f in n.get("files", [])) or "\u2013",
        ]
        for n in nodes
    ]
    table = table_html(head, rows)
    return (
        '<h2 id="task-graph">Task graph</h2>'
        "<p>One node per child task, one edge where a node uses another's output. Read from top to bottom; a node starts only when everything above it that it waits for has passed.</p>"
        f'<div class="graph">{"".join(svg)}</div>{table}'
    )


GAME_ITEM = re.compile(
    r"^\*\*([AKF]\d+)\*\*\s+(.*)$", re.S
)  # A: must be aware, K: decide, F: reflect
GAME_POSITIONS = ("agree", "disagree", "defer")
GAME_POINTS = {"A": 10, "K": 20, "F": 15}
GAME_LEVELS = (
    (0, "Curious"),
    (25, "Reader"),
    (50, "Reviewer"),
    (75, "Skeptic"),
    (100, "Review champion"),
)
GAME_CSS = """
  .tabs { display: flex; gap: 4px; margin: 24px 0 0; border-bottom: 1px solid var(--line); }
  .tabs button { font: inherit; font-weight: 600; padding: 10px 18px; border: 0; border-bottom: 3px solid transparent; background: none; color: var(--muted); cursor: pointer; margin-bottom: -1px; }
  .tabs button:hover { color: var(--fg); }
  .tabs button[aria-selected="true"] { color: var(--fg); border-bottom-color: var(--accent); }
  .tabs .tab-score { font-size: 0.8rem; font-weight: 400; color: var(--muted); margin-left: 6px; }
  .tabpanel[hidden] { display: none; }
  /* Review game: its own arcade palette, independent of the document theme. */
  .game {
    --g-ink: #0a0d1c; --g-panel: #1b2042; --g-panel2: #262c58; --g-line: #3d4578;
    --g-text: #f2f1ff; --g-muted: #a9b0dc;
    --g-cyan: #5fe1f0; --g-amber: #ffc857; --g-pink: #ff7aa8; --g-green: #63e08f; --g-violet: #b79cff; --g-red: #ff7b7b;
    position: relative; overflow: hidden; margin-top: 24px; max-width: 760px; padding: 28px 28px 32px;
    border: 2px solid var(--g-line); border-radius: 24px; color: var(--g-text); font-family: var(--font-body);
    background: radial-gradient(circle at 88% 0%, rgba(183,156,255,.28), transparent 42%), radial-gradient(circle at 0% 100%, rgba(95,225,240,.2), transparent 46%), linear-gradient(150deg, #171a33, #241a45 55%, #12253d);
    box-shadow: 0 10px 0 var(--g-ink), 0 28px 56px rgba(0,0,0,.4);
  }
  .game::before { content: ""; position: absolute; inset: 0; pointer-events: none; opacity: .5;
    background-image: radial-gradient(circle, rgba(255,255,255,.09) 1px, transparent 1.5px); background-size: 22px 22px; }
  .game > * { position: relative; }
  .game a { color: var(--g-cyan); }
  .game code { background: rgba(255,255,255,.1); border-color: rgba(255,255,255,.2); color: #ffe9a8; }
  .game .id { white-space: nowrap; flex-shrink: 0; align-self: flex-start; background: var(--g-amber); color: #2a1c00; border-color: transparent; font-weight: 700; }
  .game .id:hover, .game .id:focus-visible { background: var(--g-cyan); color: #04262d; }
  .game .text .id, .game .lesson-text .id { background: transparent; color: var(--g-cyan); border-color: rgba(95,225,240,.45); font-weight: 600; }
  .game .decisions .text > .id:first-child { background: var(--g-amber); color: #2a1c00; border-color: transparent; }
  .game .meta .id { background: rgba(255,200,87,.16); color: var(--g-amber); border-color: rgba(255,200,87,.5); font-weight: 600; }
  .game .meta .id:hover, .game .meta .id:focus-visible { background: var(--g-amber); color: #2a1c00; }
  .game h3 { font-family: "Fredoka", var(--font-body); font-weight: 600; font-size: 1.2rem; margin: 0 0 12px; display: flex; align-items: center; flex-wrap: wrap; gap: 10px; color: var(--g-text); }
  .game .step { display: inline-grid; place-items: center; width: 1.9em; height: 1.9em; border-radius: 50%; background: var(--g-cyan); color: #04262d; font-family: "Fredoka", var(--font-body); font-weight: 700; font-size: 0.85em; box-shadow: 0 3px 0 rgba(0,0,0,.35); }
  #step-1 .step { background: var(--g-green); color: #052a14; }
  #step-2 .step { background: var(--g-pink); color: #38071a; }
  #step-3 .step { background: var(--g-violet); color: #1c0d3d; }
  .game .hint { font-family: var(--font-body); font-size: 0.85rem; font-weight: 400; color: var(--g-muted); }
  .game .count { font-family: "Fredoka", var(--font-body); font-size: 0.82rem; font-weight: 600; color: var(--g-amber); background: rgba(10,13,28,.6); border: 1px solid var(--g-line); border-radius: 999px; padding: 2px 11px; margin-left: auto; font-variant-numeric: tabular-nums; }
  /* Title screen */
  .quest { text-align: center; padding: 14px 10px 10px; }
  .quest .eyebrow { display: inline-block; color: var(--g-cyan); background: rgba(95,225,240,.14); border: 1px solid rgba(95,225,240,.45); border-radius: 999px; padding: 4px 14px; margin: 0; }
  .quest .quest-title { font-family: "Fredoka", var(--font-body); font-weight: 700; font-size: clamp(1.7rem, 4vw, 2.5rem); line-height: 1.12; margin: 14px auto 12px; max-width: 15em;
    background: linear-gradient(90deg, #ffe08a, #ff9cc2 48%, #8fe9ff); -webkit-background-clip: text; background-clip: text; color: transparent; }
  .quest .quest-lede { color: var(--g-muted); max-width: 36em; margin: 0 auto 22px; font-size: 1rem; }
  .quest .points { list-style: none; padding: 0; margin: 0 auto 22px; display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; max-width: 560px; }
  .quest .points li { background: rgba(255,255,255,.05); border: 1px solid var(--g-line); border-radius: 14px; padding: 12px 8px 10px; display: grid; gap: 2px; }
  .quest .points b { font-family: "Fredoka", var(--font-body); font-weight: 700; font-size: 1.75rem; line-height: 1; }
  .quest .points span { font-size: 0.8rem; color: var(--g-muted); }
  .quest .points li:nth-child(1) b { color: var(--g-cyan); } .quest .points li:nth-child(2) b { color: var(--g-pink); } .quest .points li:nth-child(3) b { color: var(--g-amber); }
  .path { list-style: none; padding: 0; margin: 0 auto 24px; display: flex; max-width: 560px; }
  .path li { flex: 1; position: relative; display: grid; justify-items: center; gap: 6px; font-family: "Fredoka", var(--font-body); font-size: 0.82rem; color: var(--g-muted); }
  .path li:not(:last-child)::after { content: ""; position: absolute; top: 1.05rem; left: calc(50% + 1.5rem); right: calc(-50% + 1.5rem); border-top: 3px dotted var(--g-line); }
  .path .dot { width: 2.1rem; height: 2.1rem; border-radius: 50%; display: grid; place-items: center; font-weight: 700; color: #04262d; background: var(--g-cyan); box-shadow: 0 3px 0 rgba(0,0,0,.35); }
  .path li:nth-child(2) .dot { background: var(--g-green); color: #052a14; } .path li:nth-child(3) .dot { background: var(--g-pink); color: #38071a; }
  .path li:nth-child(4) .dot { background: var(--g-violet); color: #1c0d3d; }
  .path li:nth-child(5) .dot { background: linear-gradient(180deg, #ffe08a, #ffb84d); color: #3a2400; }
  .quest .quest-resume { color: var(--g-green); font-weight: 600; margin: 0 0 14px; }
  /* Buttons */
  .game button.action { font-family: "Fredoka", var(--font-body); font-weight: 600; font-size: 0.95rem; padding: 9px 18px; border-radius: 12px; border: 0; cursor: pointer; color: #04262d;
    background: linear-gradient(180deg, #7feaf5, #38bfd0); box-shadow: 0 4px 0 #1b7f8c; transition: transform .12s, box-shadow .12s, filter .12s; }
  .game button.action:hover { transform: translateY(-1px); filter: brightness(1.06); }
  .game button.action:active { transform: translateY(3px); box-shadow: 0 1px 0 #1b7f8c; }
  .game button.action:disabled { opacity: .45; cursor: not-allowed; transform: none; filter: none; }
  .game button.action.big { font-size: 1.15rem; padding: 14px 34px; border-radius: 16px; }
  #game-start { font-size: 1.2rem; padding: 14px 38px; color: #2a1400; background: linear-gradient(180deg, #ffe08a, #ffa94d); box-shadow: 0 6px 0 #a3541a; }
  #game-start::before { content: "\\25b6"; margin-right: 10px; font-size: 0.85em; }
  #game-start:active { box-shadow: 0 2px 0 #a3541a; }
  #game-finish { color: #1c0d3d; background: linear-gradient(180deg, #d3beff, #9f7dff); box-shadow: 0 5px 0 #5b3fb0; }
  #game-finish:active { box-shadow: 0 1px 0 #5b3fb0; }
  .game button.action.ghost { background: rgba(255,255,255,.06); color: var(--g-text); box-shadow: 0 3px 0 var(--g-line); border: 1px solid var(--g-line); }
  /* HUD */
  .hud { display: flex; align-items: center; gap: 14px; padding: 14px 18px; background: rgba(10,13,28,.6); border: 1px solid var(--g-line); border-radius: 18px; }
  .hud-level { font-family: "Fredoka", var(--font-body); font-weight: 600; font-size: 1rem; color: #2a1c00; padding: 5px 16px 5px 12px; border-radius: 999px; background: linear-gradient(180deg, #ffe08a, #ffb84d); box-shadow: 0 3px 0 #a66a12; white-space: nowrap; transition: transform .25s; }
  .hud-level::before { content: "\\2605"; margin-right: 6px; }
  .hud-level.up { transform: scale(1.18) rotate(-2deg); }
  .hud-bar { flex: 1; height: 16px; background: #0c1024; border: 2px solid var(--g-line); border-radius: 999px; overflow: hidden; }
  .hud-bar > div { height: 100%; width: 0; border-radius: 999px; background: linear-gradient(90deg, var(--g-cyan), var(--g-violet), var(--g-pink)); box-shadow: 0 0 12px rgba(183,156,255,.7); transition: width .35s; }
  .hud-score { font-family: "Fredoka", var(--font-body); font-weight: 600; font-variant-numeric: tabular-nums; color: var(--g-amber); background: rgba(255,255,255,.07); border-radius: 999px; padding: 4px 13px; font-size: 0.9rem; white-space: nowrap; }
  /* Badges as medals */
  .badges { list-style: none; display: flex; flex-wrap: wrap; gap: 8px; padding: 0; margin: 14px 0 0; }
  .badges li { display: flex; align-items: center; gap: 8px; font-family: "Fredoka", var(--font-body); font-size: 0.85rem; padding: 6px 14px 6px 8px; border-radius: 999px; border: 1px solid var(--g-line); color: var(--g-muted); background: rgba(255,255,255,.04); transition: transform .25s; }
  .badges li::before { content: "\\2605"; display: inline-grid; place-items: center; width: 20px; height: 20px; border-radius: 50%; font-size: 0.7rem; color: var(--g-muted); background: rgba(255,255,255,.08); }
  .badges li.earned { color: #2a1c00; background: linear-gradient(180deg, #ffe08a, #ffc857); border-color: #ffc857; font-weight: 600; box-shadow: 0 3px 0 #a66a12; }
  .badges li.earned::before { color: #ffc857; background: #2a1c00; }
  .badges li.just { transform: scale(1.14) rotate(-3deg); }
  /* Steps */
  .stepbox { margin-top: 18px; padding: 16px 18px 18px; background: rgba(10,13,28,.38); border: 1px solid var(--g-line); border-radius: 18px; transition: opacity .25s; }
  .stepbox.locked { opacity: .5; border-style: dashed; }
  .stepbox .lockmsg { display: none; margin: 0 0 10px; font-size: 0.85rem; color: var(--g-amber); font-style: italic; }
  .stepbox .lockmsg::before { content: "LOCKED"; font-style: normal; font-weight: 700; font-size: 0.7rem; letter-spacing: .08em; margin-right: 8px; padding: 1px 7px; border-radius: 999px; background: rgba(255,200,87,.18); border: 1px solid rgba(255,200,87,.5); }
  .stepbox.locked .lockmsg { display: block; }
  .game ul.aware, .game ul.decisions { list-style: none; padding: 0; margin: 0; display: grid; gap: 9px; }
  .game .aware li, .game .decisions li { padding: 12px 15px; border: 1px solid var(--g-line); border-left: 4px solid var(--g-line); border-radius: 12px; background: rgba(255,255,255,.055); transition: border-color .2s, background .2s, transform .15s, box-shadow .15s; }
  .game .aware li:hover, .game .decisions li:hover { transform: translateY(-2px); box-shadow: 0 6px 14px rgba(0,0,0,.25); border-left-color: var(--g-cyan); }
  .game .meta { margin: 6px 0 0; font-size: 0.85rem; color: var(--g-muted); }
  .game .meta b { font-weight: 600; text-transform: uppercase; font-size: 0.72rem; letter-spacing: 0.05em; margin-right: 4px; color: var(--g-cyan); }
  .game .answer .meta { margin: 6px 0 0; }
  .game .aware li:has(input:checked), .game .decisions li.answered { border-left-color: var(--g-green); background: rgba(99,224,143,.13); }
  .game .aware li:has(input:checked) .q { color: var(--g-muted); }
  .game .decisions .text { margin: 0 0 10px; }
  .game .positions { display: flex; gap: 8px; flex-wrap: wrap; }
  .game .positions label { font-family: "Fredoka", var(--font-body); font-weight: 500; border: 1px solid var(--g-line); border-radius: 999px; padding: 4px 16px; cursor: pointer; font-size: 0.9rem; background: rgba(255,255,255,.07); color: var(--g-text); transition: transform .12s, border-color .12s; }
  .game .positions label:hover { transform: translateY(-1px); border-color: var(--g-cyan); }
  .game .positions label:has(input:checked) { color: var(--g-ink); border-color: transparent; }
  .game .positions label:has(input[value="agree"]:checked) { background: var(--g-green); box-shadow: 0 3px 0 #1d7a41; }
  .game .positions label:has(input[value="disagree"]:checked) { background: var(--g-red); box-shadow: 0 3px 0 #9c2f2f; }
  .game .positions label:has(input[value="defer"]:checked) { background: var(--g-amber); box-shadow: 0 3px 0 #a66a12; }
  .game .positions input { position: absolute; opacity: 0; pointer-events: none; }
  /* Reflection card */
  .game .reflect { padding: 20px 22px; background: linear-gradient(145deg, #2a2f5e, #1e2248); border: 2px solid var(--g-line); border-top: 5px solid var(--g-cyan); border-radius: 18px; box-shadow: 0 8px 0 var(--g-ink), 0 16px 30px rgba(0,0,0,.35); perspective: 800px; }
  .game .reflect.back { background: repeating-linear-gradient(45deg, rgba(255,255,255,.04) 0 9px, transparent 9px 18px), linear-gradient(145deg, #2a2f5e, #1e2248); }
  .game .reflect.back .reflect-text { font-family: var(--font-body); font-size: 1rem; font-style: italic; color: var(--g-muted); }
  .game .card-label { font-family: "Fredoka", var(--font-body); font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.1em; color: var(--g-cyan); margin: 0 0 8px; display: flex; gap: 8px; align-items: center; }
  .game .card-label .id:empty { display: none; }
  .game .reflect-text { font-family: var(--font-display); font-size: 1.3rem; line-height: 1.45; margin: 0 0 16px; min-height: 3.6em; color: var(--g-text); }
  .game .reflect.flip .reflect-text, .game .reflect.flip .card-label { animation: gflip .45s ease; }
  @keyframes gflip { from { transform: rotateY(80deg); opacity: 0; } to { transform: none; opacity: 1; } }
  .game .lesson-card { padding: 18px 22px; background: linear-gradient(145deg, #1f3a4a, #1a2547); border: 2px solid var(--g-line); border-top: 5px solid var(--g-cyan); border-radius: 18px; box-shadow: 0 8px 0 var(--g-ink), 0 16px 30px rgba(0,0,0,.3); }
  .game ol.lessons { list-style: none; padding: 0; margin: 0 0 12px; }
  .game .lesson { margin: 0; }
  .game .lesson-context { font-size: 0.95rem; line-height: 1.55; color: var(--g-muted); margin: 0 0 12px; padding-left: 12px; border-left: 3px solid var(--g-line); }
  .game .lesson-text { font-family: var(--font-display); font-size: 1.2rem; line-height: 1.5; margin: 0 0 14px; min-height: 3em; }
  .game .check-q { display: flex; gap: 10px; align-items: flex-start; cursor: pointer; }
  .game .check-q input { width: 20px; height: 20px; margin: 1px 0 0; flex-shrink: 0; accent-color: var(--g-green); cursor: pointer; }
  .game .check-q .text { flex: 1; min-width: 0; }
  .game .reveal { font-family: "Fredoka", var(--font-body); font-weight: 500; font-size: 0.82rem; padding: 3px 12px; margin: 8px 0 0 30px; border-radius: 999px; border: 1px solid rgba(95,225,240,.5); background: rgba(95,225,240,.12); color: var(--g-cyan); cursor: pointer; }
  .game .reveal:hover { background: var(--g-cyan); color: #04262d; }
  .game .answer { display: block; margin: 8px 0 0 30px; padding: 10px 12px; border-left: 3px solid var(--g-cyan); background: rgba(95,225,240,.07); border-radius: 0 8px 8px 0; }
  .game .answer[hidden] { display: none; }
  .game .answer-fact { font-weight: 600; }
  .game .sources { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .game .src-label { font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.08em; color: var(--g-muted); }
  .game button.source { font-family: "Fredoka", var(--font-body); font-weight: 500; font-size: 0.85rem; padding: 3px 12px; border-radius: 999px; border: 1px solid rgba(255,200,87,.55); background: rgba(255,200,87,.14); color: var(--g-amber); cursor: pointer; }
  .game button.source:hover { background: var(--g-amber); color: #2a1c00; }
  .game .lesson-dots { display: flex; gap: 7px; margin: 0 0 14px; }
  .game .lesson-dots i { width: 10px; height: 10px; border-radius: 50%; background: var(--g-line); }
  .game .lesson-dots i.on { background: var(--g-green); } .game .lesson-dots i.cur { outline: 2px solid var(--g-cyan); outline-offset: 2px; }
  .game .lesson-nav { display: flex; gap: 8px; margin-top: 14px; }
  #lesson-skip { margin-top: 12px; }
  .back-pill { position: fixed; right: 20px; bottom: 20px; z-index: 50; font-family: "Fredoka", var(--font-body); font-weight: 600; padding: 10px 18px; border-radius: 999px; border: 0; cursor: pointer; color: #2a1400; background: linear-gradient(180deg, #ffe08a, #ffa94d); box-shadow: 0 5px 0 #a3541a, 0 10px 24px rgba(0,0,0,.3); }
  .back-pill[hidden] { display: none; }
  .flash { outline: 3px solid #ffc857; outline-offset: 5px; border-radius: 6px; }
  .modal { position: fixed; inset: 0; z-index: 70; display: flex; align-items: center; justify-content: center; padding: 20px; background: rgba(6,8,18,.72); }
  .modal[hidden] { display: none; }
  .modal-box { width: min(840px, 100%); max-height: 86vh; overflow: auto; background: var(--bg); color: var(--fg); border: 1px solid var(--line); border-radius: 16px; box-shadow: 0 24px 60px rgba(0,0,0,.45); outline: none; }
  .modal-head { position: sticky; top: 0; z-index: 2; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 18px; background: var(--surface); border-bottom: 1px solid var(--line); }
  .modal-ref { font-family: var(--font-mono); font-size: 0.8rem; font-weight: 700; padding: 2px 8px; border-radius: 4px; background: var(--accent); color: var(--surface); }
  .modal-title { font-family: var(--font-display); font-size: 1.05rem; margin: 0; flex: 1; min-width: 0; }
  .modal-actions { display: flex; gap: 8px; }
  .modal-actions button { font: inherit; font-size: 0.85rem; font-weight: 600; padding: 6px 14px; border-radius: 8px; border: 1px solid var(--line); background: var(--bg); color: var(--fg); cursor: pointer; }
  .modal-actions button:hover { border-color: var(--accent); }
  #modal-close { background: var(--accent); color: var(--surface); border-color: var(--accent); }
  .modal-body { padding: 18px 22px 24px; }
  .modal-body > :first-child { margin-top: 0; }
  .modal-body h2 { margin-top: 0; }
  .game .finish { margin-top: 26px; }
  .game .result { margin-top: 16px; padding: 22px 20px; border: 2px solid var(--g-amber); border-radius: 18px; background: rgba(10,13,28,.6); text-align: center; }
  .game .result h4 { font-family: "Fredoka", var(--font-body); font-weight: 700; font-size: 1.7rem; margin: 0 0 4px; background: linear-gradient(90deg, #ffe08a, #ff9cc2); -webkit-background-clip: text; background-clip: text; color: transparent; }
  .game .stars { font-size: 1.9rem; letter-spacing: 5px; color: var(--g-amber); margin: 0 0 4px; }
  .game .result .meta-line { margin: 0 0 12px; color: var(--g-muted); }
  .game .scoreboard { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; margin: 14px 0 4px; }
  .game .stat { background: rgba(255,255,255,.05); border: 1px solid var(--g-line); border-radius: 12px; padding: 10px 6px; display: grid; gap: 2px; }
  .game .stat b { font-family: "Fredoka", var(--font-body); font-size: 1.35rem; line-height: 1.1; color: var(--g-amber); font-variant-numeric: tabular-nums; }
  .game .stat span { font-size: 0.78rem; color: var(--g-muted); }
  .game .result h5 { font-family: "Fredoka", var(--font-body); font-size: 0.9rem; text-transform: uppercase; letter-spacing: 0.07em; color: var(--g-cyan); margin: 18px 0 8px; text-align: left; }
  .game .result-pos, .game .result-reflect { list-style: none; padding: 0; margin: 0; display: grid; gap: 6px; text-align: left; }
  .game .result-pos li, .game .result-reflect li { display: flex; gap: 10px; align-items: flex-start; padding: 8px 12px; background: rgba(255,255,255,.05); border: 1px solid var(--g-line); border-radius: 10px; font-size: 0.92rem; }
  .game .result-pos .q { flex: 1; min-width: 0; }
  .game .pos-chip { font-family: "Fredoka", var(--font-body); font-weight: 600; font-size: 0.8rem; padding: 2px 11px; border-radius: 999px; white-space: nowrap; }
  .game .pos-chip.agree { background: var(--g-green); color: #06240f; }
  .game .pos-chip.disagree { background: var(--g-red); color: #2b0707; }
  .game .pos-chip.defer { background: var(--g-amber); color: #2a1c00; }
  .game .pos-chip.none { background: rgba(255,255,255,.08); color: var(--g-muted); }
  .game .result-hint { color: var(--g-muted); font-size: 0.82rem; margin: 12px 0 0; }
  .game .result .actions { display: flex; gap: 8px; justify-content: center; margin-top: 12px; }
  /* Feedback */
  .toast { position: fixed; left: 50%; bottom: 28px; transform: translateX(-50%); z-index: 60; padding: 11px 22px; border-radius: 999px; background: linear-gradient(180deg, #ffe08a, #ffc857); color: #2a1400; font-family: "Fredoka", var(--font-body); font-weight: 600; box-shadow: 0 5px 0 #a66a12, 0 10px 28px rgba(0,0,0,.35); pointer-events: none; }
  .toast.pop { animation: gtoast 2.6s ease forwards; }
  @keyframes gtoast { 0% { opacity: 0; transform: translate(-50%, 14px) scale(.9); } 10% { opacity: 1; transform: translate(-50%, 0) scale(1.06); } 20%, 80% { opacity: 1; transform: translate(-50%, 0) scale(1); } 100% { opacity: 0; transform: translate(-50%, -6px); } }
  #game-confetti { position: fixed; inset: 0; pointer-events: none; overflow: hidden; z-index: 55; }
  #game-confetti i { position: absolute; top: -16px; width: 9px; height: 14px; border-radius: 2px; animation: gconf 2.4s ease-in forwards; }
  @keyframes gconf { to { transform: translateY(108vh) rotate(720deg); opacity: .85; } }
  @media (max-width: 560px) { .quest .points { grid-template-columns: 1fr; } .path { display: none; } .hud { flex-wrap: wrap; } }
  @media (prefers-reduced-motion: reduce) { .toast.pop, .game .reflect.flip .reflect-text, .game .reflect.flip .card-label, #game-confetti i { animation: none; } #game-confetti { display: none; } }
"""
GAME_JS = r"""(function(){
var root=document.getElementById('review-game');
var doc=document.getElementById('panel-doc'),gamePanel=document.getElementById('panel-game');
var tabDoc=document.getElementById('tab-doc'),tabGame=document.getElementById('tab-game');
function show(which){var g=which==='game';if(doc)doc.hidden=g;if(gamePanel)gamePanel.hidden=!g;
tabDoc.setAttribute('aria-selected',String(!g));tabGame.setAttribute('aria-selected',String(g));
var bk=document.getElementById('game-back');if(bk&&g)bk.hidden=true;}
if(tabDoc&&tabGame){tabDoc.addEventListener('click',function(){show('doc');});tabGame.addEventListener('click',function(){show('game');});
if(location.hash==='#review-game')show('game');}
document.addEventListener('click',function(e){if(e.target.closest&&e.target.closest('#game-back'))show('game');});
if(!root)return;
var items=JSON.parse(document.getElementById('reflect-items').textContent);
var PTS={A:10,K:20,F:15};
var LEVELS=[[0,'Curious'],[25,'Reader'],[50,'Reviewer'],[75,'Skeptic'],[100,'Review champion']];
var BADGES={scholar:'Scholar',eagle:'Eagle eyes',arbiter:'Arbiter',mirror:'Mirror',champion:'Review champion'};
var aware=Array.prototype.slice.call(root.querySelectorAll('input[data-game="aware"]'));
var decs=Array.prototype.slice.call(root.querySelectorAll('.decisions li'));
var KEY='review-game:'+(location.pathname&&location.pathname!=='/'?location.pathname:root.getAttribute('data-doc')||'doc');
var state={a:{},k:{},f:{},l:{},skip:false,started:false,t:0};
try{var saved=localStorage.getItem(KEY);if(saved){var o=JSON.parse(saved);if(o&&o.a&&o.k&&o.f)state=o;}}catch(e){}
if(!state.l)state.l={};
function save(){try{localStorage.setItem(KEY,JSON.stringify(state));}catch(e){}}
var intro=document.getElementById('game-intro'),board=document.getElementById('game-board');
var toastEl=document.getElementById('game-toast'),toastTimer=null;
function toast(msg){if(!toastEl)return;toastEl.textContent=msg;toastEl.hidden=false;toastEl.classList.remove('pop');void toastEl.offsetWidth;toastEl.classList.add('pop');
clearTimeout(toastTimer);toastTimer=setTimeout(function(){toastEl.hidden=true;},2600);}
var out=document.getElementById('reflect-text'),btn=document.getElementById('reflect-next'),cn=document.getElementById('reflect-n'),card=document.getElementById('reflect-card');
var lessons=Array.prototype.slice.call(root.querySelectorAll('.lesson')),cur=0;
function learnedCount(){return lessons.filter(function(li){return state.l[li.getAttribute('data-id')];}).length;}
function showLesson(i,announce){if(!lessons.length)return;cur=Math.max(0,Math.min(lessons.length-1,i));
lessons.forEach(function(li,n){li.hidden=n!==cur;});state.l[lessons[cur].getAttribute('data-id')]=true;
var ln=document.getElementById('lesson-n');if(ln)ln.textContent=cur+1;
var pv=document.getElementById('lesson-prev'),nx=document.getElementById('lesson-next');if(pv)pv.disabled=cur===0;
if(nx)nx.textContent=cur===lessons.length-1?'Finish the lessons':'Next lesson';
Array.prototype.forEach.call(root.querySelectorAll('#lesson-dots i'),function(d,n){d.classList.toggle('cur',n===cur);d.classList.toggle('on',!!state.l[lessons[n].getAttribute('data-id')]);});
score(!!announce);}
function findSource(ref){var d=document.getElementById('panel-doc');if(!d)return null;
var ids=Array.prototype.slice.call(d.querySelectorAll('.id')).filter(function(e){return e.textContent===ref;});
if(ids.length){var pk=ids.filter(function(e){return e.closest('summary,h3,h4');})[0]||ids.filter(function(e){return e.parentNode&&e.parentNode.firstElementChild===e;})[0]||ids[0];return pk.closest('details,.concern,li,tr,p')||pk;}
var low=ref.toLowerCase();return Array.prototype.slice.call(d.querySelectorAll('h2')).filter(function(x){return x.textContent.toLowerCase().indexOf(low)>=0;})[0]||null;}
function reveal(ref){var t=findSource(ref);if(!t)return null;
var d=t;while(d){if(d.tagName==='DETAILS')d.open=true;d=d.parentElement;}
t.scrollIntoView({behavior:'smooth',block:'center'});t.classList.add('flash');setTimeout(function(){t.classList.remove('flash');},2600);return t;}
var modal,mbody,mtitle,mref,mclose;
function grab(){modal=document.getElementById('source-modal');mbody=document.getElementById('modal-body');mtitle=document.getElementById('modal-title');mref=document.getElementById('modal-ref');mclose=document.getElementById('modal-close');}
var currentRef='',lastFocus=null;
function modalContent(ref){var t=findSource(ref);if(!t)return null;
var box=document.createElement('div'),title=ref;
if(/^H[1-3]$/.test(t.tagName)){title=t.textContent.trim();box.appendChild(t.cloneNode(true));
var sib=t.nextElementSibling;while(sib&&!/^H[12]$/.test(sib.tagName)){box.appendChild(sib.cloneNode(true));sib=sib.nextElementSibling;}}
else{var h=t.querySelector('h3,h4');if(h){var hc=h.cloneNode(true);Array.prototype.forEach.call(hc.querySelectorAll('.sev,.id'),function(x){x.remove();});title=hc.textContent.trim()||ref;}box.appendChild(t.cloneNode(true));}
Array.prototype.forEach.call(box.querySelectorAll('[id]'),function(el){el.removeAttribute('id');});
Array.prototype.forEach.call(box.querySelectorAll('details'),function(d){d.open=true;});
Array.prototype.forEach.call(box.querySelectorAll('.id[title]'),function(el){el.setAttribute('data-tip',el.getAttribute('title'));el.removeAttribute('title');});
return {node:box,title:title};}
function openSource(ref){grab();var c=modalContent(ref);if(!c||!modal){toast('Could not find '+ref+' in the document');return;}
currentRef=ref;mref.textContent=ref;mtitle.textContent=c.title;mbody.innerHTML='';mbody.appendChild(c.node);
var hit=Array.prototype.slice.call(mbody.querySelectorAll('.id')).filter(function(e){return e.textContent===ref;})[0];
if(hit){var card=hit.closest('article,li,tr,p,details')||hit.parentElement;if(card)card.classList.add('flash');}
lastFocus=document.activeElement;modal.hidden=false;if(mclose)mclose.focus();}
function closeModal(){grab();if(!modal||modal.hidden)return;modal.hidden=true;mbody.innerHTML='';if(lastFocus&&lastFocus.focus)lastFocus.focus();}
function jump(ref){closeModal();if(!findSource(ref)){toast('Could not find '+ref+' in the document');return;}
show('doc');var bk=document.getElementById('game-back');if(bk)bk.hidden=false;setTimeout(function(){reveal(ref);},50);}
root.addEventListener('click',function(e){var b=e.target.closest?e.target.closest('.source'):null;if(b){openSource(b.getAttribute('data-ref'));return;}
var rv=e.target.closest?e.target.closest('.reveal'):null;if(rv){var a=document.getElementById(rv.getAttribute('aria-controls'));if(!a)return;var show=a.hidden;a.hidden=!show;rv.textContent=show?'Hide answer':'Show answer';rv.setAttribute('aria-expanded',String(show));}});
document.addEventListener('click',function(e){var t=e.target;if(!t||!t.closest)return;
if(t.closest('#modal-close'))closeModal();else if(t.closest('#modal-open-doc'))jump(currentRef);else if(t.id==='source-modal')closeModal();});
document.addEventListener('keydown',function(e){if(e.key==='Escape')closeModal();});
var last='',prevPts=-1,prevLevel=-1,prevBadges={},lastPts=0,lastLevel='Curious';
function levelIdx(pct){var n=0;for(var i=0;i<LEVELS.length;i++)if(pct>=LEVELS[i][0])n=i;return n;}
function drawnIds(){return items.filter(function(x){return state.f[x.id];}).map(function(x){return x.id;});}
function pick(){if(!items.length)return;if(document.getElementById('step-3')&&document.getElementById('step-3').classList.contains('locked'))return;
var fresh=items.filter(function(x){return !state.f[x.id];});
var pool=fresh.length?fresh:items;
var c=pool[Math.floor(Math.random()*pool.length)];
if(pool.length>1&&c.id===last)c=pool[(pool.indexOf(c)+1)%pool.length];
last=c.id;
var isNew=!state.f[c.id];state.f[c.id]=true;
out.textContent=c.text;cn.textContent=c.id;
if(card){card.classList.remove('back');card.classList.remove('flip');void card.offsetWidth;card.classList.add('flip');}
save();
score(false);
toast(isNew?'+'+PTS.F+' pts \u00b7 new reflection card':'Card '+c.id+' \u00b7 already drawn');}
if(btn)btn.addEventListener('click',pick);
function setLock(id,locked){var el=document.getElementById(id);if(!el)return;el.classList.toggle('locked',locked);
Array.prototype.forEach.call(el.querySelectorAll('input,button'),function(i){i.disabled=locked;});}
function confetti(){var box=document.getElementById('game-confetti');if(!box)return;
var colors=['#1f5f7a','#2d6a3e','#8a4b00','#6b3fa0','#8c1d18'];
for(var i=0;i<48;i++){var d=document.createElement('i');d.style.left=(Math.random()*100)+'%';d.style.background=colors[i%colors.length];d.style.animationDelay=(Math.random()*0.4)+'s';d.style.transform='rotate('+Math.floor(Math.random()*180)+'deg)';box.appendChild(d);}
setTimeout(function(){box.innerHTML='';},3000);}
function score(announce){
var a=aware.filter(function(c){return c.checked;}).length,k=0;
aware.forEach(function(c){if(c.checked)state.a[c.value]=true;else delete state.a[c.value];});
decs.forEach(function(li){var id=li.getAttribute('data-id'),r=li.querySelector('input:checked');li.classList.toggle('answered',!!r);if(r){k++;state.k[id]=r.value;}else{delete state.k[id];}});
var f=drawnIds().length;
var learned=learnedCount(),learnDone=!lessons.length||learned===lessons.length||!!state.skip;
var maxA=aware.length*PTS.A,maxK=decs.length*PTS.K,maxF=items.length*PTS.F;
var pts=a*PTS.A+k*PTS.K+f*PTS.F,total=maxA+maxK+maxF,pct=total?Math.round(100*pts/total):0;
var li=levelIdx(pct),lvl=LEVELS[li][1];
document.getElementById('game-points').textContent=pts;document.getElementById('game-total').textContent=total;
var lvEl=document.getElementById('game-level');lvEl.textContent=lvl;document.getElementById('game-bar').style.width=pct+'%';
var ts=document.getElementById('tab-game-score');if(ts)ts.textContent=pts+' pts';
var cl=document.getElementById('count-learn');if(cl)cl.textContent=learned+'/'+lessons.length;
var sk=document.getElementById('lesson-skip');if(sk)sk.hidden=learnDone;
var ca=document.getElementById('count-aware'),cp=document.getElementById('count-pos'),cf=document.getElementById('count-reflect');
if(ca)ca.textContent=a+'/'+aware.length;if(cp)cp.textContent=k+'/'+decs.length;if(cf)cf.textContent=f+'/'+items.length;
var badges={scholar:lessons.length>0&&learned===lessons.length,eagle:aware.length>0&&a===aware.length,arbiter:decs.length>0&&k===decs.length,
mirror:items.length>0&&f>=Math.min(3,items.length),champion:(aware.length+decs.length+items.length)>0&&a===aware.length&&k===decs.length&&f>=items.length};
var earned=[],wasChampion=!!prevBadges.champion;
Array.prototype.forEach.call(root.querySelectorAll('#game-badges li'),function(el){var b=el.getAttribute('data-badge'),on=!!badges[b];
el.classList.toggle('earned',on);if(on&&!prevBadges[b]){el.classList.add('just');setTimeout(function(){el.classList.remove('just');},400);earned.push(BADGES[b]||b);}prevBadges[b]=on;});
setLock('step-1',!learnDone);
setLock('step-2',!(aware.length===0||a===aware.length));
setLock('step-3',!(decs.length===0||k===decs.length));
if(announce){
var msg='';
if(prevPts>=0&&pts>prevPts)msg='+'+Math.min(pts-prevPts,PTS.K)+' pts';
if(prevLevel>=0&&li>prevLevel){msg=(msg?msg+' \u00b7 ':'')+'Level up: '+lvl+'!';lvEl.classList.add('up');setTimeout(function(){lvEl.classList.remove('up');},350);}
if(earned.length)msg=(msg?msg+' \u00b7 ':'')+'Badge earned: '+earned.join(', ');
if(msg)toast(msg);
}
if(badges.champion&&!wasChampion)confetti();
prevPts=pts;prevLevel=li;prevBadges=badges;lastPts=pts;lastLevel=lvl;
save();
if(state.started&&resEl&&!resEl.hidden)renderResult();
}
var resEl=document.getElementById('game-result');
function elapsed(){return state.t?Math.max(0,Math.round((Date.now()-state.t)/1000)):0;}
function fmtTime(s){var m=Math.floor(s/60);return m+'m '+(s%60)+'s';}
function resultText(){
var lines=['Review game result','Score: '+lastPts+'/'+document.getElementById('game-total').textContent+' pts \u00b7 '+lastLevel];
if(lessons.length)lines.push('Lessons: '+learnedCount()+'/'+lessons.length+(state.skip?' (skipped)':''));
lines.push('Aware: '+aware.filter(function(c){return c.checked;}).length+'/'+aware.length);
decs.forEach(function(li){var id=li.getAttribute('data-id'),r=li.querySelector('input:checked');lines.push(id+': '+(r?r.value:'no position'));});
var d=drawnIds();lines.push('Reflected on: '+(d.length?d.join(', '):'none'));
lines.push('Time: '+fmtTime(elapsed()));return lines.join('\n');}
function stars(){var total=+document.getElementById('game-total').textContent||1,pct=100*lastPts/total;var n=pct>=100?3:pct>=70?2:pct>=40?1:0;return '\u2605'.repeat(n)+'\u2606'.repeat(3-n);}
function esc(t){var d=document.createElement('div');d.textContent=t;return d.innerHTML;}
function questionOf(li){var c=li.querySelector('.text').cloneNode(true);var own=c.querySelector('.id');if(own)own.remove();Array.prototype.forEach.call(c.querySelectorAll('.meta'),function(x){x.remove();});return c.textContent.replace(/\s+/g,' ').trim();}
function renderResult(){var h=resEl.querySelector('h4'),m=resEl.querySelector('.meta-line'),st=document.getElementById('game-stars');
h.textContent='You are a '+lastLevel;if(st)st.textContent=stars();m.textContent=lastPts+' points \u00b7 '+fmtTime(elapsed())+' on the quest';
var a=aware.filter(function(c){return c.checked;}).length,k=0,posHtml='';
decs.forEach(function(li){var id=li.getAttribute('data-id'),r=li.querySelector('input:checked'),v=r?r.value:'none';if(r)k++;
posHtml+='<li><span class="id">'+esc(id)+'</span><span class="q">'+esc(questionOf(li))+'</span><span class="pos-chip '+v+'">'+(r?v.charAt(0).toUpperCase()+v.slice(1):'No position')+'</span></li>';});
var total=document.getElementById('game-total').textContent,f=drawnIds().length;
var stats=[];
if(lessons.length)stats.push([learnedCount()+'/'+lessons.length,'lessons']);
stats.push([a+'/'+aware.length,'facts checked'],[k+'/'+decs.length,'positions taken'],[f+'/'+items.length,'cards drawn'],[fmtTime(elapsed()),'on the quest']);
document.getElementById('result-stats').innerHTML=stats.map(function(x){return '<div class="stat"><b>'+esc(x[0])+'</b><span>'+esc(x[1])+'</span></div>';}).join('');
document.getElementById('result-pos').innerHTML=posHtml;
var refl='';drawnIds().forEach(function(id){var it=items.filter(function(x){return x.id===id;})[0];if(it)refl+='<li><span class="id">'+esc(id)+'</span> '+esc(it.text)+'</li>';});
document.getElementById('result-reflect').innerHTML=refl||'<li>No card drawn yet.</li>';}
Array.prototype.forEach.call(root.querySelectorAll('input'),function(c){c.addEventListener('change',function(){score(true);});});
aware.forEach(function(c){if(state.a[c.value])c.checked=true;});
decs.forEach(function(li){var id=li.getAttribute('data-id'),v=state.k[id];if(v){var r=li.querySelector('input[value="'+v+'"]');if(r)r.checked=true;}});
var hadProgress=Object.keys(state.a).length+Object.keys(state.k).length+Object.keys(state.f).length>0;
var resume=document.getElementById('game-resume');if(resume&&hadProgress)resume.hidden=false;
function enter(){if(intro)intro.hidden=true;if(board)board.hidden=false;
var first=0;for(var i=0;i<lessons.length;i++){first=i;if(!state.l[lessons[i].getAttribute('data-id')])break;}showLesson(first,false);}
var startBtn=document.getElementById('game-start');
if(startBtn)startBtn.addEventListener('click',function(){state.started=true;if(!state.t)state.t=Date.now();save();enter();toast(hadProgress?'Welcome back \u00b7 progress restored':'Quest started \u00b7 go!');score(false);});
if(state.started)enter();
score(false);
var lp=document.getElementById('lesson-prev'),lx=document.getElementById('lesson-next'),ls=document.getElementById('lesson-skip');
if(lp)lp.addEventListener('click',function(){showLesson(cur-1,true);});
if(lx)lx.addEventListener('click',function(){if(cur<lessons.length-1){showLesson(cur+1,true);}else{score(true);toast('Lessons complete \u00b7 now check yourself');var s1=document.getElementById('step-1');if(s1&&s1.scrollIntoView)s1.scrollIntoView({behavior:'smooth',block:'start'});}});
if(ls)ls.addEventListener('click',function(){state.skip=true;save();toast('Lessons skipped \u00b7 straight to the check');score(true);});
var fin=document.getElementById('game-finish'),copy=document.getElementById('game-copy'),reset=document.getElementById('game-reset');
if(fin&&resEl){fin.addEventListener('click',function(){resEl.hidden=false;renderResult();toast('Result ready \u00b7 copy it to keep it');});}
if(copy&&resEl){copy.addEventListener('click',function(){var t=resultText();if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(t).then(function(){copy.textContent='Copied';},function(){});}});}
if(reset){reset.addEventListener('click',function(){state={a:{},k:{},f:{},l:{},skip:false,started:true,t:Date.now()};save();
Array.prototype.forEach.call(root.querySelectorAll('input'),function(c){c.checked=false;});
last='';out.textContent='The deck is face down. Draw a card to see the question.';cn.textContent='';if(card)card.classList.add('back');
if(resEl)resEl.hidden=true;prevPts=-1;prevLevel=-1;prevBadges={};showLesson(0,false);toast('New run started');});}
})();"""


def game_items(section):
    """(kind, id, text) for each review-game item (A, K or F) in a section's lists; other lines are ignored."""
    out = []
    for b in section:
        if b[0] == "ul":
            for _, _, text in b[1]:
                m = GAME_ITEM.match(text)
                if m:
                    out.append((m[1][0], m[1], m[2].strip()))
    return out


def section_after(blocks, n):
    """Blocks after heading n up to the next level 1 or 2 heading."""
    out = []
    for b in blocks[n + 1 :]:
        if b[0] == "h" and b[1] <= 2:
            break
        out.append(b)
    return out


META = re.compile(r"\b(Where|Owner|Context|Check):\s*")


def split_meta(text):
    """(body, {label: value}) for trailing 'Where:', 'Owner:', 'Context:' and 'Check:' segments of an item."""
    ms = list(META.finditer(text))
    if not ms:
        return text, {}
    metas = {}
    for n, m in enumerate(ms):
        end = ms[n + 1].start() if n + 1 < len(ms) else len(text)
        metas[m[1]] = text[m.end() : end].strip()
    return text[: ms[0].start()].rstrip(), metas


def game_meta(metas, keys=("Where", "Owner")):
    return "".join(
        f'<p class="meta"><b>{k}</b> {inline(metas[k])}</p>' for k in keys if metas.get(k)
    )


def game_html(items, doc_id=""):
    """The review game tab: a quest (start screen), score, levels, badges and a lock-step path:
    awareness checklist, a position on each decision, a deck of reflection cards.

    The HTML is fixed; the draw, the score and saved progress happen in the browser, so the same
    document still gives the same bytes. Item text is escaped, and the JSON pool cannot close its
    script tag.
    """
    aware = [x for x in items if x[0] == "A"]
    decide = [x for x in items if x[0] == "K"]
    reflect = [x for x in items if x[0] == "F"]
    total = sum(GAME_POINTS[k] for k, _, _ in items)
    rows_a = ""
    for _, i, t in aware:
        body, metas = split_meta(t)
        question = metas.get("Check") or body
        answer = f'<span class="answer" id="chk-{i}" hidden><span class="answer-fact">{inline(body)}</span>{game_meta(metas, ("Context", "Where"))}</span>'
        rows_a += (
            f'<li data-id="{i}"><label class="check-q"><input type="checkbox" data-game="aware" value="{i}"> {id_span(i)} '
            f'<span class="text q">{inline(question)}</span></label>'
            f'<button type="button" class="reveal" aria-expanded="false" aria-controls="chk-{i}">Show answer</button>{answer}</li>'
        )
    rows_k = ""
    for _, i, t in decide:
        body, metas = split_meta(t)
        rows_k += (
            f'<li data-id="{i}"><p class="text">{id_span(i)} {inline(body)}</p>'
            f'<div class="positions" role="radiogroup" aria-label="Position on {i}">'
            + "".join(
                f'<label><input type="radio" name="game-{i}" value="{v}"> {v.capitalize()}</label>'
                for v in GAME_POSITIONS
            )
            + f"</div>{game_meta(metas)}</li>"
        )
    lessons = ""
    for _, i, t in aware:
        body, metas = split_meta(t)
        where = metas.get("Where", "")
        refs = (ID.findall(where) or [where.rstrip(".")]) if where else []
        src = (
            (
                '<div class="sources"><span class="src-label">Source</span>'
                + "".join(
                    f'<button type="button" class="source" data-ref="{html.escape(r, quote=True)}">{html.escape(r)}<span aria-hidden="true"> \u2197</span></button>'
                    for r in refs
                )
                + "</div>"
            )
            if refs
            else ""
        )
        ctx = (
            f'<p class="lesson-context">{inline(metas["Context"])}</p>'
            if metas.get("Context")
            else ""
        )
        lessons += f'<li class="lesson" data-id="{i}" hidden>{ctx}<p class="lesson-text">{inline(body)}</p>{src}</li>'
    dots = "<i></i>" * len(aware)
    pool = json.dumps([{"id": i, "text": plain(t)} for _, i, t in reflect], ensure_ascii=False)
    pool = pool.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    badges = ([("scholar", f"Scholar \u00b7 all {len(aware)} lessons read")] if aware else []) + [
        ("eagle", f"Eagle eyes \u00b7 all {len(aware)} facts ticked"),
        ("arbiter", f"Arbiter \u00b7 a position on all {len(decide)} decisions"),
        ("mirror", f"Mirror \u00b7 {min(3, len(reflect))} reflection cards drawn"),
        ("champion", "Review champion \u00b7 everything done"),
    ]
    badge_html = "".join(f'<li data-badge="{k}">{v}</li>' for k, v in badges)
    return (
        f'<section class="game" id="review-game" data-doc="{html.escape(doc_id)}">'
        '<div class="quest" id="game-intro">'
        '<p class="eyebrow">Review quest</p>'
        '<h3 class="quest-title">Think you know this document? Prove it.</h3>'
        '<p class="quest-lede">Three steps stand between you and <strong>Review champion</strong>: confirm the facts you must know, '
        "take a position on each open decision, and draw reflection cards. New to the document? Start with the lessons; if you already read it, skip them. Each step unlocks the next.</p>"
        f'<ul class="points"><li><b>+{GAME_POINTS["A"]}</b><span>each fact you confirm</span></li>'
        f"<li><b>+{GAME_POINTS['K']}</b><span>each position you take</span></li>"
        f"<li><b>+{GAME_POINTS['F']}</b><span>each new reflection card</span></li></ul>"
        f'<ol class="path" aria-label="Quest path"><li><span class="dot">1</span><span>Learn</span></li>'
        f'<li><span class="dot">2</span><span>Check yourself</span></li><li><span class="dot">3</span><span>Take a position</span></li>'
        f'<li><span class="dot">4</span><span>Reflect</span></li>'
        f'<li><span class="dot">\u2605</span><span>Champion</span></li></ol>'
        '<p class="quest-resume" id="game-resume" hidden>Welcome back: your progress on this document is saved in this browser.</p>'
        '<button type="button" class="action big" id="game-start">Start the quest</button>'
        "</div>"
        '<div id="game-board" hidden>'
        '<div class="hud"><span class="hud-level" id="game-level">Curious</span>'
        '<div class="hud-bar" aria-hidden="true"><div id="game-bar"></div></div>'
        f'<span class="hud-score"><span id="game-points">0</span> / <span id="game-total">{total}</span> pts</span></div>'
        f'<ul class="badges" id="game-badges" aria-label="Badges">{badge_html}</ul>'
        + (
            '<div class="stepbox" id="step-0"><h3><span class="step">1</span> Learn<span class="hint">new to this document? one key fact per lesson, with its source</span>'
            f'<span class="count" id="count-learn">0/{len(aware)}</span></h3>'
            f'<div class="lesson-card"><p class="card-label">Lesson <span id="lesson-n">1</span> of {len(aware)}</p>'
            f'<ol class="lessons">{lessons}</ol><div class="lesson-dots" id="lesson-dots" aria-hidden="true">{dots}</div>'
            '<div class="lesson-nav"><button type="button" class="action ghost" id="lesson-prev">Back</button>'
            '<button type="button" class="action" id="lesson-next">Next lesson</button></div></div>'
            '<button type="button" class="action ghost" id="lesson-skip">I already read the document: skip the lessons</button></div>'
            '<div class="stepbox" id="step-1"><h3><span class="step">2</span> Check yourself<span class="hint">tick each fact you can now explain</span>'
            f'<span class="count" id="count-aware">0/{len(aware)}</span></h3>'
            '<p class="lockmsg">Unlocks when you finish the lessons, or skip them.</p>'
            f'<ul class="aware">{rows_a}</ul></div>'
            if aware
            else ""
        )
        + (
            '<div class="stepbox" id="step-2"><h3><span class="step">3</span> Take a position<span class="hint">agree, disagree or defer on each decision</span>'
            f'<span class="count" id="count-pos">0/{len(decide)}</span></h3>'
            '<p class="lockmsg">Unlocks when every fact is ticked.</p>'
            f'<ul class="decisions">{rows_k}</ul></div>'
            if decide
            else ""
        )
        + (
            '<div class="stepbox" id="step-3"><h3><span class="step">4</span> Draw a reflection card<span class="hint">a question on concrete items of this document</span>'
            f'<span class="count" id="count-reflect">0/{len(reflect)}</span></h3>'
            '<p class="lockmsg">Unlocks when you have taken a position on every decision.</p>'
            '<div class="reflect back" id="reflect-card"><p class="card-label">Reflection card <span class="id" id="reflect-n"></span></p>'
            '<p class="reflect-text" id="reflect-text">The deck is face down. Draw a card to see the question.</p>'
            '<button type="button" class="action" id="reflect-next">Draw a card</button></div>'
            f'<script type="application/json" id="reflect-items">{pool}</script></div>'
            if reflect
            else ""
        )
        + '<div class="finish"><button type="button" class="action big" id="game-finish">Show my result</button></div>'
        '<div class="result" id="game-result" hidden><h4></h4><p class="stars" id="game-stars"></p><p class="meta-line"></p>'
        '<div class="scoreboard" id="result-stats"></div>'
        '<h5>Your positions</h5><ul class="result-pos" id="result-pos"></ul>'
        '<h5>Reflected on</h5><ul class="result-reflect" id="result-reflect"></ul>'
        '<div class="actions"><button type="button" class="action" id="game-copy">Copy summary</button>'
        '<button type="button" class="action ghost" id="game-reset">New run</button></div>'
        '<p class="result-hint">Nothing is saved outside this browser: copy the summary into the pull request review to keep it.</p></div>'
        "</div>"
        '<div class="toast" id="game-toast" role="status" aria-live="polite" hidden></div>'
        '<div id="game-confetti" aria-hidden="true"></div>'
        f"<script>{GAME_JS}</script></section>"
        '<div class="modal" id="source-modal" hidden role="dialog" aria-modal="true" aria-labelledby="modal-title">'
        '<div class="modal-box" tabindex="-1"><div class="modal-head"><span class="modal-ref" id="modal-ref"></span>'
        '<h3 class="modal-title" id="modal-title"></h3>'
        '<div class="modal-actions"><button type="button" id="modal-open-doc">Open in document</button>'
        '<button type="button" id="modal-close">Close</button></div></div>'
        '<div class="modal-body" id="modal-body"></div></div></div>'
    )


def render(blocks, source_name="", digest="", label="", graph=None):
    DESC.clear()
    DESC.update(describe(blocks))
    COVER["tests"], COVER["criteria"] = coverage(blocks)
    h1 = next(b[2] for b in blocks if b[0] == "h" and b[1] == 1)
    m = re.match(r"^(Intent|Spec|Plan):\s*(.*)$", h1)
    kind, title = (KINDS[m[1]], m[2]) if m else ("Document", h1)
    title = re.sub(r"\s*\(from [^)]*\)\s*$", "", title)
    lede = next((b[1] for b in blocks if b[0] == "p"), "")
    task = re.search(r"\btask (\d+)", lede)
    eyebrow = (
        f"{kind} review"
        + (f" \u00b7 task {task[1]}" if task else "")
        + (f" \u00b7 {label}" if label else "")
    )
    seen, index, body, panels = set(), [], [], []
    # units after the h1: h2 sections, each h3 a concern card, a collapsible group or a plain heading; an h4 that
    # names a design decision (S/B/D) is a card too
    i = next(n for n, b in enumerate(blocks) if b[0] == "h" and b[1] == 1) + 1
    first_p_done = False
    mode, h2, ctx, pending = None, "", None, []
    work = collect_work_items(blocks)
    dag_done = False
    game = None  # the review game tab, when the document has a Review game section
    skipping = False  # inside the review game: its lists are drawn by game_html, not one by one

    def flush_panels():
        if panels:
            body.append('<div class="grid-2 scope">' + "".join(panels) + "</div>")
            panels.clear()

    def emit(x):
        flush_panels()
        body.append(x)

    def flush():
        nonlocal mode, pending
        if mode == "details":
            t, rest = pending[0], pending[1:]
            n_req = (
                sum(1 for b in rest if b[0] == "ul" for _, _, x in b[1] if RITEM.match(x))
                if ctx == "constraints"
                else 0
            )
            note = (
                f'<span class="summary-note">{n_req} requirement{"s" if n_req != 1 else ""}</span>'
                if n_req
                else ""
            )
            emit(
                f'<details{"" if flush.opened else " open"}><summary>{inline(t)}{note}</summary><div class="body">'
                + "".join(
                    (b[0] == "ul" and work_item_table(b[1])) or block_html(b, ctx) for b in rest
                )
                + "</div></details>"
            )
            flush.opened = True
        elif mode == "phase":
            emit(phase_html(pending[0], pending[1:]))
        elif mode == "area":
            emit(area_html(pending[0], pending[1:]))
        elif mode == "files":
            emit(files_html(pending[0], pending[1:]))
        elif mode == "proof":
            emit(proof_html(pending[0], pending[1:]))
        elif mode == "concern":
            emit(concern_html(pending[0], pending[1:]))
        elif mode == "decision":
            emit(decision_html(pending[0], pending[1:], collapsed=True))
        elif mode == "panel":
            panels.append(panel_html(pending[0], pending[1:]))
        elif mode == "plain":
            emit(
                f"<h3>{inline(pending[0])}</h3>" + "".join(block_html(b, ctx) for b in pending[1:])
            )
        mode, pending = None, []

    flush.opened = False

    for n in range(i, len(blocks)):
        b = blocks[n]
        if skipping:
            if b[0] == "h" and b[1] <= 2:
                skipping = False
            else:
                continue
        if b[0] == "h" and (b[1] <= 3 or (b[1] == 4 and DECISION_H.match(b[2]) and mode != "area")):
            flush()
            if b[1] == 2:
                h2 = b[2]
                ctx = next((name for name, rx in CONTEXTS if rx.match(h2)), None)
                flush.opened = False
                if ctx == "game":
                    game = game_html(game_items(section_after(blocks, n)), digest[:12])
                    skipping = True
                    continue
                sid = slug(re.sub(r"^\d+\.\s*", "", b[2]), seen)
                index.append(f'<li><a href="#{sid}">{inline(b[2])}</a></li>')
                badges = profile_badges(kind, b[2])
                emit(
                    f'<h2 id="{sid}">{inline(b[2])}{f'<span class="profiles">{badges}</span>' if badges else ""}</h2>'
                )
            else:
                if ctx == "order" and work and not dag_done and b[1] == 3:
                    emit(dag_html(work))
                    dag_done = True
                mode = (
                    "phase"
                    if ctx == "rollout" and PHASE_H.match(b[2]) and b[1] == 3
                    else "files"
                    if ctx == "files" and b[1] == 3 and FILE_H.match(b[2])
                    else "proof"
                    if ctx == "proof" and b[1] == 3
                    else "area"
                    if ctx == "design" and b[1] == 3
                    else "concern"
                    if CONCERN_H3.match(b[2])
                    else "decision"
                    if DECISION_H.match(b[2])
                    else "panel"
                    if ctx == "scope" and SCOPE_H.match(b[2])
                    else "details"
                    if GROUPED_H2.match(h2)
                    else "plain"
                )
                pending = [b[2]]
        elif b[0] == "h" and mode == "area" and b[1] == 4 and DECISION_H.match(b[2]):
            pending.append(b)
        elif b[0] == "h":
            level = b[1]
            (
                pending.append(("p", f"**{b[2]}**", ""))
                if mode
                else emit(f"<h{level}>{inline(b[2])}</h{level}>")
            )
        elif mode:
            pending.append(b)
        elif b[0] == "p" and not first_p_done and b[1] == lede:
            first_p_done = True
        else:
            emit((RISKS_H2.match(h2) and risk_cards(b)) or block_html(b, ctx))
    flush()
    flush_panels()
    if graph:
        index.append('<li><a href="#task-graph">Task graph</a></li>')
        body.append(graph_html(graph))
    foot = (
        f"Generated from <code>{html.escape(source_name)}</code>"
        + (f", sha256 <code>{digest[:12]}</code>" if digest else "")
        + " by the review-artifact script. The Markdown in the pull request is the source of truth."
    )
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        f"<title>{html.escape((label + ': ' if label else '') + title)} ({kind} review)</title>"
        f'<link rel="stylesheet" href="{FONTS}"><style>{CSS}{GAME_CSS}</style></head><body>'
        f'<main class="wrap"><p class="eyebrow">{eyebrow}</p><h1>{inline(title)}</h1>'
        + (f'<p class="lede">{inline(lede)}</p>' if lede else "")
        + (
            '<div class="tabs" role="tablist" aria-label="Views">'
            '<button type="button" role="tab" id="tab-doc" aria-controls="panel-doc" aria-selected="true">Document</button>'
            '<button type="button" role="tab" id="tab-game" aria-controls="panel-game" aria-selected="false">Review game'
            '<span class="tab-score" id="tab-game-score">0 pts</span></button></div>'
            f'<div class="tabpanel" role="tabpanel" id="panel-doc" aria-labelledby="tab-doc">{(f'<ul class="index" aria-label="Sections">{"".join(index)}</ul>' if index else "")}{"".join(body)}</div>'
            f'<div class="tabpanel" role="tabpanel" id="panel-game" aria-labelledby="tab-game" hidden>{game}</div>'
            '<button type="button" class="back-pill" id="game-back" hidden>\u2190 Back to the quest</button>'
            if game
            else (f'<ul class="index" aria-label="Sections">{"".join(index)}</ul>' if index else "")
            + "".join(body)
        )
        + f"<footer>{foot}</footer></main>"
        + (f"<script>{TIP_JS}</script>" if DESC else "")
        + "</body></html>\n"
    )


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("doc")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument(
        "--graph", help="task graph JSON, adds the Build task-graph section after the plan"
    )
    ap.add_argument(
        "--label", default="", help="short tag shown in the eyebrow and the title, for example TEST"
    )
    a = ap.parse_args(argv)
    try:
        with open(a.doc, "rb") as f:
            raw = f.read()
        graph, extra = None, b""
        if a.graph:
            with open(a.graph, "rb") as f:
                extra = f.read()
            graph = parse_graph(extra.decode("utf-8"))
        # the footer digest covers both inputs
        page = render(
            parse(raw.decode("utf-8")),
            os.path.basename(a.doc),
            hashlib.sha256(raw + extra).hexdigest(),
            a.label,
            graph,
        )
    except ParseError as e:
        print(e, file=sys.stderr)
        return 2
    with open(a.output, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    return 0


if __name__ == "__main__":
    sys.exit(main())
