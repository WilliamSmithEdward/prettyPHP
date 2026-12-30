"""The printer's shared machinery: dispatch, tokens, comments, spacing, and lists."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from typing import TypeVar

from prettyphp.doc import (
    BREAK_PARENT,
    ENSURE_LINE,
    HARDLINE,
    LINE,
    SOFTLINE,
    Doc,
    Group,
    IfBreak,
    LineSuffix,
    Wrapped,
    group,
    indent,
    join,
)
from prettyphp.settings import Settings
from prettyphp.syntax import Comment, Node, SourceFile

Handler = Callable[[Node], Doc]
T = TypeVar("T")

_WORD = re.compile(r"[A-Za-z0-9_$\u0080-\uffff]")

_MERGING_PAIRS = {
    ("+", "+"),
    ("-", "-"),
    ("&", "&"),
    ("|", "|"),
    ("=", "="),
    ("<", "<"),
    (">", ">"),
    ("<", "="),
    (">", "="),
    ("<", ">"),
    ("!", "="),
    ("=", ">"),
    ("?", "?"),
    ("?", "-"),
    ("?", ">"),
    ("/", "/"),
    ("/", "*"),
    ("*", "/"),
    ("*", "*"),
    ("-", ">"),
    (":", ":"),
    (".", "."),
    (".", "="),
    ("+", "="),
    ("-", "="),
    ("*", "="),
    ("/", "="),
    ("%", "="),
    ("&", "="),
    ("|", "="),
    ("^", "="),
    ("=", "&"),
    ("<", "?"),
    ("#", "["),
}

_URL = re.compile(r"\w+://")
_LIST_ITEM = re.compile(r"^(?:[-*+]\s|\d+[.)]\s)")

_INDENTING = frozenset(
    {
        "declaration_list",
        "enum_declaration_list",
        "compound_statement",
        "use_list",
        "property_hook_list",
        "match_block",
    }
)

IGNORE = "prettyphp-ignore"
IGNORE_START = "prettyphp-ignore-start"
IGNORE_END = "prettyphp-ignore-end"


def comment_body(comment: Comment) -> str:
    if comment.text.startswith("//"):
        return comment.text[2:].strip()
    if comment.is_hash:
        return comment.text[1:].strip()
    return ""


class Core:
    _CLASS_HANDLERS: dict[str, Callable[..., Doc]] = {}

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        handlers: dict[str, Callable[..., Doc]] = {}
        for base in reversed(cls.__mro__):
            for name, value in base.__dict__.items():
                if name.startswith("p_") and callable(value):
                    handlers[name[2:]] = value
        cls._CLASS_HANDLERS = handlers

    def __init__(self, settings: Settings, file: SourceFile, php_version: float) -> None:
        self.settings = settings
        self.file = file
        self.php_version = php_version
        self._hoisted: set[int] = set()

    # Dispatch -----------------------------------------------------------

    def print(self, node: Node) -> Doc:
        if node.verbatim:
            return self.verbatim(node)
        if node.text is not None:
            return self.tok(node)
        handler = self._CLASS_HANDLERS.get(node.type)
        if handler is None:
            return self.generic(node)
        return handler(self, node)

    # Tokens and comments ------------------------------------------------

    def tok(self, t: Node | None, *, leading: bool = True, trailing: bool = True) -> Doc:
        if t is None:
            return ""
        text = t.text
        if text is None:
            return self.print(t)
        has_leading = leading and bool(t.leading) and id(t) not in self._hoisted
        has_trailing = trailing and bool(t.trailing)
        if not has_leading and not has_trailing:
            if "\n" in text or "\r" in text:
                return self.multiline_token(text)
            return text
        parts: list[Doc] = []
        if has_leading:
            parts.append(self.leading_comments(t))
        parts.append(self.multiline_token(text) if ("\n" in text or "\r" in text) else text)
        if has_trailing:
            parts.append(self.trailing_comments(t.trailing))
        return parts

    def token_text(self, t: Node) -> Doc:
        text = t.text or ""
        if "\n" in text or "\r" in text:
            return self.multiline_token(text)
        return text

    def multiline_token(self, text: str) -> Doc:
        return [text, BREAK_PARENT]

    def hoist_leading(self, node: Node | None) -> Doc:
        if node is None or node.verbatim:
            return ""
        first = next(node.tokens(), None)
        if first is None or not first.leading or first.verbatim:
            return ""
        self._hoisted.add(id(first))
        return self.leading_comments(first)

    def leading_comments(self, t: Node, *, first_blank_allowed: bool = False) -> Doc:
        parts: list[Doc] = [ENSURE_LINE]
        comments = t.leading
        i = 0
        while i < len(comments):
            comment = comments[i]
            if i > 0 or first_blank_allowed:
                if comment.newlines_before >= 2 and self.settings.max_blank_lines > 0:
                    parts.append(HARDLINE)
            run = [comment]
            same_line_after_comment = i > 0 and comment.newlines_before == 0
            if comment.is_line and not comment.is_hash and not same_line_after_comment:
                while (
                    i + len(run) < len(comments)
                    and comments[i + len(run)].is_line
                    and not comments[i + len(run)].is_hash
                    and comments[i + len(run)].newlines_before == 1
                ):
                    run.append(comments[i + len(run)])
            if len(run) > 1 or comment.is_line:
                if comment.is_hash or same_line_after_comment:
                    parts.append(self.normalize_line_comment(comment.text))
                else:
                    parts.append(self.line_comment_block(run))
                parts.append(HARDLINE)
            else:
                parts.append(self.block_comment(comment))
                parts.append(HARDLINE if comment.newline_after else " ")
            i += len(run)
        if t.newlines_before >= 2 and comments and self.settings.max_blank_lines > 0 and parts:
            if parts[-1] is HARDLINE:
                parts.append(HARDLINE)
        return parts

    def trailing_comments(self, comments: Sequence[Comment], *, break_parent: bool = True) -> Doc:
        parts: list[Doc] = []
        for comment in comments:
            if comment.is_line:
                parts.append(LineSuffix([" ", self.normalize_line_comment(comment.text)]))
                if break_parent:
                    parts.append(BREAK_PARENT)
            else:
                parts.append([" ", self.block_comment(comment)])
        return parts

    def normalize_line_comment(self, text: str) -> str:
        text = text.rstrip()
        if not self.settings.comment_space:
            return text
        if text.startswith("//") and len(text) > 2 and text[2].isalnum():
            return "// " + text[2:]
        if text.startswith("#") and not text.startswith("#[") and not text.startswith("#!") and len(text) > 1 and text[1].isalnum():
            return "# " + text[1:]
        return text

    def block_comment(self, comment: Comment) -> Doc:
        lines = re.split(r"\r\n|\r|\n", comment.text)
        if len(lines) == 1:
            return comment.text
        rest = lines[1:]
        stars = all(line.strip().startswith("*") for line in rest if line.strip())
        if stars:
            body = [" " + line.strip() if line.strip() else "" for line in rest]
        else:
            margin = min((len(line) - len(line.lstrip()) for line in rest if line.strip()), default=0)
            body = [line[margin:].rstrip() for line in rest]
        parts: list[Doc] = [lines[0].rstrip()]
        for line in body:
            parts.append(HARDLINE)
            parts.append(line)
        return parts

    def line_comment_block(self, run: Sequence[Comment]) -> Doc:
        texts = [self.normalize_line_comment(c.text) for c in run]
        if not self.settings.comment_wrap:
            return join(HARDLINE, texts)
        segments: list[Doc] = []
        paragraph: list[str] = []

        def flush() -> None:
            if paragraph:
                segments.append(_paragraph(list(paragraph)))
                paragraph.clear()

        for text in texts:
            if _reflowable(text, len(texts)):
                paragraph.append(text)
            else:
                flush()
                segments.append(text)
        flush()
        return join(HARDLINE, segments)

    # Verbatim ----------------------------------------------------------

    def verbatim(self, node: Node) -> Doc:
        first = node.first_token()
        last = node.last_token()
        if first is None or last is None or node.start < 0:
            return self.generic(node)
        text = self.file.text(first.start, last.end)
        parts: list[Doc] = []
        if first.leading:
            parts.append(self.leading_comments(first))
        parts.append(self.multiline_token(text) if ("\n" in text or "\r" in text) else text)
        if last.trailing:
            parts.append(self.trailing_comments(last.trailing))
        return parts

    # Generic printing ---------------------------------------------------

    def generic(self, node: Node) -> Doc:
        parts: list[Doc] = []
        previous: Node | None = None
        for child in node.children:
            if previous is not None and self.space_between(previous, child):
                parts.append(" ")
            parts.append(self.print(child))
            previous = child
        return parts

    def space_between(self, left: Node, right: Node) -> bool:
        a = left.last_token()
        b = right.first_token()
        if a is None or b is None:
            return False
        if a.end >= 0 and b.start >= 0 and b.start >= a.end:
            if b.start > a.end or a.trailing or b.leading:
                return True
            return self.would_merge(a.text or "", b.text or "")
        return self.default_space(a.text or "", b.text or "")

    def default_space(self, left: str, right: str) -> bool:
        if not left or not right:
            return False
        if right in (",", ";", ")", "]", "->", "?->", "::") or left in ("(", "[", "->", "?->", "::", "$", "\\", "@"):
            return False
        return True

    @staticmethod
    def would_merge(left: str, right: str) -> bool:
        if not left or not right:
            return False
        a, b = left[-1], right[0]
        if _WORD.match(a) and _WORD.match(b):
            return True
        return (a, b) in _MERGING_PAIRS

    def join_tokens(self, docs: Sequence[tuple[Node, Doc]]) -> Doc:
        parts: list[Doc] = []
        previous: Node | None = None
        for node, doc in docs:
            if previous is not None:
                a = previous.last_token()
                b = node.first_token()
                if a is not None and b is not None and self.would_merge(a.text or "", b.text or ""):
                    parts.append(" ")
            parts.append(doc)
            previous = node
        return parts

    def spaced(self, nodes: Iterable[Node]) -> Doc:
        return join(" ", [self.print(n) for n in nodes])

    def indent_depth(self, node: Node) -> int:
        depth = 0
        parent = node.parent
        while parent is not None:
            if parent.type in _INDENTING:
                depth += 1
            elif parent.type in ("case_statement", "default_statement"):
                depth += 1
            elif parent.type == "switch_block" and self.settings.switch_case_indent:
                depth += 1
            parent = parent.parent
        return depth

    # Spacing knobs ------------------------------------------------------

    def paren_pad(self) -> str:
        return " " if self.settings.space_inside_parens else ""

    def paren_line(self) -> Doc:
        return LINE if self.settings.space_inside_parens else SOFTLINE

    def bracket_pad(self) -> str:
        return " " if self.settings.space_inside_brackets else ""

    def bracket_line(self) -> Doc:
        return LINE if self.settings.space_inside_brackets else SOFTLINE

    # Lists --------------------------------------------------------------

    def has_blank_before(self, node: Node) -> bool:
        first = node.first_token()
        if first is None or self.settings.max_blank_lines == 0:
            return False
        if first.leading:
            return first.leading[0].newlines_before >= 2
        return first.newlines_before >= 2

    def has_comments_before(self, node: Node) -> bool:
        first = node.first_token()
        return first is not None and bool(first.leading)

    def ignore_marker(self, node: Node) -> str | None:
        first = node.first_token()
        if first is None:
            return None
        for comment in first.leading:
            if comment.is_line:
                body = comment_body(comment)
                if body in (IGNORE, IGNORE_START, IGNORE_END):
                    return body
        return None

    def print_list(
        self,
        items: Sequence[Node],
        blank: Callable[[Node, Node], bool],
        print_item: Callable[[Node], Doc] | None = None,
        aligned: dict[int, Doc] | None = None,
    ) -> Doc:
        printer = print_item or self.print
        parts: list[Doc] = []
        previous: Node | None = None
        i = 0
        while i < len(items):
            item = items[i]
            marker = self.ignore_marker(item)
            if previous is not None:
                parts.append([HARDLINE, HARDLINE] if blank(previous, item) else HARDLINE)
            if marker == IGNORE_START:
                end = i
                while end + 1 < len(items) and self.ignore_marker(items[end + 1]) != IGNORE_END:
                    end += 1
                parts.append(self.verbatim_range(items[i : end + 1]))
                previous = items[end]
                i = end + 1
                continue
            if marker == IGNORE:
                parts.append(self.verbatim(item))
            elif aligned is not None and id(item) in aligned:
                parts.append(aligned[id(item)])
            else:
                parts.append(printer(item))
            previous = item
            i += 1
        return parts

    def verbatim_range(self, items: Sequence[Node]) -> Doc:
        first = items[0].first_token()
        last = items[-1].last_token()
        if first is None or last is None or first.start < 0 or last.end < 0:
            return join(HARDLINE, [self.print(item) for item in items])
        holder = Node(type="verbatim_range", start=first.start, end=last.end)
        holder.children = list(items)
        return self.verbatim(holder)

    # Shared layout helpers ----------------------------------------------

    def split_leading(self, node: Node, build: Callable[[], T]) -> tuple[Doc, T]:
        first = node.first_token()
        if first is None or not first.leading:
            return "", build()
        saved = first.leading
        first.leading = []
        try:
            built = build()
        finally:
            first.leading = saved
        return self.leading_comments(first), built

    def split_trailing(self, node: Node, build: Callable[[], T]) -> tuple[Doc, T]:
        last = node.last_token()
        if last is None or not last.trailing:
            return "", build()
        saved = last.trailing
        last.trailing = []
        try:
            built = build()
        finally:
            last.trailing = saved
        return self.trailing_comments(saved), built

    def closing(self, close: Node, line: Doc) -> Doc:
        if close.leading and line == "":
            line = HARDLINE
        return [
            self.close_comments(close),
            line,
            self.tok(close, leading=False, trailing=False),
            self.trailing_comments(close.trailing, break_parent=False),
        ]

    def close_comments(self, close: Node | None) -> Doc:
        if close is None or not close.leading:
            return ""
        parts = self.leading_comments(close)
        assert isinstance(parts, list)
        while parts and (parts[-1] is HARDLINE or parts[-1] == " "):
            parts.pop()
        before: list[Doc] = [HARDLINE]
        if close.leading[0].newlines_before >= 2 and self.settings.max_blank_lines > 0:
            before.append(HARDLINE)
        return indent([*before, parts])

    def after_header(self, head_id: object | None) -> Doc:
        if head_id is None:
            return " "
        return IfBreak(HARDLINE, " ", group_id=head_id)

    def open_brace(self, context: str) -> Doc:
        style = self.settings.brace_style
        if style == "allman" or (style == "mixed" and context in ("type", "member", "function", "namespace", "hook")):
            return HARDLINE
        return " "

    def separated(self, node: Node, separator: str = ",", *, start: int = 1) -> list[list[Node]]:
        return split(node.children[start:-1], separator)[0]

    def separators(self, node: Node, separator: str = ",", *, start: int = 1) -> list[Node]:
        return split(node.children[start:-1], separator)[1]


def split(nodes: Sequence[Node], separator: str = ",") -> tuple[list[list[Node]], list[Node]]:
    items: list[list[Node]] = [[]]
    separators: list[Node] = []
    for node in nodes:
        if node.text == separator and not node.named:
            separators.append(node)
            items.append([])
        else:
            items[-1].append(node)
    if items[-1] == []:
        items.pop()
    return items, separators


def _paragraph(texts: list[str]) -> Doc:
    words = [word for text in texts for word in text[2:].split()]
    return Wrapped("// ", words, list(texts))


def _reflowable(text: str, run_length: int) -> bool:
    body = text[2:]
    stripped = body.strip()
    if not stripped or not body.startswith(" ") or body.startswith("  "):
        return False
    if stripped.endswith((";", "{", "}")) or "=>" in stripped:
        return False
    if _URL.search(stripped) or _LIST_ITEM.match(stripped):
        return False
    if stripped.upper().startswith("TODO") and run_length > 1:
        return False
    return True


__all__ = ["Core", "Group", "SOFTLINE", "comment_body", "group", "indent", "join", "split"]
