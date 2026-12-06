"""Atomic reservations for the v4.15.9 two-arm Claude Code experiment.

Amounts are integer billionths of a US dollar. Unknown outcomes retain their
entire reservation. The runner owns one database for both arms and all retries.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

BUDGET = 10_000_000_000
# Reservations follow token counts, which are estimates. One dollar of the approved ten is never
# reserved, so a single call that costs more than its counted reservation still stays inside the
# approved total unless its count was low by more than about 160,000 tokens beyond the margin.
HEADROOM = 1_000_000_000
RESERVABLE = BUDGET - HEADROOM
REVIEWERS = {"code-reviewer", "maintainability-reviewer", "testing-reviewer"}
ARMS = {"A", "B"}


class Refused(ValueError):
    """The experiment cannot safely admit the operation."""


def initialize(path: Path) -> None:
    # Exclusive creation prevents a restart from resetting the budget.
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            CREATE TABLE calls (
                id INTEGER PRIMARY KEY, arm TEXT NOT NULL, reserved INTEGER NOT NULL,
                settled INTEGER, CHECK (reserved > 0),
                CHECK (settled IS NULL OR settled >= 0)
            );
            CREATE TABLE overruns (call INTEGER PRIMARY KEY);
            CREATE TABLE arms_started (arm TEXT PRIMARY KEY);
            CREATE TABLE spawns (
                arm TEXT NOT NULL, reviewer TEXT NOT NULL, PRIMARY KEY (arm, reviewer)
            );
            CREATE TABLE binding (slot INTEGER PRIMARY KEY CHECK (slot=1), receipt TEXT NOT NULL);
            CREATE TABLE dispatched (call INTEGER PRIMARY KEY, role TEXT NOT NULL, effort TEXT NOT NULL,
                                     thinking TEXT NOT NULL);
            CREATE TABLE measurements (arm TEXT PRIMARY KEY, result TEXT NOT NULL);
        """)


@contextmanager
def transaction(path: Path):
    # mode=rw refuses a missing ledger. Serialize admission across processes.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            nonce = _enrollment_nonce(db)
            if nonce is not None:
                _check_anchor(path, db, nonce)
            yield db
            if nonce is not None:
                _append_anchor(path, db, nonce)


# A restored copy of an enrolled ledger would forget its own spending. Monotonic
# totals are therefore also appended, HMAC-signed with the enrollment secret, to
# a log beside the ledger, and every transaction refuses a ledger whose totals
# fall below the last signed line. The line is written before the transaction
# commits, so a crash between the two leaves the log ahead and the next run
# refuses: recovery needs a person, never a silent re-spend.
ANCHOR_FIELDS = ("reserved", "calls", "spawns", "dispatched", "overruns", "arms")


def _enrollment_nonce(db: sqlite3.Connection) -> bytes | None:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='enrollment'").fetchone():
        return None
    row = db.execute("SELECT nonce FROM enrollment WHERE slot=1").fetchone()
    return row[0] if row else None


def anchor_path(path: Path, nonce: bytes) -> Path:
    return path.with_name(f"anchor-{hashlib.sha256(nonce).hexdigest()[:16]}.log")


def _totals(db: sqlite3.Connection) -> dict[str, int]:
    reserved, calls = db.execute("SELECT COALESCE(SUM(reserved), 0), COUNT(*) FROM calls").fetchone()
    return {"reserved": reserved, "calls": calls,
            "spawns": db.execute("SELECT COUNT(*) FROM spawns").fetchone()[0],
            "dispatched": db.execute("SELECT COUNT(*) FROM dispatched").fetchone()[0],
            "overruns": db.execute("SELECT COUNT(*) FROM overruns").fetchone()[0],
            "arms": db.execute("SELECT COUNT(*) FROM arms_started").fetchone()[0]}


def _mac(nonce: bytes, seq: int, totals: dict[str, int]) -> str:
    body = json.dumps({"seq": seq, **{name: totals[name] for name in ANCHOR_FIELDS}}, sort_keys=True)
    return hmac.new(nonce, body.encode("ascii"), hashlib.sha256).hexdigest()


def _last_anchor(path: Path, nonce: bytes) -> tuple[int, dict[str, int]]:
    """The last signed totals; any unreadable, unsigned or out-of-order line refuses."""
    try:
        lines = anchor_path(path, nonce).read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise Refused("Spend record is missing; the ledger cannot be trusted") from error
    seq, totals = -1, {name: 0 for name in ANCHOR_FIELDS}
    for line in lines:
        try:
            entry = json.loads(line)
            values = {name: entry[name] for name in ANCHOR_FIELDS}
            valid = (entry["seq"] == seq + 1 and all(type(v) is int and v >= 0 for v in values.values())
                     and hmac.compare_digest(entry["mac"], _mac(nonce, entry["seq"], values)))
        except (ValueError, KeyError, TypeError) as error:
            raise Refused("Spend record is unreadable") from error
        if not valid or any(values[name] < totals[name] for name in ANCHOR_FIELDS):
            raise Refused("Spend record is not a valid signed sequence")
        seq, totals = entry["seq"], values
    if seq < 0:
        raise Refused("Spend record is missing; the ledger cannot be trusted")
    return seq, totals


def _check_anchor(path: Path, db: sqlite3.Connection, nonce: bytes) -> None:
    _, recorded = _last_anchor(path, nonce)
    current = _totals(db)
    if any(current[name] < recorded[name] for name in ANCHOR_FIELDS):
        raise Refused("Ledger is older than its signed spend record; a restored copy is refused")


def _append_anchor(path: Path, db: sqlite3.Connection, nonce: bytes) -> None:
    seq, recorded = _last_anchor(path, nonce)
    current = _totals(db)
    if current == recorded:
        return
    entry = {"seq": seq + 1, **current, "mac": _mac(nonce, seq + 1, current)}
    with anchor_path(path, nonce).open("a", encoding="ascii", newline="\n") as handle:
        handle.write(json.dumps(entry, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def ledger_path() -> Path:
    return Path.home() / ".nexus-hub" / "experiments" / "v4159-t027" / "budget.sqlite"


def enroll_ledger() -> str:
    """Prepare a new ledger before capture. A replacement has a different identity."""
    path = ledger_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    initialize(path)
    nonce = secrets.token_bytes(32)
    # The first signed line exists before the enrollment commits, so an enrolled
    # ledger is never without its spend record.
    entry = {"seq": 0, **{name: 0 for name in ANCHOR_FIELDS}}
    with anchor_path(path, nonce).open("x", encoding="ascii", newline="\n") as handle:
        handle.write(json.dumps({**entry, "mac": _mac(nonce, 0, entry)}, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    with transaction(path) as db:
        db.execute("CREATE TABLE enrollment (slot INTEGER PRIMARY KEY CHECK(slot=1), nonce BLOB NOT NULL)")
        db.execute("INSERT INTO enrollment VALUES(1, ?)", (nonce,))
    return hashlib.sha256(nonce).hexdigest()


def experiment_ledger(verified_receipt: str, commitment: str) -> Path:
    if not all(isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v) for v in (verified_receipt, commitment)):
        raise Refused("Invalid experiment receipt or ledger digest")
    path = ledger_path()
    try:
        with transaction(path) as db:
            row = db.execute("SELECT nonce FROM enrollment WHERE slot=1").fetchone()
            if not row or hashlib.sha256(row[0]).hexdigest() != commitment:
                raise Refused("Ledger differs from the signed enrollment")
            db.execute("INSERT OR IGNORE INTO binding VALUES(1, ?)", (verified_receipt,))
            if db.execute("SELECT receipt FROM binding WHERE slot=1").fetchone() != (verified_receipt,):
                raise Refused("Ledger belongs to another receipt")
    except sqlite3.Error as error:
        raise Refused("Enrolled ledger is unavailable") from error
    return path


def reserve(path: Path, arm: str, amount: int) -> int:
    if arm not in ARMS or type(amount) is not int or not 0 < amount <= RESERVABLE:
        raise Refused("Invalid reservation")
    with transaction(path) as db:
        if db.execute("SELECT 1 FROM overruns").fetchone():
            raise Refused("A call failed or cost more than its reservation; the experiment has stopped")
        used, = db.execute("SELECT COALESCE(SUM(COALESCE(settled, reserved)), 0) FROM calls").fetchone()
        if amount > RESERVABLE - used:
            raise Refused("Request would exceed the $10 experiment budget (one dollar is held back)")
        return db.execute("INSERT INTO calls(arm, reserved) VALUES (?, ?)", (arm, amount)).lastrowid


def stop(path: Path, call: int) -> None:
    """Stop the experiment after a reserved call ended without a verified, settled outcome."""
    with transaction(path) as db:
        db.execute("INSERT OR IGNORE INTO overruns VALUES(?)", (call,))


def settle(path: Path, call: int, amount: int) -> None:
    """Record the verified cost. A cost above the reservation is still recorded, so the
    ledger stays truthful when a token count was low, and every later call is refused."""
    if type(amount) is not int or amount < 0:
        raise Refused("Invalid cost")
    with transaction(path) as db:
        row = db.execute("SELECT reserved, settled FROM calls WHERE id=?", (call,)).fetchone()
        if row is None or row[1] is not None:
            raise Refused("Cost is unverified or already settled")
        db.execute("UPDATE calls SET settled=? WHERE id=?", (amount, call))
        overran = amount > row[0]
        if overran:
            db.execute("INSERT INTO overruns VALUES(?)", (call,))
    if overran:
        raise Refused("A call cost more than its reservation; it is recorded and the experiment stops")


def claim_request(path: Path, receipt: str, arm: str, call: int, amount: int, role: str, effort: str,
                  thinking: str = "null") -> None:
    """Consume an open reservation once before a credential-bearing request."""
    with transaction(path) as db:
        row = db.execute("SELECT arm,reserved,settled FROM calls WHERE id=?", (call,)).fetchone()
        if (row != (arm, amount, None)
                or db.execute("SELECT receipt FROM binding WHERE slot=1").fetchone() != (receipt,)):
            raise Refused("Open reservation does not match the authorized experiment")
        try:
            db.execute("INSERT INTO dispatched VALUES(?,?,?,?)", (call, role, effort, thinking))
        except sqlite3.IntegrityError as error:
            raise Refused("Reservation was already dispatched") from error


def start_arm(path: Path, arm: str) -> None:
    """Record an arm start before any of its work; a second start is refused, folder or not."""
    if arm not in ARMS:
        raise Refused("Unknown arm")
    try:
        with transaction(path) as db:
            db.execute("INSERT INTO arms_started VALUES (?)", (arm,))
    except sqlite3.IntegrityError as error:
        raise Refused("Interrupted arm has no completed measurement; automatic restart refused") from error


def admit_spawns(path: Path, arm: str, reviewers: list[str]) -> None:
    """Charge all requested starts before exposing any of them to the client."""
    if arm not in ARMS or any(name not in REVIEWERS for name in reviewers):
        raise Refused("Unknown arm or reviewer")
    try:
        with transaction(path) as db:
            db.executemany("INSERT INTO spawns(arm, reviewer) VALUES (?, ?)",
                           [(arm, name) for name in reviewers])
    except sqlite3.IntegrityError as error:
        raise Refused("Reviewer already started in this arm") from error
