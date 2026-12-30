from __future__ import annotations

import pytest

from prettyphp.parsing import PHPSyntaxError, parse
from prettyphp.syntax import build, is_mixed_html


def test_parse_valid_php() -> None:
    tree = parse("<?php\n$x = 1;\n")
    assert not tree.root_node.has_error


def test_parse_invalid_php_reports_location() -> None:
    with pytest.raises(PHPSyntaxError) as exc_info:
        parse("<?php\nfunction foo( {\n")
    assert exc_info.value.line >= 1
    assert exc_info.value.column >= 1


def test_mixed_html_detection() -> None:
    assert not is_mixed_html(build("<?php\n$x = 1;\n"))
    assert not is_mixed_html(build("<?php\n$x = 1;\n?>\n"))
    assert not is_mixed_html(build("#!/usr/bin/env php\n<?php\necho 1;\n"))
    assert is_mixed_html(build("<div><?= $x ?></div>\n"))
    assert is_mixed_html(build("<?php if ($ok): ?><p>hi</p><?php endif; ?>\n"))
