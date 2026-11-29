#!/usr/bin/env python3
"""Generate the checker's copy of the approval-mode table from its one owner.

`docs/policy/approval-modes.json` owns approval-mode behavior. The installed
checker cannot read `docs/policy/`, so `--apply` rewrites the marked block in
`scripts/approval_binding.py` from the JSON and `--check` fails when that block
differs. Repository-internal: not installed (listed in DEV_ONLY_SCRIPTS).
"""

from __future__ import annotations

import argparse
import json
import os
import pprint
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "policy" / "approval-modes.json"
TARGET = ROOT / "scripts" / "approval_binding.py"
BEGIN = "# BEGIN GENERATED: approval-modes (scripts/build_approval_modes.py; edit docs/policy/approval-modes.json)"
END = "# END GENERATED: approval-modes"
MODES = ("manual", "auto", "full-auto")


class TableError(ValueError):
    """The source table cannot be turned into a constant."""


def _rows(rows: object, label: str) -> dict[str, dict]:
    if not isinstance(rows, list):
        raise TableError(f"{label} must be a list")
    out: dict[str, dict] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise TableError(f"{label} row without an id")
        entry: dict = {mode: row[mode] for mode in MODES if mode in row}
        if len(entry) != len(MODES):
            raise TableError(f"{label} row {row['id']} lacks a mode value")
        if "condition" in row:
            entry["condition"] = row["condition"]
            entry["otherwise"] = dict(row.get("otherwise") or {})
        out[row["id"]] = entry
    return out


def constant(source: Path = SOURCE) -> str:
    """The generated block, markers included, ending in one newline."""
    try:
        table = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TableError(f"cannot read {source}: {exc}") from exc
    if not isinstance(table, dict):
        raise TableError("the table must be a JSON object")
    value = {
        "schema_version": table["schema_version"],
        "fallback": table["fallback"],
        "combine": table["combine"],
        "actions": _rows(table.get("actions"), "actions"),
        "categories": _rows(table.get("blocker_categories"), "blocker_categories"),
        "limits": [item["id"] for item in table.get("limits", [])],
        "guarded_hosts": list(table.get("guarded_hosts", [])),
    }
    body = pprint.pformat(value, sort_dicts=False, width=100)
    return f"{BEGIN}\nAPPROVAL_MODE_TABLE: dict = {body}\n{END}\n"


def _split(text: str) -> tuple[str, str, str]:
    """Return the text before the block, the block body, and the text after it."""
    if (
        text.count(BEGIN) != 1
        or text.count(END) != 1
        or text.index(BEGIN) > text.index(END)
    ):
        raise TableError(
            f"{TARGET.name} needs exactly one generated block between its markers"
        )
    head, rest = text.split(BEGIN, 1)
    block, tail = rest.split(END, 1)
    return head, block, tail.removeprefix("\n")


def _read(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def rendered(text: str, source: Path = SOURCE) -> str:
    head, _, tail = _split(text)
    return head + constant(source) + tail


def check(target: Path = TARGET, source: Path = SOURCE) -> int:
    text = _read(target)
    try:
        want = rendered(text, source)
    except TableError as exc:
        print(f"approval-modes: {exc}", file=sys.stderr)
        return 2
    if want == text:
        print("approval-modes: generated table is current")
        return 0
    have = BEGIN + _split(text)[1] + END
    differing = sorted(
        {line.strip() for line in constant(source).splitlines()}
        ^ {line.strip() for line in have.splitlines()}
    )
    print(
        "approval-modes: generated table differs from docs/policy/approval-modes.json",
        file=sys.stderr,
    )
    for line in differing[:12]:
        print(f"  differs: {line[:120]}", file=sys.stderr)
    print("run: python scripts/build_approval_modes.py --apply", file=sys.stderr)
    return 1


def apply(target: Path = TARGET, source: Path = SOURCE) -> int:
    raw = target.read_bytes()
    crlf = b"\r\n" in raw
    try:
        out = rendered(raw.decode("utf-8").replace("\r\n", "\n"), source)
    except TableError as exc:
        print(f"approval-modes: {exc}", file=sys.stderr)
        return 2
    data = (out.replace("\n", "\r\n") if crlf else out).encode("utf-8")
    descriptor, name = tempfile.mkstemp(dir=target.parent, prefix=".approval-modes-")
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
        os.replace(name, target)
    except OSError:
        Path(name).unlink(missing_ok=True)
        raise
    print("approval-modes: generated table written")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--apply", action="store_true", help="rewrite the generated block"
    )
    group.add_argument(
        "--check", action="store_true", help="fail when the block drifts"
    )
    args = parser.parse_args(argv)
    return apply() if args.apply else check()


if __name__ == "__main__":
    raise SystemExit(main())
