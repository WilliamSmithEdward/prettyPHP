from __future__ import annotations

import pytest

from prettyphp import Settings
from prettyphp.syntax import build
from prettyphp.verify import VerificationError, verify


def test_verifier_catches_semantic_change() -> None:
    before = build("<?php\n$x = 1 + 2;\n")
    after = build("<?php\n$x = 1 - 2;\n")
    with pytest.raises(VerificationError):
        verify(before, after, Settings())


def test_verifier_catches_dropped_comment() -> None:
    before = build("<?php\n// keep me\n$x = 1;\n")
    after = build("<?php\n$x = 1;\n")
    with pytest.raises(VerificationError, match="comments changed"):
        verify(before, after, Settings())


def test_verifier_enforces_disabled_rewrites() -> None:
    before = build("<?php\n$a = array(1, 2);\n")
    after = build("<?php\n$a = [1, 2];\n")
    # Allowed when array_syntax = "short".
    verify(before, after, Settings())
    # Rejected when array_syntax = "preserve".
    with pytest.raises(VerificationError):
        verify(before, after, Settings().with_values({"array_syntax": "preserve"}))
