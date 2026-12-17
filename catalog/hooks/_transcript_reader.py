"""Shared Claude Code transcript reader (v4.16.3).

Read-only, standard library only. Claude Code writes one transcript record per
content block and repeats the same ``usage`` on every record of one model request,
so records are grouped by ``requestId`` (falling back to ``message.id``) and
``usage`` is taken once per group.

The reader never returns content strings. Callers receive token counts, character
sizes, timestamps, stop reasons and sanitized tool names, so no consumer can print
prompt text, tool input, tool output, thinking or paths by mistake.

Raises named errors (all subclasses of ``TranscriptError``) that callers map to exit
code 2: ``MissingTranscript``, ``EmptyTranscript``, ``UnsupportedFormat`` and
``NoRequests``. An unparseable line, an oversized line or an assistant record
without usable ``usage`` is counted and skipped, never echoed.
"""

from __future__ import annotations

import hashlib
import os
import re
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Mapping

MAX_LINE_BYTES = 16 * 1024 * 1024
_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.:\-]")
_CONTROL = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|[\x00-\x1f\x7f-\x9f]")
MAX_NAME_CHARS = 48


class TranscriptError(Exception):
    """Base for named, content-free transcript errors (exit code 2)."""

    name = "transcript-error"
    message = "transcript could not be read"


class MissingTranscript(TranscriptError):
    name = "missing-transcript"
    message = "transcript not found or not readable"


class EmptyTranscript(TranscriptError):
    name = "empty-transcript"
    message = "transcript is empty"


class UnsupportedFormat(TranscriptError):
    name = "unsupported-format"
    message = "unsupported transcript format: only Claude Code transcripts are supported"


class NoRequests(TranscriptError):
    name = "no-requests"
    message = "no model requests with usage were found"


@dataclass(frozen=True)
class Answer:
    """One tool result added since the previous request. Sizes only."""

    name: str
    ordinal: int
    total: int
    chars: int


@dataclass
class Request:
    index: int
    key: str
    timestamp: str
    model: str
    input_tokens: int
    output_tokens: int
    stop_reason: str
    user_chars: int = 0
    answers: list[Answer] = field(default_factory=list)
    compacted: str = ""  # "", "native" or "inferred"


@dataclass
class Transcript:
    requests: list[Request]
    unparseable: int = 0
    without_usage: int = 0
    sidechain_records: int = 0
    main_records: int = 0
    tool_calls: int = 0


def clean(text: object, limit: int = 80) -> str:
    """Strip control and ANSI characters and non-ASCII; bound the length."""
    out = _CONTROL.sub("", str(text))
    out = "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in out)
    return out[:limit]


def safe_tool_name(name: object) -> str:
    """Return a display-safe tool name; hash the server segment of an MCP name."""
    raw = clean(name, 200)
    if raw.startswith("mcp__"):
        parts = raw.split("__", 2)
        server = parts[1] if len(parts) > 1 else ""
        tool = parts[2] if len(parts) > 2 else ""
        digest = hashlib.sha256(server.encode("utf-8", "replace")).hexdigest()[:8]
        raw = "mcp:%s:%s" % (digest, tool)
    return _SAFE_NAME.sub("?", raw)[:MAX_NAME_CHARS] or "unknown"


def _iter_lines(path: Path) -> Iterator[bytes | None]:
    """Yield raw lines; ``None`` marks an oversized line that was skipped."""
    try:
        fh = path.open("rb")
    except OSError as exc:
        raise MissingTranscript() from exc
    with fh:
        while True:
            try:
                line = fh.readline(MAX_LINE_BYTES + 1)
            except OSError as exc:
                raise MissingTranscript() from exc
            if not line:
                return
            if len(line) > MAX_LINE_BYTES and not line.endswith(b"\n"):
                while True:
                    rest = fh.readline(MAX_LINE_BYTES)
                    if not rest or rest.endswith(b"\n"):
                        break
                yield None
                continue
            yield line


def _chars(content: Any) -> int:
    """Character size of a message or tool-result content; images are excluded."""
    if isinstance(content, str):
        return len(content)
    total = 0
    if isinstance(content, list):
        for block in content:
            if isinstance(block, str):
                total += len(block)
            elif isinstance(block, Mapping):
                text = block.get("text")
                if block.get("type") == "text" and isinstance(text, str):
                    total += len(text)
    return total


def _usage_input(usage: Mapping[str, Any]) -> tuple[int, int] | None:
    def num(key: str) -> int | None:
        value = usage.get(key, 0)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return None
        return value

    parts = [num("input_tokens"), num("cache_creation_input_tokens"), num("cache_read_input_tokens")]
    out = num("output_tokens")
    if out is None or any(p is None for p in parts):
        return None
    if "input_tokens" not in usage and "output_tokens" not in usage:
        return None
    return sum(p for p in parts if p is not None), out


def _is_claude_record(record: Mapping[str, Any]) -> bool:
    message = record.get("message")
    return record.get("type") in ("user", "assistant") and isinstance(message, Mapping)


class _State:
    def __init__(self) -> None:
        self.requests: list[Request] = []
        self.by_key: dict[str, Request] = {}
        self.tool_ids: dict[str, tuple[str, int]] = {}
        self.counts: dict[str, int] = {}
        self.pending_user = 0
        self.pending: list[Answer] = []
        self.compact_next = False
        self.result = Transcript(requests=self.requests)
        self.claude_records = 0

    def tool_use(self, block: Mapping[str, Any]) -> None:
        name = safe_tool_name(block.get("name", ""))
        self.counts[name] = self.counts.get(name, 0) + 1
        ident = block.get("id")
        if isinstance(ident, str):
            self.tool_ids[ident] = (name, self.counts[name])

    def user_record(self, content: Any) -> None:
        if isinstance(content, list):
            texts: list[Any] = []
            for block in content:
                if isinstance(block, Mapping) and block.get("type") == "tool_result":
                    ident = block.get("tool_use_id")
                    name, ordinal = self.tool_ids.get(ident, ("unknown", 0)) if isinstance(ident, str) else ("unknown", 0)
                    self.pending.append(Answer(name, ordinal, 0, _chars(block.get("content"))))
                else:
                    texts.append(block)
            self.pending_user += _chars(texts)
        else:
            self.pending_user += _chars(content)

    def assistant_record(self, record: Mapping[str, Any], message: Mapping[str, Any]) -> None:
        for block in message.get("content") or []:
            if isinstance(block, Mapping) and block.get("type") == "tool_use":
                self.tool_use(block)
        key = record.get("requestId") or message.get("id")
        if not isinstance(key, str) or not key:
            self.result.without_usage += 1
            return
        if key in self.by_key:
            return
        usage = message.get("usage")
        parsed = _usage_input(usage) if isinstance(usage, Mapping) else None
        if parsed is None:
            self.result.without_usage += 1
            return
        req = Request(
            index=len(self.requests) + 1,
            key=key,
            timestamp=clean(record.get("timestamp", ""), 32),
            model=safe_tool_name(message.get("model", "")),
            input_tokens=parsed[0],
            output_tokens=parsed[1],
            stop_reason=safe_tool_name(message.get("stop_reason") or ""),
            user_chars=self.pending_user,
        )
        req.answers = self.pending
        if self.compact_next:
            req.compacted = "native"
        elif self.requests and parsed[0] * 2 < self.requests[-1].input_tokens:
            req.compacted = "inferred"
        self.compact_next = False
        self.pending_user, self.pending = 0, []
        self.by_key[key] = req
        self.requests.append(req)

    def finish(self) -> Transcript:
        self.result.tool_calls = sum(self.counts.values())
        for req in self.requests:
            req.answers = [
                Answer(a.name, a.ordinal, self.counts.get(a.name, a.ordinal), a.chars)
                for a in req.answers
            ]
        return self.result


def read_transcript(path: str | os.PathLike[str]) -> Transcript:
    """Read one transcript. Read-only; never writes."""
    target = Path(path)
    if not target.is_file():
        raise MissingTranscript()
    state = _State()
    seen_any = False
    for raw in _iter_lines(target):
        if raw is None:
            seen_any = True
            state.result.unparseable += 1
            continue
        if not raw.strip():
            continue
        seen_any = True
        try:
            record = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            state.result.unparseable += 1
            continue
        if not isinstance(record, dict):
            state.result.unparseable += 1
            continue
        if record.get("type") == "system" and record.get("subtype") == "compact_boundary":
            if not record.get("isSidechain"):
                state.compact_next = True
            continue
        if not _is_claude_record(record):
            continue
        state.claude_records += 1
        if record.get("isSidechain") is True:
            state.result.sidechain_records += 1
            continue
        state.result.main_records += 1
        message = record["message"]
        if record["type"] == "user":
            state.user_record(message.get("content"))
        else:
            state.assistant_record(record, message)
    if not seen_any:
        raise EmptyTranscript()
    if state.claude_records == 0 and state.result.unparseable == 0:
        raise UnsupportedFormat()
    if not state.requests:
        raise NoRequests()
    return state.finish()


def iter_requests(path: str | os.PathLike[str]) -> Iterator[Request]:
    """Yield one object per main-loop request, grouped by request id."""
    yield from read_transcript(path).requests


def compaction_points(path: str | os.PathLike[str]) -> list[int]:
    """Request indexes that follow a compaction (native record, else inferred)."""
    return [r.index for r in read_transcript(path).requests if r.compacted]


def skipped_counts(path: str | os.PathLike[str]) -> dict[str, int]:
    t = read_transcript(path)
    return {
        "unparseable": t.unparseable,
        "without_usage": t.without_usage,
        "sidechain": t.sidechain_records,
    }


def tail_records(path: str | os.PathLike[str], max_bytes: int) -> list[dict[str, Any]]:
    """Parsed records from the last ``max_bytes`` of a transcript (CONTENT-BEARING).

    This is the one function here that returns record content. Only a helper that
    redacts everything before it prints or writes may call it; ``_context_report.py``
    never does (a test pins that). Read-only; a partial first line is dropped.
    """
    target = Path(path)
    try:
        size = target.stat().st_size
        fh = target.open("rb")
    except OSError as exc:
        raise MissingTranscript() from exc
    out: list[dict[str, Any]] = []
    with fh:
        start = max(0, size - max_bytes)
        if start:
            fh.seek(start)
            fh.readline(MAX_LINE_BYTES)
        while True:
            line = fh.readline(MAX_LINE_BYTES + 1)
            if not line:
                break
            if len(line) > MAX_LINE_BYTES and not line.endswith(b"\n"):
                while True:
                    rest = fh.readline(MAX_LINE_BYTES)
                    if not rest or rest.endswith(b"\n"):
                        break
                continue
            try:
                record = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                continue
            if isinstance(record, dict):
                out.append(record)
    return out


def is_claude_transcript(records: list[dict[str, Any]]) -> bool:
    """True when at least one record has the Claude Code conversation shape."""
    return any(_is_claude_record(r) for r in records)


def _encode_folder(directory: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", directory)


def resolve_current(
    env: Mapping[str, str] | None = None, cwd: str | None = None
) -> Path:
    """Locate the newest transcript for the current project folder.

    Claude Code stores ``<config>/projects/<folder>/<session>.jsonl`` where the
    folder is the working directory with every non-alphanumeric character replaced
    by ``-``. The newest file can belong to a sibling session in the same folder.
    """
    env = os.environ if env is None else env
    project = env.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
    config = env.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    folder = Path(config) / "projects" / _encode_folder(str(project))
    try:
        candidates = [p for p in folder.glob("*.jsonl") if p.is_file()]
    except OSError as exc:
        raise MissingTranscript() from exc
    if not candidates:
        raise MissingTranscript()
    return max(candidates, key=lambda p: p.stat().st_mtime)
