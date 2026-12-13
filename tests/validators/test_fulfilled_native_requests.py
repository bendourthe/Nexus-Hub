"""A re-rendered native round never collides with its own fulfilled request (v4.15.28 T004).

On 2026-12-11 the turn-end hook failed with "a fulfilled request id cannot be reused for a new
request": a native decision was resolved, the unchanged round was shown again (same nonce, so
the same request id), and the next observation carried that fulfilled request forward. The
controller now drops a fulfilled native request before the reconciler's reuse guard, which still
refuses any other reused id.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import run_plan

_SPEC = importlib.util.spec_from_file_location(
    "continuation_state_v41528", REPO / "catalog/skills/workflow/implement-phase/scripts/continuation_state.py")
STATE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(STATE)

NATIVE = "native:record-key:2ccb7c3f43f9d902d56a9de5c87afe90"


def _decision(identity: str) -> dict:
    return {"id": identity, "kind": "decision", "title": "Choose whether to create", "detail": "The reviewed scope",
            "options": [{"option": "Approve", "effect": "Choose the reviewed scope."},
                        {"option": "Decline", "effect": "Leave it unapproved."}], "reply": "Choose Approve or Decline."}


def _observation(requests: list[dict], resolutions: list[dict] | None = None) -> dict:
    return {"objective": "Finish the approved plan", "remaining_tasks": 5, "requests": requests,
            "resolutions": resolutions or [], "completion": {"verified": False},
            "work": [{"id": "phase-2", "title": "Implement phase 2", "evidence": "Phase 1 committed",
                      "authorized": True, "feasible": True}]}


def _settled(identity: str) -> dict:
    """A disposition in which `identity` was asked and then genuinely resolved."""
    first = STATE.reconcile(_observation([_decision(identity)]))
    resolution = {"request_id": identity, "verified": True, "evidence": "Private unit proof",
                  "authority_receipt": "private-unit-proof"}
    return STATE.reconcile(_observation([_decision(identity)], [resolution]), first)


def test_a_carried_fulfilled_native_request_is_dropped_and_reconciles() -> None:
    prior = _settled(NATIVE + ":decision")
    carried = [_decision(NATIVE + ":decision")]
    with pytest.raises(ValueError, match="fulfilled request id cannot be reused"):
        STATE.reconcile(_observation(carried), prior)  # the 2026-12-11 failure, unchanged without the filter
    kept = run_plan.drop_fulfilled_native_requests(carried, prior)
    assert kept == []
    assert STATE.reconcile(_observation(kept), prior)["resolved_requests"] == prior["resolved_requests"]


def test_a_pending_native_request_and_a_new_round_are_kept() -> None:
    prior = _settled(NATIVE + ":decision")
    pending_action = _decision(NATIVE)  # the action half is still pending, so it stays
    new_round = _decision("native:record-key:" + "f" * 32 + ":decision")
    assert run_plan.drop_fulfilled_native_requests([pending_action, new_round], prior) == [pending_action, new_round]


def test_a_reused_non_native_id_still_reaches_the_guard() -> None:
    prior = _settled("source-decision")
    carried = [_decision("source-decision")]
    assert run_plan.drop_fulfilled_native_requests(carried, prior) == carried
    with pytest.raises(ValueError, match="fulfilled request id cannot be reused"):
        STATE.reconcile(_observation(carried), prior)


def test_no_prior_disposition_drops_nothing() -> None:
    requests = [_decision(NATIVE + ":decision")]
    assert run_plan.drop_fulfilled_native_requests(requests, None) == requests
