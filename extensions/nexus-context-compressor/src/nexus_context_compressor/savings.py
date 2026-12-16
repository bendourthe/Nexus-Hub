"""Local compressor ledger: what entered context unchanged and what compression saved.

Fail-soft. Opt-in path via ``NEXUS_COMPRESSOR_PASSTHROUGH_LOG``, else a sibling
of the CCR store, else ``~/.nexus-hub/compressor-passthrough.jsonl``. The file
keeps the ``compressor-passthrough.jsonl`` name because renaming it would orphan
every existing ledger. It holds two record kinds, counts only and never command
text:

* ``passthrough``: ``ts``, ``kind``, ``tokens``, ``bytes`` for output the compressor
  kept unchanged. This is the read-only data source session-query and
  continuous-learning mine for unrealized compression savings. A record without a
  ``kind`` reads as passthrough.
* ``realized``: ``ts``, ``kind``, ``tokens_in``, ``tokens_out``, ``bytes_in``,
  ``bytes_out`` for output the compressor shrank.

No outbound I/O.
"""

from __future__ import annotations

import json
import os
import stat
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_WRITE_LOCK = threading.Lock()


def log_path() -> Path:
    override = os.environ.get("NEXUS_COMPRESSOR_PASSTHROUGH_LOG")
    if override:
        return Path(override)
    ccr = os.environ.get("NEXUS_CCR_STORE_PATH")
    if ccr:
        return Path(ccr).with_name("passthrough.jsonl")
    return Path.home() / ".nexus-hub" / "compressor-passthrough.jsonl"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _append(record: dict[str, Any]) -> None:
    """Append one whole line in one write call; owner-only on a new file (POSIX).

    POSIX ``O_APPEND`` makes a small write atomic across processes. The Windows C
    runtime emulates it by seeking, so the in-process lock keeps threads from losing
    lines there; two separate processes writing at the same instant can still lose a
    line on Windows, never interleave one, and the reader skips a partial line.
    """
    line = (json.dumps(record, separators=(",", ":")) + "\n").encode("utf-8")
    path = log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with _WRITE_LOCK:
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, line)
            finally:
                os.close(fd)
    except OSError:
        return


def record_passthrough(*, tokens: int, bytes_in: int) -> None:
    if tokens <= 0:
        return
    _append({"ts": _now(), "kind": "passthrough", "tokens": tokens, "bytes": bytes_in})


def record_realized(*, tokens_in: int, tokens_out: int, bytes_in: int, bytes_out: int) -> None:
    """Record one realized saving. Writes nothing for a zero or negative count."""
    if tokens_in <= 0 or tokens_out < 0 or tokens_out >= tokens_in or bytes_in <= 0 or bytes_out < 0:
        return
    _append(
        {
            "ts": _now(),
            "kind": "realized",
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "bytes_in": bytes_in,
            "bytes_out": bytes_out,
        }
    )


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _parse_ts(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _bound(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = _parse_ts(value.replace("Z", "")[:19])
    if parsed is None:
        raise ValueError("timestamp must look like 2026-12-01T14:00:00Z")
    return parsed


def summarize(since: str | None = None, until: str | None = None) -> dict[str, Any]:
    """Counts of realized and passthrough records in a time window.

    Reads only a regular file (never a symlink or device). A partial final line, a
    non-object line, a bad timestamp or a record with a negative or non-numeric count
    is skipped and counted in ``skipped``.
    """
    lo, hi = _bound(since), _bound(until)
    out: dict[str, Any] = {
        "realized": 0, "passthrough": 0, "skipped": 0,
        "tokens_in": 0, "tokens_out": 0, "bytes_in": 0, "bytes_out": 0,
        "percent_saved": 0.0,
    }
    path = log_path()
    try:
        info = os.lstat(path)
    except OSError:
        return out
    if not stat.S_ISREG(info.st_mode):
        return out
    try:
        fh = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return out
    with fh:
        for raw in fh:
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except ValueError:
                out["skipped"] += 1
                continue
            ts = _parse_ts(rec.get("ts")) if isinstance(rec, dict) else None
            if ts is None:
                out["skipped"] += 1
                continue
            if (lo and ts < lo) or (hi and ts > hi):
                continue
            kind = rec.get("kind", "passthrough")
            if kind == "passthrough":
                if _count(rec.get("tokens")) is None or _count(rec.get("bytes")) is None:
                    out["skipped"] += 1
                    continue
                out["passthrough"] += 1
            elif kind == "realized":
                nums = [_count(rec.get(k)) for k in ("tokens_in", "tokens_out", "bytes_in", "bytes_out")]
                if any(n is None for n in nums):
                    out["skipped"] += 1
                    continue
                out["realized"] += 1
                for key, n in zip(("tokens_in", "tokens_out", "bytes_in", "bytes_out"), nums):
                    out[key] += n  # type: ignore[operator]
            else:
                out["skipped"] += 1
    if out["bytes_in"]:
        out["percent_saved"] = round(100 * (out["bytes_in"] - out["bytes_out"]) / out["bytes_in"], 1)
    return out
