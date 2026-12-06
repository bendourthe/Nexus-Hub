"""The experiment refuses before forwarding and before releasing tool calls."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from scripts.dev import t027_budget as budget
from scripts.dev import t027_messages as messages


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "budget.sqlite"
    budget.initialize(path)
    return path


def test_concurrent_reservations_and_ambiguous_restart(ledger):
    def attempt(_):
        try:
            return budget.reserve(ledger, "A", budget.RESERVABLE // 2)
        except budget.Refused:
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = [n for n in pool.map(attempt, range(8)) if n is not None]
    assert len(ids) == 2
    with pytest.raises(FileExistsError):
        budget.initialize(ledger)
    with pytest.raises(budget.Refused):
        budget.settle(ledger, ids[0], -1)
    budget.settle(ledger, ids[0], 10)
    with pytest.raises(budget.Refused):
        budget.settle(ledger, ids[0], 0)
    budget.reserve(ledger, "B", budget.RESERVABLE // 2 - 10)
    with pytest.raises(budget.Refused):
        budget.reserve(ledger, "B", 1)


def test_six_starts_including_concurrent_duplicates(ledger):
    def attempt(_):
        try:
            budget.admit_spawns(ledger, "A", ["code-reviewer"])
            return 1
        except budget.Refused:
            return 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(attempt, range(6))) == 1
    with pytest.raises(budget.Refused):
        budget.admit_spawns(ledger, "A", ["testing-reviewer", "code-reviewer"])
    budget.admit_spawns(ledger, "A", ["maintainability-reviewer", "testing-reviewer"])
    budget.admit_spawns(ledger, "B", sorted(budget.REVIEWERS))
    with pytest.raises(budget.Refused):
        budget.admit_spawns(ledger, "B", ["code-reviewer"])


def request():
    return {"model": messages.MODEL, "messages": [{"role": "user", "content": "Review"}],
            "max_tokens": 8000}


def response():
    return {"model": messages.MODEL, "type": "message", "content": [],
            "usage": {"input_tokens": 15, "output_tokens": 3, "cache_read_input_tokens": 0,
                      "cache_creation_input_tokens": 0, "service_tier": "standard"}}


@pytest.mark.parametrize("change", [
    {"model": "some-alias"}, {"tools": [{"type": "web_search", "name": "web_search"}]},
    {"cache_control": {"type": "ephemeral", "ttl": "1h"}}, {"speed": "fast"},
    {"service_tier": "auto"}, {"messages": [{"content": [{"type": "document"}]}]},
])
def test_unqualified_requests_never_reach_provider(ledger, change):
    with pytest.raises(budget.Refused):
        messages.dispatch(ledger, "A", request() | change, lambda _: pytest.fail("forwarded"))


def test_uncertain_transport_is_charged_before_retry(ledger):
    def dropped(_):
        raise TimeoutError
    with pytest.raises(TimeoutError):
        messages.dispatch(ledger, "A", request(), dropped)
    with budget.transaction(ledger) as db:
        assert db.execute("SELECT settled FROM calls").fetchall() == [(None,)]
    with pytest.raises(budget.Refused, match="has stopped"):
        messages.dispatch(ledger, "B", request(), lambda _: pytest.fail("forwarded"))


def test_returned_tools_checked_before_delivery(ledger):
    data = response()
    data["content"] = [{"type": "tool_use", "name": "Agent", "input": {
        "subagent_type": "code-reviewer", "description": "Review fixture", "prompt": "Review fixture"}}]
    outbound = request() | {"tools": [{"name": "Agent"}]}
    assert messages.dispatch(ledger, "A", outbound, lambda _: data) == data
    with pytest.raises(budget.Refused, match="already started"):
        messages.dispatch(ledger, "A", outbound, lambda _: data)


@pytest.mark.parametrize("advertised,extra", [(False, {}), (True, {"run_in_background": True})])
def test_child_or_background_agent_request_is_never_delivered(ledger, advertised, extra):
    data = response()
    data["content"] = [{"type": "tool_use", "name": "Agent", "input": {
        "subagent_type": "testing-reviewer", "description": "Review", "prompt": "Review", **extra}}]
    outbound = request() | {"tools": [{"name": "Agent"}] if advertised else []}
    with pytest.raises(budget.Refused):
        messages.dispatch(ledger, "A", outbound, lambda _: data)


def test_unqualified_response_keeps_entire_reservation(ledger):
    data = response()
    data["usage"]["cache_creation"] = {"ephemeral_1h_input_tokens": 1}
    def unexpected_rate(outbound):
        assert outbound["inference_geo"] == "global"
        assert outbound["service_tier"] == "standard_only"
        return data
    with pytest.raises(budget.Refused, match="cache billing"):
        messages.dispatch(ledger, "A", request(), unexpected_rate)
    with pytest.raises(budget.Refused, match="has stopped"):
        messages.dispatch(ledger, "A", request(), lambda _: pytest.fail("forwarded"))


def test_read_tool_never_reaches_client(ledger):
    data = response()
    data["content"] = [{"type": "tool_use", "name": "Read", "input": {"file_path": "private"}}]
    with pytest.raises(budget.Refused, match="response tool"):
        messages.dispatch(ledger, "B", request(), lambda _: data)


def test_restarts_and_new_receipts_cannot_reset_experiment_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(budget.Path, "home", classmethod(lambda cls: tmp_path))
    receipt = "a" * 64
    commitment = budget.enroll_ledger()
    db = budget.experiment_ledger(receipt, commitment)
    budget.reserve(db, "A", budget.RESERVABLE)
    with pytest.raises(budget.Refused, match="budget"):
        budget.reserve(budget.experiment_ledger(receipt, commitment), "B", 1)
    with pytest.raises(budget.Refused, match="another receipt"):
        budget.experiment_ledger("b" * 64, commitment)
    db.unlink()
    with pytest.raises(budget.Refused, match="unavailable"):
        budget.experiment_ledger(receipt, commitment)
    assert budget.enroll_ledger() != commitment
    with pytest.raises(budget.Refused, match="signed enrollment"):
        budget.experiment_ledger(receipt, commitment)


@pytest.fixture
def enrolled(tmp_path, monkeypatch):
    monkeypatch.setattr(budget.Path, "home", classmethod(lambda cls: tmp_path))
    receipt = "a" * 64
    commitment = budget.enroll_ledger()
    return budget.experiment_ledger(receipt, commitment), receipt, commitment


def _anchor(db):
    return next(db.parent.glob("anchor-*.log"))


def test_a_restored_ledger_copy_cannot_reset_the_caps(enrolled):
    db, receipt, commitment = enrolled
    snapshot = db.read_bytes()
    budget.reserve(db, "A", budget.RESERVABLE)
    budget.admit_spawns(db, "A", ["code-reviewer", "maintainability-reviewer", "testing-reviewer"])
    db.write_bytes(snapshot)
    with pytest.raises(budget.Refused, match="restored copy"):
        budget.experiment_ledger(receipt, commitment)
    with pytest.raises(budget.Refused, match="restored copy"):
        budget.reserve(db, "B", 1)
    with pytest.raises(budget.Refused, match="restored copy"):
        budget.admit_spawns(db, "B", ["code-reviewer"])


def test_a_missing_or_edited_spend_record_refuses(enrolled):
    db, receipt, commitment = enrolled
    budget.reserve(db, "A", 5)
    anchor = _anchor(db)
    lines = anchor.read_text(encoding="ascii").splitlines()
    anchor.write_text("\n".join(lines[:-1] + [lines[-1].replace('"reserved": 5', '"reserved": 0')]) + "\n", encoding="ascii")
    with pytest.raises(budget.Refused, match="signed sequence"):
        budget.reserve(db, "A", 1)
    anchor.write_text("\n".join([lines[0], lines[0]]) + "\n", encoding="ascii")
    with pytest.raises(budget.Refused, match="signed sequence"):
        budget.reserve(db, "A", 1)
    anchor.unlink()
    with pytest.raises(budget.Refused, match="missing"):
        budget.experiment_ledger(receipt, commitment)


def test_every_spending_step_extends_the_signed_record(enrolled):
    db, receipt, _ = enrolled
    call = budget.reserve(db, "A", 7)
    budget.claim_request(db, receipt, "A", call, 7, "parent", "max")
    budget.settle(db, call, 3)
    budget.admit_spawns(db, "A", ["code-reviewer"])
    entries = [line for line in _anchor(db).read_text(encoding="ascii").splitlines()]
    assert len(entries) == 4  # enrollment, reservation, dispatch, start; settling never lowers a total
    assert '"reserved": 7' in entries[-1] and '"spawns": 1' in entries[-1] and '"dispatched": 1' in entries[-1]


def test_a_crash_after_the_record_but_before_commit_fails_closed(enrolled, monkeypatch):
    db, receipt, commitment = enrolled
    real = budget._append_anchor

    def crash(path, conn, nonce):
        real(path, conn, nonce)
        raise OSError("simulated crash before commit")

    monkeypatch.setattr(budget, "_append_anchor", crash)
    with pytest.raises(OSError):
        budget.reserve(db, "A", 9)
    monkeypatch.setattr(budget, "_append_anchor", real)
    with pytest.raises(budget.Refused, match="restored copy"):
        budget.experiment_ledger(receipt, commitment)


def test_a_cost_above_its_reservation_is_recorded_and_stops_the_experiment(ledger):
    first = budget.reserve(ledger, "A", 100)
    with pytest.raises(budget.Refused, match="more than its reservation"):
        budget.settle(ledger, first, 150)
    with budget.transaction(ledger) as db:
        assert db.execute("SELECT settled FROM calls WHERE id=?", (first,)).fetchone() == (150,)
    with pytest.raises(budget.Refused, match="has stopped"):
        budget.reserve(ledger, "B", 1)


def test_an_arm_start_survives_folder_deletion_and_ledger_restore(enrolled):
    db, receipt, commitment = enrolled
    snapshot = db.read_bytes()
    budget.start_arm(db, "A")
    with pytest.raises(budget.Refused, match="restart refused"):
        budget.start_arm(db, "A")
    budget.start_arm(db, "B")
    db.write_bytes(snapshot)
    with pytest.raises(budget.Refused, match="restored copy"):
        budget.start_arm(db, "A")


class _CountedSender:
    """A counted sender whose paid reply fails verification after payment."""

    def __init__(self, reply):
        self.reply = reply
        self.released = False

    def count_input(self, path, outbound):
        return 10

    def send_reserved(self, path, arm, call, outbound, amount):
        return self.reply

    def release(self):
        self.released = True


@pytest.mark.parametrize("input_tokens", [20_000, 100])
def test_a_reply_that_fails_checks_after_payment_is_recorded_and_stops(ledger, input_tokens):
    reply = response()
    reply["usage"]["input_tokens"] = input_tokens
    reply["usage"]["new_billing_field"] = 1  # unknown field: verification refuses after payment
    sender = _CountedSender(reply)
    reserved = messages.reservation(10, request()["max_tokens"])
    with pytest.raises(budget.Refused, match="Unqualified billing"):
        messages.dispatch(ledger, "A", request(), sender)
    with budget.transaction(ledger) as db:
        settled, = db.execute("SELECT settled FROM calls").fetchone()
    stated = input_tokens * messages.INPUT_RATE + 3 * messages.OUTPUT_RATE
    assert settled == (stated if stated > reserved else None)  # never less than the reservation
    assert not sender.released
    with pytest.raises(budget.Refused, match="has stopped"):
        messages.dispatch(ledger, "B", request(), sender)


def test_a_storage_fault_while_settling_after_payment_still_stops(ledger, monkeypatch):
    import sqlite3
    sender = _CountedSender(response())

    def broken(*_args, **_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(messages, "settle", broken)
    with pytest.raises(sqlite3.OperationalError):
        messages.dispatch(ledger, "A", request(), sender)
    assert not sender.released
    with pytest.raises(budget.Refused, match="has stopped"):
        budget.reserve(ledger, "B", 1)
