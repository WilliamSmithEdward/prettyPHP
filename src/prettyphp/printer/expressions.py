"""Expressions: operators, chains, arrays, match, closures, arrow functions, types."""

from __future__ import annotations

import functools
from collections.abc import Sequence
from dataclasses import dataclass, field

from prettyphp.doc import (
    HARDLINE,
    LINE,
    SOFTLINE,
    Align,
    Doc,
    Fill,
    IfBreak,
    conditional_group,
    group,
    indent,
    join,
    print_doc,
)
from prettyphp.printer.core import Core, split
from prettyphp.syntax import Node, walk

_PRECEDENCE = {
    "or": 1,
    "xor": 2,
    "and": 3,
    "|>": 4,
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

_SELF_BREAKING = frozenset(
    {
        "function_call_expression",
        "member_call_expression",
        "nullsafe_member_call_expression",
        "scoped_call_expression",
        "object_creation_expression",
        "array_creation_expression",
        "anonymous_function",
        "arrow_function",
        "match_expression",
        "conditional_expression",
        "binary_expression",
        "list_literal",
    }
)

_BLOCK_LIKE = frozenset(
    {
        "match_expression",
        "array_creation_expression",
        "anonymous_function",
    }
)

_SIMPLE_VALUE_TYPES = frozenset(
    {
        "integer",
        "float",
        "string",
        "encapsed_string",
        "boolean",
        "null",
        "name",
        "variable_name",
        "qualified_name",
        "class_constant_access_expression",
    }
)


@dataclass(slots=True)
class _Link:
    """One step of an object chain: ``->name`` or ``?->name`` and its call/subscript suffixes."""

    arrow: Node
    name_nodes: list[Node]
    suffixes: list[Node] = field(default_factory=list)
    is_call: bool = False


class _OperatorMarker(Node):
    def __init__(self, op: Node) -> None:
        super().__init__(type="_op")
        self.op = op


class Expressions(Core):
    def block(self, block: Node, context: str, head_id: object | None = None) -> Doc:  # pragma: no cover
        raise NotImplementedError

    def declaration_body(self, body: Node, context: str, head_id: object | None = None) -> Doc:  # pragma: no cover
        raise NotImplementedError

    # Binary operators ---------------------------------------------------

    def p_binary_expression(self, node: Node) -> Doc:
        return self.binary(node, in_condition=False)

    def binary(self, node: Node, *, in_condition: bool) -> Doc:
        operands, operators = self._flatten_binary(node)
        if len(operands) < 2 or not operators:
            return self.generic(node)
        first = self.print(operands[0])
        rest: list[Doc] = []
        after = self.settings.binary_wrap == "after_operator"
        for prev_operand, op, operand in zip(operands[:-1], operators, operands[1:], strict=True):
            op_text = op.text or ""
            prev_tok = prev_operand.last_token()
            next_tok = operand.first_token()
            touches_number = (
                (prev_tok is not None and prev_tok.type in ("integer", "float"))
                or (next_tok is not None and next_tok.type in ("integer", "float"))
            )
            tight_concat = op_text == "." and not self.settings.space_around_concat and not touches_number
            if tight_concat:
                if after:
                    rest.append([self.tok(op), SOFTLINE, self.print(operand)])
                else:
                    rest.append([SOFTLINE, self.tok(op), self.print(operand)])
            elif after:
                rest.append([" ", self.tok(op), LINE, self.print(operand)])
            else:
                rest.append([LINE, self.tok(op), " ", self.print(operand)])
        if in_condition:
            return group([first, rest])
        return group([first, indent(rest)])

    def _flatten_binary(self, node: Node) -> tuple[list[Node], list[Node]]:
        op = node.child("operator")
        op_text = op.text or "" if op is not None else ""
        level = _PRECEDENCE.get(op_text, 0)
        operands: list[Node] = []
        operators: list[Node] = []
        stack: list[Node] = [node]
        while stack:
            current = stack.pop()
            if isinstance(current, _OperatorMarker):
                operators.append(current.op)
                continue
            current_op = current.child("operator") if current.type == "binary_expression" else None
            cur_text = current_op.text or "" if current_op is not None else ""
            same_level = (
                (level > 0 and _PRECEDENCE.get(cur_text, -1) == level)
                or (level == 0 and cur_text == op_text and cur_text != "")
            )
            if (
                current_op is not None
                and same_level
                and (current is node or cur_text != "**")
                and not current.verbatim
            ):
                left = current.child("left")
                right = current.child("right")
                if left is None or right is None:
                    operands.append(current)
                    continue
                stack.append(right)
                stack.append(_OperatorMarker(current_op))
                stack.append(left)
            else:
                operands.append(current)
        return operands, operators

    # Conditional / ternary / Elvis --------------------------------------

    def p_conditional_expression(self, node: Node) -> Doc:
        condition = node.child("condition")
        body = node.child("body")
        alternative = node.child("alternative")
        question = node.first_of("?")
        colon = node.first_of(":")
        if condition is None or alternative is None or question is None or colon is None:
            return self.generic(node)
        cond = self.print(condition)
        alt = self.print(alternative)
        # Elvis operator: `$a ?: $b`
        if body is None:
            if self.settings.ternary_wrap == "after":
                return group([cond, " ", self.tok(question), self.tok(colon), indent([LINE, alt])])
            return group([cond, indent([LINE, self.tok(question), self.tok(colon), " ", alt])])
        yes = self.print(body)
        style = self.settings.ternary_wrap
        if style == "after":
            return group([cond, " ", self.tok(question), indent([LINE, yes, " ", self.tok(colon), LINE, alt])])
        return group(
            [cond, indent([LINE, self.tok(question), " ", yes, LINE, self.tok(colon), " ", alt])],
            should_break=style == "always",
        )

    # Assignments --------------------------------------------------------

    def p_assignment_expression(self, node: Node) -> Doc:
        left = node.child("left")
        right = node.child("right")
        op = node.first_of("=")
        if left is None or op is None or right is None:
            return self.generic(node)
        return self.rhs(self.print(left), op, right)

    def p_augmented_assignment_expression(self, node: Node) -> Doc:
        left = node.child("left")
        op = node.child("operator")
        right = node.child("right")
        if left is None or op is None or right is None:
            return self.generic(node)
        return self.rhs(self.print(left), op, right)

    def p_reference_assignment_expression(self, node: Node) -> Doc:
        left = node.child("left")
        right = node.child("right")
        eq = node.first_of("=")
        amp = node.first_of("&")
        if left is None or eq is None or amp is None or right is None:
            return self.generic(node)
        after, value_doc = self.split_trailing(right, lambda: self.print(right))
        op_doc: Doc = [self.tok(eq), self.tok(amp)]
        if self.self_breaking(right):
            return [group([self.print(left), " ", op_doc, " ", value_doc]), after]
        return [group([self.print(left), " ", op_doc, group(indent([LINE, value_doc]))]), after]

    def rhs(self, left: Doc, op: Node, value: Node) -> Doc:
        last = value.last_token()
        if last is None or not last.trailing:
            value_doc = self.print(value)
            if self.self_breaking(value):
                return group([left, " ", self.tok(op), " ", value_doc])
            return group([left, " ", self.tok(op), group(indent([LINE, value_doc]))])
        saved = last.trailing
        last.trailing = []
        try:
            value_doc = self.print(value)
        finally:
            last.trailing = saved
        after = self.trailing_comments(saved)
        if self.self_breaking(value):
            return [group([left, " ", self.tok(op), " ", value_doc]), after]
        return [group([left, " ", self.tok(op), group(indent([LINE, value_doc]))]), after]

    def self_breaking(self, value: Node) -> bool:
        if value.text is not None and ("\n" in value.text or "\r" in value.text):
            return True
        if value.verbatim:
            return False
        kind = value.type
        if kind == "array_creation_expression" and self._empty_array(value):
            return False
        if kind == "object_creation_expression":
            if value.first_of("anonymous_class") is not None:
                return True
            args = value.first_of("arguments")
            if args is not None and len(args.children) == 2 and not args.children[0].trailing and not args.children[1].leading:
                return False
            return args is not None
        if kind == "clone_expression":
            args = value.child("arguments")
            if args is not None and len(args.children) == 2 and not args.children[0].trailing and not args.children[1].leading:
                return False
            return args is not None
        if kind in _SELF_BREAKING:
            return True
        if kind in ("member_access_expression", "nullsafe_member_access_expression", "subscript_expression"):
            return self.chain_calls(value) > 0
        if kind == "cast_expression":
            inner = value.child("value")
            return inner is not None and self.self_breaking(inner)
        return False

    def block_like(self, value: Node) -> bool:
        if value.verbatim:
            return False
        if value.type in _BLOCK_LIKE:
            return not self._empty_array(value)
        if value.type == "object_creation_expression":
            return value.first_of("anonymous_class") is not None
        return False

    def multiline_value(self, value: Node) -> bool:
        if value.text is not None:
            return "\n" in value.text or "\r" in value.text
        if self.forced_chain(value):
            return True
        if value.type == "anonymous_function":
            return True
        if value.type == "match_expression":
            return True
        if value.type == "object_creation_expression" and value.first_of("anonymous_class") is not None:
            return True
        if value.type == "array_creation_expression":
            return self._array_forced(value)
        return False

    # Unary, casts, clone, throw, yield, include -------------------------

    def p_unary_op_expression(self, node: Node) -> Doc:
        op = node.child("operator")
        arg = node.child("argument")
        if op is None or arg is None:
            return self.generic(node)
        sep = " " if (op.text == "!" and self.settings.space_after_not) else ""
        if not sep:
            arg_first = arg.first_token()
            if arg_first is not None and self.would_merge(op.text or "", arg_first.text or ""):
                sep = " "
        return [self.tok(op), sep, self.print(arg)]

    def p_error_suppression_expression(self, node: Node) -> Doc:
        return self.join_tokens([(c, self.print(c)) for c in node.children])

    def p_update_expression(self, node: Node) -> Doc:
        return self.join_tokens([(c, self.print(c)) for c in node.children])

    def p_cast_expression(self, node: Node) -> Doc:
        open_p = node.first_of("(")
        type_n = node.child("type")
        close_p = node.first_of(")")
        val = node.child("value")
        if None in (open_p, type_n, close_p, val):
            return self.generic(node)
        assert open_p and type_n and close_p and val
        sep = " " if self.settings.space_after_cast else ""
        return [self.tok(open_p), self.print(type_n), self.tok(close_p), sep, self.print(val)]

    def p_clone_expression(self, node: Node) -> Doc:
        args = node.child("arguments")
        if args is not None and len(node.children) == 2:
            # PHP 8.5 clone($obj, ['x' => 1])
            return [self.tok(node.children[0]), self.print(args)]
        return self.spaced(node.children)

    def p_throw_expression(self, node: Node) -> Doc:
        return self.spaced(node.children)

    def p_yield_expression(self, node: Node) -> Doc:
        return self.spaced(node.children)

    def p_print_intrinsic(self, node: Node) -> Doc:
        return self.spaced(node.children)

    def p_include_expression(self, node: Node) -> Doc:
        return self.spaced(node.children)

    p_include_once_expression = p_include_expression
    p_require_expression = p_include_expression
    p_require_once_expression = p_include_expression

    def p_parenthesized_expression(self, node: Node) -> Doc:
        if len(node.children) != 3 or node.children[0].text != "(" or node.children[2].text != ")":
            return self.generic(node)
        open_p, inner, close_p = node.children
        pad = self.paren_pad()
        return [self.tok(open_p), pad, self.print(inner), pad, self.tok(close_p)]

    # Variables and names ------------------------------------------------

    def p_variable_name(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_dynamic_variable_name(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_qualified_name(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_namespace_name(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_relative_name(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_sequence_expression(self, node: Node) -> Doc:
        items, commas = split(node.children, ",")
        docs: list[Doc] = []
        for i, item in enumerate(items):
            doc = self.print_item(item)
            if i < len(commas):
                doc = [doc, self.tok(commas[i])]
            docs.append(doc)
        return join(" ", docs)

    # Member chains & calls ----------------------------------------------

    def p_member_call_expression(self, node: Node) -> Doc:
        return self.chain(node)

    def p_nullsafe_member_call_expression(self, node: Node) -> Doc:
        return self.chain(node)

    def p_member_access_expression(self, node: Node) -> Doc:
        return self.chain(node)

    def p_nullsafe_member_access_expression(self, node: Node) -> Doc:
        return self.chain(node)

    def p_subscript_expression(self, node: Node) -> Doc:
        return self.chain(node)

    def p_function_call_expression(self, node: Node) -> Doc:
        func = node.child("function")
        args = node.child("arguments")
        if func is None or args is None:
            return self.generic(node)
        return [self.print(func), self.arguments(args)]

    def p_scoped_call_expression(self, node: Node) -> Doc:
        scope = node.child("scope")
        sep = node.first_of("::")
        args = node.child("arguments")
        if None in (scope, sep, args):
            return self.generic(node)
        assert scope and sep and args
        sep_idx = node.children.index(sep)
        args_idx = node.children.index(args)
        middle = [self.print(c) for c in node.children[sep_idx + 1 : args_idx]]
        return [self.print(scope), self.tok(sep), middle, self.arguments(args)]

    def p_scoped_property_access_expression(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_class_constant_access_expression(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def chain_calls(self, node: Node) -> int:
        _, _, links = self._flatten_chain(node)
        return sum(1 for link in links if link.is_call)

    def forced_chain(self, node: Node) -> bool:
        threshold = self.settings.chain_break_threshold
        if threshold <= 0 or node.type not in (
            "member_call_expression",
            "nullsafe_member_call_expression",
            "member_access_expression",
            "nullsafe_member_access_expression",
            "subscript_expression",
        ):
            return False
        return self.chain_calls(node) >= threshold

    def _flatten_chain(self, node: Node) -> tuple[Node, list[Node], list[_Link]]:
        links: list[_Link] = []
        suffixes: list[Node] = []
        current = node
        while True:
            if current.verbatim:
                break
            kind = current.type
            if kind == "subscript_expression":
                if len(current.children) < 3 or current.children[1].text != "[":
                    break
                suffixes.append(current)
                current = current.children[0]
            elif kind in ("member_call_expression", "nullsafe_member_call_expression"):
                obj = current.child("object")
                arrow = current.first_of("->", "?->")
                args = current.child("arguments")
                if obj is None or arrow is None or args is None:
                    break
                name_nodes = [c for c in current.children if c is not obj and c is not arrow and c is not args]
                links.append(_Link(arrow, name_nodes, [args, *reversed(suffixes)], True))
                suffixes = []
                current = obj
            elif kind in ("member_access_expression", "nullsafe_member_access_expression"):
                obj = current.child("object")
                arrow = current.first_of("->", "?->")
                if obj is None or arrow is None:
                    break
                name_nodes = [c for c in current.children if c is not obj and c is not arrow]
                links.append(_Link(arrow, name_nodes, list(reversed(suffixes)), False))
                suffixes = []
                current = obj
            else:
                break
        links.reverse()
        return current, list(reversed(suffixes)), links

    def chain(self, node: Node) -> Doc:
        receiver, receiver_suffixes, links = self._flatten_chain(node)
        if not links:
            return self._print_with_suffixes(receiver, receiver_suffixes, node)
        head: list[Doc] = [self.print(receiver), *[self._chain_suffix(s) for s in receiver_suffixes]]
        calls = sum(1 for link in links if link.is_call)
        threshold = self.settings.chain_break_threshold
        first_call = next((i for i, link in enumerate(links) if link.is_call), len(links))
        for link in links[:first_call]:
            head.append(self._print_link(link))
        rest = links[first_call:]
        if not rest:
            return head
        groups: list[list[_Link]] = []
        current_group: list[_Link] = []
        for link in rest:
            current_group.append(link)
            if link.is_call:
                groups.append(current_group)
                current_group = []
        if current_group:
            groups[-1].extend(current_group)
        group_docs = [[self._print_link(link) for link in g] for g in groups]
        if threshold > 0 and calls >= threshold:
            return [head, indent([[HARDLINE, g] for g in group_docs])]
        if len(groups) >= 2:
            return group([head, indent([[SOFTLINE, g] for g in group_docs])])
        return [head, *group_docs]

    def _print_with_suffixes(self, receiver: Node, suffixes: list[Node], original: Node) -> Doc:
        if not suffixes:
            return self.generic(original) if receiver is original else self.print(receiver)
        return [self.print(receiver), *[self._chain_suffix(s) for s in suffixes]]

    def _print_link(self, link: _Link) -> Doc:
        parts: list[Doc] = [self.tok(link.arrow)]
        parts.extend(self.print(n) for n in link.name_nodes)
        parts.extend(self._chain_suffix(s) for s in link.suffixes)
        return parts

    def _chain_suffix(self, node: Node) -> Doc:
        if node.type == "arguments":
            return self.arguments(node)
        if node.type == "subscript_expression":
            open_b = node.children[1]
            close_b = node.children[-1]
            inner = node.children[2:-1]
            if not inner:
                return [self.tok(open_b), self.tok(close_b)]
            pad = self.bracket_pad()
            return [self.tok(open_b), pad, self.generic_sequence(inner), pad, self.tok(close_b)]
        return self.print(node)

    # Arguments ----------------------------------------------------------

    def p_arguments(self, node: Node) -> Doc:
        return self.arguments(node)

    def p_argument(self, node: Node) -> Doc:
        # Named arguments `name: value`, or plain value.
        colon = node.first_of(":")
        if colon is not None:
            idx = node.children.index(colon)
            left = self.join_tokens([(c, self.print(c)) for c in node.children[:idx]])
            right = self.generic_sequence(node.children[idx + 1 :])
            return [left, self.tok(colon), " ", right]
        return self.join_tokens([(c, self.print(c)) for c in node.children])

    def p_variadic_unpacking(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_variadic_placeholder(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def arguments(self, node: Node) -> Doc:
        if len(node.children) < 2:
            return self.generic(node)
        open_tok = node.children[0]
        close_tok = node.children[-1]
        items, commas = self.items_and_commas(node)
        if not items:
            if not open_tok.trailing and not close_tok.leading:
                return [self.tok(open_tok), self.tok(close_tok)]
            return group([self.tok(open_tok), self.closing(close_tok, SOFTLINE)])
        may_add = self.php_version >= 7.3
        docs = self._comma_docs(items, commas, may_add=may_add)
        return self.argument_layout(open_tok, docs, close_tok, items)

    def argument_layout(
        self,
        open_tok: Node,
        docs: list[Doc],
        close_tok: Node,
        items: Sequence[Sequence[Node]],
        *,
        force_break: bool = False,
    ) -> Doc:
        style = self.settings.argument_wrap
        open_doc = self.tok(open_tok)
        inner_line = self.paren_line()
        pad = self.paren_pad()
        hugging_close = self.closing(close_tok, pad)
        if style == "fill":
            parts: list[Doc] = []
            for i, doc in enumerate(docs):
                if i:
                    parts.append(LINE)
                parts.append(doc)
            return group([open_doc, indent([inner_line, Fill(parts)]), hugging_close], should_break=force_break)
        if style == "align":
            return group([open_doc, pad, Align(-1, join(LINE, docs)), hugging_close], should_break=force_break)
        if style == "one_per_line_close_on_last":
            expanded: Doc = group(
                [open_doc, indent([inner_line, join(LINE, docs)]), hugging_close],
                should_break=force_break,
            )
        else:
            expanded = group(
                [open_doc, indent([inner_line, join(LINE, docs)]), self.closing(close_tok, inner_line)],
                should_break=force_break,
            )
        if not force_break and self.settings.lambda_body == "hug" and not close_tok.leading and self._can_hug(items):
            close_doc = self.tok(close_tok)
            hugged_last: Doc = group(docs[-1], should_break=True)
            head = docs[:-1]
            flat = [open_doc, pad, join(" ", docs), pad, close_doc]
            hugged = [open_doc, pad, join(" ", [*head, hugged_last]), pad, close_doc]
            return conditional_group([flat, hugged, expanded])
        return expanded

    def _can_hug(self, items: Sequence[Sequence[Node]]) -> bool:
        if not items or any(len(item) != 1 for item in items):
            return False
        last = items[-1][0]
        target = last.children[-1] if last.type == "argument" and len(last.children) == 1 else last
        if not self.huggable(target):
            return False
        for item in items[:-1]:
            node = item[0]
            if any(t.leading or t.trailing for t in node.tokens()):
                return False
            if any(self.huggable(n) for n in walk(node)):
                return False
        return not any(t.leading for t in last.tokens())

    def huggable(self, node: Node) -> bool:
        if node.verbatim:
            return False
        if node.type == "anonymous_function":
            return True
        if node.type == "arrow_function":
            body = node.child("body")
            return body is not None and (self.huggable(body) or self.forced_chain(body))
        if node.type == "array_creation_expression":
            return self._array_forced(node)
        if node.type == "match_expression":
            return True
        if node.type == "object_creation_expression" and node.first_of("anonymous_class") is not None:
            return True
        return False

    def print_item(self, item: Sequence[Node]) -> Doc:
        if len(item) == 1:
            return self.print(item[0])
        return self.generic_sequence(item)

    def generic_sequence(self, nodes: Sequence[Node]) -> Doc:
        parts: list[Doc] = []
        previous: Node | None = None
        for node in nodes:
            if previous is not None and self.space_between(previous, node):
                parts.append(" ")
            parts.append(self.print(node))
            previous = node
        return parts

    def items_and_commas(self, node: Node, *, start: int = 1) -> tuple[list[list[Node]], list[Node]]:
        return split(node.children[start:-1], ",")

    def _comma_docs(
        self,
        items: Sequence[Sequence[Node]],
        commas: Sequence[Node],
        *,
        may_add: bool = False,
        item_docs: Sequence[Doc] | None = None,
    ) -> list[Doc]:
        docs: list[Doc] = []
        last = len(items) - 1
        for i, item in enumerate(items):
            if i == last and i >= len(commas) and may_add and self.settings.trailing_commas == "add" and len(item) == 1:
                if item_docs is not None:
                    base_doc = item_docs[i]
                    if isinstance(base_doc, list) and len(base_doc) == 2:
                        docs.append([base_doc[0], IfBreak(",", ""), base_doc[1]])
                    else:
                        docs.append([base_doc, IfBreak(",", "")])
                else:
                    after, doc = self.split_trailing(item[0], functools.partial(self.print_item, item))
                    docs.append([doc, IfBreak(",", ""), after])
                continue
            base = item_docs[i] if item_docs is not None else self.print_item(item)
            if i < len(commas) and i < last:
                docs.append([base, self.tok(commas[i])])
            elif i < len(commas):
                c = commas[i]
                if self.settings.trailing_commas == "preserve":
                    docs.append([base, self.tok(c)])
                elif c.leading or c.trailing:
                    docs.append(
                        [
                            base,
                            self.leading_comments(c) if c.leading else "",
                            IfBreak(self.tok(c, leading=False, trailing=False), ""),
                            self.trailing_comments(c.trailing) if c.trailing else "",
                        ]
                    )
                else:
                    docs.append([base, IfBreak(self.tok(c), "")])
            else:
                docs.append(base)
        return docs

    # Arrays and list literals -------------------------------------------

    def _empty_array(self, node: Node) -> bool:
        if node.type != "array_creation_expression":
            return False
        start = 2 if node.children and (node.children[0].text or "").lower() == "array" else 1
        if len(node.children) != start + 1:
            return False
        open_tok, close_tok = node.children[start - 1], node.children[-1]
        return not open_tok.trailing and not close_tok.leading

    def _is_assoc_item(self, item: Sequence[Node]) -> bool:
        return len(item) == 1 and item[0].type == "array_element_initializer" and item[0].first_of("=>") is not None

    def _is_simple_array_node(self, elem: Node) -> bool:
        if elem.type != "array_element_initializer" or len(elem.children) != 1:
            return False
        return _simple_value(elem.children[0])

    def _is_simple_array_item(self, item: Sequence[Node]) -> bool:
        return len(item) == 1 and self._is_simple_array_node(item[0])

    def _array_forced_items(self, items: Sequence[Sequence[Node]]) -> tuple[bool, bool]:
        """Return ``(force_break, all_simple)`` for already-split array ``items``."""
        simple_inline = self.settings.simple_lists_inline
        all_simple = simple_inline and all(self._is_simple_array_item(i) for i in items)
        threshold = self.settings.initializer_break_threshold
        force = bool(items) and threshold > 0 and not all_simple and len(items) >= threshold
        return force, all_simple

    def _array_forced(self, node: Node) -> bool:
        threshold = self.settings.initializer_break_threshold
        if threshold <= 0:
            return False
        children = node.children
        start = 2 if children and (children[0].text or "").lower() == "array" else 1
        end = len(children) - 1
        if end <= start:
            return False
        all_simple = self.settings.simple_lists_inline
        count = 0
        item_len = 0
        last_child: Node | None = None
        for i in range(start, end):
            ch = children[i]
            if ch.text == "," and not ch.named:
                if item_len > 0:
                    count += 1
                    if all_simple and (item_len != 1 or last_child is None or not self._is_simple_array_node(last_child)):
                        all_simple = False
                    if count >= threshold and not all_simple:
                        return True
                    item_len = 0
                    last_child = None
            else:
                item_len += 1
                last_child = ch
        if item_len > 0:
            count += 1
            if all_simple and (item_len != 1 or last_child is None or not self._is_simple_array_node(last_child)):
                all_simple = False
        if count == 0 or all_simple:
            return False
        return count >= threshold

    def p_array_creation_expression(self, node: Node) -> Doc:
        if len(node.children) < 2:
            return self.generic(node)
        is_long = (node.children[0].text or "").lower() == "array"
        start = 2 if is_long else 1
        open_tok = node.children[start - 1]
        close_tok = node.children[-1]
        comments = self.hoist_leading(node.children[0] if is_long else open_tok)
        prefix: Doc = self.tok(node.children[0]) if is_long else ""
        items, commas = self.items_and_commas(node, start=start)
        if not items:
            if not open_tok.trailing and not close_tok.leading:
                return [comments, prefix, self.tok(open_tok), self.tok(close_tok)]
            return [comments, group([prefix, self.tok(open_tok), self.closing(close_tok, SOFTLINE)])]

        force, simple = self._array_forced_items(items)
        inner_line = self.paren_line() if is_long else self.bracket_line()
        aligned_docs = self._aligned_array_items(items) if (self.settings.align_array_arrows and force) else None
        docs = self._comma_docs(items, commas, may_add=True, item_docs=aligned_docs)
        if simple:
            body = self._packed(docs, items, commas)
            return [comments, group([prefix, self.tok(open_tok), indent([inner_line, body]), self.closing(close_tok, inner_line)])]
        body_parts: list[Doc] = []
        for idx, (item, doc) in enumerate(zip(items, docs, strict=True)):
            if idx:
                if self.has_blank_before(item[0]) and self.settings.max_blank_lines > 0:
                    body_parts.append([HARDLINE, HARDLINE])
                else:
                    body_parts.append(LINE)
            body_parts.append(doc)
        return [
            comments,
            group(
                [
                    prefix,
                    self.tok(open_tok),
                    indent([inner_line, body_parts]),
                    self.closing(close_tok, inner_line),
                ],
                should_break=force,
            ),
        ]

    def _aligned_array_items(self, items: Sequence[Sequence[Node]]) -> list[Doc] | None:
        """Align ``=>`` in consecutive associative array entries."""
        widths: list[int | None] = []
        splits: list[tuple[Doc, Node, Node, Node] | None] = []
        for item in items:
            if len(item) == 1 and item[0].type == "array_element_initializer":
                elem = item[0]
                arrow = elem.first_of("=>")
                if arrow is not None and not elem.verbatim:
                    idx = elem.children.index(arrow)
                    if idx == 1 and len(elem.children) == 3:
                        key_node, val_node = elem.children[0], elem.children[2]
                        if not any(t.leading or t.trailing for t in key_node.tokens()):
                            key_doc = self.print(key_node)
                            w = self.flat_width(key_doc)
                            if w is not None:
                                widths.append(w)
                                splits.append((key_doc, arrow, val_node, elem))
                                continue
            widths.append(None)
            splits.append(None)

        out: list[Doc] = [None] * len(items)
        i = 0
        while i < len(items):
            if splits[i] is None:
                out[i] = self.print_item(items[i])
                i += 1
                continue
            j = i
            while j < len(items) and splits[j] is not None:
                if j > i and (self.has_blank_before(items[j][0]) or self.has_comments_before(items[j][0])):
                    break
                j += 1
            if j - i >= 2:
                target = max(w for w in widths[i:j] if w is not None)
                for k in range(i, j):
                    sp = splits[k]
                    w = widths[k]
                    assert sp is not None and w is not None
                    key_doc, arrow, val_node, _ = sp
                    out[k] = self.rhs([key_doc, " " * (target - w)], arrow, val_node)
            else:
                for k in range(i, j):
                    out[k] = self.print_item(items[k])
            i = j
        return out

    def p_array_element_initializer(self, node: Node) -> Doc:
        arrow = node.first_of("=>")
        if arrow is not None:
            idx = node.children.index(arrow)
            left = self.generic_sequence(node.children[:idx])
            right_nodes = node.children[idx + 1 :]
            if len(right_nodes) == 1:
                return self.rhs(left, arrow, right_nodes[0])
            return [left, " ", self.tok(arrow), " ", self.join_tokens([(c, self.print(c)) for c in right_nodes])]
        return self.join_tokens([(c, self.print(c)) for c in node.children])

    def p_list_literal(self, node: Node) -> Doc:
        if len(node.children) < 2:
            return self.generic(node)
        is_list_kw = (node.children[0].text or "").lower() == "list"
        start = 2 if is_list_kw else 1
        prefix: Doc = self.tok(node.children[0]) if is_list_kw else ""
        open_tok = node.children[start - 1]
        close_tok = node.children[-1]
        inner_nodes = node.children[start:-1]
        # Preserve skipped slots like `[, $b]` and `[$a, , $b]`.
        parts: list[Doc] = []
        for idx, child in enumerate(inner_nodes):
            if child.text == "," and not child.named:
                parts.append(self.tok(child))
                if idx + 1 < len(inner_nodes):
                    parts.append(" ")
            else:
                parts.append(self.print(child))
        pad = self.paren_pad() if is_list_kw else self.bracket_pad()
        return [prefix, self.tok(open_tok), pad if parts else "", parts, pad if parts else "", self.tok(close_tok)]

    def _packed(self, docs: list[Doc], items: Sequence[Sequence[Node]], commas: Sequence[Node]) -> Doc:
        nodes = [n for item in items for n in item] + list(commas)
        if any(t.leading or t.trailing for n in nodes for t in n.tokens()):
            return join(LINE, docs)
        return Fill(_fill_parts(docs))

    # Match expressions --------------------------------------------------

    def p_match_expression(self, node: Node) -> Doc:
        kw = node.first_of("match")
        cond = node.child("condition")
        body = node.child("body")
        if kw is None or cond is None or body is None:
            return self.generic(node)
        return [self.tok(kw), " ", self.print(cond), self.open_brace("statement"), self.p_match_block(body)]

    def p_match_block(self, node: Node) -> Doc:
        if len(node.children) < 2:
            return self.generic(node)
        open_tok = node.children[0]
        close_tok = node.children[-1]
        items, commas = self.items_and_commas(node)
        if not items:
            if not open_tok.trailing and not close_tok.leading:
                return [self.tok(open_tok), " ", self.tok(close_tok)]
            return [self.tok(open_tok), self.close_comments(close_tok), HARDLINE, self.tok(close_tok, leading=False)]
        aligned = self._aligned_match_arms(items) if self.settings.align_match_arms else None
        docs = self._comma_docs(items, commas, may_add=self.php_version >= 8.0, item_docs=aligned)
        arm_lines: list[Doc] = []
        for i, (item, doc) in enumerate(zip(items, docs, strict=True)):
            if i:
                arm_lines.append([HARDLINE, HARDLINE] if self.has_blank_before(item[0]) else HARDLINE)
            arm_lines.append(doc)
        return [
            self.tok(open_tok),
            indent([HARDLINE, arm_lines]),
            self.close_comments(close_tok),
            HARDLINE,
            self.tok(close_tok, leading=False),
        ]

    def _aligned_match_arms(self, items: Sequence[Sequence[Node]]) -> list[Doc]:
        splits: list[tuple[Doc, Node, Node, int] | None] = []
        for item in items:
            if len(item) == 1 and item[0].type in ("match_conditional_expression", "match_default_expression"):
                arm = item[0]
                arrow = arm.first_of("=>")
                ret = arm.child("return_expression")
                if arrow is not None and ret is not None and not arm.verbatim:
                    idx = arm.children.index(arrow)
                    left_nodes = arm.children[:idx]
                    if not any(t.leading or t.trailing for n in left_nodes for t in n.tokens()):
                        left_doc = self.generic_sequence(left_nodes)
                        w = self.flat_width(left_doc)
                        if w is not None:
                            splits.append((left_doc, arrow, ret, w))
                            continue
            splits.append(None)
        widths = [s[3] for s in splits if s is not None]
        target = max(widths) if len(widths) >= 2 else 0
        out: list[Doc] = []
        for item, sp in zip(items, splits, strict=True):
            if sp is not None and target:
                left_doc, arrow, ret, w = sp
                out.append(self.rhs([left_doc, " " * (target - w)], arrow, ret))
            else:
                out.append(self.print_item(item))
        return out

    def p_match_conditional_expression(self, node: Node) -> Doc:
        arrow = node.first_of("=>")
        ret = node.child("return_expression")
        if arrow is None or ret is None:
            return self.generic(node)
        idx = node.children.index(arrow)
        left = self.generic_sequence(node.children[:idx])
        return self.rhs(left, arrow, ret)

    def p_match_default_expression(self, node: Node) -> Doc:
        return self.p_match_conditional_expression(node)

    def p_match_condition_list(self, node: Node) -> Doc:
        items, commas = split(node.children, ",")
        docs: list[Doc] = []
        for i, item in enumerate(items):
            doc = self.print_item(item)
            if i < len(commas):
                doc = [doc, self.tok(commas[i])]
            docs.append(doc)
        return join(" ", docs)

    # Closures, arrow functions, and object creation ---------------------

    def p_anonymous_function(self, node: Node) -> Doc:
        body = node.child("body")
        if body is None or body.type != "compound_statement":
            return self.generic(node)
        body_idx = node.children.index(body)
        head_nodes = node.children[:body_idx]
        comments = self.hoist_leading(head_nodes[0] if head_nodes else None)
        head_parts: list[Doc] = []
        previous: Node | None = None
        for child in head_nodes:
            if previous is not None:
                if child.type == "formal_parameters":
                    if previous.type != "reference_modifier" and self.settings.space_before_closure_paren:
                        head_parts.append(" ")
                elif child.text == ":" and not child.named:
                    pass
                elif previous.text == ":" and not previous.named:
                    head_parts.append(" ")
                else:
                    head_parts.append(" ")
            head_parts.append(self.print(child))
            previous = child
        head_id = object()
        return [comments, group(head_parts, id=head_id), self.block(body, "lambda", head_id)]

    def p_anonymous_function_use_clause(self, node: Node) -> Doc:
        kw = node.first_of("use")
        open_tok = node.first_of("(")
        close_tok = node.children[-1] if node.children else None
        if kw is None or open_tok is None or close_tok is None or close_tok.text != ")":
            return self.generic(node)
        open_idx = node.children.index(open_tok)
        items, commas = self.items_and_commas(node, start=open_idx + 1)
        docs = self._comma_docs(items, commas, may_add=self.php_version >= 8.0)
        return [self.tok(kw), " ", self.argument_layout(open_tok, docs, close_tok, items)]

    def p_by_ref(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_arrow_function(self, node: Node) -> Doc:
        arrow = node.first_of("=>")
        body = node.child("body")
        if arrow is None or body is None:
            return self.generic(node)
        arrow_idx = node.children.index(arrow)
        head_nodes = node.children[:arrow_idx]
        head_parts: list[Doc] = []
        previous: Node | None = None
        for child in head_nodes:
            if previous is not None:
                if child.type == "formal_parameters":
                    if previous.type != "reference_modifier" and self.settings.space_before_arrow_fn_paren:
                        head_parts.append(" ")
                elif child.text == ":" and not child.named:
                    pass
                elif previous.text == ":" and not previous.named:
                    head_parts.append(" ")
                else:
                    head_parts.append(" ")
            head_parts.append(self.print(child))
            previous = child
        body_doc = self.print(body)
        if self.self_breaking(body) or self.block_like(body):
            return [head_parts, " ", self.tok(arrow), " ", body_doc]
        return group([head_parts, " ", self.tok(arrow), group(indent([LINE, body_doc]))])

    def p_object_creation_expression(self, node: Node) -> Doc:
        parts: list[Doc] = []
        previous: Node | None = None
        for child in node.children:
            if previous is not None and child.type != "arguments":
                parts.append(" ")
            parts.append(self.print(child))
            previous = child
        return parts

    def p_anonymous_class(self, node: Node) -> Doc:
        body = node.child("body")
        if body is None or body.type != "declaration_list":
            return self.generic(node)
        idx = node.children.index(body)
        head_nodes = node.children[:idx]
        parts: list[Doc] = []
        previous: Node | None = None
        for child in head_nodes:
            if previous is not None and child.type != "arguments":
                parts.append(" ")
            parts.append(self.print(child))
            previous = child
        head_id = object()
        return [group(parts, id=head_id), self.declaration_body(body, "type", head_id)]

    # Types --------------------------------------------------------------

    def p_union_type(self, node: Node) -> Doc:
        return self._compound_type(node)

    def p_intersection_type(self, node: Node) -> Doc:
        return self._compound_type(node)

    def p_type_list(self, node: Node) -> Doc:
        return self._compound_type(node)

    def p_disjunctive_normal_form_type(self, node: Node) -> Doc:
        sep = " " if self.settings.space_around_type_operators else ""
        parts: list[Doc] = []
        for child in node.children:
            if child.text in ("|", "&") and not child.named:
                parts.extend([sep, self.tok(child), sep])
            else:
                parts.append(self.print(child))
        return parts

    def _compound_type(self, node: Node) -> Doc:
        sep = " " if self.settings.space_around_type_operators else ""
        parts: list[Doc] = []
        for child in node.children:
            if child.text in ("|", "&") and not child.named:
                parts.extend([sep, self.tok(child), sep])
            else:
                parts.append(self.print(child))
        return parts

    def p_optional_type(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_named_type(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_primitive_type(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_bottom_type(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    # Width measurement --------------------------------------------------

    def flat_width(self, doc: Doc) -> int | None:
        text = print_doc(doc, 100_000, self.settings.indent_unit, self.settings.indent_size, "\n")
        return None if "\n" in text else len(text)


def _simple_value(node: Node) -> bool:
    if node.type in _SIMPLE_VALUE_TYPES:
        return node.text is None or ("\n" not in node.text and "\r" not in node.text)
    if node.type == "unary_op_expression" and len(node.children) == 2:
        return _simple_value(node.children[1])
    return False


def _fill_parts(docs: Sequence[Doc]) -> list[Doc]:
    parts: list[Doc] = []
    for i, doc in enumerate(docs):
        if i:
            parts.append(LINE)
        parts.append(doc)
    return parts
