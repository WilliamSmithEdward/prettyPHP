"""Formatting PHP islands inside mixed PHP/HTML and Laravel Blade templates.

In mixed HTML/PHP files, every byte outside ``<?php ... ?>`` and
``<?= ... ?>`` tags stays byte-for-byte verbatim, while the PHP code inside
those tags (including split alternative control-flow headers such as
``if (...):`` / ``elseif (...):`` / ``foreach (...):``) is formatted with
the configured settings and verified against the whole file's syntax tree.

In Laravel Blade templates (when ``blade_templates = true``), ``@php ...
@endphp`` blocks, ``{{ ... }}`` / ``{!! ... !!}`` expressions, and any
embedded ``<?php ... ?>`` / ``<?= ... ?>`` tags are formatted while all
Blade directives, ``{{-- ... --}}`` comments, and HTML stay verbatim.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from typing import Protocol

from prettyphp.parsing import PHPSyntaxError, parse_tree
from prettyphp.settings import Settings
from prettyphp.syntax import SourceFile, build, detect_eol
from prettyphp.verify import VerificationError, verify


class PhpFormatter(Protocol):
    def __call__(self, source: str, settings: Settings, php_version: float, *, base_indent: str = "") -> str: ...


@dataclass(frozen=True)
class _PhpIsland:
    open_start: int
    open_end: int
    close_start: int
    close_end: int
    open_tag: str
    has_close: bool


def format_mixed_html(
    source: str,
    file: SourceFile,
    settings: Settings,
    php_version: float,
    format_php: PhpFormatter,
) -> str:
    """Format PHP blocks inside a mixed HTML/PHP file while leaving HTML verbatim."""
    data = file.source
    islands = _find_php_islands(file)
    if not islands:
        return source
    eol = _resolve_eol(settings.end_of_line, detect_eol(source))
    # Settings for snippets inside templates: never strip closing ?> or append EOF newline.
    snippet_settings = dataclasses.replace(
        settings,
        closing_tag="preserve",
        insert_final_newline=False,
        end_of_line=_eol_name(eol),
    )

    chunks: list[bytes] = []
    html_parts_before: list[bytes] = []
    cursor = 0
    for island in islands:
        html_before = data[cursor : island.open_start]
        chunks.append(html_before)
        html_parts_before.append(html_before)
        formatted_island = _format_island(data, island, snippet_settings, php_version, format_php, eol)
        chunks.append(formatted_island.encode("utf-8"))
        cursor = island.close_end
    html_tail = data[cursor:]
    chunks.append(html_tail)
    html_parts_before.append(html_tail)

    result = b"".join(chunks).decode("utf-8")
    if result == source:
        return result
    # Whole-file verification: reparse and verify canonical AST + comments + verbatim HTML.
    try:
        after_file = build(result)
    except PHPSyntaxError as error:
        raise VerificationError(f"formatted mixed HTML/PHP does not parse ({error})") from None
    verify(file, after_file, snippet_settings)
    # Confirm every non-PHP HTML span stayed byte-for-byte identical.
    after_islands = _find_php_islands(after_file)
    if len(after_islands) != len(islands):
        raise VerificationError("number of PHP islands changed in mixed HTML/PHP file")
    after_data = after_file.source
    after_html: list[bytes] = []
    ac = 0
    for isl in after_islands:
        after_html.append(after_data[ac : isl.open_start])
        ac = isl.close_end
    after_html.append(after_data[ac:])
    if after_html != html_parts_before:
        raise VerificationError("HTML text outside PHP tags changed")
    return result


def _find_php_islands(file: SourceFile) -> list[_PhpIsland]:
    islands: list[_PhpIsland] = []
    open_tok = None
    for tok in file.tokens:
        if tok.type == "php_tag":
            open_tok = tok
        elif tok.type == "php_end_tag" and open_tok is not None:
            islands.append(
                _PhpIsland(
                    open_start=open_tok.start,
                    open_end=open_tok.end,
                    close_start=tok.start,
                    close_end=tok.end,
                    open_tag=(open_tok.text or "<?php").strip(),
                    has_close=True,
                )
            )
            open_tok = None
    if open_tok is not None:
        islands.append(
            _PhpIsland(
                open_start=open_tok.start,
                open_end=open_tok.end,
                close_start=len(file.source),
                close_end=len(file.source),
                open_tag=(open_tok.text or "<?php").strip(),
                has_close=False,
            )
        )
    return islands


def _format_island(
    data: bytes,
    island: _PhpIsland,
    settings: Settings,
    php_version: float,
    format_php: PhpFormatter,
    eol: str,
) -> str:
    raw_full = data[island.open_start : island.close_end].decode("utf-8")
    inner = data[island.open_end : island.close_start].decode("utf-8")
    if not inner.strip():
        return raw_full

    base_indent = _line_indent(data, island.open_start)
    if island.open_tag == "<?=":
        return _format_short_echo(inner, island.has_close, settings, php_version, format_php, raw_full, base_indent, eol)

    # Complete standalone PHP block?
    candidate = f"<?php\n{inner}"
    if not parse_tree(candidate).root_node.has_error:
        return _format_complete_block(
            island, inner, settings, php_version, format_php, raw_full, base_indent, eol
        )

    # Partial/split control-flow island (e.g. `if ($ok):`, `elseif ($b):`, `else:`, `endif;`, `if ($ok) {`, `} else {`).
    is_single = "\n" not in inner and "\r" not in inner
    formatted_partial = _format_partial_island(
        inner, settings, php_version, format_php, base_indent="" if is_single else base_indent
    )
    if formatted_partial is None:
        return raw_full
    if is_single and "\n" not in formatted_partial and "\r" not in formatted_partial:
        close_part = " ?>" if island.has_close else ""
        return f"{island.open_tag} {formatted_partial.strip()}{close_part}"
    if is_single and base_indent:
        reformatted = _format_partial_island(inner, settings, php_version, format_php, base_indent=base_indent)
        if reformatted is not None:
            formatted_partial = reformatted
    close_part = f"{eol}{base_indent}?>" if island.has_close else ""
    return f"{island.open_tag}{eol}{formatted_partial}{close_part}"


def _format_short_echo(
    inner: str,
    has_close: bool,
    settings: Settings,
    php_version: float,
    format_php: PhpFormatter,
    raw_full: str,
    base_indent: str,
    eol: str,
) -> str:
    stripped = inner.strip()
    has_semi = stripped.endswith(";")
    # Format as a PHP statement inside a synthetic `<?php ...` snippet.
    probe = f"<?php {stripped}" if has_semi else f"<?php {stripped};"
    if parse_tree(probe).root_node.has_error:
        return raw_full
    try:
        formatted = format_php(probe, settings, php_version)
    except (PHPSyntaxError, VerificationError):
        return raw_full
    body = _strip_php_header(formatted).strip()
    if not has_semi and body.endswith(";"):
        body = body[:-1].rstrip()
    if "\n" not in body and "\r" not in body:
        close_part = " ?>" if has_close else ""
        return f"<?= {body}{close_part}"
    try:
        formatted_ind = format_php(probe, settings, php_version, base_indent=base_indent)
    except (PHPSyntaxError, VerificationError):
        return raw_full
    body_ind = _strip_php_header_keep_indent(formatted_ind)
    if not has_semi and body_ind.rstrip().endswith(";"):
        body_ind = body_ind.rstrip()[:-1].rstrip()
    close_part = f"{eol}{base_indent}?>" if has_close else ""
    return f"<?={eol}{body_ind}{close_part}"


def _format_complete_block(
    island: _PhpIsland,
    inner: str,
    settings: Settings,
    php_version: float,
    format_php: PhpFormatter,
    raw_full: str,
    base_indent: str,
    eol: str,
) -> str:
    is_single_line = island.has_close and "\n" not in inner and "\r" not in inner
    probe = f"<?php\n{inner}"
    if is_single_line:
        try:
            formatted = format_php(probe, settings, php_version)
        except (PHPSyntaxError, VerificationError):
            return raw_full
        body = _strip_php_header(formatted).strip("\r\n")
        if "\n" not in body and "\r" not in body:
            return f"{island.open_tag} {body.strip()} ?>"
    try:
        formatted = format_php(probe, settings, php_version, base_indent=base_indent)
    except (PHPSyntaxError, VerificationError):
        return raw_full
    body = _strip_php_header_keep_indent(formatted)
    if not body.strip():
        return raw_full
    if island.has_close:
        return f"{island.open_tag}{eol}{body}{eol}{base_indent}?>"
    return f"{island.open_tag}{eol}{body}"


_ALT_OPENERS: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"^if\b", re.IGNORECASE), "", "\nendif;"),
    (re.compile(r"^foreach\b", re.IGNORECASE), "", "\nendforeach;"),
    (re.compile(r"^for\b", re.IGNORECASE), "", "\nendfor;"),
    (re.compile(r"^while\b", re.IGNORECASE), "", "\nendwhile;"),
    (re.compile(r"^switch\b", re.IGNORECASE), "", "\nendswitch;"),
    (re.compile(r"^declare\b", re.IGNORECASE), "", "\nenddeclare;"),
)

_ALT_CLOSERS = frozenset({"endif", "endforeach", "endfor", "endwhile", "endswitch", "enddeclare"})


def _format_partial_island(
    inner: str,
    settings: Settings,
    php_version: float,
    format_php: PhpFormatter,
    *,
    base_indent: str = "",
) -> str | None:
    text = inner.strip()
    if not text:
        return None
    # Standalone closing keywords: `endif;`, `endforeach;`, `endforeach`, `}`
    bare = text[:-1].rstrip() if text.endswith(";") else text
    if bare.lower() in _ALT_CLOSERS:
        kw = bare.lower() if settings.keyword_case == "lower" else bare
        return base_indent + kw + (";" if text.endswith(";") else "")
    if text == "}":
        return base_indent + "}"

    # Alternative colon syntax openers: `if ($x):`, `while (have_posts()): the_post();`, etc.
    if ":" in text and not text.endswith("{"):
        for pattern, prefix, suffix in _ALT_OPENERS:
            if pattern.match(text):
                stub = f"<?php\n{prefix}{text}{suffix}\n"
                if not parse_tree(stub).root_node.has_error:
                    try:
                        out = _strip_php_header_keep_indent(
                            format_php(stub, settings, php_version, base_indent=base_indent)
                        )
                    except (PHPSyntaxError, VerificationError):
                        return None
                    lines = out.splitlines()
                    if lines and lines[-1].strip().lower().startswith("end"):
                        body_lines = lines[:-1]
                        if (
                            "\n" not in inner
                            and "\r" not in inner
                            and not text.endswith(":")
                            and len(body_lines) == 2
                            and body_lines[0].rstrip().endswith(":")
                        ):
                            return f"{body_lines[0].strip()} {body_lines[1].strip()}"
                        return "\n".join(body_lines)
        # `elseif ($x):` or `else:`
        if text.endswith(":") and re.match(r"^(?:elseif|else)\b", text, re.IGNORECASE):
            stub = f"<?php\nif (1):\n{text}\nendif;\n"
            if not parse_tree(stub).root_node.has_error:
                try:
                    out = _strip_php_header_keep_indent(
                        format_php(stub, settings, php_version, base_indent=base_indent)
                    )
                except (PHPSyntaxError, VerificationError):
                    return None
                lines = out.splitlines()
                if len(lines) >= 3 and lines[0].strip().startswith("if") and lines[-1].strip().lower().startswith("end"):
                    return "\n".join(lines[1:-1])
        # `case ...:` or `default:`
        if text.endswith(":") and re.match(r"^(?:case|default)\b", text, re.IGNORECASE):
            stub = f"<?php\nswitch (1) {{\n{text}\n}}\n"
            if not parse_tree(stub).root_node.has_error:
                try:
                    out = _strip_php_header(format_php(stub, settings, php_version)).strip()
                except (PHPSyntaxError, VerificationError):
                    return None
                lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
                if len(lines) >= 3:
                    for ln in lines[1:-1]:
                        if re.match(r"^(?:case|default)\b", ln, re.IGNORECASE):
                            return base_indent + ln

    # Brace-based template splits: `if ($x) {`, `} else {`, `} elseif ($x) {`
    kr_settings = dataclasses.replace(settings, brace_style="kr", continuation_keywords="same_line")
    if text.endswith("{") and not text.startswith("}"):
        stub = f"<?php\n{text}\n}}\n"
        if not parse_tree(stub).root_node.has_error:
            try:
                out = _strip_php_header_keep_indent(
                    format_php(stub, kr_settings, php_version, base_indent=base_indent)
                )
            except (PHPSyntaxError, VerificationError):
                return None
            if out.rstrip().endswith("{ }"):
                return out.rstrip()[:-2].rstrip()
            lines = out.splitlines()
            if len(lines) >= 2 and lines[-1].strip() == "}":
                return "\n".join(lines[:-1])
    if text.startswith("}") and text.endswith("{"):
        inner_kw = text[1:].strip()
        if re.match(r"^(?:else|elseif)\b", inner_kw, re.IGNORECASE):
            stub = f"<?php\nif (1) {{\n    $_p = 1;\n{text}\n    $_p = 2;\n}}\n"
            if not parse_tree(stub).root_node.has_error:
                try:
                    out = _strip_php_header(format_php(stub, kr_settings, php_version)).strip()
                except (PHPSyntaxError, VerificationError):
                    return None
                for ln in out.splitlines():
                    s = ln.strip()
                    if s.startswith("}") and s.endswith("{"):
                        return base_indent + s
    return None


# XML processing instructions (`<?xml ... ?>`) --------------------------------

_XML_PI_RE = re.compile(r"<\?xml(?=\s|\?>).*?\?>", re.DOTALL | re.IGNORECASE)


def mask_xml_pis(source: str) -> tuple[str, dict[str, str]]:
    """Mask ``<?xml ... ?>`` instructions outside PHP code so tree-sitter-php parses XML+PHP templates."""
    saved: dict[str, str] = {}

    def _replace(match: re.Match[str]) -> str:
        raw = match.group(0)
        key = f"<!--__PRETTYPHP_XML_PI_{len(saved)}__-->"
        saved[key] = raw
        return key

    masked = _XML_PI_RE.sub(_replace, source)
    return masked, saved


def restore_xml_pis(text: str, saved: dict[str, str]) -> str:
    for key, raw in saved.items():
        text = text.replace(key, raw, 1)
    return text


# Laravel Blade templates ----------------------------------------------------

_BLADE_TOKEN_RE = re.compile(
    r"\{\{--.*?--\}\}"  # Blade comment (verbatim)
    r"|@verbatim\b.*?@endverbatim"  # Blade @verbatim block (verbatim)
    r"|@php(?=[ \t]*\r?\n|[ \t]+(?!\())(.*?)@endphp"  # @php ... @endphp block
    r"|<\?(?:php|=)\b.*?(?:\?>|\Z)"  # embedded <?php ... ?> or <?= ... ?>
    r"|(?<!@)\{\{\s*(?!-)"  # start of {{ expr }} (not @{{ escaped JS)
    r"|(?<!@)\{!!\s*",  # start of {!! expr !!} (not @{!!)
    re.DOTALL,
)


def format_blade(
    source: str,
    settings: Settings,
    php_version: float,
    format_php: PhpFormatter,
) -> str:
    """Format PHP blocks and echo expressions inside a Laravel Blade template."""
    eol = _resolve_eol(settings.end_of_line, detect_eol(source))
    snippet_settings = dataclasses.replace(
        settings,
        closing_tag="preserve",
        insert_final_newline=False,
        end_of_line=_eol_name(eol),
    )
    out: list[str] = []
    pos = 0
    length = len(source)

    while pos < length:
        match = _BLADE_TOKEN_RE.search(source, pos)
        if match is None:
            out.append(source[pos:])
            break
        start, end = match.span()
        out.append(source[pos:start])
        token_text = match.group(0)

        if token_text.startswith("{{--") or token_text.startswith("@verbatim"):
            out.append(token_text)
            pos = end
        elif token_text.startswith("@php"):
            inner = match.group(1)
            formatted = _format_blade_php_block(source, start, inner, snippet_settings, php_version, format_php, eol)
            out.append(formatted if formatted is not None else token_text)
            pos = end
        elif token_text.startswith("<?"):
            try:
                file_obj = build(token_text)
                formatted_tag = format_mixed_html(token_text, file_obj, snippet_settings, php_version, format_php)
                out.append(formatted_tag)
            except (PHPSyntaxError, VerificationError):
                out.append(token_text)
            pos = end
        elif token_text.startswith("{{") or token_text.startswith("{!!"):
            open_delim = "{{" if token_text.startswith("{{") else "{!!"
            close_delim = "}}" if open_delim == "{{" else "!!}"
            close_idx = _find_blade_close(source, start + len(open_delim), close_delim)
            if close_idx < 0:
                out.append(token_text)
                pos = end
                continue
            raw_expr = source[start + len(open_delim) : close_idx]
            full_raw = source[start : close_idx + len(close_delim)]
            formatted_expr = _format_blade_echo(
                raw_expr, open_delim, close_delim, snippet_settings, php_version, format_php
            )
            out.append(formatted_expr if formatted_expr is not None else full_raw)
            pos = close_idx + len(close_delim)
        else:  # pragma: no cover
            out.append(token_text)
            pos = end

    return "".join(out)


def _format_blade_php_block(
    source: str,
    start: int,
    inner: str,
    settings: Settings,
    php_version: float,
    format_php: PhpFormatter,
    eol: str,
) -> str | None:
    if not inner.strip():
        return None
    probe = f"<?php\n{inner}"
    if parse_tree(probe).root_node.has_error:
        return None
    line_start = source.rfind("\n", 0, start) + 1
    base_indent = source[line_start:start]
    if base_indent.strip():
        base_indent = ""
    inner_indent = base_indent + settings.indent_unit
    try:
        formatted = format_php(probe, settings, php_version, base_indent=inner_indent)
    except (PHPSyntaxError, VerificationError):
        return None
    body = _strip_php_header_keep_indent(formatted)
    if not body.strip():
        return None
    return f"@php{eol}{body}{eol}{base_indent}@endphp"


def _format_blade_echo(
    raw_expr: str,
    open_delim: str,
    close_delim: str,
    settings: Settings,
    php_version: float,
    format_php: PhpFormatter,
) -> str | None:
    stripped = raw_expr.strip()
    if not stripped:
        return None
    probe = f"<?php {stripped};"
    if parse_tree(probe).root_node.has_error:
        return None
    try:
        formatted = format_php(probe, settings, php_version)
    except (PHPSyntaxError, VerificationError):
        return None
    body = _strip_php_header(formatted).strip()
    if body.endswith(";"):
        body = body[:-1].rstrip()
    if "\n" in body or "\r" in body:
        return None
    return f"{open_delim} {body} {close_delim}"


def _find_blade_close(source: str, pos: int, close_delim: str) -> int:
    """Find matching ``}}`` or ``!!}`` outside single/double-quoted PHP strings."""
    quote: str | None = None
    i = pos
    n = len(source)
    while i < n:
        ch = source[i]
        if quote is not None:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if source.startswith(close_delim, i):
            return i
        i += 1
    return -1


# Utilities ------------------------------------------------------------------


def _strip_php_header(formatted: str) -> str:
    if formatted.startswith("<?php"):
        return formatted[5:].lstrip(" \t\r\n")
    return formatted


def _strip_php_header_keep_indent(formatted: str) -> str:
    if formatted.startswith("<?php"):
        rest = formatted[5:]
        while rest.startswith(("\r\n", "\n", "\r")):
            rest = rest[2:] if rest.startswith("\r\n") else rest[1:]
        return rest.rstrip("\r\n")
    return formatted.rstrip("\r\n")


def _line_indent(data: bytes, byte_offset: int) -> str:
    line_start = data.rfind(b"\n", 0, byte_offset) + 1
    prefix = data[line_start:byte_offset].decode("utf-8", errors="replace")
    return prefix if not prefix.strip() else ""


def _resolve_eol(setting: str, detected: str) -> str:
    if setting == "lf":
        return "\n"
    if setting == "crlf":
        return "\r\n"
    if setting == "cr":
        return "\r"
    return detected


def _eol_name(eol: str) -> str:
    if eol == "\r\n":
        return "crlf"
    if eol == "\r":
        return "cr"
    return "lf"
