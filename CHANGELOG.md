# Changelog

Each release's section becomes the body of its GitHub release.

## [1.0.1] - 2026-12-30

The first published release on PyPI and GitHub, including all features from
`1.0.0` plus a fuzzing fix found before publication:

- Comments on the closing line of an own-line block comment (such as
  `/** ... */ // note` or `/** ... */# note`) stay attached after the block
  comment instead of attaching as trailing comments to an earlier token.
  Found by Atheris fuzzing, with regression seeds added to
  `tests/fuzz_corpus/php`.

## [1.0.0] - 2026-12-30

The first release: an opinionated, fully configurable formatter for PHP,
written in Python with `tree-sitter-php` and no PHP runtime dependency.

- Prettier-style whole-file AST reprinter covering PHP 5.3 through PHP 8.5:
  Allman braces, 4-space indentation, 120-column line width, blank lines
  before `else`/`elseif`/`catch`/`finally`/`do ... while`, blank lines
  around block statements, grouped fields and separated bodied members,
  method-chain breaking, promoted constructor wrapping, associative array
  breaking, `match` expressions, attributes, enums, asymmetric visibility,
  property hooks, and the PHP 8.5 pipe operator.
- Configurable on/off/preserve rules with built-in presets for `default`,
  `per` (PER Coding Style 2.0 / PSR-12), `laravel`, `symfony`, `wordpress`,
  and `drupal`, plus per-glob `[[overrides]]`, `extend`, and `.editorconfig`
  support.
- Checked syntax rewrites with independent verification in `verify.py`:
  unbracketed namespaces, expanded and sorted `use` imports, short or long
  array syntax, lowercase keywords and primitive types, canonical modifier
  order, separated or combined attributes, obvious or redundant parenthesis
  removal, `elseif` normalization, `#` to `//` comments, single-quote
  normalization, trailing commas, Yoda conditions, and closing `?>` removal.
- Mixed PHP/HTML templates (`<?php ... ?>`, `<?= ... ?>`, alternative
  syntax) and optional Laravel Blade templates (`blade_templates = true`)
  format PHP islands while leaving surrounding HTML and Blade text verbatim.
- `syntax_errors = "format_around"` formats around isolated syntax-error
  lines without modifying unparseable lines.
- CLI (`prettyphp format`, `check`, `diff`, `config`, `init`, stdin `-`, and
  `composer.json` autoload discovery), framework/generated ignore defaults,
  `.gitignore` and `.prettyphpignore` handling, `// prettyphp-ignore`
  directives, atomic temporary-file writes, and full canonical AST +
  comment-word verification before every write.
