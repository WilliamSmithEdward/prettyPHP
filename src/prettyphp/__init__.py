"""prettyphp: an opinionated, fully configurable PHP formatter."""

from __future__ import annotations

from prettyphp.config import settings_for
from prettyphp.formatter import FormatResult, FormattingError, format_details, format_source
from prettyphp.parsing import PHPSyntaxError
from prettyphp.settings import PRESETS, Settings, SettingsError

__version__ = "1.0.1"

__all__ = [
    "PRESETS",
    "FormatResult",
    "FormattingError",
    "PHPSyntaxError",
    "Settings",
    "SettingsError",
    "__version__",
    "format_details",
    "format_source",
    "settings_for",
]
