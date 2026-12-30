from __future__ import annotations

from pathlib import Path

import pytest

from prettyphp.config import clear_caches, settings_for
from prettyphp.settings import SettingsError


def test_toml_extend_and_overrides(tmp_path: Path) -> None:
    clear_caches()
    base = tmp_path / "base.toml"
    base.write_text('preset = "per"\nmax_line_length = 100\n', encoding="utf-8")

    cfg = tmp_path / ".prettyphp.toml"
    cfg.write_text(
        'extend = "base.toml"\n'
        'align_array_arrows = true\n'
        '\n'
        '[[overrides]]\n'
        'files = ["templates/**/*.phtml"]\n'
        'brace_style = "kr"\n'
        'indent_size = 2\n',
        encoding="utf-8",
    )

    src_file = tmp_path / "src" / "Order.php"
    src_file.parent.mkdir(parents=True)
    src_file.write_text("<?php\n", encoding="utf-8")

    tpl_file = tmp_path / "templates" / "mail" / "order.phtml"
    tpl_file.parent.mkdir(parents=True)
    tpl_file.write_text("<div></div>\n", encoding="utf-8")

    s_src = settings_for(src_file)
    assert s_src.preset == "per"
    assert s_src.max_line_length == 100
    assert s_src.align_array_arrows is True
    assert s_src.brace_style == "mixed"

    s_tpl = settings_for(tpl_file)
    assert s_tpl.brace_style == "kr"
    assert s_tpl.indent_size == 2

    # CLI overrides win over everything.
    s_cli = settings_for(tpl_file, overrides={"indent_size": "4"}, preset="default")
    assert s_cli.indent_size == 4
    assert s_cli.brace_style == "allman"


def test_editorconfig_precedence(tmp_path: Path) -> None:
    clear_caches()
    (tmp_path / ".editorconfig").write_text(
        "root = true\n[*.php]\nindent_style = tab\nindent_size = 2\nmax_line_length = 90\n",
        encoding="utf-8",
    )
    php_file = tmp_path / "app.php"
    php_file.write_text("<?php\n", encoding="utf-8")

    s = settings_for(php_file)
    assert s.indent_style == "tab"
    assert s.indent_size == 2
    assert s.max_line_length == 90

    # .prettyphp.toml overrides .editorconfig.
    (tmp_path / ".prettyphp.toml").write_text('indent_style = "space"\n', encoding="utf-8")
    clear_caches()
    s2 = settings_for(php_file)
    assert s2.indent_style == "space"
    assert s2.max_line_length == 90

    # Selecting a preset in .prettyphp.toml does not clobber unrelated .editorconfig keys.
    (tmp_path / ".prettyphp.toml").write_text('preset = "per"\n', encoding="utf-8")
    clear_caches()
    s3 = settings_for(php_file)
    assert s3.preset == "per"
    assert s3.indent_style == "tab"
    assert s3.indent_size == 2
    assert s3.max_line_length == 90

    # Preset-managed keys (like wordpress indent_style=tab) beat .editorconfig.
    (tmp_path / ".editorconfig").write_text(
        "root = true\n[*.php]\nindent_style = space\nmax_line_length = 90\n",
        encoding="utf-8",
    )
    (tmp_path / ".prettyphp.toml").write_text('preset = "wordpress"\n', encoding="utf-8")
    clear_caches()
    s4 = settings_for(php_file)
    assert s4.indent_style == "tab"
    assert s4.max_line_length == 90


def test_extend_cycle_errors(tmp_path: Path) -> None:
    clear_caches()
    a = tmp_path / "a.toml"
    b = tmp_path / "b.toml"
    a.write_text('extend = "b.toml"\n', encoding="utf-8")
    b.write_text('extend = "a.toml"\n', encoding="utf-8")
    f = tmp_path / "x.php"
    f.write_text("<?php\n", encoding="utf-8")
    with pytest.raises(SettingsError, match="cycle"):
        settings_for(f, config_file=a)
