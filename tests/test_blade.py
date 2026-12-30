from __future__ import annotations

from prettyphp import Settings

from support import check


def test_blade_skipped_by_default() -> None:
    src = (
        "<div>\n"
        "    @php\n"
        "        $x=array(1,2);\n"
        "    @endphp\n"
        "    {{ $a+$b }}\n"
        "</div>\n"
    )
    check(src, src, Settings(), is_blade=True)


def test_blade_formats_php_blocks_and_echoes() -> None:
    src = (
        "<div>\n"
        "    {{-- $unformatted = array(1,2); --}}\n"
        "    @if($show)\n"
        "        @php\n"
        "            $items=array(1,2,3);\n"
        "            $total = $a+$b;\n"
        "        @endphp\n"
        "        <p>{{ $user->name.$suffix }}</p>\n"
        "        <div>{!! htmlspecialchars( $html ) !!}</div>\n"
        "    @endif\n"
        "</div>\n"
    )
    expected = (
        "<div>\n"
        "    {{-- $unformatted = array(1,2); --}}\n"
        "    @if($show)\n"
        "        @php\n"
        "            $items = [1, 2, 3];\n"
        "            $total = $a + $b;\n"
        "        @endphp\n"
        "        <p>{{ $user->name . $suffix }}</p>\n"
        "        <div>{!! htmlspecialchars($html) !!}</div>\n"
        "    @endif\n"
        "</div>\n"
    )
    check(src, expected, Settings().with_values({"blade_templates": True}), is_blade=True)


def test_blade_preserves_escaped_echo_and_verbatim() -> None:
    src = (
        "<div>\n"
        "    <p>@{{ jsCount + 1 }}</p>\n"
        "    <p>@{!! rawJs !!}</p>\n"
        "    @verbatim\n"
        "        <span>{{ vueExpr + 2 }}</span>\n"
        "        @php $notPhp = array(1,2); @endphp\n"
        "    @endverbatim\n"
        "    <p>{{ $phpVal+$other }}</p>\n"
        "</div>\n"
    )
    expected = (
        "<div>\n"
        "    <p>@{{ jsCount + 1 }}</p>\n"
        "    <p>@{!! rawJs !!}</p>\n"
        "    @verbatim\n"
        "        <span>{{ vueExpr + 2 }}</span>\n"
        "        @php $notPhp = array(1,2); @endphp\n"
        "    @endverbatim\n"
        "    <p>{{ $phpVal + $other }}</p>\n"
        "</div>\n"
    )
    check(src, expected, Settings().with_values({"blade_templates": True}), is_blade=True)
