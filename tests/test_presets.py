from __future__ import annotations

from prettyphp import PRESETS, Settings

from support import check, stable


def test_per_preset() -> None:
    src = (
        "<?php\n"
        "namespace App;\n"
        "use function strlen;\n"
        "use App\\Order;\n"
        "class Svc {\n"
        "    public function go(Order $o): array {\n"
        "        if ($o->ok) return ['a' => 1, 'b' => 2];\n"
        "        else return [];\n"
        "    }\n"
        "}\n"
    )
    expected = (
        "<?php\n\n"
        "namespace App;\n\n"
        "use App\\Order;\n\n"
        "use function strlen;\n\n"
        "class Svc\n"
        "{\n"
        "    public function go(Order $o): array\n"
        "    {\n"
        "        if ($o->ok) {\n"
        "            return [\n"
        "                'a' => 1,\n"
        "                'b' => 2,\n"
        "            ];\n"
        "        } else {\n"
        "            return [];\n"
        "        }\n"
        "    }\n"
        "}\n"
    )
    check(src, expected, Settings.from_preset("per"))


def test_laravel_preset() -> None:
    src = '<?php\nnamespace App\\Http;\nclass Ctrl {\n    public function index(): string {\n        if (!$ok) return "no";\n        return "ok";\n    }\n}\n'
    out = stable(src, Settings.from_preset("laravel"))
    assert "if (! $ok) {" in out
    assert "return 'no';" in out


def test_symfony_preset() -> None:
    src = '<?php\nclass Repo {\n    public function key(string $a): string {\n        if ($a === "x") { return $a . "_1"; }\n        return "none";\n    }\n}\n'
    out = stable(src, Settings.from_preset("symfony"))
    assert "if ('x' === $a) {" in out
    assert "return $a.'_1';" in out


def test_wordpress_preset() -> None:
    src = "<?php\nfunction render($x) {\n    $a = 1;\n    $long_name = 2;\n    if ($x === true) {\n        return array('a' => 1, 'long' => 2);\n    }\n}\n"
    out = stable(src, Settings.from_preset("wordpress"))
    assert "\t$a         = 1;" in out
    assert "if ( true === $x ) {" in out
    assert "array(" in out


def test_drupal_preset() -> None:
    src = "<?php\nfunction mymod_help($route) {\n  if ($route === 'help') return 'ok';\n}\n"
    expected = (
        "<?php\n\n"
        "function mymod_help($route) {\n"
        "  if ($route === 'help') {\n"
        "    return 'ok';\n"
        "  }\n"
        "}\n"
    )
    check(src, expected, Settings.from_preset("drupal"))


def test_all_presets_idempotent_on_modern_php() -> None:
    sample = (
        "<?php\n"
        "declare(strict_types=1);\n"
        "namespace App\\Domain;\n"
        "use App\\Contracts\\{Logger, Mailer};\n"
        "use DateTimeImmutable;\n"
        "#[Entity]\n"
        "#[Table('orders')]\n"
        "final readonly class Order {\n"
        "    public function __construct(private Logger $logger, private int $id = 1) {}\n"
        "    public function summary(): string {\n"
        "        $data = array('id' => $this->id, 'active' => true);\n"
        "        return match ($this->id) { 1 => 'one', default => 'many' };\n"
        "    }\n"
        "}\n"
    )
    for preset in PRESETS:
        stable(sample, Settings.from_preset(preset))
