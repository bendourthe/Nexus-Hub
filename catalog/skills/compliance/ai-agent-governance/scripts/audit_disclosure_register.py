#!/usr/bin/env python3
"""Audit the agent-behavior disclosure register.

Fails (exit 1) when a row is malformed or a deadline has expired into silence:
an ``open`` row past its lane deadline, a ``deferred`` or ``closed-no-action``
row with no recorded reason, or a ``published`` row that does not state its
release-note status. Standard library only.

Usage: audit_disclosure_register.py [--register PATH] [--today YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HEADER = ["Id", "Date observed", "Lane", "Status", "Resolution"]
LANE_DAYS = {"ready": 6, "minor": 12, "larger": 30}
STATUSES = {"open", "published", "deferred", "closed-no-action"}


def add_working_days(start: date, days: int) -> date:
    current = start
    while days > 0:
        current += timedelta(days=1)
        if current.weekday() < 5:
            days -= 1
    return current


def parse_rows(text: str) -> tuple[list[str] | None, list[list[str]]]:
    header: list[str] | None = None
    rows: list[list[str]] = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
        elif not set("".join(cells)) <= set("-: "):
            rows.append(cells)
    return header, rows


def audit(text: str, today: date) -> list[str]:
    header, rows = parse_rows(text)
    if header != HEADER:
        return [f"header row must be {HEADER}, found {header}"]
    problems: list[str] = []
    for row in rows:
        if len(row) != len(HEADER):
            problems.append(f"malformed row: {row}")
            continue
        rid, observed, lane, status, resolution = row
        if lane not in LANE_DAYS or status not in STATUSES:
            problems.append(f"{rid}: unknown lane or status ({lane}, {status})")
            continue
        if status == "open":
            try:
                observed_on = date.fromisoformat(observed)
            except ValueError:
                problems.append(f"{rid}: unparseable date")
                continue
            due = add_working_days(observed_on, LANE_DAYS[lane])
            if today > due:
                problems.append(
                    f"{rid}: open past its {lane} deadline ({due}) with no publication or recorded reason"
                )
        elif status in ("deferred", "closed-no-action") and len(resolution) < 10:
            problems.append(f"{rid}: {status} without a recorded reason")
        elif status == "published" and not re.search(
            r"release[- ]note", resolution, re.IGNORECASE
        ):
            problems.append(f"{rid}: published without stating its release-note status")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--register", default="docs/disclosures/register.md")
    ap.add_argument("--today", default=datetime.now(tz=timezone.utc).date().isoformat())
    a = ap.parse_args(argv)
    problems = audit(
        Path(a.register).read_text(encoding="utf-8"), date.fromisoformat(a.today)
    )
    for p in problems:
        print(f"FAIL: {p}", file=sys.stderr)
    print("register ok" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
