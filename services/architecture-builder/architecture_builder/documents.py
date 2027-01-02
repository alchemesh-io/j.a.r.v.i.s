"""The front matter of a repository, parsed once per downloaded commit and within a budget.

Repositories belong to whoever signs in, and the parser's time grows with nesting depth times
length: both are bounded per file, and the total per repository.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from workunits.frontmatter import FrontmatterError, parse_frontmatter, split_frontmatter

MAX_FRONT_MATTER_CHARS = 32 * 1024
MAX_BRACKETS_PER_LINE = 64
MAX_TOTAL_FRONT_MATTER_CHARS = 2 * 1024 * 1024
RESERVED_FILES = {"index.md", "log.md", "readme.md"}
PARSED_BYTES_PER_CHAR = 25  # memory the parsed objects take, measured on the worst case


@dataclass(frozen=True)
class Documents:
    fronts: dict[str, dict[str, Any]]  # by path; only the files that have a front matter
    problems: list[str]  # one line per file left out
    size: int = 0  # estimated bytes held by `fronts`


def parse_documents(files: dict[str, bytes]) -> Documents:
    fronts: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    budget = MAX_TOTAL_FRONT_MATTER_CHARS
    for path, content in sorted(files.items()):
        name = path.rsplit("/", 1)[-1].lower()
        if not name.endswith(".md") or name in RESERVED_FILES:
            continue
        try:
            text = content.decode("utf-8-sig").replace("\r\n", "\n")
            raw, _ = split_frontmatter(text)
            if raw is None:
                continue
            if len(raw) > MAX_FRONT_MATTER_CHARS or any(
                line.count("[") + line.count("{") > MAX_BRACKETS_PER_LINE
                for line in raw.split("\n")
            ):
                raise ValueError("front matter too large or too deeply nested")
            budget -= len(raw)
            if budget < 0:
                problems.append(
                    f"{path}: too much front matter, this file and the next are skipped"
                )
                break
            front, _ = parse_frontmatter(text)
        except (ValueError, RecursionError, FrontmatterError) as error:
            problems.append(f"{path}: {error}")
            continue
        if front:
            fronts[path] = front
    used = MAX_TOTAL_FRONT_MATTER_CHARS - max(budget, 0)
    return Documents(fronts, problems, used * PARSED_BYTES_PER_CHAR)
