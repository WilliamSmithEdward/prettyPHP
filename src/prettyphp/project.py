"""Reading PHP version and autoload targets from composer.json."""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path

_VERSION_RE = re.compile(r"(?<![\d.])(\d+)(?:\.(\d+)(?:\.\d+)?|\.\*)?(?!\.\d)")


@cache
def find_composer_json(directory: Path) -> Path | None:
    """Nearest ``composer.json`` at or above ``directory``."""
    for folder in (directory, *directory.parents):
        candidate = folder / "composer.json"
        if candidate.is_file():
            return candidate
    return None


@cache
def _read_json(path: Path) -> dict[str, object] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


@cache
def _resolve_dir(directory: Path) -> Path:
    return directory.resolve()


def php_version_for(path: Path) -> float | None:
    """Minimum PHP version declared in the nearest ``composer.json``, or None."""
    directory = _resolve_dir(path) if path.is_dir() else _resolve_dir(path.parent)
    composer = find_composer_json(directory)
    if composer is None:
        return None
    data = _read_json(composer)
    if data is None:
        return None
    # config.platform.php pins the target deployment PHP version explicitly.
    config = data.get("config")
    if isinstance(config, dict):
        platform = config.get("platform")
        if isinstance(platform, dict) and isinstance(platform.get("php"), str):
            parsed = parse_php_constraint(platform["php"])
            if parsed is not None:
                return parsed
    require = data.get("require")
    if isinstance(require, dict) and isinstance(require.get("php"), str):
        return parse_php_constraint(require["php"])
    return None


def parse_php_constraint(constraint: str) -> float | None:
    """Extract the lowest major.minor PHP version mentioned in a Composer constraint.

    Examples: ``^8.1`` -> 8.1, ``>=7.4 || ^8.0`` -> 7.4, ``~8.2.0`` -> 8.2.
    Upper-only bounds like ``<9.0`` are ignored when a lower bound is present.
    """
    branches = re.split(r"\|\|", constraint)
    minimums: list[float] = []
    for branch in branches:
        branch = branch.strip()
        if not branch:
            continue
        found: list[float] = []
        for match in _VERSION_RE.finditer(branch):
            prefix = branch[: match.start()].rstrip()
            if prefix.endswith("<") or prefix.endswith("<=") or prefix.endswith("!="):
                continue
            major = int(match.group(1))
            minor = int(match.group(2)) if match.group(2) is not None else 0
            if 5 <= major <= 20:
                found.append(float(f"{major}.{minor}"))
        if found:
            minimums.append(min(found))
    return min(minimums) if minimums else None


def composer_targets(composer_path: Path) -> list[Path]:
    """Return existing directories and files named by ``composer.json`` autoload sections."""
    resolved = composer_path.resolve()
    data = _read_json(resolved)
    if data is None:
        return []
    root = resolved.parent
    paths: list[Path] = []
    seen: set[Path] = set()

    def add(raw: object) -> None:
        if isinstance(raw, str):
            candidate = (root / raw).resolve()
            if candidate.exists() and candidate not in seen:
                seen.add(candidate)
                paths.append(candidate)
        elif isinstance(raw, list):
            for item in raw:
                add(item)

    for section_name in ("autoload", "autoload-dev"):
        section = data.get(section_name)
        if not isinstance(section, dict):
            continue
        for key in ("psr-4", "psr-0"):
            mapping = section.get(key)
            if isinstance(mapping, dict):
                for target in mapping.values():
                    add(target)
        for key in ("classmap", "files"):
            add(section.get(key))
    return paths


def clear_caches() -> None:
    _resolve_dir.cache_clear()
    find_composer_json.cache_clear()
    _read_json.cache_clear()
