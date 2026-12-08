#!/usr/bin/env python3
"""Write a turn-end hook's documented "do not stop yet" output for each host.

Shared by completion_gate.py and deck_gate.py. No import-time side effects:
importing this module starts no process and changes no global default, so a
default-on hook can depend on it without inheriting completion_gate.py's
process policy. The format names are a contract with the typed plugins
(OpenCode, OpenClaw, Pi, Hermes) and with docs/policy/completion-levers.json.
"""

from __future__ import annotations

import json
import os
import sys

FORMATS = (
    "top-level-block",
    "vscode-hook-specific-output",
    "cursor-followup-message",
    "antigravity-continue",
    "gemini-deny",
    "exit-2",
    "plugin",
)


def resolve_format(payload: dict) -> str:
    explicit = os.environ.get("NEXUS_GATE_FORMAT", "")
    if explicit in FORMATS:
        return explicit
    if "cursor_version" in payload:
        return "cursor-followup-message"
    if str(payload.get("hook_event_name", "")) == "AfterAgent":
        return "gemini-deny"
    # Kimi's documented base payload carries session_title and client_type, which
    # no other supported host sends; its hook schema has no env field to set the
    # format, and exit 2 is its documented continuation.
    if "client_type" in payload and "session_title" in payload:
        return "exit-2"
    return "top-level-block"


def emit_continue(fmt: str, reason: str, source: str = "completion-gate") -> int:
    """Write the platform's documented refuse-the-stop output; return the exit code."""
    reason = f"[Nexus-Hub: {source}] {reason}"
    if fmt == "exit-2":
        print(reason, file=sys.stderr)
        return 2
    shapes = {
        "top-level-block": {"decision": "block", "reason": reason},
        "vscode-hook-specific-output": {
            "hookSpecificOutput": {
                "hookEventName": "Stop",
                "decision": "block",
                "reason": reason,
            }
        },
        "cursor-followup-message": {"followup_message": reason},
        "antigravity-continue": {"decision": "continue", "reason": reason},
        "gemini-deny": {"decision": "deny", "reason": reason},
        # Typed plugins (OpenCode, OpenClaw, Pi, Hermes) translate this into
        # their own continuation call.
        "plugin": {"decision": "continue", "reason": reason},
    }
    sys.stdout.write(json.dumps(shapes[fmt]) + "\n")
    return 0
