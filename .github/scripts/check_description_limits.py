#!/usr/bin/env python3
"""Check 5: Description limits and glossary category nesting depth.

Validates:
- Every concept (and bundle-root index.md) has a non-empty `description`
- Every `description` is strictly one sentence and at most 1,024 characters
- Glossary category folders under `knowledge-catalog/` nest at most 3 levels deep
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import (
    GOV_ROOT,
    FrontmatterError,
    load_all_concepts,
    parse_frontmatter,
    split_sentences,
)

MAX_DESCRIPTION_LEN = 1024
MAX_GLOSSARY_DEPTH = 3


def _check_description(label: str, desc: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(desc, str) or not desc.strip():
        return [f"{label}: `description` must be a non-empty string."]
    if "\n" in desc.strip():
        errors.append(f"{label}: `description` must be a single line (one sentence).")
    if len(desc) > MAX_DESCRIPTION_LEN:
        errors.append(
            f"{label}: `description` exceeds {MAX_DESCRIPTION_LEN} characters ({len(desc)})."
        )
    sentences = split_sentences(desc)
    if len(sentences) != 1:
        errors.append(
            f"{label}: `description` must be strictly one sentence, found {len(sentences)}."
        )
    return errors


def run_check(gov_root: Path = GOV_ROOT) -> list[str]:
    errors: list[str] = []

    root_index = gov_root / "index.md"
    if root_index.is_file():
        try:
            fm, _ = parse_frontmatter(root_index.read_text(encoding="utf-8"))
        except FrontmatterError as exc:
            errors.append(f"index.md: {exc}")
        else:
            if fm is not None:
                errors.extend(_check_description("index.md", fm.get("description")))

    docs, load_errors = load_all_concepts(gov_root)
    errors.extend(load_errors)

    for doc in docs:
        errors.extend(_check_description(doc.rel_path, doc.frontmatter.get("description")))

    # Glossary category nesting depth <= 3 levels under knowledge-catalog/
    kc_root = gov_root / "knowledge-catalog"
    if kc_root.is_dir():
        for path in sorted(kc_root.rglob("*")):
            if path.is_dir() and not path.name.startswith("."):
                depth = len(path.relative_to(kc_root).parts)
                if depth > MAX_GLOSSARY_DEPTH:
                    rel = path.relative_to(gov_root).as_posix()
                    errors.append(
                        f"{rel}: glossary category nests {depth} levels deep "
                        f"(maximum allowed is {MAX_GLOSSARY_DEPTH})."
                    )

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate description limits and glossary nesting depth."
    )
    parser.add_argument("--gov-root", type=Path, default=GOV_ROOT)
    args = parser.parse_args()

    errors = run_check(args.gov_root)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print(
        f"OK: all descriptions are single-sentence (<= {MAX_DESCRIPTION_LEN} chars) "
        f"and glossary nesting is <= {MAX_GLOSSARY_DEPTH} levels."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
