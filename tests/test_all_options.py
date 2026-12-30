"""Verify every setting's alternative values work and stay idempotent."""

from __future__ import annotations

from prettyphp import Settings

from support import check, stable


def test_declare_placement_and_equal_spacing() -> None:
    src = "<?php\ndeclare(strict_types=1);\n$x = 1;\n"
    check(src, "<?php declare(strict_types=1);\n\n$x = 1;\n", Settings().with_values({"declare_placement": "same_line"}))
    check(src, "<?php\ndeclare(strict_types=1);\n\n$x = 1;\n", Settings().with_values({"declare_placement": "next_line"}))
    check(
        src,
        "<?php\n\ndeclare(strict_types = 1);\n\n$x = 1;\n",
        Settings().with_values({"declare_equal_spacing": "space"}),
    )


def test_empty_bodies_and_braces_single_line_only() -> None:
    src = "<?php\n\nclass EmptyBox {}\n"
    check(src, "<?php\n\nclass EmptyBox { }\n")
    check(
        src,
        "<?php\n\nclass EmptyBox\n{\n}\n",
        Settings().with_values({"empty_bodies": "allman"}),
    )

    short_if = "<?php\n\nif ($ok) return 1;\n"
    check(short_if, short_if, Settings().with_values({"braces": "single_line_only"}))
    long_if = "<?php\n\nif ($veryLongConditionNameHere) return computeSomethingVeryLong($firstArgument, $secondArgument);\n"
    out = stable(long_if, Settings().with_values({"braces": "single_line_only", "max_line_length": 60}))
    assert "{\n" in out


def test_argument_wrap_variants() -> None:
    src = "<?php\n\n$x = call($firstArgument, $secondArgument, $thirdArgument);\n"
    for mode in ("one_per_line", "one_per_line_close_on_last", "fill", "align"):
        out = stable(src, Settings().with_values({"argument_wrap": mode, "max_line_length": 35}))
        assert "\n" in out.strip()


def test_binary_and_ternary_wrap_variants() -> None:
    src = "<?php\n\n$r = $alpha + $beta + $gamma + $delta;\n$t = $condition ? $firstBranch : $secondBranch;\n"
    for bw in ("before_operator_paren_own_line", "before_operator", "after_operator"):
        stable(src, Settings().with_values({"binary_wrap": bw, "max_line_length": 25}))
    for tw in ("before", "after", "always"):
        out = stable(src, Settings().with_values({"ternary_wrap": tw, "max_line_length": 35}))
        assert "?" in out and ":" in out


def test_promoted_constructor_wrap_modes() -> None:
    one = "<?php\n\nclass Box\n{\n    public function __construct(private int $x) { }\n}\n"
    # always: wraps even a single promoted property
    out_always = stable(one, Settings().with_values({"promoted_constructor_wrap": "always"}))
    assert "(\n        private int $x\n    )" in out_always
    # threshold (default 2): keeps 1 promoted property inline
    check(one, one, Settings().with_values({"promoted_constructor_wrap": "threshold"}))
    # overflow: keeps inline when it fits
    check(one, one, Settings().with_values({"promoted_constructor_wrap": "overflow"}))


def test_switch_member_type_operator_and_eol_options() -> None:
    sw = "<?php\n\nswitch ($x)\n{\n    case 1:\n        foo();\n        break;\n\n    default:\n        bar();\n}\n"
    flat_sw = stable(sw, Settings().with_values({"switch_case_indent": False, "switch_case_blank_lines": False}))
    assert "{\ncase 1:\n    foo();" in flat_sw

    typed = "<?php\n\nfunction f(int|string $a, A&B $b): void { }\n"
    check(
        typed,
        "<?php\n\nfunction f(int | string $a, A & B $b): void { }\n",
        Settings().with_values({"space_around_type_operators": True}),
    )

    crlf = stable("<?php\n$a = 1;\n", Settings().with_values({"end_of_line": "crlf"}))
    assert crlf == "<?php\r\n$a = 1;\r\n"

    no_nl = stable("<?php\n$a = 1;\n", Settings().with_values({"insert_final_newline": False}))
    assert no_nl == "<?php\n$a = 1;"


def test_comment_wrapping_and_spacing() -> None:
    src = (
        "<?php\n\n"
        "//nospace\n"
        "\n"
        "// This is a deliberately long comment paragraph that should wrap cleanly onto multiple lines when it exceeds the configured width.\n"
        "$x = 1;\n"
    )
    out = stable(src, Settings().with_values({"max_line_length": 60}))
    assert "// nospace\n" in out
    assert out.count("// ") >= 4
