"""Declarations: file header, declare, namespaces, uses, classes, enums, methods, params, attributes."""

from __future__ import annotations

from collections.abc import Sequence

from prettyphp.doc import HARDLINE, LINE, SOFTLINE, Doc, group, indent, join
from prettyphp.printer.core import split
from prettyphp.printer.statements import Statements
from prettyphp.rewrites import use_kind_and_name
from prettyphp.syntax import Node, is_empty_closing_tag

_HEADER_TYPES = frozenset({"php_tag", "declare_statement", "namespace_definition", "namespace_use_declaration"})


class Declarations(Statements):
    # The file -----------------------------------------------------------

    def p_program(self, node: Node) -> Doc:
        items = node.children
        parts: list[Doc] = []
        if items:
            aligned = (
                self.align_runs(items, self.assignment_split, self.top_blank) if self.settings.align_assignments else None
            )
            parts.append(self._print_program_items(items, aligned))
        trailing = self.file.trailing_comments
        if trailing:
            holder = Node(type="eof", text="")
            holder.leading = list(trailing)
            comments = self.leading_comments(holder, first_blank_allowed=False)
            assert isinstance(comments, list)
            while comments and (comments[-1] is HARDLINE or comments[-1] == " "):
                comments.pop()
            if items:
                parts.append(HARDLINE)
                if trailing[0].newlines_before >= 2 and self.settings.max_blank_lines > 0:
                    parts.append(HARDLINE)
            parts.append(comments)
        return parts

    def _print_program_items(self, items: Sequence[Node], aligned: dict[int, Doc] | None) -> Doc:
        parts: list[Doc] = []
        previous: Node | None = None
        i = 0
        while i < len(items):
            item = items[i]
            marker = self.ignore_marker(item)
            if previous is not None:
                parts.append(self._top_separator(previous, item))
            if marker == "prettyphp-ignore-start":
                end = i
                while end + 1 < len(items) and self.ignore_marker(items[end + 1]) != "prettyphp-ignore-end":
                    end += 1
                parts.append(self.verbatim_range(items[i : end + 1]))
                previous = items[end]
                i = end + 1
                continue
            if marker == "prettyphp-ignore":
                parts.append(self.verbatim(item))
            elif aligned is not None and id(item) in aligned:
                parts.append(aligned[id(item)])
            else:
                parts.append(self.print(item))
            previous = item
            i += 1
        return parts

    def _top_separator(self, previous: Node, item: Node) -> Doc:
        # Leading shebang text already ends in \n.
        if previous.type == "text" and (previous.text or "").startswith("#!"):
            return ""
        if previous.type == "php_tag" and item.type == "declare_statement" and not self.has_comments_before(item):
            mode = self.settings.declare_placement
            if mode == "same_line":
                return " "
            if mode == "next_line":
                return HARDLINE
            if mode == "preserve":
                if item.line >= 0 and previous.end_line >= 0 and item.line == previous.end_line:
                    return " "
                return [HARDLINE, HARDLINE] if self.has_blank_before(item) else HARDLINE
            return [HARDLINE, HARDLINE] if self.settings.max_blank_lines > 0 else HARDLINE
        return [HARDLINE, HARDLINE] if self.top_blank(previous, item) else HARDLINE

    def top_blank(self, previous: Node, item: Node) -> bool:
        if self.settings.max_blank_lines == 0:
            return False
        if previous.type == "text" and (previous.text or "").startswith("#!"):
            return False
        if is_empty_closing_tag(item):
            return False
        if previous.type == "php_tag":
            if item.type in ("declare_statement", "namespace_definition", "namespace_use_declaration"):
                return True
            if self.has_blank_before(item):
                return True
            # Separate <?php from class/function declarations cleanly.
            return item.type in (
                "class_declaration",
                "interface_declaration",
                "trait_declaration",
                "enum_declaration",
                "function_definition",
            )
        if previous.type == item.type == "namespace_use_declaration":
            return self.use_blank(previous, item)
        if previous.type in _HEADER_TYPES or item.type in _HEADER_TYPES:
            return True
        return self.statement_blank(previous, item)

    def use_blank(self, previous: Node, item: Node) -> bool:
        if self.settings.use_order != "alphabetical_grouped" or self.settings.max_blank_lines == 0:
            return False
        return use_kind_and_name(previous)[0] != use_kind_and_name(item)[0]

    def p_php_tag(self, node: Node) -> Doc:
        return self.tok(node)

    def p_text_interpolation(self, node: Node) -> Doc:
        if is_empty_closing_tag(node):
            return self.tok(node.children[0])
        return self.generic(node)

    # Declare ------------------------------------------------------------

    def p_declare_statement(self, node: Node) -> Doc:
        kw = node.first_of("declare")
        open_p = node.first_of("(")
        close_p = node.first_of(")")
        if kw is None or open_p is None or close_p is None:
            return self.generic(node)
        open_idx = node.children.index(open_p)
        close_idx = node.children.index(close_p)
        items, commas = split(node.children[open_idx + 1 : close_idx], ",")
        docs: list[Doc] = []
        for i, item in enumerate(items):
            doc = self.print_item(item)
            if i < len(commas):
                doc = [doc, self.tok(commas[i])]
            docs.append(doc)
        pad = self.paren_pad()
        head: Doc = [self.tok(kw), self.tok(open_p), pad, join(" ", docs), pad, self.tok(close_p)]
        rest = node.children[close_idx + 1 :]
        if not rest:
            return head
        if len(rest) == 1 and rest[0].text == ";":
            return [head, self.tok(rest[0])]
        if rest[0].text == ":" and not rest[0].named:
            colon = rest[0]
            end_idx = next((i for i, c in enumerate(rest) if (c.text or "").lower() == "enddeclare"), len(rest))
            stmts = rest[1:end_idx]
            end_nodes = rest[end_idx:]
            parts: list[Doc] = [head, self.tok(colon)]
            if stmts:
                parts.append(indent([HARDLINE, self.statements(stmts)]))
            if end_nodes:
                parts.append([HARDLINE, *[self.tok(t) for t in end_nodes]])
            return parts
        parts = [head]
        for child in rest:
            if child.type == "compound_statement":
                parts.append(self.block(child, "statement"))
            elif child.type == "colon_block":
                parts.append(self.p_colon_block(child))
            elif (child.text or "").lower() == "enddeclare":
                parts.append([HARDLINE, self.tok(child)])
            else:
                parts.append(self.print(child))
        return parts

    def p_declare_directive(self, node: Node) -> Doc:
        eq = node.first_of("=")
        if eq is None:
            return self.generic(node)
        idx = node.children.index(eq)
        sep = " " if self.settings.declare_equal_spacing == "space" else ""
        left = self.join_tokens([(c, self.print(c)) for c in node.children[:idx]])
        right = self.join_tokens([(c, self.print(c)) for c in node.children[idx + 1 :]])
        return [left, sep, self.tok(eq), sep, right]

    # Namespaces & use declarations --------------------------------------

    def p_namespace_definition(self, node: Node) -> Doc:
        body = node.child("body")
        if body is None:
            return self.words(node.children)
        idx = node.children.index(body)
        head = self.words(node.children[:idx])
        return [head, self.namespace_body(body)]

    def namespace_body(self, body: Node) -> Doc:
        if len(body.children) < 2 or body.verbatim:
            return [" ", self.print(body)]
        open_tok = body.children[0]
        close_tok = body.children[-1]
        items = body.children[1:-1]
        if not items and not close_tok.leading and not open_tok.trailing:
            if self.settings.empty_bodies == "inline":
                return [" ", self.tok(open_tok), " ", self.tok(close_tok)]
            return [self.open_brace("namespace"), self.tok(open_tok), HARDLINE, self.tok(close_tok)]
        inner: Doc = ""
        if items:
            aligned = (
                self.align_runs(items, self.assignment_split, self.top_blank) if self.settings.align_assignments else None
            )
            inner = indent([HARDLINE, self.print_list(items, self.top_blank, aligned=aligned)])
        return [
            self.open_brace("namespace"),
            self.tok(open_tok),
            inner,
            self.close_comments(close_tok),
            HARDLINE,
            self.tok(close_tok, leading=False),
        ]

    def p_namespace_use_declaration(self, node: Node) -> Doc:
        group_node = node.child("body")
        if group_node is None:
            # Handle single or comma-separated clauses: `use A, B;`
            kw = node.first_of("use")
            semi = node.first_of(";")
            if kw is None:
                return self.words(node.children)
            end = node.children.index(semi) if semi is not None else len(node.children)
            rest = node.children[1:end]
            parts: list[Doc] = [self.tok(kw)]
            for child in rest:
                if child.text == "," and not child.named:
                    parts.append(self.tok(child))
                else:
                    parts.append([" ", self.print(child)])
            if semi is not None:
                parts.append(self.tok(semi))
            return parts
        # Group use: `use Foo\{Bar, Baz};`
        parts = []
        previous: Node | None = None
        for child in node.children:
            if previous is not None:
                if child.text in ("\\", ";") or previous.text == "\\":
                    pass
                else:
                    parts.append(" ")
            parts.append(self.print(child))
            previous = child
        return parts

    def p_namespace_use_group(self, node: Node) -> Doc:
        if len(node.children) < 2:
            return self.generic(node)
        open_tok = node.children[0]
        close_tok = node.children[-1]
        comments = self.hoist_leading(open_tok)
        items, commas = self.items_and_commas(node)
        docs = self._comma_docs(items, commas, may_add=self.php_version >= 7.2)
        return [comments, group([self.tok(open_tok), indent([SOFTLINE, join(LINE, docs)]), self.closing(close_tok, SOFTLINE)])]

    def p_namespace_use_clause(self, node: Node) -> Doc:
        return self.spaced(node.children)

    def words(self, nodes: Sequence[Node]) -> Doc:
        parts: list[Doc] = []
        for i, child in enumerate(nodes):
            if i and child.text != ";":
                parts.append(" ")
            parts.append(self.print(child))
        return parts

    # Type declarations (class, interface, trait, enum) ------------------

    def type_declaration(self, node: Node) -> Doc:
        body = node.child("body")
        attributes, header = self._split_decl_attributes(node, body)
        comments = self.hoist_leading(header[0] if header else None)
        head_id = object()
        parts: list[Doc] = [self.attribute_lines(attributes), comments, group(self.type_header(header), id=head_id)]
        if body is not None:
            parts.append(self.declaration_body(body, "type", head_id))
        return parts

    p_class_declaration = type_declaration
    p_interface_declaration = type_declaration
    p_trait_declaration = type_declaration
    p_enum_declaration = type_declaration

    def _split_decl_attributes(self, node: Node, body: Node | None) -> tuple[list[Node], list[Node]]:
        attributes: list[Node] = []
        header: list[Node] = []
        for child in node.children:
            if child is body:
                break
            if child.type == "attribute_list" and not header:
                attributes.append(child)
            else:
                header.append(child)
        return attributes, header

    def type_header(self, nodes: Sequence[Node]) -> Doc:
        parts: list[Doc] = []
        previous: Node | None = None
        for child in nodes:
            if previous is not None:
                if child.text == ":" and not child.named:
                    pass
                else:
                    parts.append(" ")
            parts.append(self.print(child))
            previous = child
        return parts

    def p_base_clause(self, node: Node) -> Doc:
        return self._clause_list(node)

    def p_class_interface_clause(self, node: Node) -> Doc:
        return self._clause_list(node)

    def _clause_list(self, node: Node) -> Doc:
        if not node.children:
            return ""
        kw = node.children[0]
        items, commas = split(node.children[1:], ",")
        docs: list[Doc] = []
        for i, item in enumerate(items):
            doc = self.print_item(item)
            if i < len(commas):
                doc = [doc, self.tok(commas[i])]
            docs.append(doc)
        if len(docs) <= 1:
            return [self.tok(kw), " ", docs[0] if docs else ""]
        return group([self.tok(kw), indent([LINE, join(LINE, docs)])])

    def declaration_body(self, body: Node, context: str, head_id: object | None = None) -> Doc:
        if len(body.children) < 2 or body.verbatim:
            return [" ", self.print(body)]
        open_tok = body.children[0]
        close_tok = body.children[-1]
        items = body.children[1:-1]
        if not items and not close_tok.leading and not open_tok.trailing:
            if self.settings.empty_bodies == "inline":
                return [self.after_header(head_id), self.tok(open_tok), " ", self.tok(close_tok)]
            return [self.open_brace(context), self.tok(open_tok), HARDLINE, self.tok(close_tok)]
        inner: Doc = ""
        if items:
            inner = indent([HARDLINE, self.members(items)])
        return [
            self.open_brace(context),
            self.tok(open_tok),
            inner,
            self.close_comments(close_tok),
            HARDLINE,
            self.tok(close_tok, leading=False),
        ]

    def members(self, items: Sequence[Node]) -> Doc:
        aligned = (
            self.align_runs(items, self.assignment_split, self.member_blank) if self.settings.align_assignments else None
        )
        return self.print_list(items, self.member_blank, aligned=aligned)

    def member_blank(self, previous: Node, item: Node) -> bool:
        if self.settings.max_blank_lines == 0:
            return False
        mode = self.settings.member_blank_lines
        if mode == "preserve":
            return self.has_blank_before(item)
        if mode == "all":
            return True
        if (
            self.is_tight_member(previous)
            and self.is_tight_member(item)
            and previous.type == item.type
            and not self.has_comments_before(item)
            and item.first_of("attribute_list") is None
        ):
            return False
        return True

    def is_tight_member(self, node: Node) -> bool:
        if node.type in ("const_declaration", "enum_case"):
            return True
        if node.type == "use_declaration":
            return node.first_of("use_list") is None
        if node.type == "property_declaration":
            return node.first_of("property_hook_list") is None
        return False

    # Trait use inside class ---------------------------------------------

    def p_use_declaration(self, node: Node) -> Doc:
        use_list = node.first_of("use_list")
        semi = node.first_of(";")
        end = node.children.index(use_list) if use_list is not None else (node.children.index(semi) if semi is not None else len(node.children))
        kw = node.children[0]
        items, commas = split(node.children[1:end], ",")
        docs: list[Doc] = []
        for i, item in enumerate(items):
            doc = self.print_item(item)
            if i < len(commas):
                doc = [doc, self.tok(commas[i])]
            docs.append(doc)
        head: Doc = [self.tok(kw), " ", join(" ", docs)]
        if use_list is not None:
            return [head, self.declaration_body(use_list, "statement")]
        return [head, self.tok(semi) if semi is not None else ""]

    def p_use_instead_of_clause(self, node: Node) -> Doc:
        return self.words(node.children)

    def p_use_as_clause(self, node: Node) -> Doc:
        return self.words(node.children)

    # Enum cases, constants, properties, hooks ---------------------------

    def p_enum_case(self, node: Node) -> Doc:
        attributes = [c for c in node.children if c.type == "attribute_list"]
        rest = [c for c in node.children if c.type != "attribute_list"]
        eq = next((c for c in rest if c.text == "="), None)
        if eq is None:
            return [self.attribute_lines(attributes), self.words(rest)]
        idx = rest.index(eq)
        semi = rest[-1] if rest[-1].text == ";" else None
        val_nodes = rest[idx + 1 : (-1 if semi is not None else len(rest))]
        left = self.words(rest[:idx])
        if len(val_nodes) == 1:
            return [self.attribute_lines(attributes), self.rhs(left, eq, val_nodes[0]), self.tok(semi) if semi else ""]
        return [self.attribute_lines(attributes), self.words(rest)]

    def p_const_declaration(self, node: Node) -> Doc:
        attributes = [c for c in node.children if c.type == "attribute_list"]
        rest = [c for c in node.children if c.type != "attribute_list"]
        return [self.attribute_lines(attributes), self._comma_declaration(rest)]

    def p_const_element(self, node: Node) -> Doc:
        eq = node.first_of("=")
        if eq is None:
            return self.generic(node)
        idx = node.children.index(eq)
        left = self.generic_sequence(node.children[:idx])
        right = node.children[idx + 1 :]
        if len(right) == 1:
            return self.rhs(left, eq, right[0])
        return self.generic(node)

    def p_property_declaration(self, node: Node) -> Doc:
        attributes = [c for c in node.children if c.type == "attribute_list"]
        hooks = node.first_of("property_hook_list")
        rest = [c for c in node.children if c.type != "attribute_list" and c is not hooks]
        parts: list[Doc] = [self.attribute_lines(attributes), self._comma_declaration(rest)]
        if hooks is not None:
            parts.append(self.p_property_hook_list(hooks))
        return parts

    def p_property_element(self, node: Node) -> Doc:
        eq = node.first_of("=")
        if eq is None:
            return self.generic(node)
        idx = node.children.index(eq)
        left = self.generic_sequence(node.children[:idx])
        right = node.children[idx + 1 :]
        if len(right) == 1:
            return self.rhs(left, eq, right[0])
        return self.generic(node)

    def p_property_hook_list(self, node: Node) -> Doc:
        if len(node.children) < 2:
            return [" ", self.generic(node)]
        open_tok = node.children[0]
        close_tok = node.children[-1]
        hooks = node.children[1:-1]
        if not hooks and not close_tok.leading:
            return [" ", self.tok(open_tok), " ", self.tok(close_tok)]
        body = indent([HARDLINE, self.print_list(hooks, lambda a, b: self.has_blank_before(b))])
        return [
            self.open_brace("hook"),
            self.tok(open_tok),
            body,
            self.close_comments(close_tok),
            HARDLINE,
            self.tok(close_tok, leading=False),
        ]

    def p_property_hook(self, node: Node) -> Doc:
        attributes = [c for c in node.children if c.type == "attribute_list"]
        rest = [c for c in node.children if c.type != "attribute_list"]
        body = node.child("body")
        arrow = node.first_of("=>")
        parts: list[Doc] = [self.attribute_lines(attributes)]
        if arrow is not None and body is not None:
            idx = rest.index(arrow)
            head = self._hook_head(rest[:idx])
            semi = rest[-1] if rest[-1].text == ";" else None
            parts.append(self.rhs(head, arrow, body))
            if semi is not None:
                parts.append(self.tok(semi))
            return parts
        if body is not None and body.type == "compound_statement":
            idx = rest.index(body)
            head_id = object()
            parts.append(group(self._hook_head(rest[:idx]), id=head_id))
            parts.append(self.block(body, "hook", head_id))
            return parts
        parts.append(self.words(rest))
        return parts

    def _hook_head(self, nodes: Sequence[Node]) -> Doc:
        parts: list[Doc] = []
        previous: Node | None = None
        for child in nodes:
            if previous is not None and child.type != "formal_parameters" and previous.type != "reference_modifier":
                parts.append(" ")
            parts.append(self.print(child))
            previous = child
        return parts

    def _comma_declaration(self, nodes: Sequence[Node]) -> Doc:
        parts: list[Doc] = []
        for i, child in enumerate(nodes):
            if i and child.text not in (",", ";"):
                parts.append(" ")
            parts.append(self.print(child))
        return parts

    # Functions and methods ----------------------------------------------

    def p_method_declaration(self, node: Node) -> Doc:
        return self._callable_declaration(node, "member")

    def p_function_definition(self, node: Node) -> Doc:
        return self._callable_declaration(node, "function")

    def _callable_declaration(self, node: Node, context: str) -> Doc:
        body = node.child("body")
        attributes, header_all = self._split_decl_attributes(node, body)
        semi: Node | None = None
        if body is None and header_all and header_all[-1].text == ";":
            semi = header_all[-1]
            header_all = header_all[:-1]
        comments = self.hoist_leading(header_all[0] if header_all else None)
        head_parts: list[Doc] = []
        previous: Node | None = None
        for child in header_all:
            if previous is not None:
                if child.type == "formal_parameters":
                    pass
                elif child.text == ":" and not child.named:
                    pass
                elif previous.type == "reference_modifier":
                    pass
                else:
                    head_parts.append(" ")
            head_parts.append(self.print(child))
            previous = child
        head_id = object()
        parts: list[Doc] = [self.attribute_lines(attributes), comments, group(head_parts, id=head_id)]
        if body is not None:
            parts.append(self.block(body, context, head_id))
        elif semi is not None:
            parts.append(self.tok(semi))
        return parts

    # Parameters ---------------------------------------------------------

    def p_formal_parameters(self, node: Node) -> Doc:
        if len(node.children) < 2 or node.children[0].text != "(":
            return self.generic(node)
        open_tok = node.children[0]
        close_tok = node.children[-1]
        items, commas = self.items_and_commas(node)
        if not items:
            if not open_tok.trailing and not close_tok.leading:
                return [self.tok(open_tok), self.tok(close_tok)]
            return group([self.tok(open_tok), self.closing(close_tok, SOFTLINE)])
        promoted_count = sum(1 for item in items if len(item) == 1 and item[0].type == "property_promotion_parameter")
        force_break = False
        if promoted_count > 0:
            mode = self.settings.promoted_constructor_wrap
            if mode == "always":
                force_break = True
            elif mode == "threshold":
                thresh = max(self.settings.initializer_break_threshold, 1)
                force_break = len(items) >= thresh
        may_add = self.php_version >= 8.0
        docs = self._comma_docs(items, commas, may_add=may_add)
        return self.argument_layout(open_tok, docs, close_tok, items, force_break=force_break)

    def p_simple_parameter(self, node: Node) -> Doc:
        return self._parameter(node)

    def p_variadic_parameter(self, node: Node) -> Doc:
        return self._parameter(node)

    def p_property_promotion_parameter(self, node: Node) -> Doc:
        return self._parameter(node)

    def _parameter(self, node: Node) -> Doc:
        parts: list[Doc] = []
        previous: Node | None = None
        for child in node.children:
            if previous is not None:
                if previous.type == "reference_modifier" or previous.text == "...":
                    pass
                else:
                    parts.append(" ")
            parts.append(self.print(child))
            previous = child
        return parts

    # Attributes & modifiers ---------------------------------------------

    def attribute_lines(self, attributes: Sequence[Node]) -> Doc:
        parts: list[Doc] = []
        for attr_list in attributes:
            for grp in attr_list.children:
                parts.append([self.print(grp), HARDLINE])
        return parts

    def p_attribute_list(self, node: Node) -> Doc:
        # Inline attribute lists (on parameters, closures, etc.).
        return join(" ", [self.print(c) for c in node.children])

    def p_attribute_group(self, node: Node) -> Doc:
        if len(node.children) < 2:
            return self.generic(node)
        open_tok = node.children[0]
        close_tok = node.children[-1]
        comments = self.hoist_leading(open_tok)
        items, commas = self.items_and_commas(node)
        if len(items) == 1:
            doc = self.print_item(items[0])
            if commas and self.settings.trailing_commas == "preserve":
                doc = [doc, self.tok(commas[0])]
            return [comments, self.tok(open_tok), doc, self.tok(close_tok)]
        docs = self._comma_docs(items, commas, may_add=self.php_version >= 8.0)
        return [comments, group([self.tok(open_tok), indent([SOFTLINE, join(LINE, docs)]), self.closing(close_tok, SOFTLINE)])]

    def p_attribute(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    def p_visibility_modifier(self, node: Node) -> Doc:
        # Both `public` and PHP 8.4 `private(set)` stay tight with no interior spaces.
        return [self.print(c) for c in node.children]

    def p_final_modifier(self, node: Node) -> Doc:
        return [self.print(c) for c in node.children]

    p_abstract_modifier = p_final_modifier
    p_readonly_modifier = p_final_modifier
    p_static_modifier = p_final_modifier
    p_reference_modifier = p_final_modifier
