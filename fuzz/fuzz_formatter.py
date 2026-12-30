"""Coverage-guided fuzzing of the parser and the formatter on arbitrary text.

  format    format_source() with the default settings returns, or refuses
            the input with PHPSyntaxError or FormattingError, never fails
            any other way, and its output formats to itself again. The input
            bytes are the source, as UTF-8.
  settings  The same, under the settings variant the first input byte picks;
            the rest is the source.

    python fuzz/fuzz_formatter.py <target> [libFuzzer options] [corpus dirs]
    python fuzz/fuzz_formatter.py format -max_total_time=60 tests/fuzz_corpus/php

The .github/workflows/fuzz.yml workflow runs each target from
tests/fuzz_corpus/php. A finding becomes a seed there, which
tests/test_fuzz_corpus.py replays on every CI run.
"""

import sys

import atheris

with atheris.instrument_imports():
    from prettyphp import FormattingError, PHPSyntaxError, Settings, format_source

VARIANTS = [
    Settings(),
    Settings.from_preset("per"),
    Settings.from_preset("wordpress"),
    Settings.from_preset("drupal"),
    Settings().with_values(
        {
            "max_line_length": 40,
            "argument_wrap": "fill",
            "parentheses": "remove_redundant",
            "quote_style": "single",
            "hash_comments": "slash",
            "yoda_conditions": "always",
            "trailing_commas": "add",
            "braces": "always",
            "attributes": "combine",
            "chain_break_threshold": 0,
        }
    ),
    Settings().with_values(
        {
            "blade_templates": True,
            "brace_style": "kr",
            "continuation_keywords": "same_line",
            "namespace_style": "bracketed",
            "array_syntax": "long",
            "align_assignments": True,
            "align_array_arrows": True,
            "align_match_arms": True,
        }
    ),
]


def check(text, settings):
    try:
        output = format_source(text, settings)
    except (PHPSyntaxError, FormattingError):
        return
    if format_source(output, settings) != output:
        raise AssertionError("formatting the output changes it again")


def fuzz_format(data):
    check(data.decode("utf-8", errors="replace"), VARIANTS[0])


def fuzz_settings(data):
    if not data:
        return
    check(data[1:].decode("utf-8", errors="replace"), VARIANTS[data[0] % len(VARIANTS)])


TARGETS = {"format": fuzz_format, "settings": fuzz_settings}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in TARGETS:
        sys.exit(f"usage: fuzz_formatter.py <{'|'.join(TARGETS)}> [libFuzzer options]")
    atheris.Setup([sys.argv[0], *sys.argv[2:]], TARGETS[sys.argv[1]])
    atheris.Fuzz()


if __name__ == "__main__":
    main()
