from __future__ import annotations

import pytest

from prettyphp.settings import DRUPAL_INCLUDE, PRESETS, Settings, SettingsError


def test_defaults_match_design() -> None:
    s = Settings()
    assert s.indent_style == "space"
    assert s.indent_size == 4
    assert s.max_line_length == 120
    assert s.brace_style == "allman"
    assert s.continuation_keywords == "blank_line"
    assert s.trailing_commas == "remove"
    assert s.closing_tag == "remove"
    assert s.array_syntax == "short"
    assert s.elseif_style == "elseif"
    assert s.keyword_case == "lower"
    assert s.hash_comments == "preserve"
    assert s.quote_style == "preserve"
    assert s.yoda_conditions == "preserve"
    assert s.blade_templates is False
    assert s.mixed_html == "format_php"


def test_all_presets_load_cleanly() -> None:
    for name in PRESETS:
        s = Settings.from_preset(name)
        assert s.preset == name
    assert Settings.from_preset("per").brace_style == "mixed"
    assert Settings.from_preset("per").trailing_commas == "add"
    assert Settings.from_preset("laravel").quote_style == "single"
    assert Settings.from_preset("laravel").space_after_not is True
    assert Settings.from_preset("symfony").space_around_concat is False
    assert Settings.from_preset("symfony").yoda_conditions == "always"
    assert Settings.from_preset("wordpress").indent_style == "tab"
    assert Settings.from_preset("wordpress").space_inside_parens is True
    assert Settings.from_preset("wordpress").space_inside_brackets is True
    assert Settings.from_preset("drupal").indent_size == 2
    assert Settings.from_preset("drupal").include == DRUPAL_INCLUDE


def test_with_values_kebab_and_validation() -> None:
    s = Settings().with_values({"max-line-length": "100", "align-array-arrows": "true", "preset": "per"})
    assert s.preset == "per"
    assert s.max_line_length == 100
    assert s.align_array_arrows is True

    with pytest.raises(SettingsError, match="did you mean"):
        Settings().with_values({"brace_styl": "kr"})

    with pytest.raises(SettingsError, match="unknown preset"):
        Settings.from_preset("unknown")

    with pytest.raises(SettingsError, match="positive number"):
        Settings().with_values({"indent_size": 0})

    custom_mods = Settings().with_values({"modifier_order": "public,static,readonly"})
    assert custom_mods.modifiers == ("public", "static", "readonly")
