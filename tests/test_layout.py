from __future__ import annotations

from prettyphp import Settings

from support import check, stable


def test_default_full_example() -> None:
    src = (
        "<?php\n"
        "declare(strict_types = 1);\n"
        "namespace Shop\\Orders {\n"
        "use Shop\\Models\\{Order, Line};\n"
        "use DateTimeImmutable;\n"
        "class OrderService {\n"
        "    static private int $maxRetries=3;\n"
        "    public function __construct(private readonly Logger $logger, private int $timeout = 30) {}\n"
        "    public function ship(Order $order): void {\n"
        "        if ($order === NULL) return;\n"
        "        $tags = array('priority', 'paid');\n"
        "        if ($order->isPaid()) { $this->send($order); } else if ($order->isPending()) { $this->hold($order); } else { $this->cancel($order); }\n"
        "    }\n"
        "}\n"
        "}\n"
        "?>\n"
    )
    expected = (
        "<?php\n"
        "\n"
        "declare(strict_types=1);\n"
        "\n"
        "namespace Shop\\Orders;\n"
        "\n"
        "use DateTimeImmutable;\n"
        "use Shop\\Models\\Line;\n"
        "use Shop\\Models\\Order;\n"
        "\n"
        "class OrderService\n"
        "{\n"
        "    private static int $maxRetries = 3;\n"
        "\n"
        "    public function __construct(\n"
        "        private readonly Logger $logger,\n"
        "        private int $timeout = 30\n"
        "    )\n"
        "    { }\n"
        "\n"
        "    public function ship(Order $order): void\n"
        "    {\n"
        "        if ($order === null) return;\n"
        "\n"
        "        $tags = ['priority', 'paid'];\n"
        "\n"
        "        if ($order->isPaid())\n"
        "        {\n"
        "            $this->send($order);\n"
        "        }\n"
        "\n"
        "        elseif ($order->isPending())\n"
        "        {\n"
        "            $this->hold($order);\n"
        "        }\n"
        "\n"
        "        else\n"
        "        {\n"
        "            $this->cancel($order);\n"
        "        }\n"
        "    }\n"
        "}\n"
    )
    check(src, expected)


def test_method_chain_breaking() -> None:
    src = "<?php\n\n$total = $order->lines->where(fn($l) => $l->isTaxable)->sum(fn($l) => $l->amount);\n"
    expected = (
        "<?php\n\n"
        "$total = $order->lines\n"
        "    ->where(fn($l) => $l->isTaxable)\n"
        "    ->sum(fn($l) => $l->amount);\n"
    )
    check(src, expected)

    # Single call stays inline.
    single = "<?php\n\n$x = $order->lines->count();\n"
    check(single, single)

    # Nullsafe chain breaks the same way.
    nullsafe = "<?php\n\n$x = $user?->profile()->address()->city();\n"
    expected_ns = (
        "<?php\n\n"
        "$x = $user\n"
        "    ?->profile()\n"
        "    ->address()\n"
        "    ->city();\n"
    )
    check(nullsafe, expected_ns)


def test_arrays_match_and_alignment() -> None:
    src = "<?php\n\n$cfg = ['host' => 'localhost', 'port' => 3306];\n$nums = [1, 2, 3];\n"
    check(
        src,
        "<?php\n\n$cfg = [\n    'host' => 'localhost',\n    'port' => 3306\n];\n$nums = [1, 2, 3];\n",
    )
    check(
        src,
        "<?php\n\n$cfg = [\n    'host' => 'localhost',\n    'port' => 3306,\n];\n$nums = [1, 2, 3];\n",
        Settings().with_values({"trailing_commas": "add"}),
    )

    aligned_src = "<?php\n\n$map = ['a' => 1, 'longer_key' => 2];\n"
    check(
        aligned_src,
        "<?php\n\n$map = [\n    'a'          => 1,\n    'longer_key' => 2\n];\n",
        Settings().with_values({"align_array_arrows": True}),
    )

    match_src = "<?php\n\n$label = match ($status) { 1 => 'Paid', 200 => 'OK', default => 'Other', };\n"
    check(
        match_src,
        "<?php\n\n$label = match ($status)\n{\n    1       => 'Paid',\n    200     => 'OK',\n    default => 'Other'\n};\n",
        Settings().with_values({"align_match_arms": True}),
    )


def test_assignment_alignment() -> None:
    src = "<?php\n\n$id = $order->id;\n$customer = $order->customer;\n"
    check(
        src,
        "<?php\n\n$id       = $order->id;\n$customer = $order->customer;\n",
        Settings().with_values({"align_assignments": True}),
    )


def test_binary_condition_and_ternary_wrapping() -> None:
    src = (
        "<?php\n\n"
        "if ($order->isPaid && $order->lineCount > 0 && $customer->isActive && $warehouse->hasInventoryFor($order)) {\n"
        "    send($order);\n"
        "}\n"
    )
    expected = (
        "<?php\n\n"
        "if (\n"
        "    $order->isPaid\n"
        "    && $order->lineCount > 0\n"
        "    && $customer->isActive\n"
        "    && $warehouse->hasInventoryFor($order)\n"
        ")\n"
        "{\n"
        "    send($order);\n"
        "}\n"
    )
    check(src, expected, Settings().with_values({"max_line_length": 70}))


def test_php84_features_and_enums() -> None:
    src = (
        "<?php\n\n"
        "enum Status: string implements Labelled\n"
        "{\n"
        "    case Pending = 'pending';\n"
        "    case Paid = 'paid';\n\n"
        "    public function label(): string\n"
        "    {\n"
        "        return $this->value;\n"
        "    }\n"
        "}\n\n"
        "class Account\n"
        "{\n"
        "    public function __construct(\n"
        "        public private(set) string $name = 'anon'\n"
        "    )\n"
        "    { }\n\n"
        "    public string $upper\n"
        "    {\n"
        "        get => strtoupper($this->name);\n"
        "    }\n"
        "}\n"
    )
    check(src, src)


def test_try_catch_finally_and_do_while() -> None:
    src = (
        "<?php\n\n"
        "try { work(); } catch (RuntimeException|LogicException $e) { log($e); } finally { cleanup(); }\n"
        "do { $i++; } while ($i < 5);\n"
    )
    expected = (
        "<?php\n\n"
        "try\n"
        "{\n"
        "    work();\n"
        "}\n"
        "\n"
        "catch (RuntimeException|LogicException $e)\n"
        "{\n"
        "    log($e);\n"
        "}\n"
        "\n"
        "finally\n"
        "{\n"
        "    cleanup();\n"
        "}\n"
        "\n"
        "do\n"
        "{\n"
        "    $i++;\n"
        "}\n"
        "\n"
        "while ($i < 5);\n"
    )
    check(src, expected)


def test_ignore_comments() -> None:
    src = (
        "<?php\n\n"
        "// prettyphp-ignore\n"
        "$a   =   array(1,2);\n"
        "$b = array(3, 4);\n"
    )
    expected = (
        "<?php\n\n"
        "// prettyphp-ignore\n"
        "$a   =   array(1,2);\n"
        "$b = [3, 4];\n"
    )
    check(src, expected)


def test_spacing_knobs_and_closures() -> None:
    src = "<?php\n\n$s = $a.$b;\n$n = (int)$x;\n$ok = !$flag;\n$f = function($x) use ($y) { return $x; };\n$g = fn ($x) => $x;\n"
    check(
        src,
        "<?php\n\n$s = $a . $b;\n$n = (int) $x;\n$ok = !$flag;\n$f = function ($x) use ($y)\n{\n    return $x;\n};\n$g = fn($x) => $x;\n",
    )
    custom = Settings().with_values(
        {
            "space_around_concat": False,
            "space_after_cast": False,
            "space_after_not": True,
            "space_before_closure_paren": False,
            "space_before_arrow_fn_paren": True,
            "brace_style": "kr",
        }
    )
    check(
        src,
        "<?php\n\n$s = $a.$b;\n$n = (int)$x;\n$ok = ! $flag;\n$f = function($x) use ($y) {\n    return $x;\n};\n$g = fn ($x) => $x;\n",
        custom,
    )
    # Tight concatenation never merges numeric literals into floats.
    num_concat = "<?php\n\n$a = 0 . 0;\n$b = 0 . $x;\n$c = $x . 0;\n$d = $x . $y;\n"
    check(
        num_concat,
        "<?php\n\n$a = 0 . 0;\n$b = 0 . $x;\n$c = $x . 0;\n$d = $x.$y;\n",
        Settings().with_values({"space_around_concat": False}),
    )


def test_heredoc_nowdoc_shebang_preserved() -> None:
    src = (
        "#!/usr/bin/env php\n"
        "<?php\n\n"
        "$a = <<<EOT\n"
        "hello   $name\n"
        "EOT;\n"
        "$b = <<<'NOW'\n"
        "raw   text\n"
        "NOW;\n"
    )
    stable(src)
    check(src, src)


def test_comment_on_closing_line_of_leading_block_comment_stays_in_place() -> None:
    pure = "<?php\n\n/**\n * doc\n */ // inline\nfunction f()\n{\n}\n"
    out = stable(pure)
    assert out == "<?php\n\n/**\n * doc\n */ // inline\nfunction f() { }\n"

    mixed = "<p>hi</p><?php\n\n/**\n * doc\n */# inline\n"
    mixed_out = stable(mixed)
    assert mixed_out == "<p>hi</p><?php\n/**\n * doc\n */ # inline"

