"""Turning the PHP syntax model into formatted source text."""

from __future__ import annotations

from prettyphp.doc import print_doc
from prettyphp.printer.declarations import Declarations
from prettyphp.settings import Settings
from prettyphp.syntax import SourceFile


class PHPPrinter(Declarations):
    pass


def print_file(file: SourceFile, settings: Settings, php_version: float, *, base_indent: str = "") -> str:
    eol = _eol(settings.end_of_line, file.eol)
    doc = PHPPrinter(settings, file, php_version).print(file.root)
    text = print_doc(doc, settings.width, settings.indent_unit, settings.indent_size, eol, base_indent=base_indent)
    if settings.insert_final_newline and text:
        if not text.endswith(eol):
            text += eol
    elif not settings.insert_final_newline:
        text = text.rstrip("\r\n")
    return text


def _eol(setting: str, detected: str) -> str:
    if setting == "lf":
        return "\n"
    if setting == "crlf":
        return "\r\n"
    if setting == "cr":
        return "\r"
    return detected


__all__ = ["PHPPrinter", "print_file"]
