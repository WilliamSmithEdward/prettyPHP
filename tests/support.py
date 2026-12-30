"""Shared test helpers."""

from __future__ import annotations

import difflib

from prettyphp import Settings, format_source


def check(
    source: str,
    expected: str,
    settings: Settings | None = None,
    *,
    php_version: float | None = None,
    is_blade: bool = False,
) -> str:
    """Format ``source``, assert it matches ``expected``, and assert idempotency."""
    actual = format_source(source, settings, php_version=php_version, is_blade=is_blade)
    if actual != expected:
        diff = "".join(
            difflib.unified_diff(
                expected.splitlines(keepends=True),
                actual.splitlines(keepends=True),
                fromfile="expected",
                tofile="actual",
            )
        )
        raise AssertionError(f"output differed:\n{diff}")
    again = format_source(actual, settings, php_version=php_version, is_blade=is_blade)
    assert again == actual, f"not idempotent:\n--- first ---\n{actual}\n--- second ---\n{again}"
    return actual


def stable(
    source: str,
    settings: Settings | None = None,
    *,
    php_version: float | None = None,
    is_blade: bool = False,
) -> str:
    """Format ``source`` and assert a second pass produces identical output."""
    first = format_source(source, settings, php_version=php_version, is_blade=is_blade)
    second = format_source(first, settings, php_version=php_version, is_blade=is_blade)
    assert second == first, f"not idempotent:\n--- first ---\n{first}\n--- second ---\n{second}"
    return first
