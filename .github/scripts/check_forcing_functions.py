#!/usr/bin/env python3
"""Check 3: Forcing-function validation and execution for AR and DR rules.

Validates:
- Frontmatter `forcing_functions` IDs match `### FF-N — <deterministic|llm> — <name>` headings 1:1
- Each heading is followed by a matching `forcing:deterministic` or `forcing:llm` fenced block
- `forcing:llm` includes a written reason why no deterministic check is feasible + prompt + rubric (pass/fail)
- Empty `forcing_functions` is allowed ONLY when status is `under_discussion` (or deprecated/superseded)
  and the section includes `_None yet — <reason>_`
- Every `active` rule has non-empty `forcing_functions` and all its `forcing:deterministic` blocks
  pass when executed from the repository root
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import (
    GOV_ROOT,
    REPO_ROOT,
    FrontmatterError,
    as_list,
    load_all_concepts,
)
from workunits.frontmatter import parse_yaml_mapping

FF_HEADING_RE = re.compile(r"^###\s+(FF-\d+)\s+[—-]\s+(deterministic|llm)\s+[—-]\s+(.+)$")
NONE_YET_RE = re.compile(r"_None yet\s+[—-]\s+.+_")


@dataclass
class ForcingBlock:
    ff_id: str
    kind: str
    name: str
    prose: str
    code_lang: str | None
    code: str | None


def _extract_forcing_section(body: str) -> str:
    lines = body.splitlines()
    in_fence = False
    capturing = False
    out: list[str] = []
    for line in lines:
        if line.strip().startswith("```"):
            in_fence = not in_fence
        if not in_fence and line.startswith("## "):
            if capturing:
                break
            if line[3:].strip() == "Forcing functions":
                capturing = True
                continue
        if capturing:
            out.append(line)
    return "\n".join(out)


def _parse_forcing_blocks(section: str) -> tuple[list[ForcingBlock], list[str]]:
    blocks: list[ForcingBlock] = []
    errors: list[str] = []
    lines = section.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("### "):
            m = FF_HEADING_RE.match(line.strip())
            if not m:
                errors.append(
                    f"Malformed forcing function heading {line!r}; "
                    "expected `### FF-N — <deterministic|llm> — <name>`."
                )
                i += 1
                continue
            ff_id, kind, name = m.group(1), m.group(2), m.group(3).strip()
            i += 1
            prose_lines: list[str] = []
            code_lang: str | None = None
            code_lines: list[str] = []
            while i < len(lines) and not lines[i].startswith("### "):
                stripped = lines[i].strip()
                if stripped.startswith("```"):
                    fence_lang = stripped[3:].strip()
                    i += 1
                    block_body: list[str] = []
                    closed = False
                    while i < len(lines):
                        if lines[i].strip() == "```":
                            closed = True
                            i += 1
                            break
                        block_body.append(lines[i])
                        i += 1
                    if not closed:
                        errors.append(f"{ff_id}: unclosed fenced code block (missing closing ```).")
                    if code_lang is None:
                        code_lang = fence_lang
                        code_lines = block_body
                    continue
                prose_lines.append(lines[i])
                i += 1
            blocks.append(
                ForcingBlock(
                    ff_id=ff_id,
                    kind=kind,
                    name=name,
                    prose="\n".join(prose_lines).strip(),
                    code_lang=code_lang,
                    code="\n".join(code_lines) if code_lang is not None else None,
                )
            )
            continue
        i += 1
    return blocks, errors


def run_check(
    gov_root: Path = GOV_ROOT,
    repo_root: Path = REPO_ROOT,
    run_drafts: bool = False,
) -> list[str]:
    errors: list[str] = []
    docs, load_errors = load_all_concepts(gov_root)
    errors.extend(load_errors)

    for doc in docs:
        fm = doc.frontmatter
        rec_type = fm.get("type")
        if rec_type not in {"AR", "DR"}:
            continue
        rel = doc.rel_path
        status = str(fm.get("status", ""))

        if "forcing_functions" not in fm:
            errors.append(f"{rel}: missing required `forcing_functions` frontmatter field.")
            continue

        declared_refs = as_list(fm.get("forcing_functions"))
        section = _extract_forcing_section(doc.body)
        blocks, parse_errors = _parse_forcing_blocks(section)
        errors.extend(f"{rel}: {e}" for e in parse_errors)

        if len(declared_refs) != len(set(declared_refs)):
            errors.append(f"{rel}: duplicate entries in `forcing_functions`: {declared_refs}.")

        block_by_id: dict[str, ForcingBlock] = {}
        for blk in blocks:
            if blk.ff_id in block_by_id:
                errors.append(f"{rel}: duplicate forcing function heading `{blk.ff_id}`.")
            block_by_id[blk.ff_id] = blk

        # Ensure 1:1 correspondence between frontmatter refs and body headings
        for ref in declared_refs:
            if ref not in block_by_id:
                errors.append(
                    f"{rel}: `forcing_functions` references `{ref}`, which has no matching `### {ref}` heading."
                )
        for ff_id in block_by_id:
            if ff_id not in declared_refs:
                errors.append(
                    f"{rel}: body defines `### {ff_id}`, which is missing from frontmatter `forcing_functions`."
                )

        # Empty forcing_functions handling
        if not declared_refs:
            if status == "active":
                errors.append(
                    f"{rel}: active rule MUST declare at least one forcing function in `forcing_functions`."
                )
            elif status == "under_discussion" and not NONE_YET_RE.search(section):
                errors.append(
                    f"{rel}: rule with no forcing functions must explain why using `_None yet — <reason>_`."
                )
            continue

        # Validate each forcing block
        for ref in declared_refs:
            declared = block_by_id.get(ref)
            if declared is None:
                continue
            blk = declared
            expected_lang = f"forcing:{blk.kind}"
            if blk.code_lang != expected_lang or blk.code is None or not blk.code.strip():
                errors.append(
                    f"{rel} ({blk.ff_id}): expected non-empty fenced block ```{expected_lang}, "
                    f"found {blk.code_lang!r}."
                )
                continue

            if not blk.prose:
                errors.append(f"{rel} ({blk.ff_id}): missing explanatory line under heading.")

            if blk.kind == "llm":
                try:
                    payload = parse_yaml_mapping(blk.code)
                except FrontmatterError as exc:
                    errors.append(f"{rel} ({blk.ff_id}): invalid YAML in forcing:llm block: {exc}")
                    continue
                if not payload.get("prompt"):
                    errors.append(f"{rel} ({blk.ff_id}): forcing:llm block missing `prompt`.")
                rubric = payload.get("rubric")
                if not isinstance(rubric, dict) or not rubric.get("pass") or not rubric.get("fail"):
                    errors.append(
                        f"{rel} ({blk.ff_id}): forcing:llm block must define `rubric: {{pass, fail}}`."
                    )
            elif blk.kind == "deterministic" and (
                status == "active" or (run_drafts and status == "under_discussion")
            ):
                # Resolved on PATH: on Windows a bare `bash` finds System32's WSL launcher first.
                bash = shutil.which("bash") or "bash"
                try:
                    proc = subprocess.run(
                        [bash, "-euo", "pipefail", "-c", blk.code],
                        cwd=str(repo_root),
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        timeout=60,
                        check=False,
                    )
                except subprocess.TimeoutExpired:
                    errors.append(
                        f"{rel} ({blk.ff_id}): deterministic forcing function timed out after 60s."
                    )
                    continue
                if proc.returncode != 0:
                    detail = (proc.stderr or proc.stdout).strip()
                    errors.append(
                        f"{rel} ({blk.ff_id}): deterministic forcing function failed "
                        f"(exit {proc.returncode}): {detail}"
                    )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate and execute rule forcing functions.")
    parser.add_argument("--gov-root", type=Path, default=GOV_ROOT)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument(
        "--run-drafts",
        action="store_true",
        help="Also execute deterministic forcing blocks on under_discussion rules.",
    )
    args = parser.parse_args()

    errors = run_check(args.gov_root, args.repo_root, run_drafts=args.run_drafts)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("OK: all rule forcing functions are valid and active deterministic checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
