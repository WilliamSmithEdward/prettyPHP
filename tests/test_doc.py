from __future__ import annotations

from prettyphp.doc import (
    HARDLINE,
    LINE,
    SOFTLINE,
    Fill,
    IfBreak,
    Wrapped,
    conditional_group,
    group,
    indent,
    join,
    print_doc,
)


def test_group_flat_and_break() -> None:
    doc = group(["foo(", indent([SOFTLINE, join([",", LINE], ["$a", "$b", "$c"])]), SOFTLINE, ")"])
    assert print_doc(doc, 40) == "foo($a, $b, $c)"
    assert print_doc(doc, 10) == "foo(\n    $a,\n    $b,\n    $c\n)"


def test_hardline_breaks_enclosing_group() -> None:
    doc = group(["a", LINE, "b", HARDLINE, "c"])
    assert print_doc(doc, 80) == "a\nb\nc"


def test_if_break_and_conditional_group() -> None:
    gid = object()
    doc = group(["[", indent([SOFTLINE, "$a", IfBreak(",", "")]), SOFTLINE, "]"], id=gid)
    assert print_doc(doc, 20) == "[$a]"
    assert print_doc(doc, 3) == "[\n    $a,\n]"

    cg = conditional_group([["a", " ", "b"], ["a", HARDLINE, "b"]])
    assert print_doc(cg, 10) == "a b"
    assert print_doc(cg, 2) == "a\nb"


def test_fill_and_wrapped() -> None:
    filled = Fill(["1,", LINE, "2,", LINE, "3,", LINE, "4"])
    assert print_doc(filled, 6) == "1, 2,\n3, 4"

    wrapped = Wrapped("// ", ["hello", "world", "again", "here"])
    assert print_doc(wrapped, 14) == "// hello world\n// again here"
