"""Mechanical leak check for ``_context_report.py`` (v4.16.3).

Usage: ``python leak_check_context_report.py <transcript.jsonl>``

Extracts user and tool text locally, builds every 8-word shingle, runs the report
in-process, and checks that no shingle appears in the report output. Prints only
``PASS`` or ``FAIL`` (never any content) and exits 0 or 1.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HOOKS_DIR))

import _context_report  # noqa: E402

SHINGLE = 8


def _texts(content: object) -> list[str]:
    if isinstance(content, str):
        return [content]
    out: list[str] = []
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict):
            if isinstance(block.get("text"), str):
                out.append(block["text"])
            if block.get("type") == "tool_result":
                out.extend(_texts(block.get("content")))
    return out


def shingles(path: Path) -> set[str]:
    found: set[str] = set()
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            message = record.get("message") if isinstance(record, dict) else None
            if not isinstance(message, dict):
                continue
            for text in _texts(message.get("content")):
                words = text.split()
                for i in range(len(words) - SHINGLE + 1):
                    found.add(" ".join(words[i : i + SHINGLE]))
    return found


def report_output(path: Path) -> str:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        _context_report.main([str(path)])
    return out.getvalue() + err.getvalue()


def leaked(path: Path) -> bool:
    text = report_output(path)
    return any(s in text for s in shingles(path))


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("FAIL")
        return 1
    result = leaked(Path(argv[0]))
    print("FAIL" if result else "PASS")
    return 1 if result else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
