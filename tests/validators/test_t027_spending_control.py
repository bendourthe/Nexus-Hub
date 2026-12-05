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
            return budget.reserve(ledger, "A", budget.BUDGET // 2)
        except budget.Refused:
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = [n for n in pool.map(attempt, range(8)) if n is not None]
    assert len(ids) == 2
    with pytest.raises(FileExistsError):
        budget.initialize(ledger)
    with pytest.raises(budget.Refused):
        budget.settle(ledger, ids[0], -1)
    with pytest.raises(budget.Refused):
        budget.settle(ledger, ids[0], budget.BUDGET)
    budget.settle(ledger, ids[0], 10)
    with pytest.raises(budget.Refused):
        budget.settle(ledger, ids[0], 0)
    budget.reserve(ledger, "B", budget.BUDGET // 2 - 10)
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
    with pytest.raises(budget.Refused, match="budget"):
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
    with pytest.raises(budget.Refused, match="budget"):
        messages.dispatch(ledger, "A", request(), lambda _: pytest.fail("forwarded"))


def test_read_tool_never_reaches_client(ledger):
    data = response()
    data["content"] = [{"type": "tool_use", "name": "Read", "input": {"file_path": "private"}}]
    with pytest.raises(budget.Refused, match="response tool"):
        messages.dispatch(ledger, "B", request(), lambda _: data)


def test_restarts_and_new_receipts_cannot_reset_experiment_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(budget.Path, "home", classmethod(lambda cls: tmp_path))
    receipt = "a" * 64
    db = budget.experiment_ledger(receipt)
    budget.reserve(db, "A", budget.BUDGET)
    with pytest.raises(budget.Refused, match="budget"):
        budget.reserve(budget.experiment_ledger(receipt), "B", 1)
    with pytest.raises(budget.Refused, match="another receipt"):
        budget.experiment_ledger("b" * 64)
