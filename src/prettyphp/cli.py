"""The prettyphp command line.

    prettyphp format PATH...   rewrite files in place     (alias --write)
    prettyphp check PATH...    exit 1 if any would change (alias --check)
    prettyphp diff PATH...     print a unified diff        (alias --diff)
    prettyphp config PATH      show effective settings for a file
    prettyphp init [DIR]       write a starter .prettyphp.toml
    prettyphp PATH             print the formatted file to stdout
    prettyphp -                format stdin to stdout

A PATH is a PHP file, a folder, or a composer.json. Exit status: 0 when
nothing needs to change, 1 when check or diff found a file that would
change, 2 when a file could not be read, parsed, or formatted, or the
settings are wrong.
"""

from __future__ import annotations

import argparse
import dataclasses
import difflib
import os
import shutil
import sys
import tempfile
from collections.abc import Iterator, Sequence
from pathlib import Path

from prettyphp import __version__, config, ignore, project
from prettyphp.config import find_config, settings_for
from prettyphp.formatter import FormattingError, format_details
from prettyphp.ignore import Ignorer, is_blade_file
from prettyphp.parsing import PHPSyntaxError
from prettyphp.project import composer_targets, php_version_for
from prettyphp.settings import PRESETS, Settings, SettingsError

_BOM = chr(0xFEFF)
_MODES = {"format": "write", "check": "check", "diff": "diff"}


class _Options:
    def __init__(self, namespace: argparse.Namespace) -> None:
        self.preset: str | None = namespace.preset
        self.overrides: dict[str, object] = {}
        for item in namespace.option or []:
            key, sep, value = item.partition("=")
            if not sep or not key.strip():
                raise SettingsError(f"--option {item!r}: use KEY=VALUE")
            self.overrides[key.strip()] = value.strip()
        self.config: Path | None = namespace.config
        self.no_ignore: bool = namespace.no_ignore
        self.stdin_filepath: Path | None = namespace.stdin_filepath
        # Validate CLI preset and overrides immediately.
        if self.preset is not None or self.overrides:
            s = Settings.from_preset(self.preset, "command line") if self.preset is not None else Settings()
            if self.overrides:
                s.with_values(self.overrides, "command line")

    def ignorer_for(self, target: Path) -> Ignorer:
        probe = target / "probe.php" if target.is_dir() else target
        settings = settings_for(probe, self.overrides, self.config, preset=self.preset)
        root = target.resolve() if target.is_dir() else target.resolve().parent
        if self.no_ignore:
            return Ignorer(
                respect_gitignore=False,
                use_ignore_files=False,
                include=settings.include,
                exclude=(),
                blade_templates=settings.blade_templates,
                root=root,
            )
        return Ignorer(
            respect_gitignore=settings.respect_gitignore,
            use_ignore_files=True,
            include=settings.include,
            exclude=settings.all_excludes,
            blade_templates=settings.blade_templates,
            root=root,
        )


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    config.clear_caches()
    project.clear_caches()
    ignore.clear_caches()
    if args and args[0] == "config":
        return _run_config_cmd(args[1:])
    if args and args[0] == "init":
        return _run_init_cmd(args[1:])
    mode = "stdout"
    if args and args[0] in _MODES:
        mode = _MODES[args.pop(0)]

    parser = argparse.ArgumentParser(prog="prettyphp", description="Format PHP source files.")
    parser.add_argument("paths", nargs="+", help="PHP files, folders, composer.json, or - for stdin")
    parser.add_argument("--version", action="version", version=f"prettyphp {__version__}")
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--write", action="store_const", const="write", dest="mode", help="same as format")
    flags.add_argument("--check", action="store_const", const="check", dest="mode", help="same as check")
    flags.add_argument("--diff", action="store_const", const="diff", dest="mode", help="same as diff")
    parser.add_argument("--preset", help="start from a built-in preset (default, per, laravel, symfony, wordpress, drupal)")
    parser.add_argument("--config", type=Path, help="use this settings file instead of searching for one")
    parser.add_argument(
        "-o", "--option", action="append", metavar="KEY=VALUE", help="set one setting, over every settings file"
    )
    parser.add_argument(
        "--no-ignore",
        action="store_true",
        help="do not skip files .gitignore, .prettyphpignore, or default excludes list",
    )
    parser.add_argument("--stdin-filepath", type=Path, help="the path stdin stands for, to find its settings")
    namespace = parser.parse_args(args)
    if namespace.mode is not None:
        if mode != "stdout" and namespace.mode != mode:
            parser.error("give a subcommand or a flag, not two different ones")
        mode = namespace.mode

    try:
        options = _Options(namespace)
        if namespace.config is not None and not namespace.config.is_file():
            raise SettingsError(f"--config {namespace.config}: no such file")
    except SettingsError as error:
        print(f"prettyphp: {error}", file=sys.stderr)
        return 2

    if namespace.paths == ["-"]:
        return _run_stdin(options)
    if "-" in namespace.paths:
        parser.error("- (stdin) cannot be combined with other paths")

    files, status = _collect(namespace.paths, options)
    if mode == "stdout" and len(files) != 1:
        if status:
            return status
        parser.error("printing to stdout takes exactly one file; use format, check, or diff")
    for path in files:
        status = max(status, _run(path, mode, options))
    return status


def _collect(targets: Sequence[str], options: _Options) -> tuple[list[Path], int]:
    files: list[Path] = []
    seen: set[Path] = set()
    status = 0
    for target in targets:
        path = Path(target)
        if not path.exists():
            print(f"{path}: no such file or folder", file=sys.stderr)
            status = 2
            continue
        try:
            ignorer = options.ignorer_for(path)
        except SettingsError as error:
            print(f"prettyphp: {error}", file=sys.stderr)
            status = 2
            continue
        for found in _expand(path, ignorer, explicit_file=path.is_file()):
            key = ignorer._resolve_cached(found)
            if key not in seen:
                seen.add(key)
                files.append(found)
    return files, status


def _expand(path: Path, ignorer: Ignorer, *, explicit_file: bool = False) -> Iterator[Path]:
    if path.is_dir():
        for folder, subfolders, names in os.walk(path):
            here = Path(folder)
            subfolders[:] = sorted(s for s in subfolders if not ignorer.skip_folder(here / s))
            for name in sorted(names):
                candidate = here / name
                if ignorer.matches_include(candidate) and not ignorer.skip_file(candidate):
                    yield candidate
    elif path.name.lower() == "composer.json":
        for target in composer_targets(path):
            yield from _expand(target, ignorer, explicit_file=target.is_file())
    elif explicit_file:
        if not ignorer.skip_file(path):
            yield path
    elif ignorer.matches_include(path) and not ignorer.skip_file(path):
        yield path


def _settings(path: Path, options: _Options) -> Settings:
    return settings_for(path, options.overrides, options.config, preset=options.preset)


def _format_text(text: str, path: Path, settings: Settings) -> str:
    bom = _BOM if text.startswith(_BOM) else ""
    version = php_version_for(path) if settings.php_version == "auto" else None
    result = format_details(text[len(bom) :], settings, php_version=version, is_blade=is_blade_file(path))
    formatted = result.text
    if result.kept_lines:
        numbers = ", ".join(str(n) for n in result.kept_lines)
        noun = "line" if len(result.kept_lines) == 1 else "lines"
        print(f"{path}: {noun} {numbers} left as written; the parser cannot read them", file=sys.stderr)
    if settings.charset == "utf-8-bom":
        bom = _BOM
    elif settings.charset == "utf-8":
        bom = ""
    return bom + formatted


def _run_stdin(options: _Options) -> int:
    path = options.stdin_filepath or Path("stdin.php")
    text = sys.stdin.read()
    try:
        settings = _settings(path, options)
        ignorer = options.ignorer_for(path)
    except SettingsError as error:
        print(f"prettyphp: {error}", file=sys.stderr)
        return 2
    if options.stdin_filepath is not None and not options.no_ignore and ignorer.skip_file(path):
        sys.stdout.write(text)
        return 0
    try:
        formatted = _format_text(text, path, settings)
    except (PHPSyntaxError, FormattingError, SettingsError) as error:
        print(f"{path}: {error}; not formatted", file=sys.stderr)
        return 2
    sys.stdout.write(formatted.lstrip(_BOM))
    return 0


def _run(path: Path, mode: str, options: _Options) -> int:
    try:
        settings = _settings(path, options)
    except SettingsError as error:
        print(f"prettyphp: {error}", file=sys.stderr)
        return 2
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            original = handle.read()
    except (OSError, UnicodeDecodeError) as error:
        print(f"{path}: cannot read: {error}", file=sys.stderr)
        return 2

    try:
        formatted = _format_text(original, path, settings)
    except PHPSyntaxError as error:
        print(f"{path}: {error}; not formatted", file=sys.stderr)
        return 2
    except FormattingError as error:
        print(f"{path}: not formatted: {error}", file=sys.stderr)
        return 2

    if mode == "stdout":
        sys.stdout.write(formatted.lstrip(_BOM))
        return 0
    if formatted == original:
        return 0
    if mode == "write":
        try:
            _replace(path, formatted)
        except OSError as error:
            print(f"{path}: cannot write: {error}", file=sys.stderr)
            return 2
        print(f"formatted {path}")
        return 0
    if mode == "diff":
        sys.stdout.writelines(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                formatted.splitlines(keepends=True),
                fromfile=str(path),
                tofile=str(path),
            )
        )
    else:
        print(f"would format {path}")
    return 1


def _replace(path: Path, text: str) -> None:
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _run_config_cmd(args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="prettyphp config", description="Print effective settings for a path.")
    parser.add_argument("path", nargs="?", default=".", type=Path, help="file or directory to inspect")
    parser.add_argument("--preset", help="override preset")
    parser.add_argument("--config", type=Path, help="explicit config file")
    parser.add_argument("-o", "--option", action="append", metavar="KEY=VALUE", help="override one setting")
    ns = parser.parse_args(args)
    overrides: dict[str, object] = {}
    try:
        for item in ns.option or []:
            key, sep, value = item.partition("=")
            if not sep or not key.strip():
                raise SettingsError(f"--option {item!r}: use KEY=VALUE")
            overrides[key.strip()] = value.strip()
        target = ns.path.resolve()
        probe = target / "probe.php" if target.is_dir() else target
        settings = settings_for(probe, overrides, ns.config, preset=ns.preset)
    except SettingsError as error:
        print(f"prettyphp: {error}", file=sys.stderr)
        return 2
    found = ns.config.resolve() if ns.config is not None else find_config(probe.parent)
    detected_php = php_version_for(probe)
    print(f"# config: {found if found is not None else '(built-in defaults)'}")
    if detected_php is not None:
        print(f"# composer php_version: {detected_php}")
    for f in dataclasses.fields(settings):
        val = getattr(settings, f.name)
        print(f"{f.name} = {_toml_literal(val)}")
    return 0


def _run_init_cmd(args: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="prettyphp init", description="Write a starter .prettyphp.toml file.")
    parser.add_argument("directory", nargs="?", default=".", type=Path, help="target directory (default: .)")
    parser.add_argument("--preset", default="default", help=f"initial preset ({', '.join(PRESETS)})")
    parser.add_argument("--force", action="store_true", help="overwrite an existing .prettyphp.toml")
    ns = parser.parse_args(args)
    try:
        chosen = Settings.from_preset(ns.preset, "command line").preset
    except SettingsError as error:
        print(f"prettyphp: {error}", file=sys.stderr)
        return 2
    target_dir = ns.directory.resolve()
    if not target_dir.is_dir():
        print(f"{ns.directory}: not a directory", file=sys.stderr)
        return 2
    dest = target_dir / ".prettyphp.toml"
    if dest.exists() and not ns.force:
        print(f"{dest}: already exists (pass --force to overwrite)", file=sys.stderr)
        return 2
    starter = (
        "# prettyphp configuration (see DESIGN.md for every setting and preset)\n"
        f'preset = "{chosen}"\n'
        "\n"
        "# max_line_length = 120\n"
        "# brace_style = \"allman\"            # allman | mixed | kr\n"
        "# continuation_keywords = \"blank_line\"  # blank_line | new_line | same_line\n"
        "# trailing_commas = \"remove\"        # remove | add | preserve\n"
        "# blade_templates = false\n"
        "\n"
        "# [[overrides]]\n"
        '# files = ["templates/**/*.phtml"]\n'
        '# brace_style = "mixed"\n'
    )
    dest.write_text(starter, encoding="utf-8")
    print(f"wrote {dest}")
    return 0


def _toml_literal(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_literal(item) for item in value) + "]"
    return repr(value)
