"""Atomic reservations for the v4.15.9 two-arm Claude Code experiment.

Amounts are integer billionths of a US dollar. Unknown outcomes retain their
entire reservation. The runner owns one database for both arms and all retries.
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

BUDGET = 10_000_000_000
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
                CHECK (settled IS NULL OR settled BETWEEN 0 AND reserved)
            );
            CREATE TABLE spawns (
                arm TEXT NOT NULL, reviewer TEXT NOT NULL, PRIMARY KEY (arm, reviewer)
            );
            CREATE TABLE binding (slot INTEGER PRIMARY KEY CHECK (slot=1), receipt TEXT NOT NULL);
        """)


@contextmanager
def transaction(path: Path):
    # mode=rw refuses a missing ledger. Serialize admission across processes.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db


def experiment_ledger(verified_receipt: str) -> Path:
    """Open the single T027 ledger. The caller must authenticate the receipt first."""
    if not isinstance(verified_receipt, str) or not re.fullmatch(r"[a-f0-9]{64}", verified_receipt):
        raise Refused("Invalid experiment receipt digest")
    directory = Path.home() / ".nexus-hub" / "experiments" / "v4159-t027"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "budget.sqlite"
    try:
        initialize(path)
    except FileExistsError:
        with transaction(path) as db:
            if db.execute("SELECT receipt FROM binding WHERE slot=1").fetchone() != (verified_receipt,):
                raise Refused("Ledger is incomplete or belongs to another receipt")
    else:
        with transaction(path) as db:
            db.execute("INSERT INTO binding VALUES(1, ?)", (verified_receipt,))
    return path


def reserve(path: Path, arm: str, amount: int) -> int:
    if arm not in ARMS or type(amount) is not int or not 0 < amount <= BUDGET:
        raise Refused("Invalid reservation")
    with transaction(path) as db:
        used, = db.execute("SELECT COALESCE(SUM(COALESCE(settled, reserved)), 0) FROM calls").fetchone()
        if amount > BUDGET - used:
            raise Refused("Request would exceed the $10 experiment budget")
        return db.execute("INSERT INTO calls(arm, reserved) VALUES (?, ?)", (arm, amount)).lastrowid


def settle(path: Path, call: int, amount: int) -> None:
    if type(amount) is not int or amount < 0:
        raise Refused("Invalid cost")
    with transaction(path) as db:
        updated = db.execute(
            "UPDATE calls SET settled=? WHERE id=? AND settled IS NULL AND reserved>=?",
            (amount, call, amount),
        )
        if updated.rowcount != 1:
            raise Refused("Cost is unverified or already settled")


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
