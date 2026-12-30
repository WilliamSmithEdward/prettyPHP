"""Formatting around lines the PHP grammar cannot parse (``syntax_errors = format_around``).

Looks for the fewest whole lines whose removal lets the source parse cleanly,
hides them behind unique placeholder comments, formats and verifies the rest,
and restores the hidden lines at their placeholder's indentation. Each hidden
line must sit between the same two code tokens before and after formatting.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from tree_sitter import Node as TSNode

from prettyphp.parsing import parse_tree
from prettyphp.rewrites import is_placeholder_comment

MAX_REGIONS = 8
MAX_PARSES = 250
WINDOW = 2
MAX_WIDTH = 3
_MAX_SPAN_SCAN = 24

_PLACEHOLDER_PREFIX = "// #prettyphp-hidden:"
_PLACEHOLDER_RE = re.compile(r"^([ \t]*)(// #prettyphp-hidden:[0-9a-f]{16})([ \t]*)$")


@dataclass
class Masked:
    text: str
    hidden: dict[str, str]
    hidden_rows: tuple[int, ...] = ()


def isolate(source: str) -> Masked | None:
    """Return ``source`` with the fewest unreadable lines hidden, or None."""
    lines = _split_lines(source)
    keep = [True] * len(lines)
    protected = [_protected(line) for line in lines]
    parses = 0
    for _ in range(MAX_REGIONS + 1):
        count, size, span = _errors(_blanked(lines, keep))
        parses += 1
        if count == 0:
            if all(keep) or not _worth_it(lines, keep):
                return None
            masked = hide(lines, keep)
            masked.hidden_rows = tuple(number + 1 for number, kept in enumerate(keep) if not kept)
            return masked
        if span is None:
            return None
        best: tuple[int, int] | None = None
        best_rows: list[int] = []
        start_row = max(span[0] - WINDOW, 0)
        end_row = min(span[1] + WINDOW, len(lines) - 1)
        if end_row - start_row > _MAX_SPAN_SCAN:
            head_end = min(span[0] + WINDOW + 4, end_row)
            tail_start = max(span[1] - WINDOW - 4, head_end + 1)
            candidates = list(range(end_row, tail_start - 1, -1)) + list(range(head_end, start_row - 1, -1))
        else:
            candidates = list(range(end_row, start_row - 1, -1))
        for width in range(1, MAX_WIDTH + 1):
            for first in candidates:
                rows = list(range(first, min(first + width, len(lines))))
                if any(not keep[r] or protected[r] or not _content(lines[r]).strip() for r in rows):
                    continue
                trial = list(keep)
                for r in rows:
                    trial[r] = False
                metric = _errors(_blanked(lines, trial))[:2]
                parses += 1
                if parses > MAX_PARSES:
                    return None
                if metric < (count, size) and (best is None or metric < best):
                    best, best_rows = metric, rows
                    if best == (0, 0):
                        break
            if best is not None:
                break
        if best is None:
            return None
        for r in best_rows:
            keep[r] = False
    return None


def hide(lines: list[str], keep: list[bool]) -> Masked:
    out: list[str] = []
    hidden: dict[str, str] = {}
    i = 0
    while i < len(lines):
        if keep[i]:
            out.append(lines[i])
            i += 1
            continue
        start = i
        while i < len(lines) and not keep[i]:
            i += 1
        chunk = "".join(lines[start:i])
        digest = hashlib.sha256(f"isolate:{start}:{chunk}".encode()).hexdigest()[:16]
        marker = f"{_PLACEHOLDER_PREFIX}{digest}"
        hidden[marker] = chunk
        ending = lines[i - 1][len(_content(lines[i - 1])) :]
        out.append(marker + (ending or "\n"))
    return Masked("".join(out), hidden)


def restore(formatted: str, hidden: dict[str, str]) -> str:
    out: list[str] = []
    for line in _split_lines(formatted):
        content = _content(line)
        ending = line[len(content) :]
        match = _PLACEHOLDER_RE.match(content)
        if match and match.group(2) in hidden:
            indent_prefix = match.group(1)
            original = hidden[match.group(2)]
            restored = _reindent(original, indent_prefix)
            if ending and not restored.endswith(("\n", "\r")):
                restored += ending
            out.append(restored)
        else:
            out.append(line)
    return "".join(out)


def _reindent(chunk: str, target_indent: str) -> str:
    lines = _split_lines(chunk)
    # Never reindent chunks that look like heredocs/nowdocs or multiline strings.
    if any("<<<" in line for line in lines):
        return chunk
    non_empty = [line for line in lines if _content(line).strip()]
    if not non_empty:
        return chunk
    margin = min(len(_content(line)) - len(_content(line).lstrip(" \t")) for line in non_empty)
    out: list[str] = []
    for line in lines:
        content = _content(line)
        ending = line[len(content) :]
        if not content.strip():
            out.append(ending)
        else:
            out.append(target_indent + content[margin:] + ending)
    return "".join(out)


def _worth_it(lines: list[str], keep: list[bool]) -> bool:
    written = [kept for line, kept in zip(lines, keep, strict=True) if _content(line).strip()]
    if sum(1 for kept in written if not kept) * 2 > len(written):
        return False
    tree = parse_tree(_blanked(lines, keep))
    return any(child.type not in ("comment", "php_tag") for child in tree.root_node.children)


def _protected(line: str) -> bool:
    stripped = _content(line).strip()
    if is_placeholder_comment(stripped):
        return True
    if stripped in ("<?php", "<?", "?>", "{", "}", "};"):
        return True
    return stripped.startswith("<?php") or stripped.startswith("#!")


def _blanked(lines: list[str], keep: list[bool]) -> str:
    return "".join(line if kept else line[len(_content(line)) :] for line, kept in zip(lines, keep, strict=True))


def _errors(text: str) -> tuple[int, int, tuple[int, int] | None]:
    tree = parse_tree(text)
    if not tree.root_node.has_error:
        return 0, 0, None
    count = 0
    size = 0
    first: TSNode | None = None
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.is_error or node.is_missing:
            count += 1
            size += node.end_byte - node.start_byte
            if first is None or node.start_byte < first.start_byte:
                first = node
            continue
        if node.has_error:
            stack.extend(node.children)
    if first is None:
        return 1, 0, None
    return count, size, (first.start_point[0], first.end_point[0])


def _split_lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def _content(line: str) -> str:
    return line.rstrip("\r\n")
