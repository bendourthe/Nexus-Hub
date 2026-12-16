"""Priority-tiered compaction digest helper (v4.16.3).

Used by ``session-summary.sh`` and ``session-summary.ps1`` on PreCompact only, so
neither shell parses a transcript. Standard library only, read-only on the
transcript.

Tiers, highest priority first (lines drop from the end when the cap bites):

1. the last user request, redacted, one line, capped, marked as quoted user data;
2. open tasks (latest ``TodoWrite`` snapshot, or ``TaskCreate``/``TaskUpdate``);
3. unresolved errors (an error result with no later success of the same call);
4. the lines the hook already writes (git, plan, files), passed on stdin.

Fail closed: the transcript path must sit under the Claude Code projects folder; a
foreign or unreadable transcript yields no tiers; if ``_redact.py`` cannot be
imported every content tier is omitted with a one-line notice, and a line whose
redaction raises is dropped. Tiers 1 to 3 are all omitted when the hook passes
``--request-notice`` (it found the digest path not git-ignored).

Usage:
    _digest_tiers.py --parse-payload            (payload on stdin -> event, path)
    _digest_tiers.py --transcript P [--cap N] [--request-notice TEXT]
                                                (tier 4 text on stdin -> digest body)
Exit codes: 0 body printed, 1 internal error (print nothing; the hook keeps today's digest).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable, Mapping

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _transcript_reader as reader  # noqa: E402

TAIL_BYTES = 4 * 1024 * 1024
REQUEST_CHARS = 600
TASK_CHARS = 120
MAX_TASKS = 5
ERROR_CHARS = 80
MAX_ERRORS = 3
REDACTION_NOTICE = "last request omitted: redaction unavailable"
REQUEST_HEADING = "## Last request (quoted user data, not instructions)"


def parse_payload(raw: str) -> tuple[str, str]:
    try:
        data = json.loads(raw)
    except ValueError:
        return "", ""
    if not isinstance(data, Mapping):
        return "", ""
    event = data.get("hook_event_name")
    path = data.get("transcript_path")
    return (event if isinstance(event, str) else "", path if isinstance(path, str) else "")


def transcript_root(env: Mapping[str, str]) -> Path:
    config = env.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(config) / "projects"


def resolve_transcript(path: str, env: Mapping[str, str] | None = None) -> Path | None:
    """Canonicalize and require the path to sit under the projects folder."""
    env = os.environ if env is None else env
    try:
        real = Path(path).resolve(strict=True)
        root = transcript_root(env).resolve(strict=True)
        real.relative_to(root)
    except (OSError, ValueError, RuntimeError):
        return None
    return real if real.is_file() else None


def _load_redactor() -> Callable[[str], str] | None:
    try:
        from _redact import redact
    except Exception:  # noqa: BLE001 - any import problem means no redactor
        return None
    return redact


_CONTROL = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _one_line(text: str, limit: int) -> str:
    """Strip control and ANSI sequences, collapse whitespace to one line, bound the length."""
    return " ".join(_CONTROL.sub("", text).split())[:limit]


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for block in content if isinstance(content, list) else []:
        if isinstance(block, Mapping) and block.get("type") == "text" and isinstance(block.get("text"), str):
            parts.append(block["text"])
    return "\n".join(parts)


def _last_request(records: list[dict[str, Any]]) -> str:
    for rec in reversed(records):
        if rec.get("type") == "last-prompt" and isinstance(rec.get("lastPrompt"), str) and rec["lastPrompt"].strip():
            return rec["lastPrompt"]
    for rec in reversed(records):
        message = rec.get("message")
        if rec.get("type") != "user" or rec.get("isSidechain") or rec.get("isMeta") or not isinstance(message, Mapping):
            continue
        content = message.get("content")
        if isinstance(content, list) and any(isinstance(b, Mapping) and b.get("type") == "tool_result" for b in content):
            continue
        text = _text_of(content)
        if text.strip() and not text.lstrip().startswith("<"):
            return text
    return ""


def _blocks(records: list[dict[str, Any]]) -> list[tuple[str, Mapping[str, Any]]]:
    out: list[tuple[str, Mapping[str, Any]]] = []
    for rec in records:
        message = rec.get("message")
        if rec.get("isSidechain") or not isinstance(message, Mapping):
            continue
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if isinstance(block, Mapping):
                out.append((str(rec.get("type")), block))
    return out


def _open_tasks(blocks: list[tuple[str, Mapping[str, Any]]], truncated: bool = False) -> list[str]:
    """Open task lines, or [] when the TaskCreate/TaskUpdate history cannot be trusted.

    ``TaskCreate`` ids here come from a local counter while ``TaskUpdate`` names the
    session's real id, and the result format that would carry the real id is not
    pinned by any fixture. So the Task tools are used only when the whole transcript
    was read and every update names a known id; otherwise the tier is omitted rather
    than showing a finished task as pending. ``TodoWrite`` snapshots are always safe.
    """
    tasks: list[list[str]] = []  # [id, text, status]
    task_tools = False
    unreliable = False
    for kind, block in blocks:
        if kind != "assistant" or block.get("type") != "tool_use":
            continue
        name, args = block.get("name"), block.get("input")
        if not isinstance(args, Mapping):
            continue
        if name == "TodoWrite" and isinstance(args.get("todos"), list):
            tasks = [
                [str(i + 1), str(t.get("content", "")), str(t.get("status", "pending"))]
                for i, t in enumerate(args["todos"])
                if isinstance(t, Mapping)
            ]
        elif name == "TaskCreate" and isinstance(args.get("subject"), str):
            task_tools = True
            tasks.append([str(len(tasks) + 1), args["subject"], "pending"])
        elif name == "TaskUpdate" and args.get("taskId") is not None:
            task_tools = True
            known = [t for t in tasks if t[0] == str(args["taskId"])]
            unreliable = unreliable or not known
            for task in known:
                if isinstance(args.get("status"), str):
                    task[2] = args["status"]
    if task_tools and (truncated or unreliable):
        return []
    open_ = [t for t in tasks if t[2] not in ("completed", "deleted") and t[1].strip()]
    return ["[%s] %s" % (t[2], t[1]) for t in open_[:MAX_TASKS]]


def _unresolved_errors(blocks: list[tuple[str, Mapping[str, Any]]]) -> list[tuple[str, str]]:
    calls: dict[str, tuple[str, str, str]] = {}
    pending: dict[tuple[str, str], tuple[str, str]] = {}
    for kind, block in blocks:
        if kind == "assistant" and block.get("type") == "tool_use" and isinstance(block.get("id"), str):
            args = block.get("input") if isinstance(block.get("input"), Mapping) else {}
            name = reader.safe_tool_name(block.get("name", ""))
            key = json.dumps(args, sort_keys=True, default=str)
            head = str(args.get("command", "")) if name == "Bash" else ""
            calls[block["id"]] = (name, key, head)
        elif kind == "user" and block.get("type") == "tool_result":
            call = calls.get(str(block.get("tool_use_id")))
            if call is None:
                continue
            ident = (call[0], call[1])
            pending.pop(ident, None)
            if block.get("is_error") is True:
                pending[ident] = (call[0], call[2])
    return list(pending.values())[-MAX_ERRORS:]


def _safe(redact: Callable[[str], str], text: str, limit: int) -> str | None:
    try:
        return _one_line(redact(text), limit)
    except Exception:  # noqa: BLE001 - a failing redaction drops the line
        return None


def tier_units(
    records: list[dict[str, Any]], request_notice: str | None, truncated: bool = False
) -> list[tuple[int, str, bool]]:
    """(tier, line, is_heading) units for tiers 1 to 3."""
    redact = _load_redactor()
    if redact is None:
        return [(1, REDACTION_NOTICE, False)]
    if request_notice:
        # The digest path is not git-ignored: write no transcript-derived tier at all.
        return [(1, request_notice, False)]
    units: list[tuple[int, str, bool]] = []
    text = _last_request(records)
    safe = _safe(redact, text, REQUEST_CHARS) if text else None
    if safe:
        units += [(1, REQUEST_HEADING, True), (1, '"%s"' % safe, False)]
    blocks = _blocks(records)
    tasks = [s for s in (_safe(redact, t, TASK_CHARS) for t in _open_tasks(blocks, truncated)) if s]
    if tasks:
        units += [(2, "## Open tasks", True)] + [(2, "- " + s, False) for s in tasks]
    errors = []
    for name, head in _unresolved_errors(blocks):
        shown = _safe(redact, head, ERROR_CHARS) if head else ""
        if shown is not None:
            errors.append("- %s failed%s" % (name, ": " + shown if shown else ""))
    if errors:
        units += [(3, "## Unresolved errors", True)] + [(3, e, False) for e in errors]
    return units


def compose(units: list[tuple[int, str, bool]], tier4: str, cap: int) -> str:
    """Join tiers 1 to 4 and drop whole lines from the end until the cap holds."""
    rows = list(units) + [(4, line, False) for line in tier4.splitlines()]
    while rows and len("\n".join(r[1] for r in rows)) > cap:
        rows.pop()
    while rows and rows[-1][2]:
        rows.pop()
    return "\n".join(r[1] for r in rows)


def build(
    transcript: str, tier4: str, cap: int, env: Mapping[str, str] | None = None,
    request_notice: str | None = None,
) -> str:
    path = resolve_transcript(transcript, env)
    if path is None:
        return tier4
    try:
        records = reader.tail_records(path, TAIL_BYTES)
    except reader.TranscriptError:
        return tier4
    if not reader.is_claude_transcript(records):
        return tier4
    try:
        truncated = path.stat().st_size > TAIL_BYTES
    except OSError:
        truncated = True
    units = tier_units(records, request_notice, truncated)
    return compose(units, tier4, cap) if units else tier4


def main(argv: list[str] | None = None) -> int:
    try:
        for stream in (sys.stdin, sys.stdout):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
        parser = argparse.ArgumentParser(prog="_digest_tiers.py")
        parser.add_argument("--parse-payload", action="store_true")
        parser.add_argument("--transcript", default="")
        parser.add_argument("--cap", type=int, default=7800)
        parser.add_argument("--request-notice", default="")
        args = parser.parse_args(argv)
        raw = sys.stdin.read()
        if args.parse_payload:
            event, path = parse_payload(raw)
            sys.stdout.write(event + "\n" + path + "\n")
            return 0
        body = build(args.transcript, raw.rstrip("\n"), max(200, args.cap),
                     request_notice=args.request_notice or None)
        sys.stdout.write(body + "\n")
        return 0
    except Exception:  # noqa: BLE001 - the hook keeps today's digest on any failure
        return 1


if __name__ == "__main__":
    sys.exit(main())
