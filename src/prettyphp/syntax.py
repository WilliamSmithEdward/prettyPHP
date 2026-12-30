"""The syntax model the formatter works on.

tree-sitter's tree is copied into ``Node`` objects that can be rearranged by
the rewrites. Comments are taken out of the tree and attached to tokens as
trivia: a comment on the same line after a token trails it, and any other
comment leads the next token. Every token also records how many line breaks
came before it, which is how blank lines are preserved.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from tree_sitter import Node as TSNode
from tree_sitter import Tree

from prettyphp.parsing import parse_bytes

_EMPTY_COMMENTS: tuple[()] = ()
_EMPTY_NODES: list[Node] = []

# Node types whose text is printed verbatim by default: string literals,
# interpolated strings, heredocs, nowdocs, and backtick shell commands.
ATOMIC_TYPES = frozenset(
    {
        "string",
        "encapsed_string",
        "heredoc",
        "nowdoc",
        "shell_command_expression",
    }
)


@dataclass(eq=False, slots=True)
class Comment:
    text: str
    start: int
    end: int
    newlines_before: int = 0
    own_line: bool = False
    newline_after: bool = False

    @property
    def is_line(self) -> bool:
        return self.text.startswith("//") or self.is_hash

    @property
    def is_hash(self) -> bool:
        return self.text.startswith("#") and not self.text.startswith("#[")

    @property
    def is_doc(self) -> bool:
        return self.text.startswith("/**")

    @property
    def is_block(self) -> bool:
        return self.text.startswith("/*")


class Node:
    __slots__ = (
        "type",
        "named",
        "children",
        "field",
        "start",
        "end",
        "text",
        "parent",
        "leading",
        "trailing",
        "newlines_before",
        "line",
        "column",
        "end_line",
        "verbatim",
        "plain_double_string",
    )

    def __init__(
        self,
        type: str,
        named: bool = True,
        children: list[Node] | None = None,
        field: str | None = None,
        start: int = -1,
        end: int = -1,
        text: str | None = None,
        parent: Node | None = None,
        leading: list[Comment] | tuple[()] = _EMPTY_COMMENTS,
        trailing: list[Comment] | tuple[()] = _EMPTY_COMMENTS,
        newlines_before: int = 0,
        line: int = -1,
        column: int = -1,
        end_line: int = -1,
        verbatim: bool = False,
        plain_double_string: bool = False,
    ) -> None:
        self.type = type
        self.named = named
        self.children: list[Node] = [] if children is None else children
        self.field = field
        self.start = start
        self.end = end
        self.text = text
        self.parent = parent
        self.leading: list[Comment] | tuple[()] = leading
        self.trailing: list[Comment] | tuple[()] = trailing
        self.newlines_before = newlines_before
        self.line = line
        self.column = column
        self.end_line = end_line
        self.verbatim = verbatim
        self.plain_double_string = plain_double_string

    def add_leading(self, comment: Comment) -> None:
        if isinstance(self.leading, list):
            self.leading.append(comment)
        else:
            self.leading = [comment]

    def prepend_leading(self, comments: Sequence[Comment]) -> None:
        if not comments:
            return
        if isinstance(self.leading, list):
            self.leading[:0] = comments
        else:
            self.leading = list(comments)

    def extend_leading(self, comments: Sequence[Comment]) -> None:
        if not comments:
            return
        if isinstance(self.leading, list):
            self.leading.extend(comments)
        else:
            self.leading = list(comments)

    def add_trailing(self, comment: Comment) -> None:
        if isinstance(self.trailing, list):
            self.trailing.append(comment)
        else:
            self.trailing = [comment]

    def extend_trailing(self, comments: Sequence[Comment]) -> None:
        if not comments:
            return
        if isinstance(self.trailing, list):
            self.trailing.extend(comments)
        else:
            self.trailing = list(comments)

    @property
    def is_token(self) -> bool:
        return self.text is not None

    def child(self, field_name: str) -> Node | None:
        for c in self.children:
            if c.field == field_name:
                return c
        return None

    def children_of(self, field_name: str) -> list[Node]:
        return [c for c in self.children if c.field == field_name]

    def first_of(self, *types: str) -> Node | None:
        for c in self.children:
            if c.type in types:
                return c
        return None

    def named_children(self) -> list[Node]:
        return [c for c in self.children if c.named]

    def tokens(self) -> Iterator[Node]:
        stack = [self]
        while stack:
            node = stack.pop()
            if node.text is not None:
                yield node
            else:
                stack.extend(reversed(node.children))

    def first_token(self) -> Node | None:
        node = self
        while node.text is None:
            if not node.children:
                return None
            node = node.children[0]
        return node

    def last_token(self) -> Node | None:
        node = self
        while node.text is None:
            if not node.children:
                return None
            node = node.children[-1]
        return node

    def __repr__(self) -> str:  # pragma: no cover
        if self.text is not None:
            return f"Token({self.type!r}, {self.text!r})"
        return f"Node({self.type!r}, {len(self.children)} children)"


def token(text: str, type: str | None = None, *, named: bool = False) -> Node:
    """A synthesized token, such as a brace or bracket a rewrite adds."""
    return Node(type=type or text, named=named, text=text)


@dataclass(slots=True)
class SourceFile:
    source: bytes
    root: Node
    tokens: list[Node]
    trailing_comments: list[Comment]
    eol: str
    has_verbatim: bool = False
    has_embedded_html: bool = False

    def text(self, start: int, end: int) -> str:
        return self.source[start:end].decode("utf-8")

    def slice(self, node: Node) -> str:
        return self.text(node.start, node.end)


def detect_eol(text: str) -> str:
    index = text.find("\n")
    if index > 0 and text[index - 1] == "\r":
        return "\r\n"
    if index >= 0:
        return "\n"
    if "\r" in text:
        return "\r"
    return "\n"


def build(source: str, *, php_only: bool = False) -> SourceFile:
    """Parse ``source`` and build the syntax model, or raise PHPSyntaxError."""
    data = source.encode("utf-8")
    tree = parse_bytes(data, php_only=php_only)
    root, tokens, comments, has_embedded_html = _copy(tree, data, source)
    trailing = _attach(data, tokens, comments)
    has_verbatim = _mark_verbatim(data, tokens)
    return SourceFile(data, root, tokens, trailing, detect_eol(source), has_verbatim, has_embedded_html)


_NAMED_TYPE_PARENT = Node("named_type")


def build_for_verify(source: str, *, php_only: bool = False) -> SourceFile:
    """Parse ``source`` into a lightweight acyclic model for ``verify``."""
    data = source.encode("utf-8")
    tree = parse_bytes(data, php_only=php_only)
    root, comments = _copy_light(tree, data, source)
    return SourceFile(data, root, [], comments, "\n")


def is_mixed_html(file: SourceFile) -> bool:
    """Whether the parsed file contains HTML content or multiple PHP sections."""
    children = file.root.children
    if not children:
        return False
    saw_php_tag = False
    last_idx = len(children) - 1
    for index, child in enumerate(children):
        ctype = child.type
        if ctype == "text":
            # A leading shebang line on a CLI PHP script is not HTML.
            if index == 0 and (child.text or "").startswith("#!"):
                continue
            return True
        if ctype == "php_tag":
            if saw_php_tag or (child.text or "").strip() == "<?=":
                return True
            saw_php_tag = True
            continue
        if ctype == "text_interpolation":
            # A trailing closing ?> at EOF with no HTML text after it is pure PHP.
            if index == last_idx and is_empty_closing_tag(child):
                continue
            return True
    return file.has_embedded_html


def is_empty_closing_tag(node: Node) -> bool:
    """Whether a ``text_interpolation`` node is only a closing ``?>`` and whitespace."""
    if node.type != "text_interpolation" or not node.children:
        return False
    if node.children[0].type != "php_end_tag":
        return False
    for child in node.children[1:]:
        if child.type != "text" or (child.text or "").strip():
            return False
    return True


def _copy(tree: Tree, data: bytes, source: str) -> tuple[Node, list[Node], list[Comment], bool]:
    is_ascii = len(data) == len(source)
    cursor = tree.walk()
    root_ts = cursor.node
    assert root_ts is not None
    root = _new_node(root_ts, None, data, source, is_ascii)
    tokens: list[Node] = []
    comments: list[Comment] = []
    has_embedded_html = False
    if root.text is not None:
        tokens.append(root)
        return root, tokens, comments, has_embedded_html

    node_stack: list[Node] = [root]
    append_token = tokens.append
    append_comment = comments.append
    atomic = ATOMIC_TYPES
    node_cls = Node
    empty_comments = _EMPTY_COMMENTS
    if cursor.goto_first_child():
        visited_children = False
        while True:
            if not visited_children:
                ts_node = cursor.node
                assert ts_node is not None
                ts_type = ts_node.type
                if ts_type == "comment":
                    append_comment(_comment(ts_node, data, source, is_ascii))
                else:
                    parent = node_stack[-1]
                    start = ts_node.start_byte
                    end = ts_node.end_byte
                    text: str | None = None
                    plain_double = False
                    if ts_node.child_count == 0 or ts_type in atomic:
                        text = source[start:end] if is_ascii else data[start:end].decode("utf-8")
                        if ts_type == "encapsed_string":
                            plain_double = _is_plain_double(ts_node, text)
                    sp = ts_node.start_point
                    child = node_cls(
                        ts_type,
                        ts_node.is_named,
                        [],
                        cursor.field_name,
                        start,
                        end,
                        text,
                        parent,
                        empty_comments,
                        empty_comments,
                        0,
                        sp[0],
                        sp[1],
                        ts_node.end_point[0],
                        False,
                        plain_double,
                    )
                    parent.children.append(child)
                    if (ts_type == "text" or ts_type == "text_interpolation") and parent is not root:
                        has_embedded_html = True
                    if text is not None:
                        append_token(child)
                    elif cursor.goto_first_child():
                        node_stack.append(child)
                        continue
            if cursor.goto_next_sibling():
                visited_children = False
            elif cursor.goto_parent():
                if len(node_stack) == 1:
                    break
                node_stack.pop()
                visited_children = True
            else:
                break
    return root, tokens, comments, has_embedded_html


def _copy_light(tree: Tree, data: bytes, source: str) -> tuple[Node, list[Comment]]:
    """Build an acyclic ``Node`` tree plus raw comments for read-only verification."""
    is_ascii = len(data) == len(source)
    cursor = tree.walk()
    root_ts = cursor.node
    assert root_ts is not None
    root_type = root_ts.type
    root_text: str | None = None
    if root_ts.child_count == 0 or root_type in ATOMIC_TYPES:
        root_text = source[root_ts.start_byte : root_ts.end_byte] if is_ascii else data[root_ts.start_byte : root_ts.end_byte].decode("utf-8")
    root = Node(
        root_type,
        root_ts.is_named,
        _EMPTY_NODES if root_text is not None else [],
        None,
        -1,
        -1,
        root_text,
        None,
        _EMPTY_COMMENTS,
        _EMPTY_COMMENTS,
        0,
        -1,
        -1,
        -1,
        False,
        False,
    )
    comments: list[Comment] = []
    if root_text is not None:
        return root, comments

    node_stack: list[Node] = [root]
    append_comment = comments.append
    atomic = ATOMIC_TYPES
    node_cls = Node
    empty_comments = _EMPTY_COMMENTS
    empty_nodes = _EMPTY_NODES
    named_type_parent = _NAMED_TYPE_PARENT
    if cursor.goto_first_child():
        visited_children = False
        while True:
            if not visited_children:
                ts_node = cursor.node
                assert ts_node is not None
                ts_type = ts_node.type
                if ts_type == "comment":
                    append_comment(_comment(ts_node, data, source, is_ascii))
                else:
                    parent = node_stack[-1]
                    text: str | None = None
                    plain_double = False
                    if ts_node.child_count == 0 or ts_type in atomic:
                        start = ts_node.start_byte
                        end = ts_node.end_byte
                        text = source[start:end] if is_ascii else data[start:end].decode("utf-8")
                        if ts_type == "encapsed_string":
                            plain_double = _is_plain_double(ts_node, text)
                    child = node_cls(
                        ts_type,
                        ts_node.is_named,
                        empty_nodes if text is not None else [],
                        cursor.field_name,
                        -1,
                        -1,
                        text,
                        named_type_parent if (ts_type == "name" and parent.type == "named_type") else None,
                        empty_comments,
                        empty_comments,
                        0,
                        -1,
                        -1,
                        -1,
                        False,
                        plain_double,
                    )
                    parent.children.append(child)
                    if text is None and cursor.goto_first_child():
                        node_stack.append(child)
                        continue
            if cursor.goto_next_sibling():
                visited_children = False
            elif cursor.goto_parent():
                if len(node_stack) == 1:
                    break
                node_stack.pop()
                visited_children = True
            else:
                break
    return root, comments


def _new_node(ts_node: TSNode, field_name: str | None, data: bytes, source: str, is_ascii: bool) -> Node:
    ts_type = ts_node.type
    start = ts_node.start_byte
    end = ts_node.end_byte
    text: str | None = None
    plain_double = False
    if ts_node.child_count == 0 or ts_type in ATOMIC_TYPES:
        text = source[start:end] if is_ascii else data[start:end].decode("utf-8")
        if ts_type == "encapsed_string":
            plain_double = _is_plain_double(ts_node, text)
    sp = ts_node.start_point
    return Node(
        ts_type,
        ts_node.is_named,
        [],
        field_name,
        start,
        end,
        text,
        None,
        _EMPTY_COMMENTS,
        _EMPTY_COMMENTS,
        0,
        sp[0],
        sp[1],
        ts_node.end_point[0],
        False,
        plain_double,
    )


def _is_plain_double(ts_node: TSNode, text: str) -> bool:
    """True when ``"..."`` contains only plain text safe to rewrite as ``'...'``."""
    if not (text.startswith('"') and text.endswith('"')) or len(text) < 2:
        return False
    inner = text[1:-1]
    if "'" in inner or "\\" in inner or "$" in inner:
        return False
    kids = ts_node.children
    if len(kids) < 2 or kids[0].type != '"' or kids[-1].type != '"':
        return False
    for child in kids[1:-1]:
        if child.type != "string_content":
            return False
    return True


def _comment(ts_node: TSNode, data: bytes, source: str, is_ascii: bool) -> Comment:
    start = ts_node.start_byte
    end = ts_node.end_byte
    text = source[start:end] if is_ascii else data[start:end].decode("utf-8")
    if text.startswith("//") or (text.startswith("#") and not text.startswith("#[")):
        stripped = text.rstrip("\r\n")
        if len(stripped) != len(text):
            end -= len(text) - len(stripped)
            text = stripped
    return Comment(text=text, start=start, end=end)


def _attach(data: bytes, tokens: list[Node], comments: list[Comment]) -> list[Comment]:
    """Attach each comment to a token; return those after the last token."""
    trailing_file: list[Comment] = []
    n_tok = len(tokens)
    n_com = len(comments)
    has_cr = b"\r" in data
    ti = 0
    ci = 0
    previous_end = 0
    previous_token: Node | None = None
    on_prev_token_line = False
    data_len = len(data)
    while ti < n_tok or ci < n_com:
        if ci < n_com and (ti >= n_tok or comments[ci].start < tokens[ti].start):
            comment = comments[ci]
            ci += 1
            c_start = comment.start
            if previous_end == c_start:
                nl_before = 0
            elif has_cr:
                nl_before = _count_newlines_range(data, previous_end, c_start)
            else:
                nl_before = data.count(b"\n", previous_end, c_start)
            if nl_before > 0:
                on_prev_token_line = False
            comment.newlines_before = nl_before
            comment.own_line = nl_before > 0 or previous_end == 0
            following_end = tokens[ti].start if ti < n_tok else data_len
            following = comments[ci].start if ci < n_com else following_end
            limit = following if following < following_end else following_end
            c_end = comment.end
            if c_end >= limit:
                comment.newline_after = False
            elif has_cr:
                comment.newline_after = _count_newlines_range(data, c_end, limit) > 0
            else:
                comment.newline_after = data.find(b"\n", c_end, limit) >= 0
            if previous_token is not None and on_prev_token_line:
                previous_token.add_trailing(comment)
            elif ti < n_tok:
                tokens[ti].add_leading(comment)
            else:
                trailing_file.append(comment)
            previous_end = c_end
        else:
            tok = tokens[ti]
            ti += 1
            t_start = tok.start
            if previous_end == t_start:
                tok.newlines_before = 0
            elif has_cr:
                tok.newlines_before = _count_newlines_range(data, previous_end, t_start)
            else:
                tok.newlines_before = data.count(b"\n", previous_end, t_start)
            previous_end = tok.end
            previous_token = tok
            on_prev_token_line = True
    return trailing_file


def _count_newlines_range(data: bytes, start: int, end: int) -> int:
    return data.count(b"\n", start, end) + data.count(b"\r", start, end) - data.count(b"\r\n", start, end)


def _mark_verbatim(data: bytes, tokens: list[Node]) -> bool:
    has_verbatim = False
    n = len(tokens)
    for i in range(n - 1):
        left = tokens[i]
        right = tokens[i + 1]
        l_end = left.end
        r_start = right.start
        if l_end >= r_start:
            continue
        if r_start - l_end == 1:
            b = data[l_end]
            if b == 32 or b == 10 or b == 9 or b == 13:
                continue
        gap = data[l_end:r_start]
        if gap.strip() and not _gap_is_comments(gap, left, right):
            ancestor = _common_ancestor(left, right)
            if ancestor is not None:
                ancestor.verbatim = True
                has_verbatim = True
    return has_verbatim


def _gap_is_comments(gap: bytes, left: Node, right: Node) -> bool:
    text = gap.decode("utf-8", errors="replace")
    for comment in left.trailing:
        text = text.replace(comment.text, "", 1)
    for comment in right.leading:
        text = text.replace(comment.text, "", 1)
    return not text.strip()


def _common_ancestor(a: Node, b: Node) -> Node | None:
    ancestors = set()
    node: Node | None = a
    while node is not None:
        ancestors.add(id(node))
        node = node.parent
    node = b
    while node is not None:
        if id(node) in ancestors:
            return node
        node = node.parent
    return None


def walk(root: Node) -> Iterator[Node]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(node.children))
