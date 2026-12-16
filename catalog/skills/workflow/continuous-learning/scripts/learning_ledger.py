#!/usr/bin/env python3
"""Durable knowledge and proposal ledger for the continuous-learning skill.

Everything is local and stdlib-only. State lives under ``<root>/.nexus/``:

- ``ledger/proposals.jsonl``  append-only log, one JSON record per event
- ``ledger/rejected-index.json``  compact index of rejected approaches
- ``ledger/rollback/<id>/``  byte copy of each target, taken before the edit
- ``knowledge/<id>.json``  one knowledge entry per rejected proposal

Invariant: a knowledge entry is never removed as a side effect of a rollback or
rejection. It is removed only by ``prune --confirm``. Every record carries a
``schema`` field; an unrecognized value is reported and skipped, never coerced.

Exit codes: 0 ok, 2 refused (missing confirmation or duplicate id), 3 blocked
by a validated-worse rejection, 4 restore mismatch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LEDGER_SCHEMA = "nexus-ledger/1"
KNOWLEDGE_SCHEMA = "nexus-knowledge/1"
INDEX_SCHEMA = "nexus-ledger-index/1"
REASON_CLASSES = ("validated-worse", "environment-failure")

_SECRET = re.compile(
    r"(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}"
    r"|(?i:bearer)\s+[A-Za-z0-9._-]{16,}|(?i:(?:password|secret|token|api[_-]?key))\s*[=:]\s*\S+)"
)


def redact(text: str) -> str:
    """Replace secret-shaped substrings before anything is written."""
    return _SECRET.sub("[REDACTED]", text)


def approach_key(approach: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", redact(approach).lower()).strip("-")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, root: Path) -> None:
        self.base = root / ".nexus"
        self.ledger = self.base / "ledger" / "proposals.jsonl"
        self.index = self.base / "ledger" / "rejected-index.json"
        self.rollback = self.base / "ledger" / "rollback"
        self.knowledge = self.base / "knowledge"

    def records(self) -> tuple[list[dict[str, Any]], list[str]]:
        """Return (readable records, skipped-reason notes) from the append-only log."""
        recs: list[dict[str, Any]] = []
        notes: list[str] = []
        if not self.ledger.exists():
            return recs, notes
        for n, line in enumerate(
            self.ledger.read_text(encoding="utf-8").splitlines(), 1
        ):
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                notes.append(f"line {n}: unparseable, skipped")
                continue
            if rec.get("schema") != LEDGER_SCHEMA:
                notes.append(
                    f"line {n}: unrecognized schema {rec.get('schema')!r}, skipped"
                )
                continue
            recs.append(rec)
        return recs, notes

    def append(self, rec: dict[str, Any]) -> None:
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        rec = {"schema": LEDGER_SCHEMA, "ts": _now(), **rec}
        with self.ledger.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")

    def load_index(self) -> tuple[dict[str, Any] | None, str]:
        """Return (index, state). State is ok, absent, or partial (unparseable)."""
        if not self.index.exists():
            return None, "absent"
        try:
            data = json.loads(self.index.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None, "partial"
        if data.get("schema") != INDEX_SCHEMA:
            return None, "partial"
        return data, "ok"

    def save_index(self, data: dict[str, Any]) -> None:
        self.index.parent.mkdir(parents=True, exist_ok=True)
        data["schema"] = INDEX_SCHEMA
        self.index.write_text(
            json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )


def _minor(release: str) -> int | None:
    m = re.match(r"v?(\d+)\.(\d+)", release or "")
    return int(m.group(1)) * 1000 + int(m.group(2)) if m else None


def check(
    store: Store, approach: str, release: str, stale_after: int
) -> dict[str, Any]:
    """Look an approach up in the rejected index. Only validated-worse blocks."""
    index, state = store.load_index()
    if state != "ok" or index is None:
        return {
            "status": "unverified",
            "reason": f"rejected index {state}; history not checked",
        }
    entry = index.get("rejected", {}).get(approach_key(approach))
    if (
        not entry
        or entry.get("superseded")
        or entry.get("reason_class") != "validated-worse"
    ):
        return {"status": "clear"}
    then, now = _minor(entry.get("release", "")), _minor(release)
    if then is not None and now is not None and now - then > stale_after:
        return {"status": "advisory", "id": entry["id"], "reason": "rejection is stale"}
    return {"status": "blocked", "id": entry["id"], "reason": entry.get("reason", "")}


def cmd_propose(store: Store, a: argparse.Namespace) -> int:
    recs, _ = store.records()
    if any(r.get("id") == a.id for r in recs):
        print(f"refused: duplicate id {a.id}", file=sys.stderr)
        return 2
    verdict = check(store, a.approach, a.release, a.stale_after)
    if verdict["status"] == "blocked":
        print(json.dumps(verdict))
        return 3
    target = Path(a.target)
    keep = store.rollback / a.id
    keep.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target, keep / target.name)
    store.append(
        {
            "id": a.id,
            "event": "proposed",
            "approach": redact(a.approach),
            "key": approach_key(a.approach),
            "target": str(target),
            "sha256_before": sha256(target),
            "release": a.release,
            "history": verdict["status"],
        }
    )
    print(json.dumps({"proposed": a.id, "history": verdict["status"]}))
    return 0


def _proposal(store: Store, pid: str) -> dict[str, Any] | None:
    recs, _ = store.records()
    for r in recs:
        if r.get("id") == pid and r.get("event") == "proposed":
            return r
    return None


def cmd_reject(store: Store, a: argparse.Namespace) -> int:
    prop = _proposal(store, a.id)
    if prop is None:
        print(f"refused: no proposal {a.id}", file=sys.stderr)
        return 2
    target = Path(prop["target"])
    shutil.copy2(store.rollback / a.id / target.name, target)
    if sha256(target) != prop["sha256_before"]:
        print("restore mismatch: bytes differ from before the edit", file=sys.stderr)
        return 4
    reason, lesson = redact(a.reason), redact(a.lesson or a.reason)
    store.knowledge.mkdir(parents=True, exist_ok=True)
    entry = {
        "schema": KNOWLEDGE_SCHEMA,
        "id": a.id,
        "approach": prop["approach"],
        "reason_class": a.reason_class,
        "lesson": lesson,
        "release": prop["release"],
    }
    (store.knowledge / f"{a.id}.json").write_text(
        json.dumps(entry, indent=2) + "\n", encoding="utf-8"
    )
    store.append(
        {
            "id": a.id,
            "event": "rejected",
            "reason_class": a.reason_class,
            "reason": reason,
        }
    )
    index, _ = store.load_index()
    index = index or {"rejected": {}}
    index["rejected"][prop["key"]] = {
        "id": a.id,
        "reason_class": a.reason_class,
        "reason": reason,
        "release": prop["release"],
        "superseded": False,
    }
    store.save_index(index)
    print(
        json.dumps(
            {"rejected": a.id, "restored": True, "sha256": prop["sha256_before"]}
        )
    )
    return 0


def cmd_accept(store: Store, a: argparse.Namespace) -> int:
    if _proposal(store, a.id) is None:
        print(f"refused: no proposal {a.id}", file=sys.stderr)
        return 2
    store.append({"id": a.id, "event": "accepted"})
    print(json.dumps({"accepted": a.id}))
    return 0


def cmd_supersede(store: Store, a: argparse.Namespace) -> int:
    index, state = store.load_index()
    key = next(
        (k for k, v in (index or {}).get("rejected", {}).items() if v["id"] == a.id),
        None,
    )
    if index is None or key is None:
        print(f"refused: no rejected entry {a.id} (index {state})", file=sys.stderr)
        return 2
    index["rejected"][key]["superseded"] = True
    store.save_index(index)
    store.append({"id": a.id, "event": "superseded", "reason": redact(a.note)})
    print(json.dumps({"superseded": a.id}))
    return 0


def cmd_prune(store: Store, a: argparse.Namespace) -> int:
    path = store.knowledge / f"{a.id}.json"
    if not a.confirm:
        print("refused: prune removes content and needs --confirm", file=sys.stderr)
        return 2
    if not path.exists():
        print(f"refused: no knowledge entry {a.id}", file=sys.stderr)
        return 2
    path.unlink()
    store.append({"id": a.id, "event": "pruned", "verdict": "Delete"})
    print(json.dumps({"pruned": a.id}))
    return 0


def cmd_check(store: Store, a: argparse.Namespace) -> int:
    verdict = check(store, a.approach, a.release, a.stale_after)
    print(json.dumps(verdict))
    return 3 if verdict["status"] == "blocked" else 0


def cmd_knowledge(store: Store, _a: argparse.Namespace) -> int:
    """List readable knowledge entries; report and skip any unrecognized schema."""
    out: list[dict[str, Any]] = []
    skipped: list[str] = []
    for f in sorted(store.knowledge.glob("*.json")) if store.knowledge.exists() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            skipped.append(f"{f.name}: unreadable")
            continue
        if data.get("schema") != KNOWLEDGE_SCHEMA:
            skipped.append(f"{f.name}: unrecognized schema {data.get('schema')!r}")
            continue
        out.append(data)
    print(json.dumps({"entries": out, "skipped": skipped}))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--root", default=".", help="project root that holds .nexus/")
    p.add_argument("--release", default="", help="current release, for example v4.16.2")
    p.add_argument(
        "--stale-after",
        type=int,
        default=2,
        help="minors before a rejection is advisory",
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in (
        "propose",
        "reject",
        "accept",
        "supersede",
        "prune",
        "check",
        "knowledge",
    ):
        sp = sub.add_parser(name)
        if name in ("propose", "check"):
            sp.add_argument("--approach", required=True)
        if name == "propose":
            sp.add_argument("--target", required=True)
        if name != "check" and name != "knowledge":
            sp.add_argument("--id", required=True)
        if name == "reject":
            sp.add_argument("--reason-class", required=True, choices=REASON_CLASSES)
            sp.add_argument("--reason", required=True)
            sp.add_argument("--lesson")
        if name == "supersede":
            sp.add_argument("--note", required=True)
        if name == "prune":
            sp.add_argument("--confirm", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    store = Store(Path(a.root))
    handlers = {
        "propose": cmd_propose,
        "reject": cmd_reject,
        "accept": cmd_accept,
        "supersede": cmd_supersede,
        "prune": cmd_prune,
        "check": cmd_check,
        "knowledge": cmd_knowledge,
    }
    return handlers[a.cmd](store, a)


if __name__ == "__main__":
    sys.exit(main())
