"""Statements, blocks, control flow, switches, try/catch, and alignment."""

from __future__ import annotations

import functools
from collections.abc import Callable, Sequence

from prettyphp.doc import HARDLINE, LINE, SOFTLINE, Doc, conditional_group, group, indent, join
from prettyphp.printer.core import split
from prettyphp.printer.expressions import Expressions
from prettyphp.syntax import Node, token

Splitter = Callable[[Node], "tuple[Doc, Node, Node, Doc] | None"]

BLOCK_STATEMENTS = frozenset(
    {
        "if_statement",
        "for_statement",
        "foreach_statement",
        "while_statement",
        "do_statement",
        "switch_statement",
        "try_statement",
        "compound_statement",
        "declare_statement",
        "function_definition",
        "class_declaration",
        "interface_declaration",
        "trait_declaration",
        "enum_declaration",
    }
)


class Statements(Expressions):
    # Blocks -------------------------------------------------------------

    def block(self, block: Node, context: str, head_id: object | None = None) -> Doc:
        if self.is_empty_block(block) and self.settings.empty_bodies == "inline":
            return [self.after_header(head_id), self.block_braces(block)]
        return [self.open_brace(context), self.block_braces(block)]

    def is_empty_block(self, block: Node) -> bool:
        if len(block.children) != 2 or block.verbatim:
            return False
        return not block.children[-1].leading and not block.children[0].trailing

    def block_braces(self, block: Node) -> Doc:
        if block.verbatim or len(block.children) < 2:
            return self.print(block)
        open_tok = block.children[0]
        close_tok = block.children[-1]
        items = block.children[1:-1]
        if not items and not close_tok.leading:
            if self.settings.empty_bodies == "inline" or open_tok.trailing:
                return [self.tok(open_tok), " ", self.tok(close_tok)]
            return [self.tok(open_tok), HARDLINE, self.tok(close_tok)]
        body: Doc = ""
        if items:
            body = indent([HARDLINE, self.statements(items)])
        return [self.tok(open_tok), body, self.close_comments(close_tok), HARDLINE, self.tok(close_tok, leading=False)]

    def p_compound_statement(self, node: Node) -> Doc:
        return self.block_braces(node)

    def p_colon_block(self, node: Node) -> Doc:
        if not node.children or node.children[0].text != ":":
            return self.generic(node)
        colon = node.children[0]
        items = node.children[1:]
        if not items:
            return self.tok(colon)
        return [self.tok(colon), indent([HARDLINE, self.statements(items)])]

    def statements(self, items: Sequence[Node]) -> Doc:
        return self.print_list(items, self.statement_blank, aligned=self.aligned_assignments(items))

    def statement_blank(self, previous: Node, item: Node) -> bool:
        if self.settings.max_blank_lines == 0:
            return False
        if self.settings.blank_lines_around_blocks and (self.is_block_statement(previous) or self.is_block_statement(item)):
            return True
        return self.has_blank_before(item)

    def is_block_statement(self, node: Node) -> bool:
        if node.type == "declare_statement":
            return node.first_of("compound_statement", "colon_block") is not None
        return node.type in BLOCK_STATEMENTS

    # Embedded statements ------------------------------------------------

    def embedded(self, body: Node, context_token: Node) -> Doc:
        if body.type == "compound_statement" and not body.verbatim:
            return self.block(body, "statement")
        if body.type == "colon_block" and not body.verbatim:
            return self.p_colon_block(body)
        if body.type == "empty_statement" or (body.text == ";" and not body.named):
            return self.print(body)
        statement = self.print(body)
        if self.settings.braces == "single_line_only":
            braced = self._braced(body)
            return conditional_group([[" ", statement], group(braced, should_break=True), braced])
        same_line = (
            body.line >= 0
            and context_token.end_line >= 0
            and body.line == context_token.end_line
            and not _starts_with_comment(body)
        )
        if same_line:
            return group(indent([LINE, statement]))
        return indent([HARDLINE, statement])

    def _braced(self, body: Node) -> Doc:
        open_tok = token("{")
        close_tok = token("}")
        return [
            self.open_brace("statement"),
            self.tok(open_tok),
            indent([HARDLINE, self.print(body)]),
            HARDLINE,
            self.tok(close_tok),
        ]

    def continuation(self, before: Node, keyword: Node, *, is_colon: bool = False) -> Doc:
        if is_colon:
            return HARDLINE
        style = self.settings.continuation_keywords
        braced = before.type in ("compound_statement", "catch_clause", "finally_clause")
        if keyword.leading:
            style = "blank_line" if style == "blank_line" else "new_line"
        if style == "same_line" and braced and self.settings.brace_style != "allman":
            return " "
        if style == "blank_line" and self.settings.max_blank_lines > 0:
            return [HARDLINE, HARDLINE]
        return HARDLINE

    # Conditions ---------------------------------------------------------

    def condition(self, cond_node: Node) -> Doc:
        if (
            cond_node.type == "parenthesized_expression"
            and len(cond_node.children) == 3
            and cond_node.children[0].text == "("
            and cond_node.children[2].text == ")"
            and not cond_node.verbatim
        ):
            open_tok, inner, close_tok = cond_node.children
            return self.condition_parts(open_tok, inner, close_tok)
        return self.print(cond_node)

    def condition_parts(self, open_tok: Node, inner: Node, close_tok: Node) -> Doc:
        inner_line = self.paren_line()
        pad = self.paren_pad()
        if self.settings.binary_wrap == "before_operator_paren_own_line" and not inner.verbatim:
            contents = self.binary(inner, in_condition=True) if inner.type == "binary_expression" else self.print(inner)
            return group(
                [
                    self.tok(open_tok),
                    indent([inner_line, contents]),
                    inner_line,
                    self.tok(close_tok),
                ]
            )
        return [self.tok(open_tok), pad, self.print(inner), pad, self.tok(close_tok)]

    # if / elseif / else -------------------------------------------------

    def p_if_statement(self, node: Node) -> Doc:
        keyword = node.first_of("if")
        cond = node.child("condition")
        body = node.child("body")
        if keyword is None or cond is None or body is None:
            return self.generic(node)
        is_colon = body.type == "colon_block"
        close_tok = cond.last_token() or keyword
        parts: list[Doc] = [self.tok(keyword), " ", self.condition(cond), self.embedded(body, close_tok)]
        prev_body: Node = body
        for alt in node.children_of("alternative"):
            if alt.type == "else_if_clause":
                alt_kw = alt.first_of("elseif")
                alt_cond = alt.child("condition")
                alt_body = alt.child("body")
                if alt_kw is None or alt_cond is None or alt_body is None:
                    parts.append([HARDLINE, self.print(alt)])
                    continue
                parts.append(self.continuation(prev_body, alt_kw, is_colon=is_colon))
                parts.append([self.tok(alt_kw), " ", self.condition(alt_cond), self.embedded(alt_body, alt_cond.last_token() or alt_kw)])
                prev_body = alt_body
            elif alt.type == "else_clause":
                else_kw = alt.first_of("else")
                alt_body = alt.child("body")
                if else_kw is None or alt_body is None:
                    parts.append([HARDLINE, self.print(alt)])
                    continue
                parts.append(self.continuation(prev_body, else_kw, is_colon=is_colon))
                parts.append(self.tok(else_kw))
                if alt_body.type == "if_statement" and not alt_body.verbatim and not _starts_with_comment(alt_body):
                    parts.append(" ")
                    parts.append(self.print(alt_body))
                else:
                    parts.append(self.embedded(alt_body, else_kw))
                prev_body = alt_body
        if is_colon:
            endif = node.first_of("endif")
            semi = node.first_of(";")
            if endif is not None:
                parts.append([HARDLINE, self.tok(endif), self.tok(semi) if semi is not None else ""])
        return parts

    # Loops --------------------------------------------------------------

    def p_while_statement(self, node: Node) -> Doc:
        kw = node.first_of("while")
        cond = node.child("condition")
        body = node.child("body")
        if kw is None or cond is None:
            return self.generic(node)
        if body is None:
            cond_idx = node.children.index(cond)
            body = node.children[cond_idx + 1] if cond_idx + 1 < len(node.children) else None
        if body is None:
            return self.generic(node)
        parts: list[Doc] = [self.tok(kw), " ", self.condition(cond), self.embedded(body, cond.last_token() or kw)]
        if body.type == "colon_block":
            end_kw = node.first_of("endwhile")
            semi = node.first_of(";")
            if end_kw is not None:
                parts.append([HARDLINE, self.tok(end_kw), self.tok(semi) if semi is not None else ""])
        return parts

    def p_do_statement(self, node: Node) -> Doc:
        do_kw = node.first_of("do")
        body = node.child("body")
        while_kw = node.first_of("while")
        cond = node.child("condition")
        semi = node.first_of(";")
        if None in (do_kw, body, while_kw, cond, semi):
            return self.generic(node)
        assert do_kw and body and while_kw and cond and semi
        body_doc = self.block(body, "statement") if body.type == "compound_statement" else indent([HARDLINE, self.print(body)])
        return [
            self.tok(do_kw),
            body_doc,
            self.continuation(body, while_kw),
            self.tok(while_kw),
            " ",
            self.condition(cond),
            self.tok(semi),
        ]

    def p_for_statement(self, node: Node) -> Doc:
        kw = node.first_of("for")
        open_tok = node.first_of("(")
        close_idx = _last_index(node.children, ")")
        if kw is None or open_tok is None or close_idx is None:
            return self.generic(node)
        open_idx = node.children.index(open_tok)
        close_tok = node.children[close_idx]
        header_children = node.children[open_idx + 1 : close_idx]
        inner: list[Doc] = []
        pending_space = False
        for child in header_children:
            if pending_space:
                inner.append(LINE)
            if child.text in (";", ",") and not child.named:
                inner.append(self.tok(child))
                pending_space = True
                continue
            pending_space = False
            inner.append(self.print(child))
        inner_line = self.paren_line()
        header = group([self.tok(kw), " ", self.tok(open_tok), indent([inner_line, inner]), inner_line, self.tok(close_tok)])
        tail = node.children[close_idx + 1 :]
        if not tail:
            return header
        if tail[0].text == ":" and not tail[0].named:
            colon = tail[0]
            end_idx = next((i for i, c in enumerate(tail) if (c.text or "").lower() == "endfor"), len(tail))
            stmts = tail[1:end_idx]
            end_nodes = tail[end_idx:]
            parts: list[Doc] = [header, self.tok(colon)]
            if stmts:
                parts.append(indent([HARDLINE, self.statements(stmts)]))
            if end_nodes:
                parts.append([HARDLINE, *[self.tok(t) for t in end_nodes]])
            return parts
        body = node.child("body") or tail[0]
        return [header, self.embedded(body, close_tok)]

    def p_foreach_statement(self, node: Node) -> Doc:
        kw = node.first_of("foreach")
        open_tok = node.first_of("(")
        close_idx = _last_index(node.children, ")")
        if kw is None or open_tok is None or close_idx is None:
            return self.generic(node)
        open_idx = node.children.index(open_tok)
        close_tok = node.children[close_idx]
        inner = self.spaced(node.children[open_idx + 1 : close_idx])
        pad = self.paren_pad()
        header: Doc = [self.tok(kw), " ", self.tok(open_tok), pad, inner, pad, self.tok(close_tok)]
        body = node.child("body")
        if body is None and close_idx + 1 < len(node.children):
            body = node.children[close_idx + 1]
        if body is None:
            return header
        parts: list[Doc] = [header, self.embedded(body, close_tok)]
        if body.type == "colon_block":
            end_kw = node.first_of("endforeach")
            semi = node.children[-1] if node.children and node.children[-1].text == ";" else None
            if end_kw is not None:
                parts.append([HARDLINE, self.tok(end_kw), self.tok(semi) if semi is not None else ""])
        return parts

    def p_pair(self, node: Node) -> Doc:
        arrow = node.first_of("=>")
        if arrow is None:
            return self.generic(node)
        idx = node.children.index(arrow)
        left = self.generic_sequence(node.children[:idx])
        right = self.generic_sequence(node.children[idx + 1 :])
        return [left, " ", self.tok(arrow), " ", right]

    # Switch -------------------------------------------------------------

    def p_switch_statement(self, node: Node) -> Doc:
        kw = node.first_of("switch")
        cond = node.child("condition")
        body = node.child("body")
        if kw is None or cond is None or body is None:
            return self.generic(node)
        if body.type == "switch_block" and body.children and body.children[0].text == ":":
            return [self.tok(kw), " ", self.condition(cond), self.p_switch_block(body)]
        return [self.tok(kw), " ", self.condition(cond), self.open_brace("statement"), self.p_switch_block(body)]

    def p_switch_block(self, node: Node) -> Doc:
        if len(node.children) < 2:
            return self.generic(node)
        is_colon = node.children[0].text == ":"
        open_tok = node.children[0]
        if is_colon:
            end_idx = next((i for i, c in enumerate(node.children) if (c.text or "").lower() == "endswitch"), len(node.children))
            sections = node.children[1:end_idx]
            tail = node.children[end_idx:]
            body_doc: Doc = ""
            if sections:
                lines = [HARDLINE, self.print_list(sections, self.section_blank)]
                body_doc = indent(lines) if self.settings.switch_case_indent else lines
            return [self.tok(open_tok), body_doc, HARDLINE, [self.tok(t) for t in tail]]
        close_tok = node.children[-1]
        sections = node.children[1:-1]
        body_doc = ""
        if sections:
            lines = [HARDLINE, self.print_list(sections, self.section_blank)]
            body_doc = indent(lines) if self.settings.switch_case_indent else lines
        comments = self.close_comments(close_tok)
        if self.settings.switch_case_indent and any(s.type in ("case_statement", "default_statement") for s in sections):
            comments = indent(comments)
        return [self.tok(open_tok), body_doc, comments, HARDLINE, self.tok(close_tok, leading=False)]

    def section_blank(self, previous: Node, item: Node) -> bool:
        if not self.settings.switch_case_blank_lines or self.settings.max_blank_lines == 0:
            return False
        return bool(self._case_statements(previous))

    def _case_statements(self, section: Node) -> list[Node]:
        sep_idx = next((i for i, c in enumerate(section.children) if c.text in (":", ";") and not c.named), None)
        if sep_idx is None:
            return []
        return section.children[sep_idx + 1 :]

    def p_case_statement(self, node: Node) -> Doc:
        sep_idx = next((i for i, c in enumerate(node.children) if c.text in (":", ";") and not c.named), None)
        if sep_idx is None:
            return self.generic(node)
        label: Doc = [self.spaced(node.children[:sep_idx]), self.tok(node.children[sep_idx])]
        stmts = node.children[sep_idx + 1 :]
        if not stmts:
            return label
        return [label, indent([HARDLINE, self.statements(stmts)])]

    p_default_statement = p_case_statement

    # Try / catch / finally ----------------------------------------------

    def p_try_statement(self, node: Node) -> Doc:
        kw = node.first_of("try")
        body = node.child("body")
        if kw is None or body is None:
            return self.generic(node)
        parts: list[Doc] = [self.tok(kw), self.block(body, "statement")]
        previous: Node = body
        for child in node.children:
            if child.type not in ("catch_clause", "finally_clause"):
                continue
            first = child.first_token()
            if first is None:
                return self.generic(node)
            parts.append(self.continuation(previous, first))
            parts.append(self.print(child))
            previous = child
        return parts

    def p_catch_clause(self, node: Node) -> Doc:
        kw = node.first_of("catch")
        open_p = node.first_of("(")
        close_p = node.first_of(")")
        body = node.child("body")
        if None in (kw, open_p, close_p, body):
            return self.generic(node)
        assert kw and open_p and close_p and body
        comments = self.hoist_leading(kw)
        open_idx = node.children.index(open_p)
        close_idx = node.children.index(close_p)
        inner = self.spaced(node.children[open_idx + 1 : close_idx])
        pad = self.paren_pad()
        head_id = object()
        head = group([self.tok(kw), " ", self.tok(open_p), pad, inner, pad, self.tok(close_p)], id=head_id)
        return [comments, head, self.block(body, "statement", head_id)]

    def p_finally_clause(self, node: Node) -> Doc:
        kw = node.first_of("finally")
        body = node.child("body")
        if kw is None or body is None:
            return self.generic(node)
        comments = self.hoist_leading(kw)
        head_id = object()
        return [comments, group(self.tok(kw), id=head_id), self.block(body, "statement", head_id)]

    # Simple statements --------------------------------------------------

    def p_expression_statement(self, node: Node) -> Doc:
        return self.join_tokens([(c, self.print(c)) for c in node.children])

    def p_return_statement(self, node: Node) -> Doc:
        return self._keyword_statement(node)

    def p_break_statement(self, node: Node) -> Doc:
        return self._keyword_statement(node)

    def p_continue_statement(self, node: Node) -> Doc:
        return self._keyword_statement(node)

    def p_echo_statement(self, node: Node) -> Doc:
        return self._keyword_statement(node)

    def p_goto_statement(self, node: Node) -> Doc:
        return self._keyword_statement(node)

    def p_exit_statement(self, node: Node) -> Doc:
        kw = node.first_of("exit", "die")
        if kw is None:
            return self.generic(node)
        open_p = node.first_of("(")
        close_idx = _last_index(node.children, ")")
        if open_p is None or close_idx is None:
            return self._keyword_statement(node)
        open_idx = node.children.index(open_p)
        close_p = node.children[close_idx]
        inner = node.children[open_idx + 1 : close_idx]
        tail = [self.print(c) for c in node.children[close_idx + 1 :]]
        if not inner:
            if not open_p.trailing and not close_p.leading:
                return [self.tok(kw), self.tok(open_p), self.tok(close_p), tail]
            return [self.tok(kw), group([self.tok(open_p), self.closing(close_p, SOFTLINE)]), tail]
        pad = self.paren_pad()
        return [
            self.tok(kw),
            self.tok(open_p),
            pad,
            self.generic_sequence(inner),
            pad,
            self.tok(close_p),
            tail,
        ]

    def _keyword_statement(self, node: Node) -> Doc:
        parts: list[Doc] = []
        for i, child in enumerate(node.children):
            if i and child.text != ";":
                parts.append(" ")
            parts.append(self.print(child))
        return parts

    def p_unset_statement(self, node: Node) -> Doc:
        kw = node.first_of("unset")
        open_p = node.first_of("(")
        close_idx = _last_index(node.children, ")")
        if kw is None or open_p is None or close_idx is None:
            return self.generic(node)
        open_idx = node.children.index(open_p)
        close_p = node.children[close_idx]
        items, commas = split(node.children[open_idx + 1 : close_idx], ",")
        docs = self._comma_docs(items, commas, may_add=self.php_version >= 7.3)
        tail = [self.print(c) for c in node.children[close_idx + 1 :]]
        return [self.tok(kw), self.argument_layout(open_p, docs, close_p, items), tail]

    def p_global_declaration(self, node: Node) -> Doc:
        return self._comma_statement(node)

    def p_function_static_declaration(self, node: Node) -> Doc:
        return self._comma_statement(node)

    def p_static_variable_declaration(self, node: Node) -> Doc:
        eq = node.first_of("=")
        if eq is None:
            return self.generic(node)
        idx = node.children.index(eq)
        left = self.generic_sequence(node.children[:idx])
        right = node.children[idx + 1 :]
        if len(right) == 1:
            return self.rhs(left, eq, right[0])
        return self.generic(node)

    def _comma_statement(self, node: Node) -> Doc:
        if len(node.children) < 2:
            return self.generic(node)
        kw = node.children[0]
        has_semi = node.children[-1].text == ";"
        end = len(node.children) - 1 if has_semi else len(node.children)
        items, commas = split(node.children[1:end], ",")
        docs: list[Doc] = []
        for i, item in enumerate(items):
            doc = self.print_item(item)
            if i < len(commas):
                doc = [doc, self.tok(commas[i])]
            docs.append(doc)
        semi = self.tok(node.children[-1]) if has_semi else ""
        return [self.tok(kw), " ", join(" ", docs), semi]

    def p_named_label_statement(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_empty_statement(self, node: Node) -> Doc:
        return self.generic(node)

    # Assignment alignment -----------------------------------------------

    def aligned_assignments(self, items: Sequence[Node]) -> dict[int, Doc] | None:
        if not self.settings.align_assignments:
            return None
        return self.align_runs(items, self.assignment_split, self.statement_blank)

    def assignment_split(self, item: Node) -> tuple[Doc, Node, Node, Doc] | None:
        if item.verbatim:
            return None
        if item.type == "expression_statement" and len(item.children) == 2 and item.children[1].text == ";":
            expr = item.children[0]
            if expr.type == "assignment_expression":
                left = expr.child("left")
                eq = expr.first_of("=")
                right = expr.child("right")
                if left is not None and eq is not None and right is not None:
                    return (self.print(left), eq, right, self.tok(item.children[1]))
        if item.type == "property_declaration" and item.children and item.children[-1].text == ";":
            if item.first_of("attribute_list") is not None:
                return None
            elems = [c for c in item.children if c.type == "property_element"]
            if len(elems) != 1:
                return None
            elem = elems[0]
            eq = elem.first_of("=")
            val = elem.child("default_value")
            name = elem.child("name")
            if eq is None or val is None or name is None:
                return None
            before = [c for c in item.children if c is not elem and c.text != ";"]
            left_parts = [self.print(c) for c in before]
            left_parts.append(self.print(name))
            return (join(" ", left_parts), eq, val, self.tok(item.children[-1]))
        if item.type == "const_declaration" and item.children and item.children[-1].text == ";":
            if item.first_of("attribute_list") is not None:
                return None
            elems = [c for c in item.children if c.type == "const_element"]
            if len(elems) != 1:
                return None
            elem = elems[0]
            eq = elem.first_of("=")
            if eq is None:
                return None
            idx = elem.children.index(eq)
            if idx != 1 or len(elem.children) != 3:
                return None
            before = [c for c in item.children if c is not elem and c.text != ";"]
            left_parts = [self.print(c) for c in before]
            left_parts.append(self.print(elem.children[0]))
            return (join(" ", left_parts), eq, elem.children[2], self.tok(item.children[-1]))
        return None

    def align_runs(
        self,
        items: Sequence[Node],
        splitter: Splitter,
        blank: Callable[[Node, Node], bool],
    ) -> dict[int, Doc] | None:
        result: dict[int, Doc] = {}
        run: list[tuple[Node, tuple[Doc, Node, Node, Doc], int, int, int]] = []
        above: dict[int, Doc] = {}

        def flush() -> None:
            if len(run) >= 2:
                target = max(entry[2] for entry in run)
                if all(depth + target + 3 + value + 1 <= self.settings.width for *_, value, depth in run):
                    for item, (left, op, value_node, end), width, _, _ in run:
                        padded = [left, " " * (target - width)]
                        result[id(item)] = [above.get(id(item), ""), self.rhs(padded, op, value_node), end]
            run.clear()

        kind = ""
        previous: Node | None = None
        for item in items:
            comments, parts = self.split_leading(item, functools.partial(splitter, item))
            above[id(item)] = comments
            measured: tuple[int, int, int] | None = None
            if (
                parts is not None
                and not any(t.leading or t.trailing for t in _left_tokens(item))
                and not self.multiline_value(parts[2])
            ):
                width = self.flat_width(parts[0])
                value_width = self.flat_width(self.print(parts[2]))
                depth = self.indent_depth(item) * self.settings.indent_size
                if width is not None and value_width is not None and depth + width + 3 + value_width + 1 <= self.settings.width:
                    measured = (width, value_width, depth)
            item_kind = item.type
            continues = (
                bool(run)
                and previous is run[-1][0]
                and not (blank(run[-1][0], item) or self.has_comments_before(item) or item_kind != kind)
            )
            if parts is None or measured is None or not continues:
                flush()
            if parts is not None and measured is not None:
                run.append((item, parts, *measured))
                kind = item_kind
            previous = item
        flush()
        return result or None


def _left_tokens(item: Node) -> list[Node]:
    tokens: list[Node] = []
    for i, t in enumerate(item.tokens()):
        if t.text == "=":
            break
        if i:
            tokens.append(t)
    return tokens


def _starts_with_comment(node: Node) -> bool:
    first = node.first_token()
    return first is not None and bool(first.leading)


def _last_index(children: Sequence[Node], text: str) -> int | None:
    for i in range(len(children) - 1, -1, -1):
        if children[i].text == text and not children[i].named:
            return i
    return None
