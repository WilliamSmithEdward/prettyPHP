from __future__ import annotations

import io
from pathlib import Path

import pytest

from prettyphp.cli import main


def test_cli_check_diff_format(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "Order.php"
    target.write_text("<?php\n$x=array(1,2);\n", encoding="utf-8")

    assert main(["check", str(target)]) == 1
    assert "would format" in capsys.readouterr().out

    assert main(["diff", str(target)]) == 1
    diff = capsys.readouterr().out
    assert "-$x=array(1,2);" in diff
    assert "+$x = [1, 2];" in diff

    assert main(["format", str(target)]) == 0
    assert target.read_text(encoding="utf-8") == "<?php\n$x = [1, 2];\n"
    assert main(["check", str(target)]) == 0


def test_cli_preset_option_and_composer_target(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    (vendor / "Dep.php").write_text("<?php\n$x=1;\n", encoding="utf-8")
    app = src / "App.php"
    app.write_text("<?php\nfunction f($x) { if ($x) return 1; }\n", encoding="utf-8")
    composer = tmp_path / "composer.json"
    composer.write_text('{"autoload": {"psr-4": {"App\\\\": "src/"}}}\n', encoding="utf-8")

    assert main(["format", "--preset", "per", str(composer)]) == 0
    assert "if ($x) {" in app.read_text(encoding="utf-8")
    # vendor/ untouched
    assert (vendor / "Dep.php").read_text(encoding="utf-8") == "<?php\n$x=1;\n"


def test_cli_stdin_and_blade_skip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("<?php\n$a=1+2;\n"))
    assert main(["-"]) == 0
    assert capsys.readouterr().out == "<?php\n$a = 1 + 2;\n"

    blade = tmp_path / "view.blade.php"
    blade.write_text("<div>{{ $a+$b }}</div>\n", encoding="utf-8")
    # Skipped by default when scanning folder.
    assert main(["check", str(tmp_path)]) == 0
    # Formatted when blade_templates=true.
    assert main(["format", "-o", "blade_templates=true", str(tmp_path)]) == 0
    assert blade.read_text(encoding="utf-8") == "<div>{{ $a + $b }}</div>\n"


def test_cli_init_and_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["init", str(tmp_path), "--preset", "laravel"]) == 0
    cfg_path = tmp_path / ".prettyphp.toml"
    assert cfg_path.is_file()
    assert 'preset = "laravel"' in cfg_path.read_text(encoding="utf-8")
    # Refuses overwrite without --force.
    assert main(["init", str(tmp_path)]) == 2
    assert main(["init", str(tmp_path), "--preset", "per", "--force"]) == 0
    capsys.readouterr()

    assert main(["config", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert 'preset = "per"' in out
    assert 'brace_style = "mixed"' in out
