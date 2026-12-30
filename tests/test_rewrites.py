from __future__ import annotations

from prettyphp import Settings

from support import check


def test_closing_tag_remove_and_preserve() -> None:
    src = "<?php\n\n$x = 1;\n?>\n"
    check(src, "<?php\n\n$x = 1;\n")
    check(src, "<?php\n\n$x = 1;\n?>\n", Settings().with_values({"closing_tag": "preserve"}))


def test_array_syntax_short_long_preserve() -> None:
    src = "<?php\n\n$a = array(1, 2);\n$b = [3, 4];\n"
    check(src, "<?php\n\n$a = [1, 2];\n$b = [3, 4];\n")
    check(
        src,
        "<?php\n\n$a = array(1, 2);\n$b = array(3, 4);\n",
        Settings().with_values({"array_syntax": "long"}),
    )
    check(
        src,
        "<?php\n\n$a = array(1, 2);\n$b = [3, 4];\n",
        Settings().with_values({"array_syntax": "preserve"}),
    )


def test_elseif_styles() -> None:
    src = "<?php\n\nif ($a) {\n    foo();\n} else if ($b) {\n    bar();\n} else {\n    baz();\n}\n"
    check(
        src,
        "<?php\n\nif ($a)\n{\n    foo();\n}\n\nelseif ($b)\n{\n    bar();\n}\n\nelse\n{\n    baz();\n}\n",
    )
    check(
        src,
        "<?php\n\nif ($a)\n{\n    foo();\n}\n\nelse if ($b)\n{\n    bar();\n}\n\nelse\n{\n    baz();\n}\n",
        Settings().with_values({"elseif_style": "else_if"}),
    )
    check(
        src,
        "<?php\n\nif ($a)\n{\n    foo();\n}\n\nelse if ($b)\n{\n    bar();\n}\n\nelse\n{\n    baz();\n}\n",
        Settings().with_values({"elseif_style": "preserve"}),
    )


def test_keyword_case_lower_and_preserve() -> None:
    src = "<?php\n\nFUNCTION foo(INT $x): BOOL\n{\n    RETURN $x === NULL ? FALSE : TRUE;\n}\n"
    check(
        src,
        "<?php\n\nfunction foo(int $x): bool\n{\n    return $x === null ? false : true;\n}\n",
    )
    check(
        src,
        "<?php\n\nFUNCTION foo(INT $x): BOOL\n{\n    RETURN $x === NULL ? FALSE : TRUE;\n}\n",
        Settings().with_values({"keyword_case": "preserve"}),
    )


def test_namespace_unbracketed_bracketed_preserve() -> None:
    bracketed = "<?php\n\nnamespace App\\Models {\n    class User {}\n}\n"
    check(bracketed, "<?php\n\nnamespace App\\Models;\n\nclass User { }\n")
    check(
        bracketed,
        "<?php\n\nnamespace App\\Models\n{\n    class User { }\n}\n",
        Settings().with_values({"namespace_style": "preserve"}),
    )
    unbracketed = "<?php\n\nnamespace App\\Models;\n\nclass User { }\n"
    check(
        unbracketed,
        "<?php\n\nnamespace App\\Models\n{\n    class User { }\n}\n",
        Settings().with_values({"namespace_style": "bracketed"}),
    )


def test_group_use_expand_and_sort() -> None:
    src = (
        "<?php\n\n"
        "use function strlen;\n"
        "use Shop\\{Order, Customer as Client};\n"
        "use const PHP_EOL;\n"
        "use DateTimeImmutable;\n"
    )
    check(
        src,
        "<?php\n\n"
        "use DateTimeImmutable;\n"
        "use Shop\\Customer as Client;\n"
        "use Shop\\Order;\n"
        "use function strlen;\n"
        "use const PHP_EOL;\n",
    )
    check(
        src,
        "<?php\n\n"
        "use DateTimeImmutable;\n"
        "use Shop\\Customer as Client;\n"
        "use Shop\\Order;\n\n"
        "use function strlen;\n\n"
        "use const PHP_EOL;\n",
        Settings().with_values({"use_order": "alphabetical_grouped"}),
    )
    check(
        src,
        "<?php\n\n"
        "use function strlen;\n"
        "use Shop\\{Order, Customer as Client};\n"
        "use const PHP_EOL;\n"
        "use DateTimeImmutable;\n",
        Settings().with_values({"use_order": "preserve", "group_use": "preserve"}),
    )


def test_modifier_order() -> None:
    src = "<?php\n\nreadonly final class Box\n{\n    static public function make(): void {}\n}\n"
    check(
        src,
        "<?php\n\nfinal readonly class Box\n{\n    public static function make(): void { }\n}\n",
    )
    check(
        src,
        "<?php\n\nreadonly final class Box\n{\n    static public function make(): void { }\n}\n",
        Settings().with_values({"modifier_order": "preserve"}),
    )


def test_attributes_separate_combine_preserve() -> None:
    src = "<?php\n\n#[Auth, Route('/home')]\nclass Home {}\n"
    check(src, "<?php\n\n#[Auth]\n#[Route('/home')]\nclass Home { }\n")
    check(
        src,
        "<?php\n\n#[Auth, Route('/home')]\nclass Home { }\n",
        Settings().with_values({"attributes": "preserve"}),
    )
    sep = "<?php\n\n#[Auth]\n#[Route('/home')]\nclass Home {}\n"
    check(
        sep,
        "<?php\n\n#[Auth, Route('/home')]\nclass Home { }\n",
        Settings().with_values({"attributes": "combine"}),
    )


def test_hash_comments_and_quotes_and_yoda() -> None:
    src = '<?php\n\n# note\n$msg = "hello";\n\nif ($x === null) return;\n'
    # By default: hash comments, quotes, and yoda are preserved.
    check(src, '<?php\n\n# note\n$msg = "hello";\n\nif ($x === null) return;\n')
    # All three opt-in rewrites enabled:
    opt = Settings().with_values(
        {"hash_comments": "slash", "quote_style": "single", "yoda_conditions": "always"}
    )
    check(src, "<?php\n\n// note\n$msg = 'hello';\n\nif (null === $x) return;\n", opt)
    # Interpolated strings and strings with apostrophes stay double-quoted.
    interp = '<?php\n\n$a = "hi $name";\n$b = "it\'s fine";\n$c = "line\\n";\n'
    check(interp, interp, Settings().with_values({"quote_style": "single"}))


def test_parentheses_rewrite() -> None:
    src = "<?php\n\nfunction f(int $x): int\n{\n    return (($x));\n}\n"
    check(src, "<?php\n\nfunction f(int $x): int\n{\n    return $x;\n}\n")
    check(
        src,
        "<?php\n\nfunction f(int $x): int\n{\n    return (($x));\n}\n",
        Settings().with_values({"parentheses": "preserve"}),
    )
