"""Parsing PHP source into a tree-sitter concrete syntax tree."""

from __future__ import annotations

import threading

import tree_sitter_php
from tree_sitter import Language, Node, Parser, Tree

_LANGUAGE_PHP = Language(tree_sitter_php.language_php())
_LANGUAGE_PHP_ONLY = Language(tree_sitter_php.language_php_only())
_LOCAL = threading.local()


def _parser(php_only: bool) -> Parser:
    attr = "php_only" if php_only else "php"
    parser: Parser | None = getattr(_LOCAL, attr, None)
    if parser is None:
        parser = Parser(_LANGUAGE_PHP_ONLY if php_only else _LANGUAGE_PHP)
        setattr(_LOCAL, attr, parser)
    return parser


class PHPSyntaxError(ValueError):
    """The source does not parse as PHP, so it is not formatted.

    ``line`` and ``column`` are 1-based and point at the first error the
    parser found.
    """

    def __init__(self, line: int, column: int, hint: str = "") -> None:
        super().__init__(f"syntax error at line {line}, column {column}{hint}")
        self.line = line
        self.column = column


def parse_tree_bytes(data: bytes, *, php_only: bool = False) -> Tree:
    """Parse UTF-8 ``data``, errors and all."""
    buf = data if data.endswith((b"\n", b"\r")) else data + b"\n"
    return _parser(php_only).parse(buf)


def parse_tree(source: str, *, php_only: bool = False) -> Tree:
    """Parse ``source``, errors and all."""
    return parse_tree_bytes(source.encode("utf-8"), php_only=php_only)


def parse_bytes(data: bytes, *, php_only: bool = False) -> Tree:
    """Parse UTF-8 ``data`` and return its tree, or raise PHPSyntaxError."""
    tree = parse_tree_bytes(data, php_only=php_only)
    if tree.root_node.has_error:
        node = _first_error(tree.root_node)
        row, column = node.start_point if node is not None else (0, 0)
        raise PHPSyntaxError(row + 1, column + 1)
    return tree


def parse(source: str, *, php_only: bool = False) -> Tree:
    """Parse ``source`` and return its tree, or raise PHPSyntaxError."""
    return parse_bytes(source.encode("utf-8"), php_only=php_only)


def _first_error(root: Node) -> Node | None:
    found = None
    node = root
    while True:
        if node.is_error or node.is_missing:
            found = node
        child = next((c for c in node.children if c.is_error or c.is_missing or c.has_error), None)
        if child is None:
            return found
        node = child
