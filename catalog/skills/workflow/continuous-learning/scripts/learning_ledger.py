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

Exit codes: 0 ok, 2 refused (bad or unsafe id, target outside the root, missing
confirmation, duplicate id, overlapping open proposal, or a proposal that is
already accepted or rejected), 3 blocked by a validated-worse rejection,
4 restore mismatch.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LEDGER_SCHEMA = "nexus-ledger/1"
KNOWLEDGE_SCHEMA = "nexus-knowledge/1"
INDEX_SCHEMA = "nexus-ledger-index/1"
REASON_CLASSES = ("validated-worse", "environment-failure")
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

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


def _inside(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
    except ValueError:
        return False
    return True


def write_atomic(path: Path, data: bytes) -> None:
    """Write via a temp file in the same folder, then os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


class Store:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.base = self.root / ".nexus"
        self.ledger = self.base / "ledger" / "proposals.jsonl"
        self.index = self.base / "ledger" / "rejected-index.json"
        self.rollback = self.base / "ledger" / "rollback"
        self.knowledge = self.base / "knowledge"
        self.lockfile = self.base / "ledger" / ".lock"

    def safe(self, path: Path) -> Path:
        """Return path only when it resolves inside the store base."""
        if not _inside(path, self.base):
            raise ValueError(f"path escapes the store: {path}")
        return path

    @contextlib.contextmanager
    def lock(self, timeout: float = 30.0) -> Iterator[None]:
        """Hold an exclusive inter-process lock for a mutating command."""
        self.lockfile.parent.mkdir(parents=True, exist_ok=True)
        with self.lockfile.open("a+b") as fh:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    _lock_file(fh)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(0.05)
            try:
                yield
            finally:
                _unlock_file(fh)

    def records(self) -> tuple[list[dict[str, Any]], list[str]]:
        """Return (readable records, skipped-reason notes) from the append-only log."""
        recs: list[dict[str, Any]] = []
        notes: list[str] = []
        if not self.ledger.exists():
            return recs, notes
        for n, raw in enumerate(self.ledger.read_bytes().splitlines(), 1):
            try:
                rec = json.loads(raw.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                notes.append(f"line {n}: unparseable, skipped")
                continue
            if not isinstance(rec, dict):
                notes.append(f"line {n}: not a JSON object, skipped")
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
            fh.flush()
            os.fsync(fh.fileno())

    def load_index(self) -> tuple[dict[str, Any] | None, str]:
        """Return (index, state). State is ok, absent, or partial (unusable)."""
        if not self.index.exists():
            return None, "absent"
        try:
            data = json.loads(self.index.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None, "partial"
        if (
            not isinstance(data, dict)
            or data.get("schema") != INDEX_SCHEMA
            or not isinstance(data.get("rejected"), dict)
        ):
            return None, "partial"
        return data, "ok"

    def save_index(self, data: dict[str, Any]) -> None:
        data["schema"] = INDEX_SCHEMA
        write_atomic(
            self.index,
            (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"),
        )

    def rebuild_index(self) -> dict[str, Any]:
        """Rebuild the rejected index from the ledger, the source of truth."""
        recs, _ = self.records()
        props = {r.get("id"): r for r in recs if r.get("event") == "proposed"}
        rejected: dict[str, Any] = {}
        for r in recs:
            if r.get("event") != "rejected":
                continue
            prop = props.get(r.get("id"), {})
            key = r.get("key") or prop.get("key")
            if not key:
                continue
            rejected[key] = {
                "id": r.get("id"),
                "reason_class": r.get("reason_class"),
                "reason": r.get("reason", ""),
                "release": r.get("release") or prop.get("release", ""),
                "superseded": False,
            }
        for r in recs:
            if r.get("event") == "superseded":
                for v in rejected.values():
                    if v["id"] == r.get("id"):
                        v["superseded"] = True
        return {"rejected": rejected}

    def index_for_update(self) -> dict[str, Any]:
        """Return a usable index, rebuilding from the ledger when it is not ok."""
        index, state = self.load_index()
        if index is not None:
            return index
        if state == "partial":
            bak = self.index.with_name("rejected-index.json.bak")
            if not bak.exists():
                shutil.copy2(self.index, bak)
            else:
                shutil.copy2(
                    self.index,
                    bak.with_name(f"rejected-index.{_now()}.bak".replace(":", "")),
                )
        return self.rebuild_index()


if sys.platform == "win32":
    import msvcrt

    def _lock_file(fh: Any) -> None:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)

    def _unlock_file(fh: Any) -> None:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock_file(fh: Any) -> None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock_file(fh: Any) -> None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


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
        not isinstance(entry, dict)
        or entry.get("superseded")
        or entry.get("reason_class") != "validated-worse"
    ):
        return {"status": "clear"}
    then, now = _minor(entry.get("release", "")), _minor(release)
    if then is not None and now is not None and now - then > stale_after:
        return {"status": "advisory", "id": entry["id"], "reason": "rejection is stale"}
    return {"status": "blocked", "id": entry["id"], "reason": entry.get("reason", "")}


def _resolve_target(store: Store, raw: str) -> Path | None:
    """Resolve a target against the root; None when it falls outside the root."""
    p = Path(raw)
    p = (p if p.is_absolute() else store.root / p).resolve()
    return p if _inside(p, store.root) else None


def _terminal_ids(recs: list[dict[str, Any]]) -> set[Any]:
    return {r.get("id") for r in recs if r.get("event") in ("accepted", "rejected")}


def cmd_propose(store: Store, a: argparse.Namespace) -> int:
    recs, _ = store.records()
    if any(r.get("id") == a.id for r in recs):
        print(f"refused: duplicate id {a.id}", file=sys.stderr)
        return 2
    target = _resolve_target(store, a.target)
    if target is None or not target.is_file():
        print(
            f"refused: target not a file inside the root: {a.target}", file=sys.stderr
        )
        return 2
    rel = target.relative_to(store.root).as_posix()
    done = _terminal_ids(recs)
    for r in recs:
        if r.get("event") != "proposed" or r.get("id") in done:
            continue
        other = _resolve_target(store, str(r.get("target", "")))
        if other == target:
            print(
                f"refused: open proposal {r.get('id')} already targets {rel}",
                file=sys.stderr,
            )
            return 2
    verdict = check(store, a.approach, a.release, a.stale_after)
    if verdict["status"] == "blocked":
        print(json.dumps(verdict))
        return 3
    keep = store.safe(store.rollback / a.id)
    keep.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target, keep / target.name)
    store.append(
        {
            "id": a.id,
            "event": "proposed",
            "approach": redact(a.approach),
            "key": approach_key(a.approach),
            "target": rel,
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
    recs, _ = store.records()
    if a.id in _terminal_ids(recs):
        print(f"refused: {a.id} is already accepted or rejected", file=sys.stderr)
        return 2
    target = _resolve_target(store, str(prop.get("target", "")))
    saved = store.rollback / a.id / Path(str(prop.get("target", ""))).name
    if target is None or not _inside(saved, store.rollback):
        print("refused: recorded target is outside the root", file=sys.stderr)
        return 2
    if not saved.is_file():
        print(f"refused: rollback copy missing for {a.id}", file=sys.stderr)
        return 2
    pre_hash = None
    if target.is_file():
        pre = store.safe(store.rollback / a.id / f"{target.name}.pre-restore")
        shutil.copy2(target, pre)
        pre_hash = sha256(target)
    write_atomic(target, saved.read_bytes())
    if sha256(target) != prop["sha256_before"]:
        print("restore mismatch: bytes differ from before the edit", file=sys.stderr)
        return 4
    reason, lesson = redact(a.reason), redact(a.lesson or a.reason)
    entry = {
        "schema": KNOWLEDGE_SCHEMA,
        "id": a.id,
        "approach": prop["approach"],
        "reason_class": a.reason_class,
        "lesson": lesson,
        "release": prop["release"],
    }
    write_atomic(
        store.safe(store.knowledge / f"{a.id}.json"),
        (json.dumps(entry, indent=2) + "\n").encode("utf-8"),
    )
    store.append(
        {
            "id": a.id,
            "event": "rejected",
            "reason_class": a.reason_class,
            "reason": reason,
            "key": prop["key"],
            "release": prop["release"],
            "pre_restore_sha256": pre_hash,
        }
    )
    index = store.index_for_update()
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
    index = store.index_for_update()
    key = next(
        (
            k
            for k, v in index.get("rejected", {}).items()
            if isinstance(v, dict) and v.get("id") == a.id
        ),
        None,
    )
    if key is None:
        print(f"refused: no rejected entry {a.id}", file=sys.stderr)
        return 2
    index["rejected"][key]["superseded"] = True
    store.save_index(index)
    store.append({"id": a.id, "event": "superseded", "reason": redact(a.note)})
    print(json.dumps({"superseded": a.id}))
    return 0


def cmd_prune(store: Store, a: argparse.Namespace) -> int:
    path = store.safe(store.knowledge / f"{a.id}.json")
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
        except (json.JSONDecodeError, UnicodeDecodeError):
            skipped.append(f"{f.name}: unreadable")
            continue
        if not isinstance(data, dict):
            skipped.append(f"{f.name}: not a JSON object")
            continue
        if data.get("schema") != KNOWLEDGE_SCHEMA:
            skipped.append(f"{f.name}: unrecognized schema {data.get('schema')!r}")
            continue
        out.append(data)
    print(json.dumps({"entries": out, "skipped": skipped}))
    return 0


def _id_arg(value: str) -> str:
    if not ID_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError(
            f"invalid id {value!r}: use {ID_PATTERN.pattern}"
        )
    return value


def default_root() -> Path:
    """Git top-level of the working directory, else the working directory."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            stdin=subprocess.DEVNULL,
            creationflags=_NO_WINDOW,
        )
        top = done.stdout.strip()
        if top:
            return Path(top)
    except (subprocess.CalledProcessError, OSError):
        # git is missing or this is not a repository: fall back to the working directory.
        return Path.cwd()
    return Path.cwd()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--root",
        default=None,
        help="project root that holds .nexus/ (default: git top-level, else cwd)",
    )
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
            sp.add_argument("--id", required=True, type=_id_arg)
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
    store = Store(Path(a.root) if a.root else default_root())
    handlers = {
        "propose": cmd_propose,
        "reject": cmd_reject,
        "accept": cmd_accept,
        "supersede": cmd_supersede,
        "prune": cmd_prune,
        "check": cmd_check,
        "knowledge": cmd_knowledge,
    }
    if a.cmd in ("check", "knowledge"):
        return handlers[a.cmd](store, a)
    with store.lock():
        return handlers[a.cmd](store, a)


if __name__ == "__main__":
    sys.exit(main())
