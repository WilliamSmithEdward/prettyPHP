"""Replays every fuzz seed through the properties fuzz/fuzz_formatter.py checks."""

from pathlib import Path

import pytest

from prettyphp import FormattingError, PHPSyntaxError, Settings, format_source

CORPUS = Path(__file__).parent / "fuzz_corpus" / "php"
SEEDS = sorted(CORPUS.iterdir())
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


def test_corpus_is_not_empty() -> None:
    assert SEEDS


@pytest.mark.parametrize("variant", range(len(VARIANTS)))
@pytest.mark.parametrize("seed", SEEDS, ids=lambda path: path.name)
def test_seed_formats_stably(seed: Path, variant: int) -> None:
    text = seed.read_bytes().decode("utf-8", errors="replace")
    settings = VARIANTS[variant]
    try:
        output = format_source(text, settings)
    except (PHPSyntaxError, FormattingError):
        return
    assert format_source(output, settings) == output
