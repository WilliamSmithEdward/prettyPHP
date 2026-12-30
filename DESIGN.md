# prettyphp design

An opinionated, fully configurable formatter for PHP, written in Python, in the
spirit of Prettier. It parses each file with tree-sitter and reprints it in one
consistent layout, supporting pure PHP files, mixed PHP/HTML templates,
optional Laravel Blade templates, and presets for major PHP frameworks.

## Foundations

| Decision | Choice |
| --- | --- |
| Package, command, import name | `prettyphp` |
| Python | 3.11+ |
| Parser | `tree-sitter-php` through `tree-sitter`. No PHP runtime dependency. |
| Model | Prettier-style whole-file AST reprinter with every rule configurable on/off/preserve, plus per-glob `[[overrides]]` and `extend`. |
| Inputs | A `.php` / `.phtml` (or configured PHP) file, a folder, a `composer.json`, or stdin (`-`). |
| Safety | Every output is reparsed and its canonical AST compared to the input's, ignoring whitespace and only the enabled rewrites; comments must hold the same words and HTML text must stay identical. Any mismatch leaves the file untouched and reports an error. |

The printer is an iterative Prettier-style layout engine (`doc.py`): handlers
turn each syntax node into groups, indents, and line breaks, and the engine
fits them to the line width. Comments are attached to tokens as leading or
trailing trivia, so rearranging tokens cannot drop a comment. String,
heredoc, nowdoc, and shell command literals are printed verbatim unless
`quote_style = "single"` converts a plain double-quoted string.

## Command line

Subcommands, with Prettier-style flags as aliases:

```bash
prettyphp format src/
prettyphp check src/
prettyphp diff Order.php
prettyphp config src/Order.php
prettyphp init
```

| Subcommand | Flag alias | Behavior |
| --- | --- | --- |
| `format` | `--write` | Rewrite files in place |
| `check` | `--check` | Exit 1 if any file would change |
| `diff` | `--diff` | Print a unified diff, change nothing |
| `config` | (none) | Print the effective resolved settings for a file or folder |
| `init` | (none) | Write a starter `.prettyphp.toml` file |
| (none) | (none) | Print the formatted file to stdout |

`-` formats stdin to stdout. `-o KEY=VALUE` sets one setting over every config
file (repeatable), `--preset NAME` picks a preset, `--config FILE` names a
settings file, `--no-ignore` turns off ignore files and default framework
skips, and `--stdin-filepath` names the path stdin stands for. Exit status is
0 when clean, 1 when `check` or `diff` finds changes, and 2 on any error.
Writes go to a temporary file swapped in atomically.

## Configuration and presets

Settings are resolved per source file, highest precedence first:

1. Command-line options (`--preset`, `-o KEY=VALUE`)
2. Matching `[[overrides]]` in the active config file (in order)
3. The nearest `.prettyphp.toml`, `prettyphp.toml`, or `[tool.prettyphp]` in
   `pyproject.toml` (following `extend` if set)
4. `.editorconfig` (standard keys)
5. The chosen `preset` (default: `default`)
6. Built-in defaults (tables below)

Unknown settings, unknown presets, and invalid values are errors.

### Presets

| Preset | Style |
| --- | --- |
| `default` | Owner's style: 4 spaces, 120 cols, Allman braces, blank line before `else`/`elseif`/`catch`/`finally`/`do-while`, `trailing_commas = "remove"`, expanded sorted `use`, short arrays, PER operator spacing and modifier order. |
| `per` | PER Coding Style 2.0 / PSR-12: `brace_style = "mixed"`, `continuation_keywords = "same_line"`, `braces = "always"`, `use_order = "alphabetical_grouped"`, `trailing_commas = "add"`. |
| `laravel` | Laravel / Pint style: PER base with `quote_style = "single"`, `use_order = "alphabetical"`, `trailing_commas = "add"`, `space_after_not = true`. |
| `symfony` | Symfony CS style: PER base with `quote_style = "single"`, `space_around_concat = false`, `trailing_commas = "add"`, `yoda_conditions = "always"`. |
| `wordpress` | WordPress Coding Standards: tabs, `brace_style = "kr"`, `continuation_keywords = "same_line"`, `space_inside_parens = true`, `space_inside_brackets = true`, `align_assignments = true`, `align_array_arrows = true`, `yoda_conditions = "always"`, `array_syntax = "preserve"`. |
| `drupal` | Drupal Coding Standards: 2 spaces, `brace_style = "kr"`, `continuation_keywords = "same_line"`, `braces = "always"`, `max_line_length = 80`, includes Drupal extensions (`.module`, `.inc`, `.install`, `.theme`, `.profile`, `.engine`). |

### .editorconfig mapping

| .editorconfig key | prettyphp setting |
| --- | --- |
| `indent_style`, `indent_size` | `indent_style`, `indent_size` |
| `max_line_length` | `max_line_length` |
| `end_of_line` | `end_of_line` |
| `charset` | `charset` |
| `insert_final_newline` | `insert_final_newline` |
| `trim_trailing_whitespace` | `trim_trailing_whitespace` |

## Defaults

Every rule and behavior below is configurable (on, off, or `preserve`).

### Whitespace and files

| Setting | Default | Alternatives |
| --- | --- | --- |
| `preset` | `default` | `per`, `laravel`, `symfony`, `wordpress`, `drupal` |
| `indent_style` | `space` | `tab` |
| `indent_size` | `4` | any positive integer |
| `max_line_length` | `120` | any integer, `0` for no limit |
| `end_of_line` | `preserve` | `lf`, `crlf`, `cr` |
| `charset` | `preserve` | `utf-8`, `utf-8-bom` |
| `insert_final_newline` | `true` | `false` |
| `trim_trailing_whitespace` | `true` | `false` |
| `php_version` | `auto`: read `require.php` or `config.platform.php` from the nearest `composer.json`; loose files assume latest PHP | `latest`, or a version such as `7.4`, `8.1`, `8.4` |

### File header, namespaces, and imports

| Setting | Default | Alternatives |
| --- | --- | --- |
| `closing_tag` | `remove`: drop redundant closing `?>` at EOF in pure-PHP files | `preserve` |
| `declare_placement` | `blank_line`: `<?php\n\ndeclare(strict_types=1);` | `same_line`, `next_line`, `preserve` |
| `declare_equal_spacing` | `none`: `declare(strict_types=1)` | `space` |
| `namespace_style` | `unbracketed`: convert single bracketed namespace to `namespace App;` | `bracketed`, `preserve` |
| `use_order` | `alphabetical`: ordinal sort by kind (`use`, `use function`, `use const`), no blank lines between kinds | `alphabetical_grouped`, `preserve` |
| `group_use` | `expand`: split `use Foo\{A, B};` into separate `use` lines | `preserve` |

### Braces and control structures

| Setting | Default | Alternatives |
| --- | --- | --- |
| `brace_style` | `allman` | `kr`, `mixed` (Allman for classes/traits/interfaces/enums/functions/methods, K&R for control structures) |
| `continuation_keywords` | `blank_line`: blank line before `else`, `elseif`, `catch`, `finally`, and `do ... while` | `new_line`, `same_line` |
| `braces` | `preserve` | `always`, `single_line_only` |
| `empty_bodies` | `inline`: `{ }` on the declaration line, or on its own line when the header wraps | `allman` |
| `elseif_style` | `elseif`: rewrite braced `else if` to `elseif` | `else_if`, `preserve` |
| `switch_case_indent` | `true` | `false` |
| `switch_case_blank_lines` | `true`: blank line between non-empty case sections; fall-through labels stay stacked | `false` |

### Blank lines

| Setting | Default | Alternatives |
| --- | --- | --- |
| `member_blank_lines` | `group_fields`: consecutive constants, properties, and trait uses stay tight; one blank line around methods and bodied members | `all`, `preserve` |
| `blank_lines_around_blocks` | `true`: blank line before and after block statements, except directly after `{` or before `}` | `false` |
| `max_blank_lines` | `1` | any integer, `0` |

### Line breaking and wrapping

| Setting | Default | Alternatives |
| --- | --- | --- |
| `argument_wrap` | `one_per_line`: each argument or parameter on its own line, `)` on its own line | `one_per_line_close_on_last`, `fill`, `align` |
| `chain_break_threshold` | `2`: chains of 2+ method calls (`->` / `?->`) always break before each arrow; property reads stay on the receiver line | any integer, `0` to break only past `max_line_length` |
| `binary_wrap` | `before_operator_paren_own_line` | `before_operator`, `after_operator` |
| `ternary_wrap` | `before`: break before `?` and `:` | `after`, `always` |
| `lambda_body` | `hug`: trailing multiline closures and broken initializers hug the call | `argument` |
| `promoted_constructor_wrap` | `always`: wrap constructor parameters one per line whenever any parameter uses property promotion | `threshold`, `overflow` |
| `initializer_break_threshold` | `2`: associative arrays and arrays of complex items break at 2+ entries | any integer, `0` to break only past `max_line_length` |
| `simple_lists_inline` | `true`: plain list arrays of literals/variables stay inline when they fit | `false` |
| `trailing_commas` | `remove` | `add`, `preserve` |

### PHP spacing

| Setting | Default | Alternatives |
| --- | --- | --- |
| `space_around_concat` | `true`: `$a . $b` | `false`: `$a.$b` |
| `space_after_cast` | `true`: `(int) $x` | `false`: `(int)$x` |
| `space_after_not` | `false`: `!$x` | `true`: `! $x` |
| `space_before_closure_paren` | `true`: `function ($x)` | `false`: `function($x)` |
| `space_before_arrow_fn_paren` | `false`: `fn($x) =>` | `true`: `fn ($x) =>` |
| `space_inside_parens` | `false`: `if ($x)`, `foo($a)` | `true`: `if ( $x )`, `foo( $a )` |
| `space_inside_brackets` | `false`: `$a[$k]`, `[1, 2]` | `true`: `$a[ $k ]`, `[ 1, 2 ]` |
| `space_around_type_operators` | `false`: `int|string`, `A&B` | `true`: `int | string`, `A & B` |

### Alignment

| Setting | Default | Alternatives |
| --- | --- | --- |
| `align_assignments` | `false` | `true`: consecutive assignments, property/const initializers |
| `align_array_arrows` | `false` | `true`: consecutive `=>` entries in multiline arrays |
| `align_match_arms` | `false` | `true`: `=>` arms in `match` expressions |

### Syntax rewrites

Every token-changing rewrite has an explicit off (`preserve`) mode and a
corresponding canonicalization in `verify.py`.

| Setting | Default | Alternatives |
| --- | --- | --- |
| `array_syntax` | `short`: rewrite `array(...)` to `[...]` | `long`, `preserve` |
| `keyword_case` | `lower`: lowercase PHP keywords, primitive types, and `true`/`false`/`null` | `preserve` |
| `modifier_order` | `per`: `final`/`abstract`, visibility (+ asymmetric set-visibility), `readonly`, `static` | `visibility_first`, `preserve`, or custom modifier list |
| `attributes` | `separate`: one `#[...]` attribute per line on declarations; parameter attributes stay inline | `combine`, `preserve` |
| `parentheses` | `remove_obvious`: drop parens around return/throw values, lone names/literals, or whole conditions | `remove_redundant`, `preserve` |
| `hash_comments` | `preserve` | `slash`: rewrite `#` line comments to `//` (excluding `#[Attribute]` and `#!` shebang) |
| `quote_style` | `preserve`: print all string literals verbatim | `single`: rewrite plain double-quoted strings with no escapes or interpolation to single quotes |
| `yoda_conditions` | `preserve` | `always`, `never` (applied only to side-effect-free comparisons between a literal/constant and a variable/property) |

### Comments

| Setting | Default | Alternatives |
| --- | --- | --- |
| `comment_space` | `true`: `//text` becomes `// text` (`////`, `//---`, and `/**` docblocks left alone) | `false` |
| `comment_wrap` | `true`: rewrap long prose `//` paragraphs to `max_line_length`, sparing code, URLs, lists, indented text, and `TODO:` blocks | `false` |

### Templates, discovery, and safety

| Setting | Default | Alternatives |
| --- | --- | --- |
| `mixed_html` | `format_php`: format PHP islands inside `<?php ... ?>` and `<?= ... ?>`, leaving HTML verbatim and supporting alternative syntax | `skip_file` |
| `blade_templates` | `false`: skip `*.blade.php` by default | `true`: format PHP inside `@php ... @endphp`, `{{ ... }}`, `{!! ... !!}`, and `<?php ... ?>` while leaving Blade directives and HTML verbatim |
| `include` | `["*.php", "*.phtml"]` | list of glob patterns (the `drupal` preset adds `.module`, `.inc`, `.install`, `.theme`, `.profile`, `.engine`) |
| `exclude` | framework/generated defaults (`vendor`, `node_modules`, `storage/framework`, `bootstrap/cache`, `var/cache`, `var/log`, `var/view_preprocessed`, `generated`, `pub/static`, `_ide_helper*.php`, `.phpstorm.meta.php`) | list of glob patterns |
| `extend_exclude` | `[]` | extra glob patterns appended to `exclude` |
| `respect_gitignore` | `true` | `false` |
| `syntax_errors` | `skip_file` | `format_around`: hide the fewest unparseable lines behind placeholders, format the rest, and restore them in place |

## Skipping files and regions

- Default ignores skip `vendor/`, `node_modules/`, hidden folders, common
  framework caches/generated directories, `*.blade.php` (unless
  `blade_templates = true`), and files marked `@generated` or
  `<auto-generated` in their opening comments.
- `.gitignore` (inside a git repo, when `respect_gitignore = true`) and
  `.prettyphpignore` files are honored in gitignore syntax.
- `// prettyphp-ignore` leaves the next statement or member untouched.
- `// prettyphp-ignore-start` ... `// prettyphp-ignore-end` leaves a range
  untouched.
