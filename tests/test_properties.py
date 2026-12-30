from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from prettyphp import PRESETS, Settings, format_source

_VAR = st.sampled_from(["$a", "$b", "$c", "$count", "$order"])
_LIT = st.sampled_from(["0", "1", "42", "'ok'", '"plain"', "true", "false", "null"])
_OP = st.sampled_from(["+", "-", "*", ".", "===", "!==", "&&", "||", "??"])


@st.composite
def _php_expr(draw: st.DrawFn) -> str:
    kind = draw(st.integers(0, 7))
    if kind == 0:
        return draw(_VAR)
    if kind == 1:
        return draw(_LIT)
    if kind == 2:
        left = draw(st.one_of(_VAR, _LIT))
        op = draw(_OP)
        right = draw(st.one_of(_VAR, _LIT))
        expr = f"{left} {op} {right}"
        return f"(({expr}))" if draw(st.booleans()) else expr
    if kind == 3:
        items = draw(st.lists(st.one_of(_VAR, _LIT), min_size=0, max_size=4))
        trailing = "," if items and draw(st.booleans()) else ""
        arr = ", ".join(items) + trailing
        return f"array({arr})" if draw(st.booleans()) else f"[{arr}]"
    if kind == 4:
        k = draw(st.sampled_from(["'a'", "'key'", "'longer'"]))
        v = draw(st.one_of(_VAR, _LIT))
        return f"[{k} => {v}]"
    if kind == 5:
        v = draw(_VAR)
        return f"({v}) === {draw(_LIT)}"
    if kind == 6:
        return f"match ({draw(_VAR)}) {{ 1 => {draw(_LIT)}, default => {draw(_LIT)}, }}"
    return f"{draw(_VAR)} |> trim(...)"


@st.composite
def _php_stmt(draw: st.DrawFn) -> str:
    kind = draw(st.integers(0, 5))
    if kind == 0:
        return f"{draw(_VAR)} = {draw(_php_expr())};"
    if kind == 1:
        cond = f"{draw(_VAR)} === {draw(_LIT)}"
        body = f"{draw(_VAR)} = {draw(_LIT)};"
        if draw(st.booleans()):
            return f"if ({cond}) {{ {body} }} else if ({draw(_VAR)}) {{ return; }} else {{ {body} }}"
        return f"if ({cond}) {body}"
    if kind == 2:
        return f"return {draw(_php_expr())};"
    if kind == 3:
        prefix = "#" if draw(st.booleans()) else "//"
        return f"{prefix} {draw(st.sampled_from(['note', 'check value', 'step one']))}\n{draw(_VAR)} = {draw(_LIT)};"
    if kind == 4:
        return f"exit({draw(_LIT)});" if draw(st.booleans()) else "exit();"
    return f"[{draw(_VAR)}, , {draw(_VAR)}] = $arr;"


@settings(max_examples=120, deadline=None)
@given(
    preset=st.sampled_from(PRESETS),
    parens=st.sampled_from(["preserve", "remove_obvious", "remove_redundant"]),
    yoda=st.sampled_from(["preserve", "always", "never"]),
    braces=st.sampled_from(["preserve", "always", "single_line_only"]),
    stmts=st.lists(_php_stmt(), min_size=1, max_size=5),
)
def test_generated_php_safe_and_idempotent(
    preset: str,
    parens: str,
    yoda: str,
    braces: str,
    stmts: list[str],
) -> None:
    source = "<?php\n" + "\n".join(stmts) + "\n"
    cfg = Settings.from_preset(preset).with_values(
        {"parentheses": parens, "yoda_conditions": yoda, "braces": braces}
    )
    first = format_source(source, cfg)
    second = format_source(first, cfg)
    assert second == first
