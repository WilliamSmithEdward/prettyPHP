from __future__ import annotations

from pathlib import Path

from prettyphp.project import clear_caches, composer_targets, parse_php_constraint, php_version_for


def test_parse_php_constraints() -> None:
    assert parse_php_constraint("^8.1") == 8.1
    assert parse_php_constraint("^8") == 8.0
    assert parse_php_constraint("8.*") == 8.0
    assert parse_php_constraint(">=8") == 8.0
    assert parse_php_constraint(">=7.4 || ^8.0") == 7.4
    assert parse_php_constraint("~8.2.0") == 8.2
    assert parse_php_constraint(">=8.0,<8.4") == 8.0
    assert parse_php_constraint("!=8.0, >=8.1") == 8.1
    assert parse_php_constraint("*") is None


def test_composer_version_and_targets(tmp_path: Path) -> None:
    clear_caches()
    src = tmp_path / "src"
    tests = tmp_path / "tests"
    helpers = tmp_path / "helpers.php"
    src.mkdir()
    tests.mkdir()
    helpers.write_text("<?php\n", encoding="utf-8")
    composer = tmp_path / "composer.json"
    composer.write_text(
        '{\n'
        '  "require": { "php": "^8.2" },\n'
        '  "autoload": {\n'
        '    "psr-4": { "App\\\\": "src/" },\n'
        '    "files": ["helpers.php"]\n'
        '  },\n'
        '  "autoload-dev": {\n'
        '    "psr-4": { "Tests\\\\": "tests/" }\n'
        '  }\n'
        '}\n',
        encoding="utf-8",
    )
    app_file = src / "App.php"
    app_file.write_text("<?php\n", encoding="utf-8")
    assert php_version_for(app_file) == 8.2
    targets = composer_targets(composer)
    assert src.resolve() in targets
    assert tests.resolve() in targets
    assert helpers.resolve() in targets
