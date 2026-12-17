"""Build a Markdown handoff digest from a Claude Code session transcript.

Read-only. The input JSONL is never modified, and no pruned transcript is ever
written: the output is a digest a fresh session can read. Standard library only.

What the digest holds, in order: every user message verbatim, the rules pinned
with ``#pin``, the files the session touched, and an omission ledger that records
which old tool results a reader may drop. A ledger line names the tool, the
``tool_use_id``, the rule, the sizes, and a content hash. It never holds raw tool
input or output.

Rules (only for non-pinned, non-errored results of ``Read``, ``Grep``, ``Glob``,
and ``LS``; ``Bash``, ``WebFetch``, MCP tools, unknown tools, a ``.log`` read, and
any errored result are never touched):

* R1 (truncated): a ``Read`` whose path a later successful ``Edit``, ``Write``,
  ``MultiEdit``, ``NotebookEdit``, or ``Bash`` call changed (a ``Bash`` call counts
  when its command text contains the path), or that a later ``Read`` of the same
  path with a covering range supersedes.
* R3 (omitted): an earlier call identical in tool and input to a later call whose
  result is byte-identical.
* R2 (truncated): a result longer than 2,000 characters that is older than
  ``--stale-after`` main-chain messages.

A result gets at most one ledger line, tested in the order R1, R3, R2.

Records are read as Claude Code writes them: ``type`` is ``user`` or
``assistant``; ``message.content`` is a string or a list of ``text``,
``tool_use`` (``id``, ``name``, ``input``), ``tool_result`` (``tool_use_id``,
``content``, ``is_error``), and ``image`` blocks; ``uuid``, ``parentUuid`` and
``isSidechain`` link the chain. Any other record type is counted as unknown and
kept out of the ledger. Token figures are estimates (characters divided by 4).

Security notes: the output is created exclusively (never overwritten), refused if
it is a symlink or resolves inside a git worktree (without ``--allow-in-repo``),
and gets mode 0600 on POSIX. On Windows the file inherits the ACL of its parent
directory; no extra ACL is applied. The digest keeps user messages verbatim and is
NOT redacted: apply egress-redaction before sharing it.

Exit codes: 0 written, 1 internal error, 2 input or output error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HEAD_CHARS = 300
LONG_RESULT = 2000
RERUNNABLE = frozenset({"Read", "Grep", "Glob", "LS"})
WRITERS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
PIN_RE = re.compile(r"^#pin\s+(.+)$", re.IGNORECASE)
DRIVE_RE = re.compile(r"^[A-Za-z]:/")


class InputError(Exception):
    """Input or output problem: exit code 2."""


@dataclass
class Call:
    id: str
    name: str
    input: dict[str, Any]
    seq: tuple[int, int]
    main_idx: int | None
    sidechain: bool


@dataclass
class Result:
    tool_use_id: str
    text: str
    is_error: bool
    seq: tuple[int, int]
    main_idx: int | None
    sidechain: bool


@dataclass
class Digest:
    user_messages: list[tuple[str, bool]] = field(default_factory=list)
    compact_summaries: list[str] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    results: list[Result] = field(default_factory=list)
    messages_in: int = 0
    unknown: int = 0
    off_chain: int = 0
    total_chars: int = 0
    main_count: int = 0


def norm_path(raw: str) -> str:
    """Forward slashes, normalized; case-folded for Windows-style paths."""
    text = os.path.normpath(raw.replace("\\", "/")).replace("\\", "/")
    if DRIVE_RE.match(text) or sys.platform == "win32":
        text = text.casefold()
    return text


def call_path(call: Call) -> str | None:
    value = call.input.get("file_path") or call.input.get("notebook_path")
    value = value or call.input.get("path")
    return norm_path(value) if isinstance(value, str) and value else None


def block_text(content: Any) -> tuple[str, bool]:
    """Return the text of a content value and whether it held an image."""
    if isinstance(content, str):
        return content, False
    parts: list[str] = []
    image = False
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            parts.append(block["text"])
        elif block.get("type") == "image":
            image = True
    return "\n".join(parts), image


def read_records(path: Path) -> list[tuple[int, dict[str, Any]]]:
    records: list[tuple[int, dict[str, Any]]] = []
    bad: list[int] = []
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError as exc:
        raise InputError(f"cannot read input: {exc}") from exc
    with handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line)
            except ValueError:
                bad.append(number)
                continue
            if isinstance(value, dict):
                records.append((number, value))
            else:
                bad.append(number)
    if bad:
        raise InputError("invalid JSON on line(s): " + ", ".join(map(str, bad)))
    return records


def is_message(rec: dict[str, Any]) -> bool:
    message = rec.get("message")
    return (
        rec.get("type") in ("user", "assistant")
        and isinstance(message, dict)
        and isinstance(message.get("content"), (str, list))
    )


def main_chain(records: list[tuple[int, dict[str, Any]]]) -> dict[int, int]:
    """Map line number to main-chain message index (parentUuid walk)."""
    msgs = [(n, r) for n, r in records if is_message(r) and not r.get("isSidechain")]
    by_uuid = {r["uuid"]: (n, r) for n, r in records if isinstance(r.get("uuid"), str)}
    if not msgs:
        return {}
    if not any(isinstance(r.get("uuid"), str) for _, r in msgs):
        return {n: i for i, (n, _) in enumerate(msgs)}
    chain: list[int] = []
    seen: set[str] = set()
    cur: tuple[int, dict[str, Any]] | None = msgs[-1]
    while cur is not None:
        number, rec = cur
        uid = rec.get("uuid")
        if isinstance(uid, str):
            if uid in seen:
                break
            seen.add(uid)
        if is_message(rec) and not rec.get("isSidechain"):
            chain.append(number)
        parent = rec.get("parentUuid")
        if not isinstance(parent, str):
            # A compact boundary has a null parentUuid and names the record it
            # follows in logicalParentUuid; keep walking so earlier messages stay.
            parent = rec.get("logicalParentUuid")
        cur = by_uuid.get(parent) if isinstance(parent, str) else None
    chain.reverse()
    return {n: i for i, n in enumerate(chain)}


def collect(records: list[tuple[int, dict[str, Any]]]) -> Digest:
    dig = Digest()
    index = main_chain(records)
    dig.main_count = len(index)
    for number, rec in records:
        if not is_message(rec):
            dig.unknown += 1
            continue
        side = bool(rec.get("isSidechain"))
        idx = index.get(number)
        if idx is None and not side:
            dig.off_chain += 1
            continue
        dig.messages_in += 1
        absorb(dig, rec, number, idx, side)
    return dig


def absorb(
    dig: Digest, rec: dict[str, Any], number: int, idx: int | None, side: bool
) -> None:
    content = rec["message"]["content"]
    blocks = (
        content if isinstance(content, list) else [{"type": "text", "text": content}]
    )
    texts: list[str] = []
    for pos, block in enumerate(blocks):
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        seq = (number, pos)
        if kind == "text" and isinstance(block.get("text"), str):
            texts.append(block["text"])
        elif kind == "image":
            texts.append("[image omitted from the digest]")
        elif kind == "tool_use" and isinstance(block.get("id"), str):
            args = block.get("input") if isinstance(block.get("input"), dict) else {}
            dig.calls.append(
                Call(block["id"], str(block.get("name")), args, seq, idx, side)
            )
            dig.total_chars += len(json.dumps(args, sort_keys=True))
        elif kind == "tool_result" and isinstance(block.get("tool_use_id"), str):
            text, _ = block_text(block.get("content"))
            dig.results.append(
                Result(
                    block["tool_use_id"],
                    text,
                    block.get("is_error") is True,
                    seq,
                    idx,
                    side,
                )
            )
            dig.total_chars += len(text)
    if rec["type"] == "user" and texts and not rec.get("isMeta"):
        joined = "\n".join(texts)
        if rec.get("isCompactSummary"):
            dig.compact_summaries.append(joined)
        else:
            dig.user_messages.append((joined, side))
    dig.total_chars += sum(len(t) for t in texts)


def covers(later: dict[str, Any], earlier: dict[str, Any]) -> bool:
    lo_l, lo_e = int(later.get("offset") or 1), int(earlier.get("offset") or 1)
    lim_l, lim_e = later.get("limit"), earlier.get("limit")
    if lo_l > lo_e:
        return False
    if lim_l is None:
        return True
    return lim_e is not None and lo_l + int(lim_l) >= lo_e + int(lim_e)


def sha12(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def is_log_path(path: str | None) -> bool:
    return bool(path) and (path.endswith(".log") or "/logs/" in f"/{path}")


def build_ledger(
    dig: Digest, pin_recent: int, stale_after: int
) -> tuple[list[str], list[str], int]:
    calls = {c.id: c for c in dig.calls}
    ok_results = {r.tool_use_id: r for r in dig.results if not r.is_error}
    lines: list[str] = []
    notes: list[str] = []
    saved = 0
    for res in dig.results:
        call = calls.get(res.tool_use_id)
        if call is None or res.is_error or res.sidechain or call.sidechain:
            continue
        if call.name not in RERUNNABLE or call.main_idx is None:
            continue
        path = call_path(call)
        if is_log_path(path) or call.main_idx >= dig.main_count - pin_recent:
            continue
        verdict = judge(dig, call, res, path, ok_results, stale_after)
        if verdict is None:
            continue
        category, rule, after, note = verdict
        saved += len(res.text) - after
        lines.append(
            f"- {category}: {call.name} {call.id} rule={rule} "
            f"chars={len(res.text)}->{after} sha256={sha12(res.text)}"
        )
        if note:
            notes.append(f"- {call.id}: {note}")
    return lines, notes, saved


def judge(
    dig: Digest,
    call: Call,
    res: Result,
    path: str | None,
    ok_results: dict[str, Result],
    stale_after: int,
) -> tuple[str, str, int, str] | None:
    changed = stale_note(dig, call, path, ok_results)
    if changed is not None:
        return "truncated", "R1", min(len(res.text), HEAD_CHARS), changed
    if repeated(dig, call, res):
        return "omitted", "R3", 0, ""
    age = dig.main_count - 1 - (call.main_idx or 0)
    if len(res.text) > LONG_RESULT and age > stale_after:
        return "truncated", "R2", HEAD_CHARS, ""
    return None


def stale_note(
    dig: Digest, call: Call, path: str | None, ok: dict[str, Result]
) -> str | None:
    if call.name != "Read" or path is None:
        return None
    for other in dig.calls:
        if other.seq <= call.seq or other.id not in ok:
            continue
        where = (
            f"message {other.main_idx}"
            if other.main_idx is not None
            else f"sidechain line {other.seq[0]}"
        )
        if other.name in WRITERS and call_path(other) == path:
            return f"file changed at {where}"
        if other.name == "Bash" and path in norm_command(
            str(other.input.get("command", "")), path
        ):
            return f"file changed at {where}"
        if (
            other.name == "Read"
            and call_path(other) == path
            and covers(other.input, call.input)
        ):
            return f"superseded by a covering read at {where}"
    return None


def norm_command(command: str, path: str) -> str:
    text = command.replace("\\", "/")
    return (
        text.casefold()
        if path == path.casefold() and (DRIVE_RE.match(path) or sys.platform == "win32")
        else text
    )


def repeated(dig: Digest, call: Call, res: Result) -> bool:
    key = (call.name, json.dumps(call.input, sort_keys=True))
    by_id = {r.tool_use_id: r for r in dig.results}
    for other in dig.calls:
        if other.seq <= call.seq or other.sidechain:
            continue
        if (other.name, json.dumps(other.input, sort_keys=True)) != key:
            continue
        later = by_id.get(other.id)
        if later is not None and not later.is_error and later.text == res.text:
            return True
    return False


def files_touched(dig: Digest) -> list[str]:
    last: dict[str, tuple[str, str]] = {}
    for call in dig.calls:
        shown = call.input.get("file_path") or call.input.get("notebook_path")
        if call.name in WRITERS | {"Read"} and isinstance(shown, str):
            where = str(call.main_idx) if call.main_idx is not None else "sidechain"
            last[shown] = (call.name, where)
    return [
        f"- {p} (last: {op}, message {where})"
        for p, (op, where) in sorted(last.items())
    ]


def unpaired(dig: Digest) -> list[str]:
    use_ids = {c.id for c in dig.calls}
    res_ids = {r.tool_use_id for r in dig.results}
    out = [
        f"- call without result: {c.name} {c.id}"
        for c in dig.calls
        if c.id not in res_ids
    ]
    out += [
        f"- result without call: {r.tool_use_id}"
        for r in dig.results
        if r.tool_use_id not in use_ids
    ]
    return out


def render(dig: Digest, ledger: list[str], notes: list[str]) -> str:
    out = ["# Handoff Digest", "", "## User messages", ""]
    for number, (text, side) in enumerate(dig.user_messages, 1):
        out += [f"### Message {number}{' (sidechain)' if side else ''}", "", text, ""]
    pins = [
        m.group(1).strip()
        for t, _ in dig.user_messages
        if (m := PIN_RE.match(t.strip().split("\n")[0]))
    ]
    if pins:
        out += ["## Pinned rules", ""] + [f"- {p}" for p in dict.fromkeys(pins)] + [""]
    if dig.compact_summaries:
        note = "Written by Claude Code at a compact boundary. These are not user messages."
        out += ["## Compaction summaries", "", note, ""]
        for number, text in enumerate(dig.compact_summaries, 1):
            out += [f"### Compaction summary {number}", "", text, ""]
    out += ["## Files touched", ""] + (files_touched(dig) or ["- none"]) + [""]
    out += ["## Omission ledger", ""] + (ledger or ["- none"]) + [""]
    if notes:
        out += ["## Ledger notes", ""] + notes + [""]
    gaps = unpaired(dig)
    if gaps:
        out += ["## Unpaired calls", ""] + gaps + [""]
    out += [
        "## Unknown records",
        "",
        f"- {dig.unknown} record(s) of an unrecognized type were not interpreted.",
        "",
    ]
    return "\n".join(out)


def inside_worktree(path: Path) -> bool:
    return any((p / ".git").exists() for p in [path.parent, *path.parent.parents])


def default_out(source: Path) -> Path:
    home = os.environ.get("NEXUS_HUB_HOME") or str(Path.home() / ".nexus-hub")
    return Path(home) / "state" / "handoffs" / f"{source.stem}-digest.md"


def write_exclusive(target: Path, source: Path, allow_repo: bool, body: str) -> None:
    resolved = target.resolve()
    if os.path.lexists(target):
        raise InputError(f"output already exists, not overwritten: {target}")
    if resolved == source.resolve():
        raise InputError("output path is the input path")
    if not allow_repo and inside_worktree(resolved):
        raise InputError(
            "output is inside a git worktree; pass --allow-in-repo to allow it"
        )
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(target, flags, 0o600)
    except OSError as exc:
        raise InputError(f"cannot create output: {exc}") from exc
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(body)


def run(args: argparse.Namespace) -> int:
    source = Path(args.input)
    target = Path(args.out) if args.out else default_out(source)
    if not source.is_file():
        raise InputError(f"input not found: {source}")
    if os.path.lexists(target):
        raise InputError(f"output already exists, not overwritten: {target}")
    dig = collect(read_records(source))
    ledger, notes, saved = build_ledger(dig, args.pin_recent, args.stale_after)
    write_exclusive(target, source, args.allow_in_repo, render(dig, ledger, notes))
    summary = {
        "status": "written",
        "out": str(target),
        "messages_in": dig.messages_in,
        "user_messages_kept": len(dig.user_messages),
        "ledger_lines": len(ledger),
        "unknown_records": dig.unknown,
        "est_tokens_before": dig.total_chars // 4,
        "est_tokens_after": max(dig.total_chars - saved, 0) // 4,
        "estimates_note": "token figures are characters divided by 4",
    }
    print(json.dumps(summary))
    print(
        "The digest keeps user messages verbatim and is not redacted; "
        "apply egress-redaction before sharing it.",
        file=sys.stderr,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a read-only handoff digest.")
    parser.add_argument("input", help="session transcript (JSONL)")
    parser.add_argument(
        "--out", help="digest path (default: state/handoffs under NEXUS_HUB_HOME)"
    )
    parser.add_argument("--pin-recent", type=int, default=6)
    parser.add_argument("--stale-after", type=int, default=20)
    parser.add_argument("--allow-in-repo", action="store_true")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - one-line message, exit 1
        print(f"internal error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
