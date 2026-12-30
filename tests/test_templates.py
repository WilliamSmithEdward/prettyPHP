from __future__ import annotations

from prettyphp import Settings

from support import check


def test_mixed_html_alternative_syntax() -> None:
    src = (
        '<div class="box">\n'
        '  <?php IF ($a&&$b): ?>\n'
        '    <p><?= htmlspecialchars( $name , ENT_QUOTES ) ?></p>\n'
        '  <?php ELSEIF ($c): ?>\n'
        '    <span>alt</span>\n'
        '  <?php ELSE: ?>\n'
        '    <span>none</span>\n'
        '  <?php ENDIF; ?>\n'
        '</div>\n'
    )
    expected = (
        '<div class="box">\n'
        '  <?php if ($a && $b): ?>\n'
        '    <p><?= htmlspecialchars($name, ENT_QUOTES) ?></p>\n'
        '  <?php elseif ($c): ?>\n'
        '    <span>alt</span>\n'
        '  <?php else: ?>\n'
        '    <span>none</span>\n'
        '  <?php endif; ?>\n'
        '</div>\n'
    )
    check(src, expected)


def test_mixed_html_wordpress_preset() -> None:
    src = (
        "<article>\n"
        "  <?php if ($show&&$ready): ?>\n"
        "    <h1><?= esc_html($title) ?></h1>\n"
        "  <?php endif; ?>\n"
        "</article>\n"
    )
    expected = (
        "<article>\n"
        "  <?php if ( $show && $ready ): ?>\n"
        "    <h1><?= esc_html( $title ) ?></h1>\n"
        "  <?php endif; ?>\n"
        "</article>\n"
    )
    check(src, expected, Settings.from_preset("wordpress"))


def test_mixed_html_complete_header_block() -> None:
    src = (
        "<?php\n"
        "$items=array(1,2,3);\n"
        "$title = 'Shop';\n"
        "?>\n"
        "<h1><?= $title ?></h1>\n"
    )
    expected = (
        "<?php\n"
        "$items = [1, 2, 3];\n"
        "$title = 'Shop';\n"
        "?>\n"
        "<h1><?= $title ?></h1>\n"
    )
    check(src, expected)


def test_mixed_html_skip_file_option() -> None:
    src = "<div><?=  $a+$b  ?></div>\n"
    check(src, src, Settings().with_values({"mixed_html": "skip_file"}))


def test_xml_declaration_and_short_open_tag() -> None:
    xml_src = '<?xml version="1.0" encoding="UTF-8"?>\n<feed><title><?= htmlspecialchars( $title ) ?></title></feed>\n'
    xml_expected = '<?xml version="1.0" encoding="UTF-8"?>\n<feed><title><?= htmlspecialchars($title) ?></title></feed>\n'
    check(xml_src, xml_expected)

    short_src = "<div><? echo $a+$b; ?></div>\n"
    check(short_src, "<div><? echo $a + $b; ?></div>\n")
