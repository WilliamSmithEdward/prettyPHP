"""Every formatting setting, built-in presets, defaults, and validation.

DESIGN.md describes every setting and preset. ``Settings.with_values``
validates a mapping of setting names to values and raises ``SettingsError``
naming the first problem, with close-match suggestions for unknown names.
"""

from __future__ import annotations

import dataclasses
import difflib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

PER_MODIFIER_ORDER = (
    "final",
    "abstract",
    "public",
    "protected",
    "private",
    "readonly",
    "static",
)

VISIBILITY_FIRST_MODIFIER_ORDER = (
    "public",
    "protected",
    "private",
    "final",
    "abstract",
    "static",
    "readonly",
)

_KNOWN_MODIFIERS = frozenset(PER_MODIFIER_ORDER)

DEFAULT_INCLUDE: tuple[str, ...] = ("*.php", "*.phtml")
DRUPAL_INCLUDE: tuple[str, ...] = (
    "*.php",
    "*.phtml",
    "*.module",
    "*.inc",
    "*.install",
    "*.theme",
    "*.profile",
    "*.engine",
)
DEFAULT_EXCLUDE: tuple[str, ...] = (
    "vendor",
    "node_modules",
    "storage/framework",
    "bootstrap/cache",
    "var/cache",
    "var/log",
    "var/view_preprocessed",
    "generated",
    "pub/static",
    "_ide_helper.php",
    "_ide_helper_models.php",
    ".phpstorm.meta.php",
)

PRESETS: tuple[str, ...] = ("default", "per", "laravel", "symfony", "wordpress", "drupal")

PRESET_OVERRIDES: dict[str, dict[str, object]] = {
    "default": {},
    "per": {
        "brace_style": "mixed",
        "continuation_keywords": "same_line",
        "braces": "always",
        "use_order": "alphabetical_grouped",
        "trailing_commas": "add",
    },
    "laravel": {
        "brace_style": "mixed",
        "continuation_keywords": "same_line",
        "braces": "always",
        "use_order": "alphabetical",
        "trailing_commas": "add",
        "quote_style": "single",
        "space_after_not": True,
    },
    "symfony": {
        "brace_style": "mixed",
        "continuation_keywords": "same_line",
        "braces": "always",
        "use_order": "alphabetical_grouped",
        "trailing_commas": "add",
        "quote_style": "single",
        "space_around_concat": False,
        "yoda_conditions": "always",
    },
    "wordpress": {
        "indent_style": "tab",
        "brace_style": "kr",
        "continuation_keywords": "same_line",
        "space_inside_parens": True,
        "space_inside_brackets": True,
        "align_assignments": True,
        "align_array_arrows": True,
        "yoda_conditions": "always",
        "array_syntax": "preserve",
    },
    "drupal": {
        "indent_size": 2,
        "max_line_length": 80,
        "brace_style": "kr",
        "continuation_keywords": "same_line",
        "braces": "always",
        "include": DRUPAL_INCLUDE,
    },
}


_PRESET_MANAGED_KEYS: frozenset[str] = frozenset(
    key for overrides in PRESET_OVERRIDES.values() for key in overrides
)


class SettingsError(ValueError):
    """Raised when a setting name, preset, or value is invalid."""


@dataclass(frozen=True)
class Settings:
    preset: str = "default"

    # Whitespace and files
    indent_style: str = "space"
    indent_size: int = 4
    max_line_length: int = 120
    end_of_line: str = "preserve"
    charset: str = "preserve"
    insert_final_newline: bool = True
    trim_trailing_whitespace: bool = True
    php_version: str = "auto"

    # File header, namespaces, and imports
    closing_tag: str = "remove"
    declare_placement: str = "blank_line"
    declare_equal_spacing: str = "none"
    namespace_style: str = "unbracketed"
    use_order: str = "alphabetical"
    group_use: str = "expand"

    # Braces and control structures
    brace_style: str = "allman"
    continuation_keywords: str = "blank_line"
    braces: str = "preserve"
    empty_bodies: str = "inline"
    elseif_style: str = "elseif"
    switch_case_indent: bool = True
    switch_case_blank_lines: bool = True

    # Blank lines
    member_blank_lines: str = "group_fields"
    blank_lines_around_blocks: bool = True
    max_blank_lines: int = 1

    # Line breaking and wrapping
    argument_wrap: str = "one_per_line"
    chain_break_threshold: int = 2
    binary_wrap: str = "before_operator_paren_own_line"
    ternary_wrap: str = "before"
    lambda_body: str = "hug"
    promoted_constructor_wrap: str = "always"
    initializer_break_threshold: int = 2
    simple_lists_inline: bool = True
    trailing_commas: str = "remove"

    # PHP spacing
    space_around_concat: bool = True
    space_after_cast: bool = True
    space_after_not: bool = False
    space_before_closure_paren: bool = True
    space_before_arrow_fn_paren: bool = False
    space_inside_parens: bool = False
    space_inside_brackets: bool = False
    space_around_type_operators: bool = False

    # Alignment
    align_assignments: bool = False
    align_array_arrows: bool = False
    align_match_arms: bool = False

    # Syntax rewrites
    array_syntax: str = "short"
    keyword_case: str = "lower"
    modifier_order: tuple[str, ...] | str = "per"
    attributes: str = "separate"
    parentheses: str = "remove_obvious"
    hash_comments: str = "preserve"
    quote_style: str = "preserve"
    yoda_conditions: str = "preserve"

    # Comments
    comment_space: bool = True
    comment_wrap: bool = True

    # Templates, discovery, and safety
    mixed_html: str = "format_php"
    blade_templates: bool = False
    include: tuple[str, ...] = DEFAULT_INCLUDE
    exclude: tuple[str, ...] = DEFAULT_EXCLUDE
    extend_exclude: tuple[str, ...] = ()
    respect_gitignore: bool = True
    syntax_errors: str = "skip_file"

    @classmethod
    def from_preset(cls, name: str, source: str = "settings") -> Settings:
        preset_name = _validate_preset(name, source)
        return cls().apply_preset(preset_name, source)

    def apply_preset(self, name: str, source: str = "settings") -> Settings:
        preset_name = _validate_preset(name, source)
        defaults = Settings()
        changes: dict[str, object] = {key: getattr(defaults, key) for key in _PRESET_MANAGED_KEYS}
        changes["preset"] = preset_name
        changes.update(PRESET_OVERRIDES[preset_name])
        return dataclasses.replace(self, **changes)  # type: ignore[arg-type]

    def with_values(self, values: Mapping[str, object], source: str = "settings") -> Settings:
        current = self
        normalized = {name.replace("-", "_"): value for name, value in values.items()}
        if "preset" in normalized:
            current = current.apply_preset(str(normalized["preset"]), source)
        changes: dict[str, object] = {}
        for key, value in normalized.items():
            if key == "preset":
                continue
            if key not in _FIELDS:
                raise SettingsError(f"{source}: unknown setting {key!r}{_suggest(key, _FIELDS)}")
            changes[key] = _validate(key, value, source)
        return dataclasses.replace(current, **changes)  # type: ignore[arg-type]

    @property
    def width(self) -> int:
        return self.max_line_length if self.max_line_length > 0 else 1_000_000

    @property
    def indent_unit(self) -> str:
        return "\t" if self.indent_style == "tab" else " " * self.indent_size

    @property
    def all_excludes(self) -> tuple[str, ...]:
        return (*self.exclude, *self.extend_exclude)

    @property
    def modifiers(self) -> tuple[str, ...] | None:
        if self.modifier_order == "preserve":
            return None
        if self.modifier_order == "per":
            return PER_MODIFIER_ORDER
        if self.modifier_order == "visibility_first":
            return VISIBILITY_FIRST_MODIFIER_ORDER
        assert isinstance(self.modifier_order, tuple)
        return self.modifier_order


_CHOICES: dict[str, tuple[str, ...]] = {
    "preset": PRESETS,
    "indent_style": ("space", "tab"),
    "end_of_line": ("preserve", "lf", "crlf", "cr"),
    "charset": ("preserve", "utf-8", "utf-8-bom"),
    "closing_tag": ("remove", "preserve"),
    "declare_placement": ("blank_line", "same_line", "next_line", "preserve"),
    "declare_equal_spacing": ("none", "space"),
    "namespace_style": ("unbracketed", "bracketed", "preserve"),
    "use_order": ("alphabetical", "alphabetical_grouped", "preserve"),
    "group_use": ("expand", "preserve"),
    "brace_style": ("allman", "kr", "mixed"),
    "continuation_keywords": ("blank_line", "new_line", "same_line"),
    "braces": ("preserve", "always", "single_line_only"),
    "empty_bodies": ("inline", "allman"),
    "elseif_style": ("elseif", "else_if", "preserve"),
    "member_blank_lines": ("group_fields", "all", "preserve"),
    "argument_wrap": ("one_per_line", "one_per_line_close_on_last", "fill", "align"),
    "binary_wrap": ("before_operator_paren_own_line", "before_operator", "after_operator"),
    "ternary_wrap": ("before", "after", "always"),
    "lambda_body": ("hug", "argument"),
    "promoted_constructor_wrap": ("always", "threshold", "overflow"),
    "trailing_commas": ("remove", "add", "preserve"),
    "array_syntax": ("short", "long", "preserve"),
    "keyword_case": ("lower", "preserve"),
    "attributes": ("separate", "combine", "preserve"),
    "parentheses": ("remove_obvious", "remove_redundant", "preserve"),
    "hash_comments": ("preserve", "slash"),
    "quote_style": ("preserve", "single"),
    "yoda_conditions": ("preserve", "always", "never"),
    "mixed_html": ("format_php", "skip_file"),
    "syntax_errors": ("skip_file", "format_around"),
}

_LIST_FIELDS = frozenset({"include", "exclude", "extend_exclude"})
_FIELDS = {f.name: f for f in dataclasses.fields(Settings)}


def _suggest(name: str, choices: Sequence[str] | Mapping[str, object]) -> str:
    match = difflib.get_close_matches(name, list(choices), n=1)
    return f" (did you mean {match[0]!r}?)" if match else ""


def _validate_preset(name: object, source: str) -> str:
    text = str(name).strip().lower().replace("-", "_")
    if text not in PRESETS:
        raise SettingsError(f"{source}: unknown preset {name!r}{_suggest(text, PRESETS)}")
    return text


def _validate(key: str, value: object, source: str) -> object:
    default = getattr(Settings(), key)
    where = f"{source}: {key}"
    if key == "modifier_order":
        if isinstance(value, str):
            low = value.strip().lower().replace("-", "_")
            if low in ("per", "visibility_first", "preserve"):
                return low
            names: Sequence[object] = [part.strip() for part in value.split(",") if part.strip()]
        elif isinstance(value, (list, tuple)):
            names = value
        else:
            raise SettingsError(f"{where} must be 'per', 'visibility_first', 'preserve', or a list of modifiers")
        if not names:
            raise SettingsError(f"{where} must not be empty")
        order = tuple(str(name).strip().lower() for name in names)
        unknown = [name for name in order if name not in _KNOWN_MODIFIERS]
        if unknown:
            raise SettingsError(f"{where}: unknown modifier {unknown[0]!r}{_suggest(unknown[0], sorted(_KNOWN_MODIFIERS))}")
        return order
    if key == "php_version":
        text = str(value).strip().lower()
        if text in ("auto", "latest"):
            return text
        try:
            float(text)
        except ValueError:
            raise SettingsError(f"{where} must be 'auto', 'latest', or a version such as '8.2'") from None
        return text
    if key in _LIST_FIELDS:
        if isinstance(value, str):
            return tuple(part.strip() for part in value.split(",") if part.strip())
        if isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value):
            return tuple(value)
        raise SettingsError(f"{where} must be a list of glob strings")
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            return value.strip().lower() == "true"
        raise SettingsError(f"{where} must be true or false")
    if isinstance(default, int):
        if isinstance(value, bool):
            raise SettingsError(f"{where} must be a whole number")
        try:
            number = int(str(value))
        except ValueError:
            raise SettingsError(f"{where} must be a whole number") from None
        if number < 0 or (key == "indent_size" and number == 0):
            raise SettingsError(f"{where} must be a positive number")
        return number
    text = str(value).strip().lower() if key == "charset" else str(value).strip().lower().replace("-", "_")
    choices = _CHOICES.get(key)
    if choices is not None and text not in choices:
        raise SettingsError(f"{where} must be one of {', '.join(choices)}{_suggest(text, choices)}")
    return text
