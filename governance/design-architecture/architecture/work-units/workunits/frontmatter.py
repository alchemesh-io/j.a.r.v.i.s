"""Zero-dependency strict YAML frontmatter parser for OKF v0.3 documents.

Supports the YAML 1.2 core subset used by OKF frontmatter:
- Block mappings (nested), block sequences (scalars or mappings)
- Flow mappings `{ key: value, ... }` and flow sequences `[a, b, ...]`
- Quoted strings (single and double, UTF-8 safe), bare scalars, booleans, ints, floats, null
- Block scalars (`|`, `|-`, `>`, `>-`) preserving `#`, blank lines, and relative indentation
- Comments (`# ...`) outside quotes
- Rejects duplicate mapping keys (OKF v0.3 section 4)
"""

from __future__ import annotations

import re
from typing import Any


class FrontmatterError(ValueError):
    """Raised when YAML frontmatter is malformed or violates OKF rules."""


def split_frontmatter(text: str) -> tuple[str | None, str]:
    """Return `(raw_yaml, body)`. Returns `(None, text)` if no frontmatter."""
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return None, text
    for idx in range(1, len(lines)):
        if lines[idx] == "---":
            raw_yaml = "\n".join(lines[1:idx])
            body = "\n".join(lines[idx + 1 :])
            if text.endswith("\n"):
                body += "\n"
            return raw_yaml, body
    raise FrontmatterError("Unterminated frontmatter block (missing closing '---').")


def parse_frontmatter(text: str) -> tuple[dict[str, Any] | None, str]:
    """Parse YAML frontmatter from Markdown text."""
    raw_yaml, body = split_frontmatter(text)
    if raw_yaml is None:
        return None, body
    if not raw_yaml.strip():
        return {}, body
    data = parse_yaml_mapping(raw_yaml)
    if not isinstance(data, dict):
        raise FrontmatterError("Frontmatter must parse as a YAML mapping.")
    return data, body


def _can_open_quote(text: str, idx: int) -> bool:
    """Return True if a quote at `idx` starts a YAML token rather than a mid-word apostrophe."""
    if idx == 0:
        return True
    prev = text[idx - 1]
    return prev.isspace() or prev in "[:,{-"


def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if escaped:
            escaped = False
            i += 1
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            i += 1
            continue
        if in_single:
            if ch == "'":
                if i + 1 < n and line[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if ch == "'" and _can_open_quote(line, i):
            in_single = True
        elif ch == '"' and _can_open_quote(line, i):
            in_double = True
        elif ch == "#" and (i == 0 or line[i - 1].isspace()):
            return line[:i].rstrip()
        i += 1
    return line.rstrip()


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    depth_sq = 0
    depth_cu = 0
    in_single = False
    in_double = False
    escaped = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if escaped:
            buf.append(ch)
            escaped = False
            i += 1
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            buf.append(ch)
            i += 1
            continue
        if in_single:
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    buf.append("''")
                    i += 2
                    continue
                in_single = False
            buf.append(ch)
            i += 1
            continue
        if ch == "'" and _can_open_quote(text, i):
            in_single = True
            buf.append(ch)
        elif ch == '"' and _can_open_quote(text, i):
            in_double = True
            buf.append(ch)
        elif ch == "[":
            depth_sq += 1
            buf.append(ch)
        elif ch == "]":
            depth_sq -= 1
            buf.append(ch)
        elif ch == "{":
            depth_cu += 1
            buf.append(ch)
        elif ch == "}":
            depth_cu -= 1
            buf.append(ch)
        elif ch == sep and depth_sq == 0 and depth_cu == 0:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    if depth_sq != 0 or depth_cu != 0 or in_single or in_double:
        raise FrontmatterError(f"Unbalanced brackets or quotes in: {text!r}")
    return parts


def _find_key_colon(text: str) -> int:
    in_single = False
    in_double = False
    escaped = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if escaped:
            escaped = False
            i += 1
            continue
        if in_double:
            if ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
            i += 1
            continue
        if in_single:
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if ch == "'" and _can_open_quote(text, i):
            in_single = True
        elif ch == '"' and _can_open_quote(text, i):
            in_double = True
        elif ch == ":" and (i + 1 == n or text[i + 1].isspace()):
            return i
        i += 1
    return -1


def parse_scalar(value: str) -> Any:
    """Parse a YAML inline value (scalar, flow list, or flow mapping)."""
    s = value.strip()
    if not s:
        return None
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        return [parse_scalar(item) for item in _split_top_level(inner, ",")]
    if s.startswith("{") and s.endswith("}"):
        inner = s[1:-1].strip()
        if not inner:
            return {}
        result: dict[str, Any] = {}
        for item in _split_top_level(inner, ","):
            colon = _find_key_colon(item)
            if colon == -1:
                raise FrontmatterError(f"Invalid flow mapping entry: {item!r}")
            k = _unquote_key(item[:colon].strip())
            if k in result:
                raise FrontmatterError(f"Duplicate key in flow mapping: {k!r}")
            v = item[colon + 1 :].strip()
            result[k] = parse_scalar(v)
        return result
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        if len(s) < 2:
            raise FrontmatterError(f"Invalid quoted string: {s!r}")
        if s[0] == "'":
            return s[1:-1].replace("''", "'")
        return _unescape_double_quoted(s[1:-1])
    if s in ("null", "Null", "NULL", "~"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[+-]?[0-9]+", s):
        return int(s)
    if re.fullmatch(r"[+-]?[0-9]+\.[0-9]+", s):
        return float(s)
    if s.startswith(("[", "{")) or s.endswith(("]", "}")):
        raise FrontmatterError(f"Malformed flow collection: {s!r}")
    return s


_ESCAPE_MAP = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}


def _unescape_double_quoted(raw: str) -> str:
    def repl(match: re.Match[str]) -> str:
        esc = match.group(1)
        if esc in _ESCAPE_MAP:
            return _ESCAPE_MAP[esc]
        if esc.startswith("u") and len(esc) == 5:
            return chr(int(esc[1:], 16))
        return match.group(0)

    return re.sub(r'\\(["\\/bfnrt]|u[0-9a-fA-F]{4})', repl, raw)


def _unquote_key(key: str) -> str:
    if (key.startswith('"') and key.endswith('"')) or (key.startswith("'") and key.endswith("'")):
        return str(parse_scalar(key))
    return key


def _skip_blank_and_comments(raw_lines: list[str], pos: int) -> int:
    n = len(raw_lines)
    while pos < n:
        line = raw_lines[pos]
        if "\t" in line[: len(line) - len(line.lstrip(" \t"))]:
            raise FrontmatterError(f"Tabs are not allowed for indentation (line {pos + 1}).")
        cleaned = _strip_comment(line)
        if cleaned.strip():
            return pos
        pos += 1
    return pos


def _line_indent_and_content(raw_lines: list[str], pos: int) -> tuple[int, str]:
    line = raw_lines[pos]
    if "\t" in line[: len(line) - len(line.lstrip(" \t"))]:
        raise FrontmatterError(f"Tabs are not allowed for indentation (line {pos + 1}).")
    cleaned = _strip_comment(line)
    indent = len(cleaned) - len(cleaned.lstrip(" "))
    return indent, cleaned.lstrip(" ")


def _consume_block_scalar(
    raw_lines: list[str], pos: int, parent_indent: int, style: str
) -> tuple[str, int]:
    """Read a literal (`|`/`|-`) or folded (`>`/`>-`) block scalar verbatim from raw lines."""
    n = len(raw_lines)
    collected: list[str] = []
    block_indent: int | None = None

    while pos < n:
        raw_line = raw_lines[pos]
        if not raw_line.strip():
            collected.append("")
            pos += 1
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        if indent <= parent_indent:
            break
        if block_indent is None:
            block_indent = indent
        if indent < block_indent:
            break
        collected.append(raw_line[block_indent:])
        pos += 1

    # Strip trailing blank lines (then restore single trailing newline unless chomping `-`)
    while collected and collected[-1] == "":
        collected.pop()

    if style.startswith("|"):
        text = "\n".join(collected)
    else:
        # Folded scalar: join consecutive non-empty non-indented lines with spaces
        folded_parts: list[str] = []
        for idx, entry in enumerate(collected):
            if idx == 0:
                folded_parts.append(entry)
            elif (
                entry == ""
                or collected[idx - 1] == ""
                or entry.startswith(" ")
                or collected[idx - 1].startswith(" ")
            ):
                folded_parts.append("\n" + entry)
            else:
                folded_parts.append(" " + entry)
        text = "".join(folded_parts)

    if not style.endswith("-") and text:
        text += "\n"
    return text, pos


def parse_yaml_mapping(raw: str) -> dict[str, Any]:
    """Parse block YAML into a Python dict, rejecting duplicate keys."""
    raw_lines = raw.splitlines()
    pos = _skip_blank_and_comments(raw_lines, 0)
    if pos >= len(raw_lines):
        return {}

    base_indent, _ = _line_indent_and_content(raw_lines, pos)
    val, next_pos = _parse_block(raw_lines, pos, base_indent)
    next_pos = _skip_blank_and_comments(raw_lines, next_pos)
    if next_pos < len(raw_lines):
        _, leftover = _line_indent_and_content(raw_lines, next_pos)
        raise FrontmatterError(f"Unexpected trailing YAML at: {leftover!r}")
    if not isinstance(val, dict):
        raise FrontmatterError("Top-level YAML frontmatter must be a mapping.")
    return val


def _parse_block(raw_lines: list[str], pos: int, base_indent: int) -> tuple[Any, int]:
    indent, content = _line_indent_and_content(raw_lines, pos)
    if indent < base_indent:
        raise FrontmatterError(f"Unexpected indentation at: {content!r}")
    if content.startswith("- ") or content == "-":
        return _parse_sequence(raw_lines, pos, indent)
    return _parse_mapping(raw_lines, pos, indent)


def _parse_sequence(raw_lines: list[str], pos: int, base_indent: int) -> tuple[list[Any], int]:
    items: list[Any] = []
    n = len(raw_lines)
    while True:
        pos = _skip_blank_and_comments(raw_lines, pos)
        if pos >= n:
            break
        indent, content = _line_indent_and_content(raw_lines, pos)
        if indent < base_indent:
            break
        if indent > base_indent:
            raise FrontmatterError(f"Unexpected indentation in sequence: {content!r}")
        if not (content.startswith("- ") or content == "-"):
            break
        rest = content[2:].strip() if content.startswith("- ") else ""
        pos += 1
        if not rest:
            next_pos = _skip_blank_and_comments(raw_lines, pos)
            if next_pos < n:
                child_indent, _ = _line_indent_and_content(raw_lines, next_pos)
                if child_indent > base_indent:
                    child, pos = _parse_block(raw_lines, next_pos, child_indent)
                    items.append(child)
                    continue
            items.append(None)
            continue

        colon = _find_key_colon(rest)
        if colon != -1 and not rest.startswith(("{", "[", '"', "'")):
            item_indent = base_indent + 2
            synthetic = [" " * item_indent + rest]
            while pos < n:
                raw_line = raw_lines[pos]
                if not raw_line.strip():
                    synthetic.append(raw_line)
                    pos += 1
                    continue
                next_indent, _ = _line_indent_and_content(raw_lines, pos)
                if next_indent < item_indent:
                    break
                synthetic.append(raw_line)
                pos += 1
            mapping, used = _parse_mapping(synthetic, 0, item_indent)
            used = _skip_blank_and_comments(synthetic, used)
            if used != len(synthetic):
                raise FrontmatterError(f"Malformed mapping inside sequence item: {rest!r}")
            items.append(mapping)
        else:
            items.append(parse_scalar(rest))
    return items, pos


def _parse_mapping(raw_lines: list[str], pos: int, base_indent: int) -> tuple[dict[str, Any], int]:
    mapping: dict[str, Any] = {}
    n = len(raw_lines)
    while True:
        pos = _skip_blank_and_comments(raw_lines, pos)
        if pos >= n:
            break
        indent, content = _line_indent_and_content(raw_lines, pos)
        if indent < base_indent:
            break
        if indent > base_indent:
            raise FrontmatterError(f"Unexpected indentation in mapping: {content!r}")
        if content.startswith("- ") or content == "-":
            break
        colon = _find_key_colon(content)
        if colon == -1:
            raise FrontmatterError(f"Expected 'key: value' mapping entry, got: {content!r}")
        key = _unquote_key(content[:colon].strip())
        if not key:
            raise FrontmatterError(f"Empty key in mapping line: {content!r}")
        if key in mapping:
            raise FrontmatterError(f"Duplicate YAML key: {key!r}")
        rest = content[colon + 1 :].strip()
        pos += 1
        if rest in ("|", "|-", ">", ">-"):
            val, pos = _consume_block_scalar(raw_lines, pos, base_indent, rest)
            mapping[key] = val
        elif rest:
            mapping[key] = parse_scalar(rest)
        else:
            next_pos = _skip_blank_and_comments(raw_lines, pos)
            if next_pos < n:
                child_indent, _ = _line_indent_and_content(raw_lines, next_pos)
                if child_indent > base_indent:
                    child, pos = _parse_block(raw_lines, next_pos, child_indent)
                    mapping[key] = child
                    continue
            mapping[key] = None
    return mapping, pos
