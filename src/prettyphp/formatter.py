"""The formatting pipeline: parse, rewrite, print, and verify.

``format_source`` refuses input that does not parse (``PHPSyntaxError``) and
raises ``FormattingError`` rather than return output that the verifier finds
different in meaning from the input. Formatting runs in a worker thread with
a large stack so deeply nested files fail cleanly instead of crashing.
"""

from __future__ import annotations

import dataclasses
import sys
import threading
from collections.abc import Callable
from typing import TypeVar

from prettyphp.isolate import isolate, restore
from prettyphp.parsing import PHPSyntaxError, parse, parse_tree
from prettyphp.printer import print_file
from prettyphp.rewrites import is_placeholder_comment, rewrite
from prettyphp.settings import Settings
from prettyphp.syntax import SourceFile, build, build_for_verify, is_mixed_html
from prettyphp.templates import format_blade, format_mixed_html, mask_xml_pis, restore_xml_pis
from prettyphp.verify import VerificationError, snapshot, verify_snapshot

LATEST = 99.0
_STACK_SIZE = 255 * 1024 * 1024
_RECURSION_LIMIT = 50_000
_lock = threading.Lock()

T = TypeVar("T")


class FormattingError(Exception):
    """The formatter could not produce verified output."""


def php_version_of(settings: Settings, detected: float | None = None) -> float:
    if settings.php_version == "auto":
        return detected if detected is not None else LATEST
    if settings.php_version == "latest":
        return LATEST
    return float(settings.php_version)


@dataclasses.dataclass(frozen=True)
class FormatResult:
    text: str
    kept_lines: tuple[int, ...] = ()


def format_source(
    source: str,
    settings: Settings | None = None,
    *,
    php_version: float | None = None,
    is_blade: bool = False,
) -> str:
    """Return ``source`` formatted according to ``settings``."""
    return format_details(source, settings, php_version=php_version, is_blade=is_blade).text


def format_details(
    source: str,
    settings: Settings | None = None,
    *,
    php_version: float | None = None,
    is_blade: bool = False,
) -> FormatResult:
    """Like ``format_source``, also reporting any lines kept verbatim under ``format_around``."""
    chosen = settings or Settings()
    version = php_version_of(chosen, php_version)
    return _run_with_big_stack(lambda: _format(source, chosen, version, is_blade=is_blade))


def _format(source: str, settings: Settings, php_version: float, *, is_blade: bool) -> FormatResult:
    if is_blade:
        if not settings.blade_templates:
            return FormatResult(source)
        try:
            return FormatResult(format_blade(source, settings, php_version, _format_parsed))
        except VerificationError as error:
            raise FormattingError(str(error)) from None

    # Preserve raw/binary payloads after top-level `__halt_compiler();` verbatim.
    halt_split = _split_halt_compiler(source)
    if halt_split is not None:
        head, tail = halt_split
        head_settings = dataclasses.replace(settings, closing_tag="preserve", insert_final_newline=False)
        formatted_head = _format_parsed(head, head_settings, php_version)
        return FormatResult(formatted_head + tail)

    try:
        file = build(source)
    except PHPSyntaxError as error:
        # Handle XML+PHP templates whose `<?xml ... ?>` header was parsed as a short open tag.
        if "<?xml" in source.lower():
            masked, saved = mask_xml_pis(source)
            if saved:
                try:
                    xml_file = build(masked)
                except PHPSyntaxError:
                    pass
                else:
                    if settings.mixed_html == "skip_file":
                        return FormatResult(source)
                    try:
                        formatted_masked = format_mixed_html(masked, xml_file, settings, php_version, _format_parsed)
                    except VerificationError as verror:
                        raise FormattingError(str(verror)) from None
                    return FormatResult(restore_xml_pis(formatted_masked, saved))
        if settings.syntax_errors == "format_around":
            around = _format_around(source, settings, php_version)
            if around is not None:
                return around
        raise error from None

    if is_mixed_html(file):
        if settings.mixed_html == "skip_file":
            return FormatResult(source)
        try:
            return FormatResult(format_mixed_html(source, file, settings, php_version, _format_parsed))
        except VerificationError as error:
            raise FormattingError(str(error)) from None

    return FormatResult(_format_parsed(source, settings, php_version, file=file))


def _split_halt_compiler(source: str) -> tuple[str, str] | None:
    """If ``source`` has a clean ``__halt_compiler();`` with trailing payload, split after ``;``."""
    if "__halt_compiler" not in source.lower():
        return None
    tree = parse_tree(source)
    data = source.encode("utf-8")
    for child in tree.root_node.children:
        if child.is_error or child.is_missing or child.has_error:
            return None
        if child.type == "expression_statement" and child.child_count == 2:
            call, semi = child.children
            if call.type == "function_call_expression" and semi.type == ";":
                fn = call.child_by_field_name("function")
                if fn is not None and (data[fn.start_byte : fn.end_byte]).decode("utf-8", errors="replace").lower() == "__halt_compiler":
                    tail = data[child.end_byte :].decode("utf-8")
                    if tail.strip():
                        return data[: child.end_byte].decode("utf-8"), tail
                    return None
    return None


def _format_parsed(
    source: str,
    settings: Settings,
    php_version: float,
    *,
    base_indent: str = "",
    file: SourceFile | None = None,
) -> str:
    parsed = build(source) if file is None else file
    expected_tree, expected_comments = snapshot(parsed, settings)
    rewrite(parsed, settings, php_version)
    text = print_file(parsed, settings, php_version, base_indent=base_indent)
    if text == source:
        return text
    try:
        result = build_for_verify(text)
    except PHPSyntaxError as error:
        raise FormattingError(f"the formatted code does not parse ({error})") from None
    try:
        verify_snapshot(expected_tree, expected_comments, result, settings)
    except VerificationError as error:
        raise FormattingError(str(error)) from None
    return text


def _format_around(source: str, settings: Settings, php_version: float) -> FormatResult | None:
    masked = isolate(source)
    if masked is None:
        return None
    # Do not restructure namespace braces around hidden lines.
    safe_settings = dataclasses.replace(settings, namespace_style="preserve")
    masked_file = build(masked.text)
    if is_mixed_html(masked_file):
        if settings.mixed_html == "skip_file":
            return None
        try:
            formatted = format_mixed_html(masked.text, masked_file, safe_settings, php_version, _format_parsed)
        except VerificationError as error:
            raise FormattingError(str(error)) from None
    else:
        formatted = _format_parsed(masked.text, safe_settings, php_version, file=masked_file)
    if _placements(masked.text) != _placements(formatted):
        raise FormattingError("a line the parser cannot read would move")
    return FormatResult(restore(formatted, masked.hidden), masked.hidden_rows)


def _placements(text: str) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    previous = ""
    pending: list[str] = []
    stack = [parse(text).root_node]
    leaves = []
    while stack:
        node = stack.pop()
        if node.child_count == 0 or node.type == "comment":
            leaves.append(node)
        else:
            stack.extend(reversed(node.children))
    for leaf in leaves:
        content = (leaf.text or b"").decode("utf-8").rstrip("\r\n")
        if leaf.type == "comment":
            if is_placeholder_comment(content):
                pending.append(content)
            continue
        for placeholder in pending:
            out.append((placeholder, previous, content))
        pending = []
        previous = content
    out.extend((placeholder, previous, "") for placeholder in pending)
    return out


def _run_with_big_stack(work: Callable[[], T]) -> T:
    try:
        return work()
    except RecursionError:
        pass
    result: list[T] = []
    failure: list[BaseException] = []

    def target() -> None:
        try:
            result.append(work())
        except RecursionError:
            failure.append(FormattingError("the file is nested too deeply to format"))
        except BaseException as error:  # noqa: BLE001
            failure.append(error)

    with _lock:
        old_limit = sys.getrecursionlimit()
        old_size = threading.stack_size()
        try:
            threading.stack_size(_STACK_SIZE)
            sys.setrecursionlimit(max(old_limit, _RECURSION_LIMIT))
            worker = threading.Thread(target=target, name="prettyphp-format")
            worker.start()
            worker.join()
        finally:
            threading.stack_size(old_size)
            sys.setrecursionlimit(old_limit)
    if failure:
        raise failure[0]
    return result[0]
