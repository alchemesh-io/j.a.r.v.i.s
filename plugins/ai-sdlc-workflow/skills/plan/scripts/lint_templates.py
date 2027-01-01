#!/usr/bin/env python3
"""Lint the AI SDLC stage skills (P3.0).

Checks, each reported on its own line; exit status 1 if any fails:
  templates  each bundled template renders empty and keeps its own headings
  documents  with --doc TEMPLATE=FILE, FILE's headings match TEMPLATE's; a plan
             also needs the four routing lines of the Risks block
  publish    each skill dir passes a publish dry run (frontmatter, zip, id)
  pins       every pin in pins.json is an exact version; with --resolve it
             also exists in the Agent Registry (read-only gcloud calls)

With --doc only the templates and document checks run (exit 0 means the
documents are fine); add --all to also run publish and pins.

Usage: lint_templates.py [--skills-dir DIR] [--doc intent=intent.md ...] [--all] [--resolve]
"""

import argparse
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parents[2]
TEMPLATES = {  # template name -> (skill, path inside the skill)
    "intent": ("plan", "assets/intent.md"),
    "spec": ("design", "assets/spec.md"),
    "plan": ("build", "assets/plan.md"),
}
STAGES = [
    "brainstorm",
    "review-artifact",
    "plan",
    "design",
    "build",
    "test",
    "deploy",
    "maintain",
    "graph-orchestration",
]
PLACEHOLDER = re.compile(r"<[^>\n]*>")
HEADING = re.compile(r"^(#{1,6}) (.*?)\s*$")
PAREN = re.compile(r"\s*\([^()]*\)\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")


def headings(text):
    """(level, title) for each heading outside code fences."""
    out, fenced = [], False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced and (m := HEADING.match(line)):
            out.append((len(m[1]), m[2]))
    return out


def render_empty(template):
    """The template with every <placeholder> removed."""
    return PLACEHOLDER.sub("", template)


def pattern(title):
    """Regex for a template heading: <x> matches anything, numbers any number.

    A trailing parenthetical on either side is ignored, and so is spacing.
    """
    parts = []
    for tok in re.split(r"(<[^>]*>|\d+)", PAREN.sub("", title)):
        if tok.startswith("<"):
            parts.append(".*?")
        elif tok.isdigit():
            parts.append(r"\d+")
        else:
            parts.append(re.escape(tok).replace(r"\ ", r"\s+"))
    body = "".join(parts)
    body = body.replace(r"\s+.*?", r"\s*.*?")
    body = body[: -len(r"\s+")] if body.endswith(r"\s+") else body
    return re.compile("^" + body + r"\s*(\(.*\))?$")


def match_headings(template, document):
    """Problems (list of str) when document's headings do not follow template's.

    Each template heading must appear in the document, in order, at the same
    level. A title holds <placeholders> (any text) and numbers (any number); a
    heading with a placeholder may repeat (requirements, areas of concern) and,
    below level 2, be absent. A level 1 or 2 heading in the document that
    matches no template heading is reported; deeper free structure is not.
    """
    t, d = headings(template), headings(document)
    used, pos, problems = set(), 0, []
    for level, title in t:
        pat = pattern(title)
        repeatable = "<" in title
        j = next((k for k in range(pos, len(d)) if d[k][0] == level and pat.match(d[k][1])), None)
        if j is None:
            if not (repeatable and level > 2):
                problems.append(f"missing heading '{'#' * level} {title}'")
            continue
        used.add(j)
        pos = j + 1
        if repeatable:
            k = pos
            while k < len(d) and d[k][0] >= level:
                if d[k][0] == level and pat.match(d[k][1]):
                    used.add(k)
                    pos = k + 1
                k += 1
    for k, (dl, dt) in enumerate(d):
        if dl <= 2 and k not in used:
            problems.append(f"unexpected heading '{'#' * dl} {dt}'")
    return problems


ROUTING = ("Impact", "Rules challenged", "Unknown decisions", "Sign-off required")
RULE_IDS = re.compile(r"^(AR|DR)-\d+(\s*,\s*(AR|DR)-\d+)*$")
DECISION_IDS = re.compile(r"^[A-Z]\d+[a-z]?(\s*,\s*[A-Z]\d+[a-z]?)*$")


def routing_problems(document):
    """The plan's routing block (R-STG-7): four lines in one fenced block under ## Risks.

    A value is the text before the first ';' (the rest is a free note). Any rule
    challenged or unknown decision makes the plan high impact, which needs the
    decision authority; low impact needs only an engineer.
    """
    risks = re.search(r"^## Risks[^\n]*\n(.*?)(?=^## |\Z)", document, re.S | re.M)
    if not risks:
        return ["routing block: no '## Risks' section"]
    blocks = [
        b
        for b in re.findall(r"^```[^\n]*\n(.*?)^```", risks[1], re.S | re.M)
        if [line.split(":")[0] for line in b.strip().splitlines()[:4]] == list(ROUTING)
    ]
    if not blocks:
        return [
            "routing block missing under Risks: a fenced block with Impact, Rules challenged, Unknown decisions, Sign-off required"
        ]
    if len(blocks) > 1:
        return ["routing block appears more than once under Risks"]
    v = {
        line.split(":", 1)[0]: line.split(":", 1)[1].split(";")[0].strip().strip('"').lower()
        for line in blocks[0].strip().splitlines()[:4]
    }
    out = []
    if v["Impact"] not in ("low", "high"):
        out.append(f"routing block: Impact must be low or high, got {v['Impact']!r}")
    if v["Rules challenged"] != "none found" and not RULE_IDS.match(v["Rules challenged"].upper()):
        out.append("routing block: Rules challenged must be 'none found' or AR/DR ids")
    if v["Unknown decisions"] != "none" and not DECISION_IDS.match(v["Unknown decisions"].upper()):
        out.append("routing block: Unknown decisions must be 'none' or decision ids")
    if v["Sign-off required"] != "engineer" and not v["Sign-off required"].startswith(
        "decision authority"
    ):
        out.append(
            "routing block: Sign-off required must be 'engineer' or 'decision authority (technical lead and architect)'"
        )
    if out:
        return out
    needs_high = v["Rules challenged"] != "none found" or v["Unknown decisions"] != "none"
    if needs_high and v["Impact"] != "high":
        out.append(
            "routing block: a challenged rule or an unknown decision makes Impact high (R-STG-7)"
        )
    if (v["Impact"] == "high") != v["Sign-off required"].startswith("decision authority"):
        out.append(
            "routing block: Impact high needs decision authority sign-off, low needs engineer"
        )
    return out


def reference_problems(document):
    """Spec ids (S, B, Q and R-<AXIS>-<n>) used but never defined: a typo or a deleted decision."""
    body = re.sub(r"^(```|~~~).*?^\1", "", document, flags=re.S | re.M)
    defined = set(re.findall(r"^#{3,4} ([SB]\d+)\.", body, re.M))
    defined |= set(re.findall(r"^\s*[-*] \*\*(Q\d+)\*\*", body, re.M))
    defined |= set(re.findall(r"^\s*[-*] \*\*(R-[A-Z0-9]+-\d+)\*\*", body, re.M))
    defined |= set(re.findall(r"^\s*[-*] \*\*(PB\d+)\*\*", body, re.M))
    defined |= set(re.findall(r"^\s*[-*] \*\*(T\d+) \u00b7", body, re.M))
    used = set(re.findall(r"\b([SBQT]\d+|PB\d+|R-[A-Z0-9]+-\d+)\b", body))
    out = [f"{i} is referenced but not defined" for i in sorted(used - defined)]
    for m in re.finditer(r"^\s*[-*] \*\*(PB\d+)\*\*(.*)$", body, re.M):
        for key in ("Intent", "Impact", "Priority"):
            if f"{key}:" not in m[2]:
                out.append(f"{m[1]} has no '{key}:'")
        pr = re.search(r"Priority:\s*(\w+)", m[2])
        if pr and pr[1] not in ("MUST", "SHOULD", "NICE"):
            out.append(f"{m[1]} priority must be MUST, SHOULD or NICE, got {pr[1]}")
        if "](intent.md" not in m[2]:
            out.append(f"{m[1]} 'Intent:' must link to intent.md")
    for m in re.finditer(r"^\s*[-*] \*\*(T\d+) \u00b7(.*)$", body, re.M):
        for key in ("How", "What", "Covers"):
            if f"{key}:" not in m[2]:
                out.append(f"{m[1]} has no '{key}:'")
    out += glossary_problems(body)
    out += phase_problems(body)
    out += file_problems(body)
    return out


CATALOG_REF = re.compile(r"Ref:\s*(\[[^\]]+\]\([^)\s]+\)|none\b)")


def glossary_problems(body):
    """Every glossary term cites a knowledge-catalog/work-unit Ref: link or says none."""
    m = re.search(r"^## (?:\d+\.\s*)?Glossary\b.*?(?=^## |\Z)", body, re.M | re.S)
    if not m:
        return []
    out = []
    for line in m[0].splitlines():
        term = re.match(r"^\s*[-*] \*\*(.+?)\*\*", line)
        if term and not CATALOG_REF.search(line):
            out.append(
                f"glossary term '{term[1]}' has no Ref: reference (knowledge catalog or work unit)"
            )
    return out


def phase_problems(body):
    """Each rollout phase (### P<n> · title) carries Steps and a Definition of done with at least one checkbox."""
    out = []
    parts = re.split(r"^### (P\d+) \u00b7.*$", body, flags=re.M)
    for pid, text in zip(parts[1::2], parts[2::2], strict=False):
        text = re.split(r"^#{1,3} ", text, maxsplit=1, flags=re.M)[0]
        if not re.search(r"^\*\*Steps\*\*\s*$", text, re.M):
            out.append(f"{pid} has no **Steps**")
        m = re.search(r"^\*\*Definition of done\*\*\s*$(.*)", text, re.M | re.S)
        if not m or not re.search(r"^\s*- \[[ xX]\]", m[1], re.M):
            out.append(f"{pid} has no **Definition of done** checklist")
    return out


FILE_ACTIONS = ("create", "update", "rename", "delete")


def file_problems(body):
    """Plan 'Files that change': each reason block holds a File | Action | What changes table with valid actions."""
    m = re.search(r"^## Files that change\s*$(.*?)(?=^## |\Z)", body, re.M | re.S)
    if not m:
        return []
    out = []
    parts = re.split(r"^### (.*)$", m[1], flags=re.M)
    blocks = [
        (t.strip(), x)
        for t, x in zip(parts[1::2], parts[2::2], strict=False)
        if not t.strip().lower().startswith("shared files")
    ]
    if not blocks:
        out.append("Files that change has no '### <reason>' block")
    for title, text in blocks:
        rows = [r for r in text.splitlines() if r.lstrip().startswith("|")]
        if not rows or [c.strip().lower() for c in rows[0].strip().strip("|").split("|")] != [
            "file",
            "action",
            "what changes",
        ]:
            out.append(f"files block '{title}' has no | File | Action | What changes | table")
            continue
        for r in rows[2:]:
            cells = [c.strip() for c in re.split(r"(?<!\\)\|", r.strip().strip("|"))]
            if len(cells) != 3 or not all(cells):
                out.append(
                    f"files block '{title}': row needs File, Action and What changes: {r.strip()[:60]}"
                )
            elif cells[1] not in FILE_ACTIONS:
                out.append(
                    f"files block '{title}': action must be create, update, rename or delete, got '{cells[1]}'"
                )
            elif (cells[1] == "rename") != ("\u2192" in cells[0]):
                out.append(
                    f"files block '{title}': a rename shows `old` \u2192 `new` in File, and only a rename does"
                )
    return out


def check_templates(skills):
    results = []
    for name, (skill, rel) in TEMPLATES.items():
        path = skills / skill / rel
        if not path.is_file():
            results.append((f"template {name}", [f"{path} not found"]))
            continue
        tpl = path.read_text()
        empty = render_empty(tpl)
        problems = [f"empty render: {p}" for p in match_headings(tpl, empty)]
        if not headings(tpl):
            problems.append("no headings")
        # placeholders must be balanced: a stray '<' would hide text from the render
        if tpl.count("<") != tpl.count(">") and "R-<AREA>" not in tpl:
            problems.append("unbalanced < >")
        results.append((f"template {name}", problems))
    prompt = skills / "design/references/design-prompt.md"
    results.append(
        (
            "design prompt",
            []
            if prompt.is_file() and prompt.read_text().strip()
            else [f"{prompt} missing or empty"],
        )
    )
    for stage in ("test", "deploy"):
        extra = [p.name for p in (skills / stage).glob("assets/*")]
        results.append((f"no template in {stage}", [f"unexpected asset {n}" for n in extra]))
    return results


def frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None
    out, section = {}, None
    for line in m[1].splitlines():
        if re.match(r"^\s+\S", line) and section:
            k, _, v = line.strip().partition(":")
            out.setdefault(section, {})[k] = v.strip().strip('"')
        else:
            k, _, v = line.partition(":")
            if v.strip():
                out[k] = v.strip()
            else:
                section = k
    return out


def check_publish(skills):
    results = []
    for stage in STAGES:
        d = skills / stage
        problems = []
        md = d / "SKILL.md"
        if not md.is_file():
            results.append((f"publish dry run {stage}", ["SKILL.md missing"]))
            continue
        fm = frontmatter(md.read_text())
        if fm is None:
            problems.append("no frontmatter")
        else:
            if fm.get("name") != stage:
                problems.append(f"name {fm.get('name')!r} != dir name")
            if not fm.get("description"):
                problems.append("empty description")
            if not re.fullmatch(r"\d+\.\d+\.\d+", fm.get("metadata", {}).get("version", "")):
                problems.append("metadata.version is not x.y.z")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for f in sorted(d.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    z.write(f, f.relative_to(d))
        if "SKILL.md" not in zipfile.ZipFile(buf).namelist():
            problems.append("SKILL.md not in payload")
        results.append((f"publish dry run {stage}", problems))
    return results


def registry(args):
    r = subprocess.run(
        ["gcloud", "alpha", "agent-registry", *args, "--format=json"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-300:])
    return json.loads(r.stdout or "[]")


def check_pins(skills, resolve, project, location):
    pins = json.loads((skills / "plan/pins.json").read_text())
    results = []
    for name, pin in pins.items():
        version = pin.get("version")
        problems = []
        if (
            not isinstance(version, str)
            or not re.fullmatch(r"[\w.-]+", version)
            or version in ("latest", "*")
        ):
            problems.append(f"{name} is not pinned to an exact version (got {version!r})")
        elif resolve:
            try:
                found = [
                    s
                    for s in registry(
                        ["skills", "list", f"--project={project}", f"--location={location}"]
                    )
                    if s.get("displayName") == name
                ]
                if not found:
                    problems.append(f"{name} not found in the registry ({project}, {location})")
                else:
                    skill = found[0]["name"].rsplit("/", 1)[-1]
                    revs = registry(
                        [
                            "skills",
                            "revisions",
                            "list",
                            f"--skill={skill}",
                            f"--project={project}",
                            f"--location={location}",
                        ]
                    )
                    if not any(r["name"].endswith("/" + version) for r in revs):
                        problems.append(f"{name} has no revision {version}")
            except Exception as e:  # registry unreachable is a failure, not a pass
                problems.append(f"registry lookup failed: {e}")
        results.append((f"pin {name}", problems))
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--skills-dir", type=Path, default=SKILLS_DIR)
    ap.add_argument("--doc", action="append", default=[], metavar="TEMPLATE=FILE")
    ap.add_argument("--all", action="store_true", help="with --doc, also run publish and pins")
    ap.add_argument(
        "--resolve", action="store_true", help="also resolve pins in the Agent Registry"
    )
    ap.add_argument("--project", default="d-platform-raytflf9")
    ap.add_argument("--location", default="global")
    a = ap.parse_args(argv)
    results = check_templates(a.skills_dir)
    for spec in a.doc:
        name, _, file = spec.partition("=")
        skill, rel = TEMPLATES[name]
        document = Path(file).read_text()
        problems = match_headings((a.skills_dir / skill / rel).read_text(), document)
        if name == "plan":
            problems += routing_problems(document)
        if name == "spec":
            problems += reference_problems(document)
        results.append((f"document {file} vs {name}", problems))
    if a.all or not a.doc:
        results += check_publish(a.skills_dir)
        results += check_pins(a.skills_dir, a.resolve, a.project, a.location)
    for label, problems in results:
        print(f"{'FAIL' if problems else 'ok  '} {label}")
        for p in problems:
            print(f"       - {p}")
    return 1 if any(p for _, p in results) else 0


if __name__ == "__main__":
    sys.exit(main())
