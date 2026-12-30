"""Syntax rewrites: configurable token-level transformations.

Every rewrite edits the syntax model in place before printing and does
nothing when its setting is off or ``preserve``. Removed tokens transfer
their comments to neighbours so no comment is ever lost.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from prettyphp.settings import Settings
from prettyphp.syntax import Comment, Node, SourceFile, is_empty_closing_tag, token, walk
from prettyphp.verify import is_embedded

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

_ATTRIBUTE_DECL_OWNERS = frozenset(
    {
        "class_declaration",
        "interface_declaration",
        "trait_declaration",
        "enum_declaration",
        "method_declaration",
        "property_declaration",
        "const_declaration",
        "function_definition",
        "enum_case",
        "anonymous_class",
        "property_hook",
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

_SIMPLE_LITERALS = frozenset({"integer", "float", "string", "encapsed_string", "boolean", "null"})
_YODA_OPS = frozenset({"==", "===", "!=", "!==", "<>"})
_EMBEDDED_PARENTS = frozenset(
    {
        "if_statement",
        "else_if_clause",
        "else_clause",
        "while_statement",
        "for_statement",
        "foreach_statement",
        "do_statement",
    }
)
_PLACEHOLDER_PREFIX = "// #prettyphp-hidden:"


def is_placeholder_comment(text: str) -> bool:
    return text.startswith(_PLACEHOLDER_PREFIX)


def rewrite(file: SourceFile, settings: Settings, php_version: float) -> None:
    root = file.root
    has_verbatim = file.has_verbatim

    # 1. Single linear token pass for leaf-only rewrites (case, quotes, hash comments).
    do_lower = settings.keyword_case == "lower"
    do_quotes = settings.quote_style == "single"
    do_hash = settings.hash_comments == "slash"
    if do_lower or do_quotes or do_hash:
        for tok in file.tokens:
            if do_hash:
                if tok.leading:
                    for comment in tok.leading:
                        _convert_hash(comment)
                if tok.trailing:
                    for comment in tok.trailing:
                        _convert_hash(comment)
            if has_verbatim and _frozen(tok):
                continue
            if do_lower:
                _lowercase_keyword_token(tok)
            if do_quotes and tok.plain_double_string and tok.type == "encapsed_string" and tok.text is not None:
                tok.text = "'" + tok.text[1:-1] + "'"
                tok.type = "string"
                tok.plain_double_string = False
        if do_hash and file.trailing_comments:
            for comment in file.trailing_comments:
                _convert_hash(comment)

    # 2. File-header rewrites (top-level program children only).
    if settings.closing_tag == "remove":
        remove_closing_tag(file)
    if settings.namespace_style == "unbracketed":
        to_unbracketed_namespace(file)
    elif settings.namespace_style == "bracketed":
        to_bracketed_namespace(file)

    # 3. Namespace use rewrites (only top-level program and namespace bodies).
    do_expand_use = settings.group_use == "expand"
    do_sort_use = settings.use_order != "preserve"
    if do_expand_use or do_sort_use:
        for container in _use_containers(root):
            if container.verbatim:
                continue
            if do_expand_use:
                _expand_group_uses_in(container)
            if do_sort_use:
                _sort_uses_in(container)

    # 4. Single unified pre-order structural walk (skips verbatim subtrees and leaf tokens).
    modifiers = settings.modifiers
    do_mods = modifiers is not None
    attrs_mode = settings.attributes
    do_attrs = attrs_mode in ("separate", "combine")
    array_mode = settings.array_syntax if (settings.array_syntax != "short" or php_version >= 5.4) else "preserve"
    do_arrays = array_mode in ("short", "long")
    elseif_mode = settings.elseif_style
    do_elseif = elseif_mode in ("elseif", "else_if")
    parens_mode = settings.parentheses
    do_parens = parens_mode != "preserve"
    do_braces = settings.braces == "always"
    do_commas = settings.trailing_commas == "remove"

    if do_mods or do_attrs or do_arrays or do_elseif or do_parens or do_braces or do_commas:
        stack: list[Node] = [root]
        pop = stack.pop
        push = stack.append
        while stack:
            node = pop()
            if node.verbatim or node.text is not None:
                continue
            ntype = node.type
            if do_parens and ntype == "parenthesized_expression":
                unwrapped = _unwrap_parens_node(node, parens_mode, php_version)
                if unwrapped is not None:
                    if unwrapped.text is None and not unwrapped.verbatim:
                        push(unwrapped)
                    continue
            if do_mods and ntype in _MODIFIER_OWNERS:
                assert modifiers is not None
                _order_modifiers_node(node, modifiers)
            if do_attrs and ntype == "attribute_list":
                if attrs_mode == "separate":
                    _separate_attributes_node(node)
                else:
                    _combine_attributes_node(node)
            if do_arrays and ntype == "array_creation_expression":
                if array_mode == "short":
                    _to_short_array_node(node)
                else:
                    _to_long_array_node(node)
            if do_elseif and ntype == "if_statement":
                if elseif_mode == "elseif":
                    _to_elseif_node(node)
                else:
                    _to_else_if_node(node)
            if do_braces and ntype in _EMBEDDED_PARENTS:
                _add_braces_node(node)
            if do_commas and ntype in _TRAILING_COMMA_CONTAINERS:
                _remove_trailing_comma_node(node)
            for child in reversed(node.children):
                if child.text is None and not child.verbatim:
                    push(child)

    # 5. Yoda conditions (runs after parentheses unwrapping).
    if settings.yoda_conditions != "preserve":
        _rewrite_yoda_fast(root, settings.yoda_conditions)


def _use_containers(root: Node) -> list[Node]:
    containers: list[Node] = [root]
    for child in root.children:
        if child.type == "namespace_definition":
            body = child.child("body")
            if body is not None and body.type == "compound_statement":
                containers.append(body)
        elif child.type == "compound_statement":
            containers.append(child)
    return containers


def _lowercase_keyword_token(node: Node) -> None:
    text = node.text
    if text is None or text.islower():
        return
    lower = text.lower()
    if text == lower:
        return
    if (not node.named or node.type in ("boolean", "null", "primitive_type", "cast_type", "bottom_type")) and (
        lower in _CASE_INSENSITIVE_KEYWORDS
    ):
        node.text = lower
    elif (
        node.type == "name"
        and node.parent is not None
        and node.parent.type == "named_type"
        and (lower == "self" or lower == "parent" or lower == "static")
    ):
        node.text = lower


# Helpers -----------------------------------------------------------------


def _frozen(node: Node) -> bool:
    current: Node | None = node
    while current is not None:
        if current.verbatim:
            return True
        current = current.parent
    return False


def _has_comments(nodes: Iterable[Node]) -> bool:
    return any(t.leading or t.trailing for n in nodes for t in n.tokens())


def _after_hidden(node: Node) -> bool:
    first = node.first_token()
    return first is not None and any(is_placeholder_comment(c.text) for c in first.leading)


def _set_children(node: Node, children: list[Node]) -> None:
    node.children = children
    for child in children:
        child.parent = node


def _as_leading(comments: Sequence[Comment]) -> list[Comment]:
    for comment in comments:
        comment.own_line = True
        comment.newline_after = True
        comment.newlines_before = max(comment.newlines_before, 1)
    return list(comments)


def _copy_tokens(node: Node) -> Node:
    if node.text is not None:
        return Node(
            type=node.type,
            named=node.named,
            text=node.text,
            field=node.field,
            plain_double_string=node.plain_double_string,
        )
    copy = Node(type=node.type, named=node.named, field=node.field)
    _set_children(copy, [_copy_tokens(c) for c in node.children])
    return copy


# Closing tag ?> ----------------------------------------------------------


def remove_closing_tag(file: SourceFile) -> None:
    children = file.root.children
    if not children or not is_empty_closing_tag(children[-1]):
        return
    closing = children[-1]
    if _frozen(closing):
        return
    end_tag = closing.first_token()
    if end_tag is not None:
        moved = _as_leading([*end_tag.leading, *end_tag.trailing])
        if moved:
            file.trailing_comments[:0] = moved
    children.pop()


# Namespaces --------------------------------------------------------------


def to_unbracketed_namespace(file: SourceFile) -> None:
    root = file.root
    children = root.children
    namespaces = [c for c in children if c.type == "namespace_definition"]
    if len(namespaces) != 1:
        return
    ns = namespaces[0]
    if _frozen(ns):
        return
    name = ns.child("name")
    body = ns.child("body")
    if name is None or body is None or body.type != "compound_statement" or len(body.children) < 2:
        return
    index = children.index(ns)
    allowed_before = ("php_tag", "text", "declare_statement")
    if any(c.type not in allowed_before for c in children[:index]):
        return
    after = children[index + 1 :]
    if any(not is_empty_closing_tag(c) for c in after):
        return
    head = [c for c in ns.children if c is not body]
    open_tok, close_tok = body.children[0], body.children[-1]
    members = body.children[1:-1]
    moved_open = _as_leading([*open_tok.leading, *open_tok.trailing])
    first_member = members[0].first_token() if members else None
    if first_member is not None:
        first_member.prepend_leading(moved_open)
    else:
        file.trailing_comments[:0] = moved_open
    file.trailing_comments[:0] = _as_leading([*close_tok.leading, *close_tok.trailing])
    unbracketed = Node(type="namespace_definition")
    _set_children(unbracketed, [*head, token(";")])
    _set_children(root, [*children[:index], unbracketed, *members, *after])


def to_bracketed_namespace(file: SourceFile) -> None:
    root = file.root
    children = root.children
    namespaces = [c for c in children if c.type == "namespace_definition"]
    if len(namespaces) != 1:
        return
    ns = namespaces[0]
    if _frozen(ns) or ns.child("body") is not None or not ns.children or ns.children[-1].text != ";":
        return
    index = children.index(ns)
    rest = children[index + 1 :]
    trailing_tags: list[Node] = []
    if rest and is_empty_closing_tag(rest[-1]):
        trailing_tags = [rest[-1]]
        rest = rest[:-1]
    semicolon = ns.children[-1]
    open_tok = token("{")
    close_tok = token("}")
    open_tok.leading = list(semicolon.leading)
    open_tok.trailing = list(semicolon.trailing)
    if not trailing_tags:
        close_tok.leading = _as_leading(file.trailing_comments)
        file.trailing_comments = []
    body = Node(type="compound_statement", field="body")
    _set_children(body, [open_tok, *rest, close_tok])
    bracketed = Node(type="namespace_definition")
    _set_children(bracketed, [*ns.children[:-1], body])
    _set_children(root, [*children[:index], bracketed, *trailing_tags])


# Use imports -------------------------------------------------------------


def use_kind_and_name(node: Node) -> tuple[int, str]:
    """Return ``(kind_rank, full_name)`` for a ``namespace_use_declaration``."""
    top_kind = ""
    prefix_parts: list[str] = []
    clauses: list[Node] = []
    group_node = node.child("body")
    for child in node.children:
        if child.type in ("function", "const") and not child.named:
            top_kind = (child.text or "").lower()
        elif child.type == "namespace_name":
            prefix_parts.append("".join(t.text or "" for t in child.tokens()))
        elif child.type == "namespace_use_clause":
            clauses.append(child)
    if group_node is not None and group_node.type == "namespace_use_group":
        clauses = [c for c in group_node.children if c.type == "namespace_use_clause"]
    kind = top_kind
    name_parts: list[str] = []
    if clauses:
        clause = clauses[0]
        for c in clause.children:
            if c.field == "type" or (c.type in ("function", "const") and not c.named):
                kind = (c.text or "").lower()
            elif c.field == "alias" or (c.text == "as" and not c.named):
                continue
            else:
                name_parts.append("".join(t.text or "" for t in c.tokens()))
    prefix = "".join(prefix_parts).strip("\\")
    full = "".join(name_parts).lstrip("\\")
    if prefix:
        full = f"{prefix}\\{full}"
    rank = 0 if kind == "" else (1 if kind == "function" else 2)
    return (rank, full)


def _expand_group_uses_in(container: Node) -> None:
    new_children: list[Node] = []
    changed = False
    for child in container.children:
        if child.type == "namespace_use_declaration" and not child.verbatim:
            expanded = _expand_one_use(child)
            if expanded is not None:
                new_children.extend(expanded)
                changed = True
                continue
        new_children.append(child)
    if changed:
        _set_children(container, new_children)


def expand_group_uses(root: Node) -> None:
    for container in list(walk(root)):
        if container.type not in ("program", "compound_statement") or _frozen(container):
            continue
        _expand_group_uses_in(container)


def _expand_one_use(node: Node) -> list[Node] | None:
    group_node = node.child("body")
    clauses = [c for c in node.children if c.type == "namespace_use_clause"]
    if group_node is None and len(clauses) <= 1:
        return None
    use_kw = node.first_of("use")
    if use_kw is None:
        return None
    top_kind = next((c for c in node.children if c.type in ("function", "const") and not c.named), None)
    prefix_node = next((c for c in node.children if c.type == "namespace_name"), None)
    prefix_text = "".join(t.text or "" for t in prefix_node.tokens()).strip("\\") if prefix_node is not None else ""
    if group_node is not None and group_node.type == "namespace_use_group":
        clauses = [c for c in group_node.children if c.type == "namespace_use_clause"]
        commas = [c for c in group_node.children if c.text == "," and not c.named]
        open_brace = group_node.first_of("{")
        close_brace = group_node.first_of("}")
        if open_brace is not None and (open_brace.leading or open_brace.trailing):
            if clauses and clauses[0].first_token() is not None:
                clauses[0].first_token().prepend_leading(_as_leading([*open_brace.leading, *open_brace.trailing]))  # type: ignore[union-attr]
        if close_brace is not None and (close_brace.leading or close_brace.trailing):
            if clauses and clauses[-1].last_token() is not None:
                clauses[-1].last_token().extend_trailing([*close_brace.leading, *close_brace.trailing])  # type: ignore[union-attr]
    else:
        commas = [c for c in node.children if c.text == "," and not c.named]
    if not clauses:
        return None
    for comma, clause in zip(commas, clauses, strict=False):
        last = clause.last_token()
        if last is not None:
            last.extend_trailing(comma.trailing)
            last.extend_trailing(comma.leading)
    semicolon = node.first_of(";")
    result: list[Node] = []
    for idx, clause in enumerate(clauses):
        clause_kind = next((c for c in clause.children if c.field == "type" or (c.type in ("function", "const") and not c.named)), None)
        alias_node = clause.child("alias")
        as_tok = clause.first_of("as")
        target_nodes = [
            c for c in clause.children
            if c is not clause_kind and c is not alias_node and c is not as_tok
        ]
        target_text = "".join(t.text or "" for n in target_nodes for t in n.tokens()).lstrip("\\")
        full_text = f"{prefix_text}\\{target_text}" if prefix_text else target_text
        new_clause = Node(type="namespace_use_clause")
        clause_kids: list[Node] = []
        kind_tok = clause_kind or (_copy_tokens(top_kind) if top_kind is not None else None)
        if kind_tok is not None:
            kind_copy = _copy_tokens(kind_tok)
            kind_copy.field = "type"
            clause_kids.append(kind_copy)
        name_node = _build_qualified_name(full_text)
        # Keep any leading comments on the clause's original first token.
        orig_first = clause.first_token()
        new_first = name_node.first_token()
        if orig_first is not None and orig_first.leading and new_first is not None:
            new_first.extend_leading(orig_first.leading)
        clause_kids.append(name_node)
        if as_tok is not None and alias_node is not None:
            clause_kids.append(_copy_tokens(as_tok))
            clause_kids.append(_copy_tokens(alias_node))
        orig_last = clause.last_token()
        new_last = clause_kids[-1].last_token()
        if orig_last is not None and orig_last.trailing and new_last is not None:
            new_last.extend_trailing(orig_last.trailing)
        _set_children(new_clause, clause_kids)

        decl = Node(type="namespace_use_declaration")
        kw = _copy_tokens(use_kw)
        if idx == 0:
            kw.leading = list(use_kw.leading)
            kw.newlines_before = use_kw.newlines_before
        semi = token(";")
        if idx == len(clauses) - 1 and semicolon is not None:
            semi.trailing = list(semicolon.trailing)
        _set_children(decl, [kw, new_clause, semi])
        result.append(decl)
    return result


def _build_qualified_name(full_text: str) -> Node:
    parts = [p for p in full_text.split("\\") if p]
    if len(parts) <= 1:
        return token(parts[0] if parts else full_text, "name", named=True)
    ns = Node(type="namespace_name", field="prefix")
    ns_kids: list[Node] = []
    for i, part in enumerate(parts[:-1]):
        if i:
            ns_kids.append(token("\\"))
        ns_kids.append(token(part, "name", named=True))
    _set_children(ns, ns_kids)
    sep = token("\\")
    sep.field = "prefix"
    leaf = token(parts[-1], "name", named=True)
    qname = Node(type="qualified_name")
    _set_children(qname, [ns, sep, leaf])
    return qname


def _sort_uses_in(node: Node) -> None:
    children = node.children
    i = 0
    while i < len(children):
        if children[i].type != "namespace_use_declaration":
            i += 1
            continue
        end = i + 1
        while (
            end < len(children)
            and children[end].type == "namespace_use_declaration"
            and not _after_hidden(children[end])
        ):
            end += 1
        run = children[i:end]
        ordered = sorted(run, key=use_kind_and_name)
        if ordered != run:
            _keep_header(run, ordered)
            children[i:end] = ordered
        i = end


def sort_uses(root: Node) -> None:
    for node in walk(root):
        if node.type not in ("program", "compound_statement") or _frozen(node):
            continue
        _sort_uses_in(node)


def _keep_header(run: Sequence[Node], ordered: Sequence[Node]) -> None:
    old = run[0].first_token()
    new = ordered[0].first_token()
    if old is None or new is None or old is new:
        return
    header = old.leading
    old.leading = []
    new.prepend_leading(header)
    old.newlines_before, new.newlines_before = new.newlines_before, old.newlines_before


# Modifiers ---------------------------------------------------------------


def _modifier_rank(node: Node, order: Sequence[str]) -> float:
    tokens = list(node.tokens())
    if not tokens:
        return 900.0
    first = (tokens[0].text or "").lower()
    # PHP 8.4 asymmetric visibility (e.g. private(set)) always follows regular visibility.
    is_asymmetric = len(tokens) > 1 and any(t.text == "(" for t in tokens)
    if is_asymmetric:
        vis_indices = [order.index(v) for v in ("public", "protected", "private") if v in order]
        base = max(vis_indices) if vis_indices else 2
        return base + 0.5
    if first in order:
        return float(order.index(first))
    return 900.0


def _order_modifiers_node(node: Node, order: Sequence[str]) -> None:
    indexes = [i for i, c in enumerate(node.children) if c.type in _MODIFIER_TYPES]
    if len(indexes) < 2 or indexes[-1] - indexes[0] != len(indexes) - 1:
        return
    run = [node.children[i] for i in indexes]
    if any(_after_hidden(m) for m in run[1:]):
        return
    ordered = sorted(run, key=lambda m: _modifier_rank(m, order))
    if ordered != run:
        _keep_header(run, ordered)
        node.children[indexes[0] : indexes[-1] + 1] = ordered


def order_modifiers(root: Node, order: Sequence[str]) -> None:
    for node in walk(root):
        if node.type not in _MODIFIER_OWNERS or _frozen(node):
            continue
        _order_modifiers_node(node, order)


# Attributes --------------------------------------------------------------


def _separate_attributes_node(node: Node) -> None:
    if node.parent is not None and node.parent.type not in _ATTRIBUTE_DECL_OWNERS:
        return
    new_groups: list[Node] = []
    changed = False
    for grp in node.children:
        if grp.type == "attribute_group":
            pieces = _split_attribute_group(grp)
            changed = changed or len(pieces) > 1
            new_groups.extend(pieces)
        else:
            new_groups.append(grp)
    if changed:
        _set_children(node, new_groups)


def separate_attributes(root: Node) -> None:
    for node in list(walk(root)):
        if node.type != "attribute_list" or _frozen(node):
            continue
        _separate_attributes_node(node)


def _split_attribute_group(grp: Node) -> list[Node]:
    kids = grp.children
    attrs = [c for c in kids if c.type == "attribute"]
    if len(attrs) < 2 or kids[0].text != "#[" or kids[-1].text != "]":
        return [grp]
    commas = [c for c in kids if c.text == "," and not c.named]
    for comma, attr in zip(commas, attrs, strict=False):
        last = attr.last_token()
        if last is not None:
            last.extend_trailing(comma.trailing)
            last.extend_trailing(comma.leading)
    pieces: list[Node] = []
    for i, attr in enumerate(attrs):
        open_tok = kids[0] if i == 0 else token("#[")
        close_tok = kids[-1] if i == len(attrs) - 1 else token("]")
        piece = Node(type="attribute_group", field=grp.field)
        _set_children(piece, [open_tok, attr, close_tok])
        pieces.append(piece)
    return pieces


def _combine_attributes_node(node: Node) -> None:
    if node.parent is not None and node.parent.type not in _ATTRIBUTE_DECL_OWNERS:
        return
    merged: list[Node] = []
    for grp in node.children:
        prev = merged[-1] if merged else None
        if (
            grp.type == "attribute_group"
            and prev is not None
            and prev.type == "attribute_group"
            and not _has_comments([grp])
        ):
            attrs = [c for c in grp.children if c.type == "attribute"]
            kids = list(prev.children[:-1])
            for attr in attrs:
                kids.extend([token(","), attr])
            kids.append(prev.children[-1])
            _set_children(prev, kids)
        else:
            merged.append(grp)
    _set_children(node, merged)


def combine_attributes(root: Node) -> None:
    for node in list(walk(root)):
        if node.type != "attribute_list" or _frozen(node):
            continue
        _combine_attributes_node(node)


# Array syntax ------------------------------------------------------------


def _to_short_array_node(node: Node) -> None:
    if len(node.children) < 3:
        return
    if (node.children[0].text or "").lower() != "array" or node.children[1].text != "(":
        return
    kw, open_p, close_p = node.children[0], node.children[1], node.children[-1]
    open_b = token("[")
    close_b = token("]")
    open_b.leading = [*kw.leading, *open_p.leading]
    open_b.trailing = [*kw.trailing, *open_p.trailing]
    open_b.newlines_before = kw.newlines_before
    close_b.leading = list(close_p.leading)
    close_b.trailing = list(close_p.trailing)
    _set_children(node, [open_b, *node.children[2:-1], close_b])


def to_short_arrays(root: Node) -> None:
    for node in walk(root):
        if node.type != "array_creation_expression" or _frozen(node):
            continue
        _to_short_array_node(node)


def _to_long_array_node(node: Node) -> None:
    if len(node.children) < 2:
        return
    if node.children[0].text != "[" or node.children[-1].text != "]":
        return
    open_b, close_b = node.children[0], node.children[-1]
    kw = token("array")
    kw.leading = list(open_b.leading)
    kw.newlines_before = open_b.newlines_before
    open_p = token("(")
    open_p.trailing = list(open_b.trailing)
    close_p = token(")")
    close_p.leading = list(close_b.leading)
    close_p.trailing = list(close_b.trailing)
    _set_children(node, [kw, open_p, *node.children[1:-1], close_p])


def to_long_arrays(root: Node) -> None:
    for node in walk(root):
        if node.type != "array_creation_expression" or _frozen(node):
            continue
        _to_long_array_node(node)


# elseif / else if --------------------------------------------------------


def _to_elseif_node(node: Node) -> None:
    body = node.child("body")
    if body is not None and body.type == "colon_block":
        return
    while True:
        else_clause = next((c for c in node.children if c.type == "else_clause"), None)
        if else_clause is None or else_clause.verbatim:
            break
        alt_body = else_clause.child("body")
        if alt_body is None or alt_body.type != "if_statement" or alt_body.verbatim:
            break
        inner_body = alt_body.child("body")
        if inner_body is None or inner_body.type == "colon_block":
            break
        else_kw = else_clause.first_of("else")
        if_kw = alt_body.first_of("if")
        if else_kw is None or if_kw is None or else_kw.trailing or if_kw.leading:
            break
        cond = alt_body.child("condition")
        if cond is None:
            break
        elseif_kw = token("elseif")
        elseif_kw.leading = list(else_kw.leading)
        elseif_kw.newlines_before = else_kw.newlines_before
        elseif_clause = Node(type="else_if_clause", field="alternative")
        _set_children(elseif_clause, [elseif_kw, cond, inner_body])
        inner_alts = alt_body.children_of("alternative")
        idx = node.children.index(else_clause)
        _set_children(node, [*node.children[:idx], elseif_clause, *inner_alts, *node.children[idx + 1 :]])


def to_elseif(root: Node) -> None:
    for node in list(walk(root)):
        if node.type != "if_statement" or _frozen(node):
            continue
        _to_elseif_node(node)


def _to_else_if_node(node: Node) -> None:
    body = node.child("body")
    if body is not None and body.type == "colon_block":
        return
    alts = [c for c in node.children if c.field == "alternative"]
    if not any(a.type == "else_if_clause" for a in alts):
        return
    head = [c for c in node.children if c.field != "alternative"]
    trailing: list[Node] = []
    for alt in reversed(alts):
        if alt.type == "else_clause":
            trailing = [alt]
        elif alt.type == "else_if_clause":
            kw = alt.first_of("elseif")
            cond = alt.child("condition")
            alt_body = alt.child("body")
            if kw is None or cond is None or alt_body is None:
                trailing.insert(0, alt)
                continue
            else_kw = token("else")
            else_kw.leading = list(kw.leading)
            else_kw.newlines_before = kw.newlines_before
            if_kw = token("if")
            if_kw.trailing = list(kw.trailing)
            nested_if = Node(type="if_statement", field="body")
            _set_children(nested_if, [if_kw, cond, alt_body, *trailing])
            else_node = Node(type="else_clause", field="alternative")
            _set_children(else_node, [else_kw, nested_if])
            trailing = [else_node]
        else:
            trailing.insert(0, alt)
    _set_children(node, [*head, *trailing])


def to_else_if(root: Node) -> None:
    for node in list(walk(root)):
        if node.type != "if_statement" or _frozen(node):
            continue
        _to_else_if_node(node)


# Keyword case ------------------------------------------------------------


def lowercase_keywords(root: Node) -> None:
    for node in walk(root):
        if node.text is None or _frozen(node):
            continue
        _lowercase_keyword_token(node)


# Parentheses -------------------------------------------------------------


_PHP_PRECEDENCE = {
    "or": 1,
    "xor": 2,
    "and": 3,
    "??": 5,
    "||": 6,
    "&&": 7,
    "|": 8,
    "^": 9,
    "&": 10,
    "==": 11,
    "!=": 11,
    "===": 11,
    "!==": 11,
    "<>": 11,
    "<=>": 11,
    "<": 12,
    "<=": 12,
    ">": 12,
    ">=": 12,
    "<<": 13,
    ">>": 13,
    "+": 14,
    "-": 14,
    ".": 14,
    "*": 15,
    "/": 15,
    "%": 15,
    "instanceof": 17,
    "**": 18,
}

_REQUIRED_PAREN_PARENTS = frozenset(
    {
        "if_statement",
        "else_if_clause",
        "while_statement",
        "do_statement",
        "switch_statement",
        "match_expression",
    }
)

_ACCESS_PARENTS = frozenset(
    {
        "member_access_expression",
        "nullsafe_member_access_expression",
        "member_call_expression",
        "nullsafe_member_call_expression",
        "scoped_call_expression",
        "scoped_property_access_expression",
        "class_constant_access_expression",
        "subscript_expression",
        "function_call_expression",
        "object_creation_expression",
        "dynamic_variable_name",
    }
)


def _unwrap_parens_node(node: Node, mode: str, php_version: float) -> Node | None:
    if node.parent is None:
        return None
    kids = node.children
    if len(kids) != 3 or kids[0].text != "(" or kids[2].text != ")":
        return None
    if kids[0].leading or kids[0].trailing or kids[2].leading or kids[2].trailing:
        return None
    parent = node.parent
    # Never remove the grammar-required (...) of if/while/switch/match.
    if node.field == "condition" and parent.type in _REQUIRED_PAREN_PARENTS:
        return None
    inner = kids[1]
    if inner.type == "object_creation_expression" and parent.type in _ACCESS_PARENTS and php_version < 8.4:
        return None
    if parent.type in _ACCESS_PARENTS:
        return None
    if inner.type == "conditional_expression" and parent.type == "conditional_expression":
        # PHP 8.0+ forbids unparenthesized nested ternary operators.
        return None
    if parent.type == "binary_expression":
        p_op = parent.child("operator")
        if p_op is not None and p_op.text == "|>":
            # PHP 8.5 pipe operator has strict parenthesization rules on operands.
            return None
    if mode == "remove_obvious" and not _obviously_redundant(node, inner):
        return None
    if mode == "remove_redundant" and not (_obviously_redundant(node, inner) or _precedence_redundant(node, inner)):
        return None
    inner.field = node.field
    idx = parent.children.index(node)
    parent.children[idx] = inner
    inner.parent = parent
    return inner


def remove_parentheses(root: Node, mode: str, php_version: float) -> None:
    for node in list(walk(root)):
        if node.type != "parenthesized_expression" or _frozen(node):
            continue
        _unwrap_parens_node(node, mode, php_version)


def _obviously_redundant(node: Node, inner: Node) -> bool:
    parent = node.parent
    assert parent is not None
    if parent.type == "parenthesized_expression" or inner.type == "parenthesized_expression":
        return True
    if parent.type in ("return_statement", "throw_expression", "yield_expression"):
        return inner.type not in ("assignment_expression", "augmented_assignment_expression")
    if inner.type in ("variable_name", *_SIMPLE_LITERALS) and parent.type not in ("unary_op_expression",):
        return True
    return False


_RIGHT_OPEN_LOW_PREC = frozenset(
    {
        "assignment_expression",
        "augmented_assignment_expression",
        "reference_assignment_expression",
        "conditional_expression",
        "yield_expression",
        "throw_expression",
        "arrow_function",
        "include_expression",
        "include_once_expression",
        "require_expression",
        "require_once_expression",
        "print_intrinsic",
    }
)


def _has_open_right_tail(node: Node) -> bool:
    """True if ``node``'s rightmost unparenthesized spine ends in a low-precedence expression."""
    current: Node | None = node
    while current is not None and current.text is None:
        if current.type in _RIGHT_OPEN_LOW_PREC:
            return True
        if current.type == "binary_expression":
            current = current.child("right")
            continue
        if current.type in ("unary_op_expression", "cast_expression", "error_suppression_expression"):
            current = current.children[-1] if current.children else None
            continue
        break
    return False


def _precedence_redundant(node: Node, inner: Node) -> bool:
    parent = node.parent
    assert parent is not None
    if parent.type in ("argument", "array_element_initializer", "expression_statement", "arrow_function"):
        return inner.type not in ("assignment_expression", "augmented_assignment_expression") or parent.type == "expression_statement"
    if parent.type == "assignment_expression" and node.field == "right":
        return inner.type not in ("binary_expression",) or (
            (inner.child("operator").text or "") not in ("and", "or", "xor")  # type: ignore[union-attr]
        )
    if parent.type == "binary_expression" and inner.type == "binary_expression":
        if _has_open_right_tail(inner):
            return False
        outer_op = parent.child("operator")
        inner_op = inner.child("operator")
        if outer_op is None or inner_op is None:
            return False
        outer_t = outer_op.text or ""
        inner_t = inner_op.text or ""
        outer_p = _PHP_PRECEDENCE.get(outer_t)
        inner_p = _PHP_PRECEDENCE.get(inner_t)
        if outer_p is None or inner_p is None:
            return False
        if inner_t == "**" or outer_t == "**":
            return False
        if inner_p > outer_p:
            return True
        if inner_p == outer_p and node.field == "left" and outer_t not in ("??", "==", "===", "!=", "!==", "<>", "<=>", "<", "<=", ">", ">="):
            return True
    return False


# Braces ------------------------------------------------------------------


def _add_braces_node(node: Node) -> None:
    if node.type == "for_statement" and node.first_of(":") is not None:
        return
    for idx, child in enumerate(node.children):
        if not is_embedded(node, child):
            continue
        if child.type in ("compound_statement", "colon_block"):
            continue
        if node.type == "else_clause" and child.type == "if_statement":
            continue
        block = Node(type="compound_statement", field=child.field)
        child.field = None
        _set_children(block, [token("{"), child, token("}")])
        node.children[idx] = block
        block.parent = node


def add_braces(root: Node) -> None:
    for node in list(walk(root)):
        if _frozen(node) or node.type not in _EMBEDDED_PARENTS:
            continue
        _add_braces_node(node)


# Trailing commas ---------------------------------------------------------


def _remove_trailing_comma_node(node: Node) -> None:
    if len(node.children) < 3:
        return
    if node.type == "unset_statement":
        if len(node.children) < 5 or node.children[-1].text != ";" or node.children[-2].text != ")":
            return
        comma_idx, close_idx = len(node.children) - 3, len(node.children) - 2
    else:
        comma_idx, close_idx = len(node.children) - 2, len(node.children) - 1
    comma = node.children[comma_idx]
    close = node.children[close_idx]
    if comma.text != "," or comma.named or close.text not in (")", "]", "}"):
        return
    if node.type == "list_literal" and node.children[comma_idx - 1].text in (",", "[", "("):
        return
    if any(is_placeholder_comment(c.text) for c in [*comma.trailing, *close.leading]):
        return
    before = node.children[comma_idx - 1].last_token()
    if before is None:
        return
    before.extend_trailing(comma.trailing)
    close.prepend_leading(_as_leading(comma.leading))
    del node.children[comma_idx]


def remove_trailing_commas(root: Node) -> None:
    for node in walk(root):
        if node.type not in _TRAILING_COMMA_CONTAINERS or _frozen(node):
            continue
        _remove_trailing_comma_node(node)


# Hash comments -----------------------------------------------------------


def rewrite_hash_comments(file: SourceFile) -> None:
    for tok in file.tokens:
        for comment in tok.leading:
            _convert_hash(comment)
        for comment in tok.trailing:
            _convert_hash(comment)
    for comment in file.trailing_comments:
        _convert_hash(comment)


def _convert_hash(comment: Comment) -> None:
    if comment.is_hash and not comment.text.startswith("#!"):
        comment.text = "//" + comment.text[1:]


# Quote style -------------------------------------------------------------


def rewrite_quotes(root: Node) -> None:
    for node in walk(root):
        if _frozen(node):
            continue
        if node.type == "encapsed_string" and node.plain_double_string and node.text is not None:
            node.text = "'" + node.text[1:-1] + "'"
            node.type = "string"
            node.plain_double_string = False


# Yoda conditions ---------------------------------------------------------


def _rewrite_yoda_node(node: Node, mode: str) -> None:
    op = node.child("operator")
    if op is None or (op.text or "") not in _YODA_OPS:
        return
    left = node.child("left")
    right = node.child("right")
    if left is None or right is None:
        return
    want_swap = False
    if mode == "always" and _is_yoda_var(left) and _is_yoda_literal(right):
        want_swap = True
    elif mode == "never" and _is_yoda_literal(left) and _is_yoda_var(right):
        want_swap = True
    if not want_swap or _has_comments([left, op, right]):
        return
    li = node.children.index(left)
    ri = node.children.index(right)
    left.field, right.field = right.field, left.field
    node.children[li], node.children[ri] = right, left


def _rewrite_yoda_fast(root: Node, mode: str) -> None:
    stack: list[Node] = [root]
    pop = stack.pop
    push = stack.append
    while stack:
        node = pop()
        if node.verbatim or node.text is not None:
            continue
        if node.type == "binary_expression":
            _rewrite_yoda_node(node, mode)
        for child in reversed(node.children):
            if child.text is None and not child.verbatim:
                push(child)


def rewrite_yoda(root: Node, mode: str) -> None:
    for node in walk(root):
        if node.type != "binary_expression" or _frozen(node):
            continue
        _rewrite_yoda_node(node, mode)


def _is_yoda_literal(node: Node) -> bool:
    if node.type in _SIMPLE_LITERALS:
        return True
    if node.type == "unary_op_expression" and len(node.children) == 2:
        op, arg = node.children
        return op.text in ("+", "-") and arg.type in ("integer", "float")
    return False


def _is_yoda_var(node: Node) -> bool:
    return node.type in ("variable_name", "member_access_expression", "scoped_property_access_expression")
