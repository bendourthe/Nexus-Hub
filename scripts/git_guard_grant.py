#!/usr/bin/env python3
"""Approve-once for a git command the git guard blocked (v4.15.28).

The git guard (catalog/hooks/git-guardrails.{sh,ps1}) blocks a dangerous git command and
prints it in its block message, which the host shows the user. This helper lets the user
allow that exact command once, with one approving reply, without turning the guard off:

1. `guard` (called by the guard on an eligible block): when this session holds an unexpired
   grant for this exact command, it consumes the grant and exits 0 (allow once). Otherwise
   it records a sealed pending entry for the session and command and exits 1 (stay blocked).
2. `observe_prompt` (called by the user-prompt hook core, completion_gate.py capture): when
   the user's prompt means approval (approval_binding.classify_reply, v4.15.30) and it is the first
   prompt since the pending command was shown, it writes a sealed one-time grant that
   expires after 15 minutes. Any other prompt shows the command again in the hook's
   systemMessage, so the next prompt may approve it; a decline word drops it.

Only the user-prompt hook writes a grant, and it runs on a prompt the user typed. Entries
are sealed with the run secret and kept under `runs/git-grants/`, which the
approval-mode-guard hook protects from agent tool calls. A process running as the same
operating-system account outside a guarded tool call can still forge them (known gap
DF-19, the same boundary as approval rounds).

Approve-once runs only under Claude Code (`approval_binding.detect_host`), the host whose
transcript is verified to show the user a hook's block message. Elsewhere the guard blocks
exactly as before and no pending entry is written.

Exit codes for `guard`: 0 allowed once, 1 blocked with a pending entry (the guard tells the
user how to approve it), 2 blocked with approve-once unavailable on this host, 3 unavailable.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import hmac
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import approval_binding  # installed beside this file

GRANT_SECONDS = 15 * 60
PENDING_SECONDS = 15 * 60
SHOWN_COMMAND_LIMIT = 2000


def runs_dir() -> Path:
    override = os.environ.get("NEXUS_HUB_RUNS_DIR")
    home = Path(os.environ.get("USERPROFILE") or os.environ.get("HOME") or Path.home())
    return Path(override) if override else home / ".nexus-hub" / "runs"


def command_digest(command: str) -> str:
    """One digest for the same command from either shell: no CR, no outer whitespace."""
    return hashlib.sha256(command.replace("\r", "").strip().encode("utf-8")).hexdigest()


def _path(runs: Path, kind: str, session: str) -> Path:
    return runs / "git-grants" / f"{kind}-{hashlib.sha256(session.encode('utf-8')).hexdigest()}.json"


def _seal(secret: bytes, body: dict) -> str:
    fields = {key: value for key, value in body.items() if key != "mac"}
    return hmac.new(secret, approval_binding.canonical(fields), hashlib.sha256).hexdigest()


def _write(path: Path, secret: bytes, body: dict) -> None:
    body = dict(body)
    body["mac"] = _seal(secret, body)
    approval_binding._write_private(path, body)


def _read(path: Path, secret: bytes, session: str) -> dict | None:
    """The sealed entry for `session`, or None (a damaged or foreign entry is removed)."""
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, UnicodeDecodeError):
        path.unlink(missing_ok=True)
        return None
    if (not isinstance(body, dict) or body.get("session") != session
            or not hmac.compare_digest(str(body.get("mac", "")), _seal(secret, body))):
        path.unlink(missing_ok=True)
        return None
    return body


def guard(runs: Path, secret: bytes, session: str, command: str, *, now: float | None = None) -> bool:
    """Consume a matching grant (True) or record the command as pending (False)."""
    now = time.time() if now is None else now
    wanted = command_digest(command)
    grant_path = _path(runs, "grant", session)
    grant = _read(grant_path, secret, session)
    if grant is not None:
        grant_path.unlink(missing_ok=True)  # one use, whatever it matched
        if grant.get("command_sha256") == wanted and now <= float(grant.get("expires", 0)):
            return True
    _write(_path(runs, "pending", session), secret, {
        "session": session, "command_sha256": wanted, "command": command.replace("\r", "").strip(),
        "shown_at": now})
    return False


def _visible(command: str) -> str:
    text = "".join(ch if ch.isprintable() else f"\\x{ord(ch):02x}" if ord(ch) < 256 else "?" for ch in command)
    return text if len(text) <= SHOWN_COMMAND_LIMIT else text[:SHOWN_COMMAND_LIMIT] + " ..."


def observe_prompt(runs: Path, secret: bytes, session: str, prompt: str, *, now: float | None = None) -> str | None:
    """Turn the user's reply into a grant, a decline or a reminder; return the systemMessage."""
    now = time.time() if now is None else now
    pending_path = _path(runs, "pending", session)
    pending = _read(pending_path, secret, session)
    if pending is None:
        return None
    if now - float(pending.get("shown_at", 0)) > PENDING_SECONDS:
        pending_path.unlink(missing_ok=True)
        return None
    shown = _visible(str(pending.get("command", "")))
    # Judged by meaning (v4.15.30): any reply that means a plain yes or no counts.
    word = approval_binding.canonical_reply_word(prompt)
    if word is None:
        row = {"prompt": approval_binding.digest(prompt), "trimmed": approval_binding.exact_digest(prompt)}
        word = approval_binding.reply_of(row)
    if word in approval_binding.APPROVE_REPLIES:
        pending_path.unlink(missing_ok=True)
        _write(_path(runs, "grant", session), secret, {
            "session": session, "command_sha256": pending["command_sha256"], "expires": now + GRANT_SECONDS})
        return (f"[Nexus-Hub: git-guardrails] You approved this exact git command once (valid 15 minutes): {shown}. "
                "The agent may now run it again; any other command stays blocked.")
    if word in approval_binding.DECLINE_REPLIES:
        pending_path.unlink(missing_ok=True)
        return f"[Nexus-Hub: git-guardrails] Declined. This git command stays blocked: {shown}"
    pending["shown_at"] = now
    _write(pending_path, secret, pending)
    return (f"[Nexus-Hub: git-guardrails] A blocked git command is waiting: {shown}. "
            "To allow it once, approve it in your next message (for example \"approve\" or \"yes, go ahead\"); "
            "anything else keeps it blocked.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    one = sub.add_parser("guard", help="consume a grant or record the command as pending (stdin: base64 command)")
    one.add_argument("--session", required=True)
    args = parser.parse_args(argv)
    try:
        command = base64.b64decode(sys.stdin.buffer.read().strip(), validate=True).decode("utf-8")
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return 3
    if not args.session or not command.strip() or approval_binding.runner_launched():
        return 3
    if approval_binding.detect_host() != "claude":
        return 2
    runs = runs_dir()
    try:
        secret = approval_binding.run_secret(runs, create=True)
        return 0 if secret and guard(runs, secret, args.session, command) else 1
    except OSError:
        return 3


if __name__ == "__main__":
    sys.exit(main())
