"""A pending whole-minor approval round must not trap the agent in a turn-end loop.

Reproduces the v1.5 report of 2026-12-08: a minor-scope question round was rendered, the
owner's click was not recorded, and the turn-end hook blocked every turn with "pre-create
native context unavailable" until the host's 9-block cap.
"""
from __future__ import annotations

import json

from .test_completion_minor_record import SESSION, minor  # noqa: F401
import completion_gate


def _turn_ends(monkeypatch, capsys, message: str, count: int) -> list[str]:
    monkeypatch.setattr(completion_gate, "_read_payload", lambda: {
        "session_id": SESSION, "hook_event_name": "Stop", "last_assistant_message": message})
    outputs = []
    for _ in range(count):
        completion_gate.cmd_stop(reconcile_only=True)
        outputs.append(capsys.readouterr().out)
    return outputs


def _render_round(minor) -> dict:  # noqa: F811
    minor.capture(SESSION, "/implement v0.5", at=0.0)
    rendered = minor.render(SESSION, "--approvals", str(minor.approvals()), "--question")
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    return json.loads(rendered.stdout)


def test_pending_minor_round_blocks_at_most_once(minor, monkeypatch, capsys):  # noqa: F811
    _render_round(minor)
    outputs = _turn_ends(monkeypatch, capsys, "I asked for approval.", 10)
    blocks = [out for out in outputs if out.strip()]
    assert len(blocks) <= 1, blocks
    assert all("pre-create native context unavailable" not in out for out in outputs)


def test_pending_minor_round_never_reports_an_unavailable_context(minor, monkeypatch, capsys):  # noqa: F811
    rendered = _render_round(minor)
    outputs = _turn_ends(monkeypatch, capsys, rendered.get("chat_summary", ""), 3)
    assert all("pre-create native context unavailable" not in out for out in outputs)
