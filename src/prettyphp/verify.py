"""Checking that formatting changed layout, never meaning.

The input and the output are parsed and reduced to canonical syntax trees,
which must be equal. Canonicalization removes only the token differences
that the configured rewrites are allowed to make, written independently
from ``rewrites.py`` so a bug in one cannot hide in the other. Comments
must hold the same words (with ``#`` and ``//`` normalized only when
``hash_comments`` is enabled), and surrounding HTML text must match.
"""

from __future__ import annotations

from collections import Counter
from typing import Protocol

from prettyphp.syntax import Comment, Node, SourceFile, is_empty_closing_tag

Canon = tuple[object, ...]


class VerifyOptions(Protocol):
    @property
    def closing_tag(self) -> str: ...
    @property
    def namespace_style(self) -> str: ...
    @property
    def use_order(self) -> str: ...
    @property
    def group_use(self) -> str: ...
    @property
    def elseif_style(self) -> str: ...
    @property
    def braces(self) -> str: ...
    @property
    def trailing_commas(self) -> str: ...
    @property
    def array_syntax(self) -> str: ...
    @property
    def keyword_case(self) -> str: ...
    @property
    def modifier_order(self) -> tuple[str, ...] | str: ...
    @property
    def attributes(self) -> str: ...
    @property
    def parentheses(self) -> str: ...
    @property
    def hash_comments(self) -> str: ...
    @property
    def quote_style(self) -> str: ...
    @property
    def yoda_conditions(self) -> str: ...


class _AllAllowed:
    closing_tag = "remove"
    namespace_style = "unbracketed"
    use_order = "alphabetical"
    group_use = "expand"
    elseif_style = "elseif"
    braces = "always"
    trailing_commas = "remove"
    array_syntax = "short"
    keyword_case = "lower"
    modifier_order: tuple[str, ...] | str = "per"
    attributes = "separate"
    parentheses = "remove_redundant"
    hash_comments = "slash"
    quote_style = "single"
    yoda_conditions = "always"


_ALL = _AllAllowed()

_MODIFIER_TYPES = frozenset(
    {
        "final_modifier",
        "abstract_modifier",
        "visibility_modifier",
        "readonly_modifier",
        "static_modifier",
    }
)

_MODIFIER_OWNERS = frozenset(
    {
        "class_declaration",
        "interface_declaration",
        "trait_declaration",
        "enum_declaration",
        "method_declaration",
        "property_declaration",
        "const_declaration",
        "property_promotion_parameter",
    }
)

_TRAILING_COMMA_CONTAINERS = frozenset(
    {
        "array_creation_expression",
        "arguments",
        "formal_parameters",
        "anonymous_function_use_clause",
        "match_block",
        "namespace_use_group",
        "list_literal",
        "attribute_group",
        "unset_statement",
    }
)

_CASE_INSENSITIVE_KEYWORDS = frozenset(
    {
        "abstract", "and", "array", "as", "break", "callable", "case", "catch", "class",
        "clone", "const", "continue", "declare", "default", "do", "echo", "else", "elseif",
        "empty", "enddeclare", "endfor", "endforeach", "endif", "endswitch", "endwhile",
        "enum", "eval", "exit", "extends", "final", "finally", "fn", "for", "foreach",
        "function", "global", "goto", "if", "implements", "include", "include_once",
        "instanceof", "insteadof", "interface", "isset", "list", "match", "namespace", "new",
        "or", "print", "private", "protected", "public", "readonly", "require",
        "require_once", "return", "static", "switch", "throw", "trait", "try", "unset",
        "use", "var", "while", "xor", "yield", "yield from",
        "int", "integer", "float", "double", "real", "string", "bool", "boolean", "object",
        "mixed", "void", "never", "iterable", "null", "true", "false", "self", "parent",
        "strict_types", "ticks", "encoding",
    }
)

_EMBEDDED_BODIES = {
    "if_statement": ("body",),
    "else_if_clause": ("body",),
    "else_clause": ("body",),
    "while_statement": ("body",),
    "for_statement": ("body",),
    "foreach_statement": ("body",),
    "do_statement": ("body",),
}

_YODA_OPS = frozenset({"==", "===", "!=", "!==", "<>"})
_YODA_LITERAL_TYPES = frozenset({"integer", "float", "string", "encapsed_string", "boolean", "null"})
_KW_NODE_TYPES = frozenset({"boolean", "null", "primitive_type", "cast_type", "bottom_type"})

_EMIT_NODE = 1
_EMIT_WRAP_BLOCK = 2
_EMIT_ATTR_GROUP = 3
_EMIT_SORTED_RUN = 4
_EMIT_YODA = 5
_EMIT_IF_CHAIN = 6
_LITERAL = 7

_SLOW_TYPES = (
    frozenset(
        {
            "program",
            "compound_statement",
            "colon_block",
            "case_statement",
            "default_statement",
            "declare_statement",
            "attribute_list",
        }
    )
    | _MODIFIER_OWNERS
    | _TRAILING_COMMA_CONTAINERS
    | frozenset(_EMBEDDED_BODIES)
)


class VerificationError(Exception):
    """The formatted text would not mean what the source meant."""


def snapshot(file: SourceFile, options: VerifyOptions | None = None) -> tuple[Canon, Counter[str]]:
    """Capture canonical AST and comment words before mutating ``file``."""
    opts = options or _ALL
    return (
        canonical(file.root, opts),
        comment_words(file, normalize_hash=opts.hash_comments != "preserve"),
    )


def verify_snapshot(
    expected_tree: Canon,
    expected_comments: Counter[str],
    after: SourceFile,
    options: VerifyOptions | None = None,
) -> None:
    opts = options or _ALL
    right = canonical(after.root, opts)
    if not _equal(expected_tree, right):
        raise VerificationError(
            f"the formatted code differs from the source ({_first_difference(expected_tree, right)})"
        )
    after_comments = comment_words(after, normalize_hash=opts.hash_comments != "preserve")
    if expected_comments != after_comments:
        missing = expected_comments - after_comments
        extra = after_comments - expected_comments
        detail = next(iter(missing or extra))
        raise VerificationError(f"the comments changed ({detail!r})")


def verify(before: SourceFile, after: SourceFile, options: VerifyOptions | None = None) -> None:
    expected_tree, expected_comments = snapshot(before, options)
    verify_snapshot(expected_tree, expected_comments, after, options)


def comment_words(file: SourceFile, *, normalize_hash: bool = False) -> Counter[str]:
    words: Counter[str] = Counter()
    for comment in _all_comments(file):
        text = comment.text
        if text.startswith("/**"):
            lines = [line.strip() for line in text.splitlines()]
            words["/**" + "\n".join(lines)] += 1
        elif text.startswith("/*"):
            lines = [line.strip() for line in text.splitlines()]
            words["/*" + "\n".join(lines)] += 1
        elif text.startswith("//"):
            words.update(text[2:].split())
        elif text.startswith("#") and not text.startswith("#["):
            if normalize_hash:
                words.update(text[1:].split())
            else:
                words.update("#:" + w for w in text[1:].split())
    return words


def _all_comments(file: SourceFile) -> list[Comment]:
    comments: list[Comment] = list(file.trailing_comments)
    for token in file.tokens:
        if token.leading:
            comments.extend(token.leading)
        if token.trailing:
            comments.extend(token.trailing)
    return comments


def canonical(node: Node, options: VerifyOptions | None = None) -> Canon:
    """Iteratively reduce ``node`` to its canonical syntax tree tuple."""
    opts = options or _ALL
    norm_parens = opts.parentheses != "preserve"
    norm_arrays = opts.array_syntax != "preserve"
    norm_elseif = opts.elseif_style != "preserve"
    norm_yoda = opts.yoda_conditions != "preserve"
    norm_close = opts.closing_tag != "preserve"
    norm_ns = opts.namespace_style != "preserve"
    norm_attrs = opts.attributes != "preserve"
    norm_use_order = opts.use_order != "preserve"
    norm_group_use = opts.group_use != "preserve"
    norm_uses = norm_use_order or norm_group_use
    norm_mods = opts.modifier_order != "preserve"
    norm_commas = opts.trailing_commas != "preserve"
    norm_braces = opts.braces != "preserve"
    norm_quotes = opts.quote_style != "preserve"
    norm_kw = opts.keyword_case != "preserve"

    results: list[object] = []
    # Stack entries are either a Node to evaluate or an opcode tuple.
    stack: list[object] = [node]
    pop_stack = stack.pop
    push_stack = stack.append
    extend_stack = stack.extend
    push_res = results.append

    while stack:
        cmd = pop_stack()
        if type(cmd) is not Node:
            assert isinstance(cmd, tuple)
            tag = cmd[0]
            if tag == _EMIT_NODE:
                node_type, count = cmd[1], cmd[2]
                assert isinstance(count, int)
                if count == 0:
                    push_res((node_type, ()))
                else:
                    items = results[-count:]
                    del results[-count:]
                    push_res((node_type, tuple(items)))
            elif tag == _LITERAL:
                push_res(cmd[1])
            elif tag == _EMIT_WRAP_BLOCK:
                inner_val = results.pop()
                push_res(("compound_statement", (("{", "{"), inner_val, ("}", "}"))))
            elif tag == _EMIT_ATTR_GROUP:
                inner_val = results.pop()
                push_res(("attribute_group", (("#[", "#["), inner_val, ("]", "]"))))
            elif tag == _EMIT_SORTED_RUN:
                count = cmd[1]
                assert isinstance(count, int)
                run_items = _pop_n(results, count)
                run_items.sort(key=repr)
                results.extend(run_items)
            elif tag == _EMIT_YODA:
                op_val = cmd[1]
                right_val = results.pop()
                left_val = results.pop()
                pair = (left_val, right_val) if repr(left_val) <= repr(right_val) else (right_val, left_val)
                push_res(("binary_expression", (pair[0], op_val, pair[1])))
            elif tag == _EMIT_IF_CHAIN:
                branch_count, has_else = cmd[1], cmd[2]
                assert isinstance(branch_count, int) and isinstance(has_else, bool)
                else_val: object = results.pop() if has_else else None
                raw_branches = _pop_n(results, branch_count * 2)
                branches = tuple(
                    ("branch", raw_branches[i], raw_branches[i + 1]) for i in range(0, len(raw_branches), 2)
                )
                push_res(("if_chain", branches, else_val))
            continue

        cur = cmd
        text = cur.text
        if text is not None:
            ctype = cur.type
            if norm_quotes and (ctype == "string" or ctype == "encapsed_string"):
                if ctype == "string" and len(text) >= 2 and text[0] == "'" and text[-1] == "'":
                    inner = text[1:-1]
                    if "'" not in inner and "\\" not in inner and "$" not in inner:
                        push_res(("plain_string", inner))
                        continue
                elif ctype == "encapsed_string" and cur.plain_double_string:
                    push_res(("plain_string", text[1:-1]))
                    continue
            if norm_kw:
                if (not cur.named and text and text[0].isalpha()) or ctype in _KW_NODE_TYPES:
                    lower = text.lower()
                    if lower in _CASE_INSENSITIVE_KEYWORDS:
                        push_res((ctype.lower(), lower))
                        continue
                elif ctype == "name" and cur.parent is not None and cur.parent.type == "named_type":
                    lower = text.lower()
                    if lower == "self" or lower == "parent" or lower == "static":
                        push_res((ctype, lower))
                        continue
            push_res((ctype, text))
            continue

        ctype = cur.type

        # Parentheses canonicalization.
        if (
            norm_parens
            and ctype == "parenthesized_expression"
            and len(cur.children) == 3
            and cur.children[0].text == "("
            and cur.children[2].text == ")"
        ):
            push_stack(cur.children[1])
            continue

        # Array syntax canonicalization: array(...) <-> [...]
        if norm_arrays and ctype == "array_creation_expression":
            kids = cur.children
            start = 2 if kids and (kids[0].text or "").lower() == "array" else 1
            inner_nodes = kids[start:-1]
            if norm_commas and inner_nodes and inner_nodes[-1].text == "," and not inner_nodes[-1].named:
                inner_nodes = inner_nodes[:-1]
            push_stack((_EMIT_NODE, "array_creation_expression", len(inner_nodes)))
            extend_stack(reversed(inner_nodes))
            continue

        # elseif vs else if canonicalization.
        if norm_elseif and ctype == "if_statement" and not _is_colon_if(cur):
            _push_if_chain(cur, norm_braces, stack)
            continue

        # Yoda conditions canonicalization for safe literal-vs-variable equality.
        if norm_yoda and ctype == "binary_expression":
            op = cur.child("operator")
            if op is not None and (op.text or "") in _YODA_OPS:
                left_n = cur.child("left")
                right_n = cur.child("right")
                if left_n is not None and right_n is not None:
                    u_left = _unwrap_parens_for_yoda(left_n) if norm_parens else left_n
                    u_right = _unwrap_parens_for_yoda(right_n) if norm_parens else right_n
                    if _is_yoda_pair(u_left, u_right):
                        push_stack((_EMIT_YODA, _canonical_leaf(op, opts)))
                        push_stack(u_right)
                        push_stack(u_left)
                        continue

        # Fast path for regular interior nodes where no container rewrite applies.
        if ctype not in _SLOW_TYPES:
            kids = cur.children
            push_stack((_EMIT_NODE, ctype, len(kids)))
            extend_stack(reversed(kids))
            continue

        children = cur.children

        # Drop redundant trailing ?> in pure-PHP files.
        if norm_close and ctype == "program" and children and is_empty_closing_tag(children[-1]):
            children = children[:-1]

        # Single bracketed namespace -> unbracketed namespace + body statements.
        if norm_ns and ctype == "program":
            children = _unbracketed_namespace(children)

        # Attribute list: split grouped attributes #[A, B] -> #[A] #[B].
        if norm_attrs and ctype == "attribute_list":
            attr_ops: list[tuple[int, Node]] = []
            for grp in children:
                if grp.type == "attribute_group":
                    for ch in grp.children:
                        if ch.type == "attribute":
                            attr_ops.append((1, ch))
                else:
                    attr_ops.append((0, grp))
            push_stack((_EMIT_NODE, "attribute_list", len(attr_ops)))
            for is_attr, target in reversed(attr_ops):
                if is_attr:
                    push_stack((_EMIT_ATTR_GROUP,))
                push_stack(target)
            continue

        # General slow-container node: assemble child evaluation operations in order.
        ops: list[tuple[object, ...]] = []
        emitted_count = 0
        n_children = len(children)
        is_mod_owner = norm_mods and ctype in _MODIFIER_OWNERS
        is_comma_container = norm_commas and ctype in _TRAILING_COMMA_CONTAINERS
        is_embedded_parent = norm_braces and ctype in _EMBEDDED_BODIES
        i = 0
        while i < n_children:
            child = children[i]

            if norm_uses and child.type == "namespace_use_declaration":
                use_nodes: list[Node] = []
                while i < n_children and children[i].type == "namespace_use_declaration":
                    use_nodes.append(children[i])
                    i += 1
                expanded_literals: list[Canon] = []
                use_eval_nodes: list[Node] = []
                if norm_group_use:
                    for un in use_nodes:
                        entries = _expand_use_entries(un)
                        if entries is not None:
                            expanded_literals.extend(entries)
                        else:
                            use_eval_nodes.append(un)
                else:
                    use_eval_nodes.extend(use_nodes)
                total_in_run = len(expanded_literals) + len(use_eval_nodes)
                emitted_count += total_in_run
                if norm_use_order:
                    ops.append(("sorted_use_run", expanded_literals, use_eval_nodes))
                else:
                    for lit in expanded_literals:
                        ops.append(("literal", lit))
                    for un in use_eval_nodes:
                        ops.append(("use_raw", un))
                continue

            if is_mod_owner and child.type in _MODIFIER_TYPES:
                mod_nodes: list[Node] = []
                while i < n_children and children[i].type in _MODIFIER_TYPES:
                    mod_nodes.append(children[i])
                    i += 1
                emitted_count += len(mod_nodes)
                ops.append(("sorted_mod_run", mod_nodes))
                continue

            if (
                is_comma_container
                and child.text == ","
                and not child.named
                and not (ctype == "list_literal" and i > 0 and children[i - 1].text in (",", "[", "("))
                and (
                    (i == n_children - 2 and children[-1].text in (")", "]", "}"))
                    or (ctype == "unset_statement" and i == n_children - 3 and children[-2].text == ")")
                )
            ):
                i += 1
                continue

            if is_embedded_parent and is_embedded(cur, child) and _needs_braces(cur, child):
                emitted_count += 1
                ops.append(("wrap_block", child))
                i += 1
                continue

            emitted_count += 1
            ops.append(("eval", child))
            i += 1

        push_stack((_EMIT_NODE, ctype, emitted_count))
        for op_item in reversed(ops):
            kind = op_item[0]
            if kind == "eval":
                push_stack(op_item[1])
            elif kind == "literal":
                push_stack((_LITERAL, op_item[1]))
            elif kind == "wrap_block":
                push_stack((_EMIT_WRAP_BLOCK,))
                push_stack(op_item[1])
            elif kind == "sorted_mod_run":
                mod_list = op_item[1]
                assert isinstance(mod_list, list)
                push_stack((_EMIT_SORTED_RUN, len(mod_list)))
                extend_stack(reversed(mod_list))
            elif kind == "use_raw":
                use_raw_node = op_item[1]
                assert isinstance(use_raw_node, Node)
                raw_kids = [c for c in use_raw_node.children if not (c.text == "," and not c.named)]
                push_stack((_EMIT_NODE, use_raw_node.type, len(raw_kids)))
                extend_stack(reversed(raw_kids))
            elif kind == "sorted_use_run":
                lits, raws = op_item[1], op_item[2]
                assert isinstance(lits, list) and isinstance(raws, list)
                push_stack((_EMIT_SORTED_RUN, len(lits) + len(raws)))
                for raw_use_node in reversed(raws):
                    assert isinstance(raw_use_node, Node)
                    raw_kids = [c for c in raw_use_node.children if not (c.text == "," and not c.named)]
                    push_stack((_EMIT_NODE, raw_use_node.type, len(raw_kids)))
                    extend_stack(reversed(raw_kids))
                for lit in reversed(lits):
                    push_stack((_LITERAL, lit))

    assert len(results) == 1
    result = results[0]
    assert isinstance(result, tuple)
    return result


def _pop_n(results: list[object], count: int) -> list[object]:
    if count == 0:
        return []
    out = results[-count:]
    del results[-count:]
    return out


def _push_if_chain(node: Node, norm_braces: bool, stack: list[object]) -> None:
    branches: list[tuple[Node, Node, Node]] = []
    else_pair: tuple[Node, Node] | None = None
    current: Node | None = node
    while current is not None:
        cond = current.child("condition")
        body = current.child("body")
        assert cond is not None and body is not None
        branches.append((current, cond, body))
        alts = current.children_of("alternative")
        next_if: Node | None = None
        for alt in alts:
            if alt.type == "else_if_clause":
                c = alt.child("condition")
                b = alt.child("body")
                if c is not None and b is not None:
                    branches.append((alt, c, b))
            elif alt.type == "else_clause":
                b = alt.child("body")
                if b is not None and b.type == "if_statement" and not _is_colon_if(b):
                    next_if = b
                elif b is not None:
                    else_pair = (alt, b)
        current = next_if

    stack.append((_EMIT_IF_CHAIN, len(branches), else_pair is not None))
    if else_pair is not None:
        parent_n, body_n = else_pair
        if norm_braces and _needs_braces(parent_n, body_n):
            stack.append((_EMIT_WRAP_BLOCK,))
        stack.append(body_n)
    for parent_n, cond_n, body_n in reversed(branches):
        if norm_braces and _needs_braces(parent_n, body_n):
            stack.append((_EMIT_WRAP_BLOCK,))
        stack.append(body_n)
        stack.append(cond_n)


def _canonical_leaf(node: Node, opts: VerifyOptions) -> Canon:
    text = node.text or ""
    if opts.quote_style != "preserve" and node.type in ("string", "encapsed_string"):
        if node.type == "string" and text.startswith("'") and text.endswith("'"):
            inner = text[1:-1]
            if "'" not in inner and "\\" not in inner and "$" not in inner:
                return ("plain_string", inner)
        elif node.type == "encapsed_string" and node.plain_double_string:
            return ("plain_string", text[1:-1])
    if opts.keyword_case != "preserve":
        lower = text.lower()
        if (not node.named or node.type in ("boolean", "null", "primitive_type", "cast_type", "bottom_type")) and (
            lower in _CASE_INSENSITIVE_KEYWORDS
        ):
            return (node.type.lower(), lower)
        if node.type == "name" and node.parent is not None and node.parent.type == "named_type" and lower in ("self", "parent", "static"):
            return (node.type, lower)
    return (node.type, text)


def _is_colon_if(node: Node) -> bool:
    body = node.child("body")
    return body is not None and body.type == "colon_block"


def is_embedded(parent: Node, child: Node) -> bool:
    fields = _EMBEDDED_BODIES.get(parent.type)
    if fields is None:
        return False
    return child.field in fields


def _needs_braces(parent: Node, child: Node) -> bool:
    if child.type in ("compound_statement", "colon_block"):
        return False
    if parent.type == "for_statement" and parent.first_of(":") is not None:
        return False
    if parent.type == "else_clause" and child.type == "if_statement":
        return False
    return True


def _unbracketed_namespace(children: list[Node]) -> list[Node]:
    namespaces = [c for c in children if c.type == "namespace_definition"]
    if len(namespaces) != 1:
        return children
    ns = namespaces[0]
    body = ns.child("body")
    if body is None or body.type != "compound_statement" or len(body.children) < 2:
        return children
    index = children.index(ns)
    allowed_before = ("php_tag", "text", "declare_statement")
    if any(c.type not in allowed_before for c in children[:index]):
        return children
    if any(not is_empty_closing_tag(c) for c in children[index + 1 :]):
        return children
    name = ns.child("name")
    if name is None:
        return children
    head = [c for c in ns.children if c is not body]
    unbracketed = Node(type="namespace_definition")
    unbracketed.children = [*head, Node(type=";", named=False, text=";")]
    members = body.children[1:-1]
    return [*children[:index], unbracketed, *members, *children[index + 1 :]]


def _expand_use_entries(node: Node) -> list[Canon] | None:
    """Expand a ``namespace_use_declaration`` into canonical single-import tuples, or None if non-standard."""
    top_kind = ""
    prefix_parts: list[str] = []
    group_node = node.child("body")
    clauses: list[Node] = []
    for child in node.children:
        if child.type in ("function", "const") and not child.named:
            top_kind = (child.text or "").lower()
        elif child.type == "namespace_name":
            prefix_parts.append("".join(t.text or "" for t in child.tokens()))
        elif child.type == "namespace_use_clause":
            clauses.append(child)
    prefix = "".join(prefix_parts).strip("\\")
    if group_node is not None and group_node.type == "namespace_use_group":
        clauses = [c for c in group_node.children if c.type == "namespace_use_clause"]
    if not clauses:
        return None
    entries: list[Canon] = []
    for clause in clauses:
        kind = top_kind
        alias = ""
        name_parts: list[str] = []
        for c in clause.children:
            if c.field == "type" or (c.type in ("function", "const") and not c.named):
                kind = (c.text or "").lower()
            elif c.field == "alias":
                alias = "".join(t.text or "" for t in c.tokens())
            elif c.text == "as" and not c.named:
                continue
            else:
                name_parts.append("".join(t.text or "" for t in c.tokens()))
        full = "".join(name_parts).lstrip("\\")
        if prefix:
            full = f"{prefix}\\{full}"
        entries.append(("use_entry", kind, full, alias))
    return entries


def _unwrap_parens_for_yoda(node: Node) -> Node:
    cur = node
    while (
        cur.type == "parenthesized_expression"
        and len(cur.children) == 3
        and cur.children[0].text == "("
        and cur.children[2].text == ")"
    ):
        cur = cur.children[1]
    return cur


def _is_yoda_pair(left: Node, right: Node) -> bool:
    return (_is_yoda_literal(left) and _is_yoda_var(right)) or (_is_yoda_var(left) and _is_yoda_literal(right))


def _is_yoda_literal(node: Node) -> bool:
    if node.type in _YODA_LITERAL_TYPES:
        return True
    if node.type == "unary_op_expression" and len(node.children) == 2:
        op, arg = node.children
        return op.text in ("+", "-") and arg.type in ("integer", "float")
    return False


def _is_yoda_var(node: Node) -> bool:
    return node.type in ("variable_name", "member_access_expression", "scoped_property_access_expression")


def _equal(left: object, right: object) -> bool:
    """Compare canonical trees in C, falling back to an iterative check on deep trees."""
    try:
        return bool(left == right)
    except RecursionError:
        return _equal_iterative(left, right)


def _equal_iterative(left: object, right: object) -> bool:
    """Iteratively compare arbitrarily deep canonical tuples without C recursion limits."""
    stack: list[tuple[object, object]] = [(left, right)]
    pop = stack.pop
    push = stack.append
    while stack:
        a, b = pop()
        if a is b:
            continue
        if type(a) is tuple and type(b) is tuple:
            if len(a) != len(b):
                return False
            for x, y in zip(a, b, strict=True):
                if x is y:
                    continue
                if type(x) is tuple and type(y) is tuple:
                    if len(x) == 2 and len(y) == 2 and type(x[1]) is str and type(y[1]) is str:
                        if x[0] != y[0] or x[1] != y[1]:
                            return False
                    else:
                        push((x, y))
                elif x != y:
                    return False
            continue
        if a != b:
            return False
    return True


def _first_difference(left: object, right: object) -> str:
    stack: list[tuple[object, object, tuple[str, ...]]] = [(left, right, ())]
    while stack:
        a, b, path = stack.pop()
        if a is b:
            continue
        if isinstance(a, tuple) and isinstance(b, tuple):
            if len(a) == 2 and len(b) == 2 and isinstance(a[1], str) and isinstance(b[1], str):
                if a[0] == b[0] and a[1] == b[1]:
                    continue
                return f"{'/'.join(path)}: {a[1]!r} became {b[1]!r}"
            if len(a) == 2 and len(b) == 2 and a[0] == b[0]:
                ca, cb = a[1], b[1]
                if isinstance(ca, tuple) and isinstance(cb, tuple):
                    child_path = (*path, str(a[0]))
                    if len(ca) != len(cb):
                        stack.append((f"{len(ca)} children", f"{len(cb)} children", child_path))
                    for x, y in reversed(list(zip(ca, cb, strict=False))):
                        stack.append((x, y, child_path))
                    continue
            if len(a) == len(b) and a and a[0] == b[0] and isinstance(a[0], str):
                child_path = (*path, a[0])
                for x, y in reversed(list(zip(a[1:], b[1:], strict=True))):
                    if x is not y:
                        stack.append((x, y, child_path))
                continue
            if len(a) == len(b) and all(not isinstance(x, tuple) and not isinstance(y, tuple) and x == y for x, y in zip(a, b, strict=True)):
                continue
            return f"{'/'.join(path)}: {a!r} became {b!r}"
        if a == b:
            continue
        return f"{'/'.join(path)}: {a!r} became {b!r}"
    return ""
