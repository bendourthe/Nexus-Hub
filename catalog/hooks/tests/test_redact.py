"""Tests for catalog/hooks/_redact.py (v4.16.3)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

HOOKS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HOOKS_DIR))

import _redact  # noqa: E402

# One fixture string per secret-scan pattern, built so no real secret is committed.
SAMPLES = {
    "AKIA[0-9A-Z]{16}": "AKIA" + "ABCDEFGHIJKLMNOP",
    "sk-[a-zA-Z0-9]{20,}": "sk-" + "a1b2c3d4e5f6g7h8i9j0k1",
    "ghp_[a-zA-Z0-9]{36,}": "ghp_" + "a" * 36,
    "gho_[a-zA-Z0-9]{36,}": "gho_" + "b" * 36,
    "ghs_[a-zA-Z0-9]{36,}": "ghs_" + "c" * 36,
    "ghr_[a-zA-Z0-9]{36,}": "ghr_" + "d" * 36,
    "xoxb-[0-9a-zA-Z-]{20,}": "xoxb-" + "1" * 22,
    "xoxp-[0-9a-zA-Z-]{20,}": "xoxp-" + "2" * 22,
    "xoxa-[0-9a-zA-Z-]{20,}": "xoxa-" + "3" * 22,
    "-----BEGIN RSA PRIVATE KEY-----": "-----BEGIN RSA PRIVATE KEY-----\nMIIB\n-----END RSA PRIVATE KEY-----",
    "-----BEGIN EC PRIVATE KEY-----": "-----BEGIN EC PRIVATE KEY-----\nMHcC\n-----END EC PRIVATE KEY-----",
    "-----BEGIN PRIVATE KEY-----": "-----BEGIN PRIVATE KEY-----\nMIIE\n-----END PRIVATE KEY-----",
    "-----BEGIN OPENSSH PRIVATE KEY-----": "-----BEGIN OPENSSH PRIVATE KEY-----\nb3Bl\n-----END OPENSSH PRIVATE KEY-----",
}


def _scan_patterns() -> set[str]:
    sh = (HOOKS_DIR / "secret-scan.sh").read_text(encoding="utf-8")
    ps1 = (HOOKS_DIR / "secret-scan.ps1").read_text(encoding="utf-8")
    from_sh = set(re.findall(r"^\s*'(.+?):::", sh, re.M))
    from_ps1 = set(re.findall(r"Pattern = '(.+?)';", ps1))
    assert from_sh == from_ps1, "secret-scan siblings disagree"
    return from_sh


def test_every_secret_scan_pattern_is_listed_here() -> None:
    assert _scan_patterns() <= {p for p, _ in _redact.PATTERNS}
    assert _scan_patterns() == set(SAMPLES), "add a sample for any new secret-scan pattern"


@pytest.mark.parametrize("pattern", sorted(SAMPLES))
def test_every_secret_scan_pattern_fixture_is_redacted(pattern: str) -> None:
    sample = SAMPLES[pattern]
    out = _redact.redact("before %s after" % sample)
    assert "[REDACTED:" in out and out.startswith("before ") and out.endswith(" after")
    body = sample.splitlines()[1] if "\n" in sample else sample
    assert body not in out


def test_assignment_values_are_redacted_but_the_key_name_stays() -> None:
    out = _redact.redact('password = "hunter2hunter2" and TOKEN: \'abcdefghijkl\'')
    assert "hunter2" not in out and "abcdefghijkl" not in out
    assert "password = [REDACTED:assignment]" in out


def test_bearer_token_is_redacted() -> None:
    assert "abcdefghijklmnopqrstuvwxyz" not in _redact.redact("Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123")


def test_plain_text_is_untouched_and_empty_stays_empty() -> None:
    assert _redact.redact("fix the failing parser test") == "fix the failing parser test"
    assert _redact.redact("") == ""


@pytest.mark.parametrize("bad", [None, 5, b"bytes", ["a"]])
def test_non_text_input_raises(bad: object) -> None:
    with pytest.raises(TypeError):
        _redact.redact(bad)  # type: ignore[arg-type]
