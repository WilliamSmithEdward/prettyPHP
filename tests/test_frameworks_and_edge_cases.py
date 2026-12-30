"""Stress tests covering real-world PHP frameworks and subtle language edge cases."""

from __future__ import annotations

from prettyphp import PRESETS, Settings

from support import check, stable


def test_laravel_migration_and_eloquent_chains() -> None:
    src = """<?php

use Illuminate\\Database\\Migrations\\Migration;
use Illuminate\\Database\\Schema\\Blueprint;
use Illuminate\\Support\\Facades\\Schema;

return new class extends Migration {
    public function up(): void {
        Schema::create('orders', function (Blueprint $table) {
            $table->id();
            $table->foreignId('user_id')->constrained()->cascadeOnDelete();
            $table->timestamps();
        });
    }

    public function query(): mixed {
        return User::query()->where('active', true)->whereHas('orders', function ($q) {
            $q->where('total', '>', 100);
        })->orderByDesc('created_at')->paginate(25);
    }
};
"""
    for preset in ("default", "per", "laravel"):
        out = stable(src, Settings.from_preset(preset))
        assert "return new class extends Migration" in out
        assert "->where('active', true)" in out
        assert "->orderByDesc('created_at')" in out


def test_symfony_doctrine_entity_and_controller() -> None:
    src = """<?php
declare(strict_types=1);
namespace App\\Entity;
use Doctrine\\ORM\\Mapping as ORM;
use Symfony\\Component\\Validator\\Constraints as Assert;

#[ORM\\Entity(repositoryClass: OrderRepository::class), ORM\\Table(name: 'orders')]
class Order {
    #[ORM\\Id]
    #[ORM\\GeneratedValue]
    #[ORM\\Column]
    private ?int $id = null;

    public function __construct(
        #[Assert\\NotBlank]
        private readonly string $reference,
        private readonly ?DateTimeImmutable $paidAt = null,
    ) {}

    public function status(): string {
        return match (true) {
            $this->paidAt !== null => 'paid',
            $this->reference === '' => 'draft',
            default => 'pending',
        };
    }
}
"""
    for preset in ("default", "per", "symfony"):
        out = stable(src, Settings.from_preset(preset))
        assert "#[ORM\\Entity(repositoryClass: OrderRepository::class)]" in out
        assert "#[ORM\\Table(name: 'orders')]" in out
        assert "#[Assert\\NotBlank]" in out


def test_wordpress_loop_template() -> None:
    src = """<main id="primary">
  <?php if ( have_posts() ) : ?>
    <?php while ( have_posts() ) : the_post(); ?>
      <article id="post-<?php the_ID(); ?>">
        <h2><?= esc_html( get_the_title() ) ?></h2>
      </article>
    <?php endwhile; ?>
  <?php else : ?>
    <p><?php esc_html_e( 'Nothing found.', 'theme' ); ?></p>
  <?php endif; ?>
</main>
"""
    out = stable(src, Settings.from_preset("wordpress"))
    assert "<?php while ( have_posts() ): the_post(); ?>" in out
    assert "<?= esc_html( get_the_title() ) ?>" in out
    assert "<main id=\"primary\">" in out
    assert "</main>" in out


def test_magento_phtml_and_brace_split_template() -> None:
    src = """<?php
/** @var \\Magento\\Framework\\View\\Element\\Template $block */
$items = $block->getItems();
?>
<ul class="items">
<?php if (count($items) > 0) { ?>
    <?php foreach ($items as $k => $item): ?>
        <li><?= $escaper->escapeHtml($item->getName()) ?></li>
    <?php endforeach; ?>
<?php } else { ?>
    <li>Empty</li>
<?php } ?>
</ul>
"""
    out = stable(src)
    assert "<?php if (count($items) > 0) { ?>" in out
    assert "<?php } else { ?>" in out
    assert "<?php } ?>" in out
    assert "<li><?= $escaper->escapeHtml($item->getName()) ?></li>" in out


def test_drupal_module_and_render_array() -> None:
    src = """<?php
function my_module_page_attachments(array &$attachments) {
  $attachments['#attached']['library'][] = 'my_module/global';
  if ($attachments['#attached'] === null) return;
  $build = [
    '#theme' => 'item_list',
    '#items' => array('one', 'two'),
  ];
  return $build;
}
"""
    out = stable(src, Settings.from_preset("drupal"))
    assert "  if ($attachments['#attached'] === null) {\n    return;\n  }" in out
    assert "['one', 'two']" in out


def test_php_misc_statements_and_expressions() -> None:
    src = """<?php

for ($i = 0, $j = 10; $i < $j; $i++, $j--) {
    if ($i === 3) continue;
    if ($i === 7) break 1;
}
for (;;) {
    break;
}
foreach ($items as $key => &$value) {
    $value = $value ?? 'default';
}
switch ($code):
    case 1:
    case 2:
        echo $a, $b;
        break;
    default:
        print $c;
endswitch;
global $g1, $g2;
static $count = 0;
unset($g1, $g2);
[$first, , $third] = $arr;
list($x, $y) = $pair;
$ref =& $first;
$fn = $this->handle(...);
$cloned = clone($obj, ['x' => 1]);
$dyn = $$var + ${$expr} + $obj->{$prop};
$elvis = $a ?: $b;
$pow = $x ** 2;
$cmp = $x <=> $y;
$safe = @$risky();
try {
    yield $k => $v;
    yield from $other;
} catch (RuntimeException) {
    goto done;
}
done:
"""
    for preset in PRESETS:
        stable(src, Settings.from_preset(preset))


def test_comments_everywhere_preserved() -> None:
    src = """<?php

// Leading file comment
//
// Second paragraph of a long comment that mentions https://example.com/a/very/long/url/that/should/never/wrap
// - bullet item one
// - bullet item two

/**
 * PHPDoc block.
 *
 * @param int $x Value
 */
function demo(
    int $x, // trailing param comment
    /* inline block */ string $y = 'a'
): array
{
    // before empty block
    if ($x > 0)
    {
        // only comment inside block
    }

    // prettyphp-ignore-start
    $matrix = [
        1,   2,   3,
        4,   5,   6,
    ];
    // prettyphp-ignore-end

    // trailing return comment
    return [$x, $y]; // after return
}
// EOF comment
"""
    for preset in PRESETS:
        out = stable(src, Settings.from_preset(preset))
        assert "https://example.com/a/very/long/url/that/should/never/wrap" in out
        assert "1,   2,   3," in out
        assert "// EOF comment" in out


def test_all_rewrites_disabled_preserve_mode() -> None:
    preserve_all = Settings().with_values(
        {
            "closing_tag": "preserve",
            "declare_placement": "preserve",
            "namespace_style": "preserve",
            "use_order": "preserve",
            "group_use": "preserve",
            "elseif_style": "preserve",
            "braces": "preserve",
            "trailing_commas": "preserve",
            "array_syntax": "preserve",
            "keyword_case": "preserve",
            "modifier_order": "preserve",
            "attributes": "preserve",
            "parentheses": "preserve",
            "hash_comments": "preserve",
            "quote_style": "preserve",
            "yoda_conditions": "preserve",
            "comment_space": False,
            "comment_wrap": False,
            "blank_lines_around_blocks": False,
            "member_blank_lines": "preserve",
        }
    )
    src = (
        '<?php declare(strict_types=1);\n'
        'namespace App {\n'
        'use B\\Two;\n'
        'use A\\{One, Three};\n'
        '#nospace\n'
        '#[A, B]\n'
        'readonly final class X {\n'
        '    public function f(): void {\n'
        '        $a = array(1, 2,);\n'
        '        $s = "plain";\n'
        '        IF (($a)) { RETURN; } ELSE IF (FALSE) { RETURN; }\n'
        '    }\n'
        '}\n'
        '}\n'
        '?>\n'
    )
    out = stable(src, preserve_all)
    assert "<?php declare(strict_types=1);" in out
    assert "namespace App\n{" in out
    assert "use B\\Two;\n    use A\\{One, Three};" in out
    assert "#nospace" in out
    assert "#[A, B]" in out
    assert "readonly final class X" in out
    assert "array(1, 2,)" in out
    assert '"plain"' in out
    assert "IF (($a))" in out
    assert "ELSE IF (FALSE)" in out
    assert "?>" in out


def test_minimal_and_empty_inputs() -> None:
    check("", "")
    check("<?php\n", "<?php\n")
    check("<?php\n// only comment\n", "<?php\n// only comment\n")
    check("<div>pure html</div>\n", "<div>pure html</div>\n")


def test_deeply_nested_expressions_do_not_overflow_stack() -> None:
    depth = 200
    expr = "$x"
    for _ in range(depth):
        expr = f"({expr} + 1)"
    src = f"<?php\n\n$r = {expr};\n"
    stable(src)


def test_halt_compiler_preserves_trailing_payload() -> None:
    src = "<?php\n\n$a=array(1,2);\n__halt_compiler();RAW PAYLOAD {{{ not php\nline 2\n"
    expected = "<?php\n\n$a = [1, 2];\n__halt_compiler();RAW PAYLOAD {{{ not php\nline 2\n"
    check(src, expected)


def test_flexible_heredoc_multi_ns_php84_and_semicolon_switch() -> None:
    heredoc_src = (
        "<?php\n\n"
        "$arr = [\n"
        "    <<<EOT\n"
        "    line 1\n"
        "    line 2\n"
        "    EOT,\n"
        "    <<<'NOW'\n"
        "    raw 1\n"
        "    NOW\n"
        "];\n"
    )
    check(heredoc_src, heredoc_src)

    multi_ns = (
        "<?php\n\n"
        "namespace A\n"
        "{\n"
        "    class Foo { }\n"
        "}\n\n"
        "namespace\n"
        "{\n"
        "    $x = 1;\n"
        "}\n"
    )
    check(multi_ns, multi_ns)

    php84 = (
        "<?php\n\n"
        "abstract class Base\n"
        "{\n"
        "    protected(set) string $title = '';\n\n"
        "    abstract public string $slug\n"
        "    {\n"
        "        get;\n"
        "    }\n\n"
        "    public string $ref\n"
        "    {\n"
        "        &get => $this->title;\n"
        "    }\n"
        "}\n"
    )
    check(php84, php84)

    semi_sw = (
        "<?php\n\n"
        "switch ($x)\n"
        "{\n"
        "    case 1;\n"
        "        break;\n\n"
        "    default;\n"
        "        break;\n"
        "}\n"
    )
    check(semi_sw, semi_sw)


def test_corpus_regressions() -> None:
    # 1. Dynamic scoped call $cls::{$method}(...$args) preserves braces (Laravel).
    dyn_scoped = "<?php\n\n$r = $value::{$method}(...$parameters);\n"
    check(dyn_scoped, dyn_scoped)

    # 2. Trailing comma on unset(...) under trailing_commas=add (Laravel Model).
    unset_long = (
        "<?php\n\n"
        "unset(\n"
        "    $this->veryLongAttributeCollectionNameOne[$key],\n"
        "    $this->veryLongAttributeCollectionNameTwo[$key],\n"
        ");\n"
    )
    check(unset_long, unset_long, Settings.from_preset("laravel").with_values({"max_line_length": 60}))

    # 3. Empty-body for(...); loop keeps its semicolon (Composer / WordPress).
    empty_for = "<?php\n\nfor ($i = 0; $i < $offset; $i++, $this->next());\n"
    check(empty_for, empty_for)
    check(empty_for, empty_for, Settings.from_preset("per"))

    # 4. Colon-syntax for (...): ... endfor; and declare(...): ... enddeclare; (CodeIgniter4 / WordPress).
    colon_for = (
        "<?php\n\n"
        "for ($i = 0; $i < 3; $i++):\n"
        "    $x = $i;\n"
        "endfor;\n"
    )
    for preset in PRESETS:
        stable(colon_for, Settings.from_preset(preset))

    colon_declare = (
        "<?php\n\n"
        "declare(ticks=1):\n"
        "    foo();\n"
        "enddeclare;\n"
    )
    for preset in PRESETS:
        stable(colon_declare, Settings.from_preset(preset))

    # 5. Trailing block comment on last argument under trailing_commas=add (Composer ClearCacheCommand).
    trailing_arg_comment = (
        "<?php\n\n"
        "$cache->gc($config->get('cache-ttl'), 1024 * 1024 * 1024 /* 1GB limit */);\n"
    )
    stable(trailing_arg_comment, Settings.from_preset("per").with_values({"max_line_length": 60}))

    # 6. Comment above long array(...) must not duplicate (WordPress).
    comment_long_array = (
        "<?php\n\n"
        "$rules = array(\n"
        "    // First rule.\n"
        "    array(\n"
        "        'key' => 'val'\n"
        "    )\n"
        ");\n"
    )
    out = stable(comment_long_array, Settings.from_preset("wordpress"))
    assert out.count("// First rule.") == 1

    # 7. Multiline array blank lines stay idempotent with align_array_arrows (WordPress).
    blank_aligned = (
        "<?php\n\n"
        "$map = array(\n"
        "    'short' => 1,\n"
        "\n"
        "    'much_longer_key' => 2,\n"
        "    'mid' => 3,\n"
        ");\n"
    )
    stable(blank_aligned, Settings.from_preset("wordpress"))

    # 8. Indented mixed HTML <?php ... ?> holding multiline string & nowdoc must not alter string content.
    mixed_multiline_str = (
        "<div>\n"
        "\t<?php\n"
        "\t$sql = \"SELECT *\n"
        "\t\tFROM posts\";\n"
        "\t$js = <<<'JS'\n"
        "\t\tconsole.log(1);\n"
        "\t\tJS;\n"
        "\t?>\n"
        "</div>\n"
    )
    stable(mixed_multiline_str)

    # 9. Single-line comment-only PHP tag in mixed HTML (WordPress network.php).
    comment_tag = "<div><?php // @todo note ?></div>\n"
    check(comment_tag, comment_tag)

    # 10. Single-line indented template `if (...):` that wraps across lines stays idempotent (WordPress twentyten).
    wrapped_tpl = (
        "<div>\n"
        "\t<?php if ((function_exists('get_post_format') && 'gallery' === get_post_format($post->ID)) || in_category('gallery')): ?>\n"
        "\t\t<p>gallery</p>\n"
        "\t<?php endif; ?>\n"
        "</div>\n"
    )
    stable(wrapped_tpl, Settings().with_values({"max_line_length": 70}))
    stable(wrapped_tpl, Settings.from_preset("wordpress").with_values({"max_line_length": 70}))

    # 11. Very deep chained calls (like Drupal migration fixtures) never overflow canonical verifier stack.
    chain = "$db->insert('t')" + "->values(['k' => 1])" * 1200
    stable(f"<?php\n\n{chain};\n")

    # 12. PHP 8.5 pipe operator |> chains and partial function application (PHPStan).
    pipe_src = (
        "<?php\n\n"
        "$out = array_filter($items, static fn($x) => $x > 0)\n"
        "    |> array_values(...)\n"
        "    |> (static fn($xs) => array_map(str_replace(' ', '-', ?), $xs));\n"
    )
    for preset in PRESETS:
        stable(pipe_src, Settings.from_preset(preset))
    stable(pipe_src, Settings().with_values({"parentheses": "remove_redundant"}))

    # 13. PHP 8.5 clone($obj, [...]) with multiline array does not double-indent.
    clone_src = (
        "<?php\n\n"
        "$copy = clone($orig, [\n"
        "    'active' => true,\n"
        "    'updated_at' => $now\n"
        "]);\n"
    )
    check(clone_src, clone_src)

    # 14. remove_redundant keeps parens when inner binary ends in a low-precedence assignment (Symfony DI).
    assign_in_bool = (
        "<?php\n\n"
        "if (($a && $tag = $v) || ($b && $tag = $w))\n"
        "{\n"
        "    useTag($tag);\n"
        "}\n\n"
        "if ($ok && (null !== $c = $r->get()) && $c->isPublic())\n"
        "{\n"
        "    useC($c);\n"
        "}\n"
    )
    out = stable(assign_in_bool, Settings().with_values({"parentheses": "remove_redundant"}))
    assert "($a && $tag = $v)" in out
    assert "(null !== $c = $r->get())" in out

    # 15. exit_statement normalizes interior spacing and respects space_inside_parens.
    check(
        "<?php\n\nexit;\nexit(  );\nexit(  1  );\n",
        "<?php\n\nexit;\nexit();\nexit(1);\n",
    )
    check(
        "<?php\n\nexit;\nexit();\nexit(1);\n",
        "<?php\n\nexit;\nexit();\nexit( 1 );\n",
        Settings.from_preset("wordpress"),
    )

    # 16. list_literal skipped slots and trailing comma guards.
    list_src = (
        "<?php\n\n"
        "[$a, , $b] = $arr;\n"
        "[, $b] = $arr;\n"
        "[$a, ,] = $arr;\n"
        "list($x, , $y) = $arr;\n"
    )
    for preset in PRESETS:
        s = Settings.from_preset(preset)
        out = stable(list_src, s)
        if s.space_inside_brackets:
            assert "[ $a, , $b ]" in out
            assert "[ $a, , ]" in out
        else:
            assert "[$a, , $b]" in out
            assert "[$a, ,]" in out

    # 17. Parenthesized variable/literal with Yoda rewrite verifies cleanly.
    paren_yoda = "<?php\n\nif (($x) === 1)\n{\n    $a = 1;\n}\n"
    for preset in ("symfony", "wordpress"):
        out = stable(paren_yoda, Settings.from_preset(preset))
        assert "1 === $x" in out
    out_never = stable(
        "<?php\n\nif ((1) === $x)\n{\n    $a = 1;\n}\n",
        Settings().with_values({"yoda_conditions": "never"}),
    )
    assert "$x === 1" in out_never

    # 18. Double-parenthesized binary expression unwraps in a single idempotent pass (PhpSpreadsheet).
    double_paren = (
        "<?php\n\n"
        "if ((is_numeric($arg)) || (is_bool($arg)) || ((is_string($arg) && ($arg != ''))))\n"
        "{\n"
        "    return $arg;\n"
        "}\n"
    )
    out_dp = stable(double_paren, Settings().with_values({"parentheses": "remove_redundant"}))
    assert "|| is_string($arg) && $arg != ''" in out_dp

    # 19. Large packed simple array (Fill) stays fast and idempotent.
    big_list = "<?php\n\n$nums = [" + ", ".join(str(i) for i in range(1500)) + "];\n"
    stable(big_list)

    # 20. Inline comments in dense PHP 8 syntax stay intact across all presets.
    dense_comments = (
        "<?php\n"
        "# hash before attr\n"
        "#[/* a */ Route(/* b */ '/x' /* c */), /* d */ Pure /* e */]\n"
        "final /* f */ readonly /* g */ class /* h */ C\n"
        "{\n"
        "    public function f(/* a */ int $x /* b */): string\n"
        "    {\n"
        "        return match (/* c */ $x /* d */) {\n"
        "            /* e */ 1 /* f */, /* g */ 2 /* h */ => /* i */ 'a' /* j */,\n"
        "            /* k */ default /* l */ => /* m */ 'b' /* n */,\n"
        "        };\n"
        "    }\n"
        "}\n"
    )
    for preset in PRESETS:
        stable(dense_comments, Settings.from_preset(preset))
