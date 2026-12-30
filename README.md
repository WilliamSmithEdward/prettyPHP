# prettyphp

[![PyPI version](https://img.shields.io/pypi/v/prettyphp)](https://pypi.org/project/prettyphp/)
[![Python versions](https://img.shields.io/pypi/pyversions/prettyphp)](https://pypi.org/project/prettyphp/)
[![Downloads](https://static.pepy.tech/badge/prettyphp/month)](https://pepy.tech/projects/prettyphp)
[![CI](https://github.com/WilliamSmithEdward/prettyPHP/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/WilliamSmithEdward/prettyPHP/actions/workflows/ci.yml)
[![Security](https://github.com/WilliamSmithEdward/prettyPHP/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/WilliamSmithEdward/prettyPHP/actions/workflows/security.yml)
[![Malware scan](https://github.com/WilliamSmithEdward/prettyPHP/actions/workflows/malware-scan.yml/badge.svg?branch=main)](https://github.com/WilliamSmithEdward/prettyPHP/actions/workflows/malware-scan.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/WilliamSmithEdward/prettyPHP/badge)](https://scorecard.dev/viewer/?uri=github.com/WilliamSmithEdward/prettyPHP)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/WilliamSmithEdward/prettyPHP/blob/main/LICENSE)

An opinionated, fully configurable formatter for PHP, written in Python, in
the spirit of Prettier. It parses each file with
[tree-sitter](https://tree-sitter.github.io/) and reprints it in one
consistent layout: braces, indentation, line breaks, blank lines, spacing,
and configurable rewrites such as expanded sorted `use` imports, short
arrays, `elseif` normalization, and canonical modifier ordering. It needs no
PHP runtime.

Before:

```php
<?php
declare(strict_types = 1);
namespace Shop\Orders {
use Shop\Models\{Order, Line};
use DateTimeImmutable;
class OrderService {
    static private int $maxRetries=3;
    public function __construct(private readonly Logger $logger, private int $timeout = 30) {}
    public function ship(Order $order): void {
        if ($order === NULL) return;
        $tags = array('priority', 'paid');
        if ($order->isPaid()) { $this->send($order); } else if ($order->isPending()) { $this->hold($order); } else { $this->cancel($order); }
    }
}
}
?>
```

After `prettyphp format`:

```php
<?php

declare(strict_types=1);

namespace Shop\Orders;

use DateTimeImmutable;
use Shop\Models\Line;
use Shop\Models\Order;

class OrderService
{
    private static int $maxRetries = 3;

    public function __construct(
        private readonly Logger $logger,
        private int $timeout = 30
    )
    { }

    public function ship(Order $order): void
    {
        if ($order === null) return;

        $tags = ['priority', 'paid'];

        if ($order->isPaid())
        {
            $this->send($order);
        }

        elseif ($order->isPending())
        {
            $this->hold($order);
        }

        else
        {
            $this->cancel($order);
        }
    }
}
```

## Install

Python 3.11 or later.

```bash
pip install prettyphp
```

## Use

```bash
prettyphp format src/
prettyphp check src/
prettyphp diff Order.php
prettyphp config src/Order.php
prettyphp init
```

`format` rewrites files in place, `check` exits 1 when any file would
change, and `diff` prints a unified diff. `--write`, `--check`, and `--diff`
are aliases. Given one file and no command, the formatted file goes to
stdout; `-` formats stdin to stdout, with `--stdin-filepath` naming the path
whose settings apply.

A target can be a PHP file (`.php`, `.phtml`, or configured extensions), a
folder, or a `composer.json` (formatting its PSR-4, PSR-0, classmap, and
file autoload paths).

| Option | Meaning |
| --- | --- |
| `--preset NAME` | Start from a preset (`default`, `per`, `laravel`, `symfony`, `wordpress`, `drupal`). |
| `-o KEY=VALUE`, `--option` | Set one setting, over every settings file. Repeatable. |
| `--config FILE` | Use this settings file instead of searching for one. |
| `--no-ignore` | Do not skip what `.gitignore`, `.prettyphpignore`, or default framework skips list. |
| `--stdin-filepath PATH` | The path stdin stands for. |

Exit status: 0 when nothing needs to change, 1 when `check` or `diff` found
a file that would change, 2 when a file could not be read, parsed, or
formatted, or a setting is wrong.

From Python:

```python
from prettyphp import PHPSyntaxError, FormattingError, Settings, format_details, format_source

formatted = format_source(source)
per_style = format_source(source, Settings.from_preset("per"))
narrow = format_source(source, Settings().with_values({"max_line_length": 100}))

# format_details also reports lines left as written under format_around.
result = format_details(source, Settings().with_values({"syntax_errors": "format_around"}))
print(result.text, result.kept_lines)
```

## Presets and framework support

Every rule is configurable on/off/`preserve`, and built-in presets cover
common PHP ecosystems out of the box:

- `default`: 4 spaces, 120 cols, Allman braces, blank line before
  `else`/`elseif`/`catch`/`finally`/`do-while`, `trailing_commas = "remove"`,
  expanded sorted `use`, short arrays, PER spacing and modifier order.
- `per`: PER Coding Style 2.0 / PSR-12.
- `laravel`: PER base with Laravel / Pint conventions.
- `symfony`: PER base with Symfony CS conventions.
- `wordpress`: WordPress Coding Standards (tabs, K&R braces, spaces inside
  parens/brackets, aligned assignments and `=>`, Yoda conditions).
- `drupal`: Drupal Coding Standards (2 spaces, K&R braces, Drupal extensions
  `.module`, `.inc`, `.install`, `.theme`, `.profile`, `.engine`).

Mixed PHP/HTML templates (`<?php ... ?>`, `<?= ... ?>`, alternative syntax
`if (...): ... endif;`) format the PHP islands while keeping surrounding HTML
verbatim. Laravel Blade templates (`*.blade.php`) are skipped by default and
can be enabled with `blade_templates = true`.

## Configuration

Settings come from, highest precedence first:

1. Command-line options (`--preset`, `-o KEY=VALUE`);
2. Matching `[[overrides]]` in the active config file;
3. The nearest `.prettyphp.toml`, `prettyphp.toml`, or `[tool.prettyphp]` in
   `pyproject.toml` (following `extend` if set);
4. `.editorconfig`;
5. The selected preset and built-in defaults.

```toml
# .prettyphp.toml
preset = "default"
max_line_length = 120
align_array_arrows = true

[[overrides]]
files = ["templates/**/*.phtml"]
brace_style = "mixed"
```

Every setting, its default, and its alternatives are documented in
[DESIGN.md](https://github.com/WilliamSmithEdward/prettyPHP/blob/main/DESIGN.md).

## Skipping files and code

`vendor/`, `node_modules/`, hidden folders, common framework cache/generated
directories (`storage/framework/`, `bootstrap/cache/`, `var/cache/`,
`generated/`, `_ide_helper*.php`, `.phpstorm.meta.php`), `*.blade.php`
(unless `blade_templates = true`), and files marked `@generated` or
`<auto-generated` are skipped by default, along with `.gitignore` and
`.prettyphpignore`.

Inside a file, `// prettyphp-ignore` leaves the next statement or member as
written, and `// prettyphp-ignore-start` ... `// prettyphp-ignore-end` leaves
everything between them as written.

## Safety

Every formatted output is parsed again and compared with the input as
canonical syntax trees, accounting only for the rewrites allowed by the
settings, while verifying that comment words and surrounding HTML text are
unchanged. Any mismatch leaves the file untouched and reports an error.

## License

[MIT](https://github.com/WilliamSmithEdward/prettyPHP/blob/main/LICENSE)
