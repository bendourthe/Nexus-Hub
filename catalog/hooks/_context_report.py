"""Per-request context report for a Claude Code transcript (v4.16.3).

Read-only, standard library only. Prints one row per main-loop model request with
exact totals (from ``usage``, printed bare) and estimated growth (printed with
``~``), then the top tool calls by attributed growth, then a footer.

Usage:
    python _context_report.py <transcript.jsonl> [--top N] [--window N] [--json]
    python _context_report.py --current [--top N] [--window N] [--json]

Growth for a request is its input minus the previous request's input, with the
previous request's output subtracted first (it re-enters the input as assistant
content) and the result clamped at zero. It is split over the user message and tool
results added since the previous request at about 4 characters per token. What the
split cannot explain prints as ``~unattributed``: thinking dropped from context and
hook-injected context both land there.

Output contract: counts, tool names, timestamps and per-tool ordinals only. Never
prompt text, tool input, tool output, thinking or paths. MCP server segments are
hashed. An uncaught exception prints only its class name.

Exit codes: 0 report printed, 1 internal error, 2 input error (named).
Only Claude Code transcripts are supported.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Any, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import _transcript_reader as reader  # noqa: E402

CHARS_PER_TOKEN = 4


@dataclass
class Share:
    label: str
    ordinal: int
    total: int
    tokens: int


@dataclass
class Row:
    request: reader.Request
    growth: int
    unattributed: int
    shares: list[Share]


def _rows(requests: Sequence[reader.Request]) -> list[Row]:
    rows: list[Row] = []
    prev_in, prev_out = 0, 0
    for req in requests:
        adjusted = max(0, req.input_tokens - prev_in - prev_out)
        parts = [("user message", 0, 0, req.user_chars // CHARS_PER_TOKEN)] if req.user_chars else []
        parts += [(a.name, a.ordinal, a.total, a.chars // CHARS_PER_TOKEN) for a in req.answers]
        wanted = sum(p[3] for p in parts)
        scale = min(1.0, adjusted / wanted) if wanted else 1.0
        shares = [Share(p[0], p[1], p[2], int(p[3] * scale)) for p in parts]
        explained = sum(s.tokens for s in shares)
        rows.append(Row(req, adjusted, max(0, adjusted - explained), shares))
        prev_in, prev_out = req.input_tokens, req.output_tokens
    return rows


def _label(share: Share) -> str:
    if not share.ordinal:
        return share.label
    return "%s #%d of %d" % (share.label, share.ordinal, share.total)


def _markers(req: reader.Request) -> str:
    marks = []
    if req.compacted:
        marks.append("compacted before" + (" (inferred)" if req.compacted == "inferred" else ""))
    if req.stop_reason == "max_tokens":
        marks.append("cut off (max_tokens)")
    return "; ".join(marks)


def _top(rows: Sequence[Row], count: int) -> list[tuple[Row, Share]]:
    calls = [(r, s) for r in rows for s in r.shares if s.ordinal]
    calls.sort(key=lambda item: -item[1].tokens)
    return calls[:count]


def _savings(t: reader.Transcript) -> dict[str, Any] | None:
    """Compressor savings in the transcript's time window, or None when not installed.

    The compressor package owns the ledger path and its parsing; this only asks it.
    """
    try:
        from nexus_context_compressor.savings import summarize

        first, last = t.requests[0].timestamp, t.requests[-1].timestamp
        return dict(summarize(first or None, last or None))
    except Exception:  # noqa: BLE001 - absent or broken package means "not installed"
        return None


def _savings_line(data: dict[str, Any] | None) -> str:
    if data is None:
        return "compressor savings: not installed"
    if not data["realized"]:
        return "compressor savings (all sessions in this time window): none recorded"
    return "compressor savings (all sessions in this time window): %d realized, bytes %d -> %d (%.1f%% saved)" % (
        data["realized"], data["bytes_in"], data["bytes_out"], data["percent_saved"],
    )


def _footer(t: reader.Transcript, rows: Sequence[Row]) -> list[str]:
    skipped = t.unparseable + t.without_usage
    lines = []
    if skipped:
        lines.append(
            "%d records skipped: %d unparseable, %d without usage"
            % (skipped, t.unparseable, t.without_usage)
        )
    lines.append("%d sidechain records excluded" % t.sidechain_records)
    lines.append("~unattributed total: ~%d tokens" % sum(r.unattributed for r in rows))
    lines.append(_savings_line(_savings(t)))
    return lines


def render_text(t: reader.Transcript, top: int, window: int | None) -> str:
    rows = _rows(t.requests)
    out = ["context report: %d requests" % len(rows)]
    out.append("window: %d tokens" % window if window else "window size unknown")
    out.append("totals are exact from usage; ~ marks an estimate")
    out.append("")
    out.append("req  time                  input         output   growth   answered / markers")
    for row in rows:
        req = row.request
        parts = [_label(s) + " ~" + str(s.tokens) for s in row.shares if s.ordinal]
        if row.shares and row.shares[0].ordinal == 0 and row.shares[0].tokens:
            parts.insert(0, "user message ~" + str(row.shares[0].tokens))
        if row.unattributed:
            parts.append("~unattributed ~" + str(row.unattributed))
        marks = _markers(req)
        pct = " (%d%%)" % round(100 * req.input_tokens / window) if window else ""
        out.append(
            "%-4d %-21s %-13s %-8s ~%-7d %s"
            % (req.index, req.timestamp, str(req.input_tokens) + pct, req.output_tokens, row.growth,
               ", ".join(parts) + ((" | " if parts else "") + marks if marks else ""))
        )
    out.append("")
    out.append("top %d tool calls by attributed growth:" % top)
    for n, (row, share) in enumerate(_top(rows, top), 1):
        out.append("%d. %s at %s (request %d): ~%d tokens" % (n, _label(share), row.request.timestamp, row.request.index, share.tokens))
    out.append("")
    out.extend(_footer(t, rows))
    return "\n".join(reader.clean(line, 200) for line in out) + "\n"


def render_json(t: reader.Transcript, top: int, window: int | None) -> str:
    rows = _rows(t.requests)
    data: dict[str, Any] = {
        "window": window,
        "requests": [
            {
                "index": r.request.index,
                "timestamp": r.request.timestamp,
                "input": r.request.input_tokens,
                "output": r.request.output_tokens,
                "growth_est": r.growth,
                "unattributed_est": r.unattributed,
                "answered": [
                    {"tool": s.label, "ordinal": s.ordinal, "of": s.total, "tokens_est": s.tokens}
                    for s in r.shares
                ],
                "compacted": r.request.compacted,
                "stop_reason": r.request.stop_reason,
            }
            for r in rows
        ],
        "top": [
            {"request": row.request.index, "tool": s.label, "ordinal": s.ordinal, "of": s.total, "tokens_est": s.tokens}
            for row, s in _top(rows, top)
        ],
        "skipped": {"unparseable": t.unparseable, "without_usage": t.without_usage},
        "sidechain_records": t.sidechain_records,
        "unattributed_total_est": sum(r.unattributed for r in rows),
        "compressor_savings": _savings(t),
    }
    return json.dumps(data, indent=2) + "\n"


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="_context_report.py", description=__doc__.split("\n\n")[0])
    p.add_argument("transcript", nargs="?", help="path to a Claude Code transcript (.jsonl)")
    p.add_argument("--current", action="store_true", help="use the newest transcript for this project")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--window", type=int, default=None)
    p.add_argument("--json", action="store_true")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
        if args.top < 1 or (args.window is not None and args.window < 1):
            sys.stderr.write("error: invalid-argument: --top and --window must be positive\n")
            return 2
        if bool(args.transcript) == bool(args.current):
            sys.stderr.write("error: invalid-argument: give a transcript path or --current\n")
            return 2
        path = reader.resolve_current() if args.current else args.transcript
        t = reader.read_transcript(path)
        render = render_json if args.json else render_text
        sys.stdout.write(render(t, args.top, args.window))
        return 0
    except reader.TranscriptError as exc:
        sys.stderr.write("error: %s: %s\n" % (exc.name, exc.message))
        return 2
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - print the class name only, never the message
        sys.stderr.write("error: internal: %s\n" % type(exc).__name__)
        return 1


if __name__ == "__main__":
    sys.exit(main())
