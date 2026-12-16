"""Executable redaction for text a hook writes to disk or re-injects (v4.16.3).

Implements the policy owned by the ``egress-redaction`` skill; this module only
applies it and does not restate it. Standard library only; the function is pure.

``PATTERNS`` repeats the secret patterns that ``secret-scan.sh`` and
``secret-scan.ps1`` enforce, and a catalog test fails when either sibling gains or
loses a pattern this list lacks, so the three cannot drift. ``EXTRA_PATTERNS`` is a
deliberate superset that redaction needs and blocking does not.

``redact(text)`` returns the text with each match replaced by ``[REDACTED:<kind>]``.
Empty text returns empty text. Non-text input raises ``TypeError``; callers treat
that as a redaction failure and fail closed.
"""

from __future__ import annotations

import re

# (regex, description) exactly as in secret-scan.sh / secret-scan.ps1.
PATTERNS: tuple[tuple[str, str], ...] = (
    (r"AKIA[0-9A-Z]{16}", "AWS Access Key ID"),
    (r"sk-[a-zA-Z0-9]{20,}", "API key (OpenAI/Stripe-style sk- prefix)"),
    (r"sk-ant-[A-Za-z0-9_-]{20,}", "Anthropic API key"),
    (r"AIza[0-9A-Za-z_-]{35}", "Google API key"),
    (r"ghp_[a-zA-Z0-9]{36,}", "GitHub Personal Access Token"),
    (r"gho_[a-zA-Z0-9]{36,}", "GitHub OAuth Token"),
    (r"ghs_[a-zA-Z0-9]{36,}", "GitHub Server Token"),
    (r"ghr_[a-zA-Z0-9]{36,}", "GitHub Refresh Token"),
    (r"xoxb-[0-9a-zA-Z-]{20,}", "Slack Bot Token"),
    (r"xoxp-[0-9a-zA-Z-]{20,}", "Slack User Token"),
    (r"xoxa-[0-9a-zA-Z-]{20,}", "Slack App Token"),
    (r"-----BEGIN RSA PRIVATE KEY-----", "RSA Private Key"),
    (r"-----BEGIN EC PRIVATE KEY-----", "EC Private Key"),
    (r"-----BEGIN PRIVATE KEY-----", "Private Key (PKCS#8)"),
    (r"-----BEGIN OPENSSH PRIVATE KEY-----", "OpenSSH Private Key"),
)

ASSIGNMENT = (
    r"(?i)\b(password|secret|token|api_key|apikey|auth_token|access_token)(\s*[:=]\s*)"
    r"([\"'])[^\"']{8,}[\"']?"
)
EXTRA_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{20,}", "Bearer token"),
    (r"sk-[A-Za-z0-9_-]{20,}", "API key (sk- prefix, including sk-proj- and sk-ant-)"),
    (r"github_pat_[A-Za-z0-9_]{22,}", "GitHub fine-grained token"),
    (r"://[^/\s:@]+:[^/\s@]+@", "URL credentials"),
    (r"(?i)(?<=[?&])(?:token|key|api_key|access_token|sig|signature|password)=[^&\s]+", "URL query token"),
    (r"[A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|API_KEY)=\S{8,}", "environment assignment"),
)
_KEY_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"
)
_COMPILED = tuple((re.compile(p), d) for p, d in (*PATTERNS, *EXTRA_PATTERNS))
_ASSIGN = re.compile(ASSIGNMENT)


def redact(text: str) -> str:
    """Return ``text`` with secrets replaced by ``[REDACTED:<kind>]``."""
    if not isinstance(text, str):
        raise TypeError("redact() takes text")
    if not text:
        return ""
    out = _KEY_BLOCK.sub("[REDACTED:private key]", text)
    for pattern, kind in _COMPILED:
        out = pattern.sub("[REDACTED:%s]" % kind, out)
    return _ASSIGN.sub(lambda m: "%s%s[REDACTED:assignment]" % (m.group(1), m.group(2)), out)
