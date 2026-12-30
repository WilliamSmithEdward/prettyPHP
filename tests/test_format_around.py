from __future__ import annotations

import pytest

from prettyphp import PHPSyntaxError, Settings, format_details


def test_syntax_error_skips_by_default() -> None:
    bad = "<?php\n$a=1;\n@@@ broken syntax @@@\n$b=2;\n"
    with pytest.raises(PHPSyntaxError):
        format_details(bad)


def test_format_around_preserves_unparseable_line() -> None:
    bad = "<?php\n\n$a=1;\n@@@ broken syntax @@@\n$b=2;\n"
    result = format_details(bad, Settings().with_values({"syntax_errors": "format_around"}))
    assert result.kept_lines == (4,)
    assert "$a = 1;" in result.text
    assert "@@@ broken syntax @@@" in result.text
    assert "$b = 2;" in result.text


def test_format_around_mixed_html_template() -> None:
    tpl = (
        "<div>\n"
        "    <?php $x=1+2; ?>\n"
        "    <h1><?= esc($title), esc($code) ?></h1>\n"
        "    <p><?=   $x   ?></p>\n"
        "</div>\n"
    )
    settings = Settings().with_values({"syntax_errors": "format_around"})
    r1 = format_details(tpl, settings)
    assert r1.kept_lines == (3,)
    assert "<?php $x = 1 + 2; ?>" in r1.text
    assert "<h1><?= esc($title), esc($code) ?></h1>" in r1.text
    assert "<p><?= $x ?></p>" in r1.text
    assert format_details(r1.text, settings).text == r1.text


def test_format_around_protects_bare_braces_and_is_idempotent() -> None:
    bad = (
        "<?php\n\n"
        "class Demo\n"
        "{\n"
        "    public function f(DateTimeImmutable $d { get; }): void\n"
        "    {\n"
        "    }\n"
        "}\n"
    )
    settings = Settings().with_values({"syntax_errors": "format_around"})
    r1 = format_details(bad, settings)
    r2 = format_details(r1.text, settings)
    assert r2.text == r1.text
