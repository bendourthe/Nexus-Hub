"""The `approvals` control: a sealed approval mode that derives the posture control (plan v4.15.10).

A weaker mode needs a person (terminal `yes` or a panel confirmation) and is refused in an agent session
and in a runner-launched session; a stricter one needs nobody. The derived `posture` write shares the one
confirmation. Every test works inside `tmp_path`.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from scripts.lib.settings_control import apply
from tests.settings_control.conftest import Machine

NONCE = "d" * 64


def person(ctx: apply.Context, answer: str = "yes") -> apply.Context:
    ctx.is_tty = lambda: True
    ctx.ask = lambda prompt: answer
    return ctx


def mode_file(m: Machine) -> Path:
    return m.home / ".nexus-hub" / "approvals.json"


def effective(m: Machine, host: str = "claude") -> Any:
    return apply._approval_module().effective(host, apply._approval_env(m.context({})))


def panel_token(m: Machine, value: str) -> None:
    m.env["NEXUS_SETTINGS_PANEL_NONCE"] = NONCE
    body = {
        "token_sha256": hashlib.sha256(NONCE.encode("ascii")).hexdigest(),
        "action": "set",
        "control": "approvals",
        "value": value,
        "tool": None,
        "issued_at": 990.0,
    }
    path = m.home / ".nexus-hub" / "settings-panel-token.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body), encoding="utf-8")
    if os.name != "nt":
        path.chmod(0o600)


def test_setting_manual_needs_nobody_and_seals_the_file(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    doc = apply.set_approvals(machine.context(catalog), "manual")
    assert doc["control"] == "approvals" and doc["confirmation"] == {
        "required": False,
        "kind": None,
    }
    assert mode_file(machine).is_file()
    mode = effective(machine)
    assert (mode.value, mode.reason) == ("manual", "sealed")
    assert doc["results"][0]["write"] == "internal.approval_mode"


@pytest.mark.parametrize("value", ["auto", "full-auto"])
def test_a_weaker_mode_is_refused_in_an_agent_session(
    machine: Machine, catalog: dict[str, Any], value: str
) -> None:
    marker = apply.agent_markers(catalog)[0]
    machine.env[marker] = "1"
    with pytest.raises(apply.Refusal, match="agent session"):
        apply.set_approvals(person(machine.context(catalog)), value)
    assert not mode_file(machine).exists()


@pytest.mark.parametrize("value", ["auto", "full-auto"])
def test_a_weaker_mode_is_refused_in_a_runner_launched_session(
    machine: Machine, catalog: dict[str, Any], value: str
) -> None:
    machine.env["NEXUS_RUNNER_LAUNCH"] = "1"
    with pytest.raises(apply.Refusal, match="plan runner"):
        apply.set_approvals(person(machine.context(catalog)), value)
    assert not mode_file(machine).exists()


def test_a_weaker_mode_needs_a_terminal_or_a_panel_confirmation(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    with pytest.raises(apply.Refusal, match="needs a person"):
        apply.set_approvals(machine.context(catalog), "auto")
    assert not mode_file(machine).exists()


def test_a_terminal_yes_seals_auto(machine: Machine, catalog: dict[str, Any]) -> None:
    doc = apply.set_approvals(person(machine.context(catalog)), "auto")
    assert doc["confirmation"] == {"required": True, "kind": "confirmed"}
    assert doc["derived"] == {"posture": "accept-edits"}
    assert effective(machine).value == "auto"


def test_a_terminal_answer_other_than_yes_writes_nothing(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    with pytest.raises(apply.Refusal, match="not 'yes'"):
        apply.set_approvals(person(machine.context(catalog), "no"), "full-auto")
    assert not mode_file(machine).exists()


def test_a_panel_confirmation_for_the_exact_change_works_once(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    panel_token(machine, "auto")
    apply.set_approvals(machine.context(catalog), "auto")
    assert effective(machine).value == "auto"
    panel_token(machine, "auto")
    with pytest.raises(apply.Refusal):
        apply.set_approvals(
            machine.context(catalog), "full-auto"
        )  # a token names one exact value


def test_full_auto_reads_as_auto_without_the_guard(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    apply.set_approvals(person(machine.context(catalog)), "full-auto")
    assert (effective(machine, "claude").value, effective(machine, "codex").value) == (
        "full-auto",
        "auto",
    )


def test_a_stricter_mode_needs_nobody(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    apply.set_approvals(person(machine.context(catalog)), "full-auto")
    doc = apply.set_approvals(machine.context(catalog), "manual")
    assert (
        doc["confirmation"]["required"] is False
        and effective(machine).value == "manual"
    )


def test_a_dry_run_writes_nothing_and_needs_nobody(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    doc = apply.set_approvals(machine.context(catalog), "full-auto", dry_run=True)
    assert doc["dry_run"] is True and doc["results"][0]["status"] == "would-write"
    assert not mode_file(machine).exists()


def test_an_unknown_value_is_a_usage_error(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    with pytest.raises(apply.UsageError):
        apply.set_approvals(machine.context(catalog), "yolo")


def test_a_missing_store_fails_closed_with_nothing_written(
    machine: Machine, catalog: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    def gone() -> Any:
        raise apply.UsageError(
            "the approval-mode store is missing; re-run the Nexus-Hub installer, nothing was written"
        )

    monkeypatch.setattr(apply, "_approval_module", gone)
    with pytest.raises(apply.UsageError, match="missing"):
        apply.set_approvals(person(machine.context(catalog)), "auto")
    assert not mode_file(machine).exists()


def test_the_derived_posture_is_the_one_a_direct_set_would_write(
    machine: Machine, admitted: dict[str, Any]
) -> None:
    machine.put("claude-user", {})
    doc = apply.set_approvals(person(machine.context(admitted)), "full-auto")
    written = [
        r
        for r in doc["results"]
        if r["status"] == "written" and r["write"] != "internal.approval_mode"
    ]
    assert written, doc["results"]
    assert doc["confirmation"]["kind"] == "confirmed"


def test_show_reports_host_tools_not_yet_set_after_a_fresh_auto(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    ctx = person(machine.context(catalog))
    apply.set_approvals(ctx, "auto")
    # a host tool whose posture is changed afterwards no longer matches the derived value
    machine.put("claude-user", {"permissions": {"defaultMode": "default"}})
    state = apply.approvals_state(ctx, list(machine.records(catalog).values()))
    assert state["value"] == "auto" and state["host_tools_match"] is False
    assert state["text"] == "Auto (host tools not yet set)"


def test_show_names_the_fallback_reason_for_an_invalid_file(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    ctx = person(machine.context(catalog))
    apply.set_approvals(ctx, "auto")
    mode_file(machine).write_text("{broken", encoding="utf-8")
    state = apply.approvals_state(ctx)
    assert (state["value"], state["source"], state["reason"]) == (
        "manual",
        "fallback",
        "unreadable",
    )
    assert state["text"] == "Manual (unreadable)"


@pytest.mark.parametrize("value", ["manual", "auto"])
def test_host_tools_match_after_a_set_even_though_codex_shares_one_native_value(
    machine: Machine, catalog: dict[str, Any], value: str
) -> None:
    # Codex maps both ask and accept-edits to approval_policy "on-request", so its row reads
    # "ask/accept-edits"; the derived posture must still count as matched (DF-108).
    machine.put("codex-user", '# Codex config\nmodel = "gpt-6.1-sol"\n')
    machine.put("claude-user", {})
    ctx = person(machine.context(catalog))
    apply.set_approvals(ctx, value)
    records = machine.records(catalog)
    codex_row = records[("posture", "codex", "cli")]
    assert codex_row["value"] == "ask/accept-edits"
    state = apply.approvals_state(ctx, list(records.values()))
    assert state["value"] == value and state["host_tools_match"] is True
    assert "host tools not yet set" not in state["text"]


def test_a_codex_row_that_is_not_the_derived_value_still_reports_not_matched(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    machine.put("codex-user", '# Codex config\napproval_policy = "never"\n')
    machine.put("claude-user", {})
    ctx = person(machine.context(catalog))
    apply.set_approvals(ctx, "manual")
    machine.put("codex-user", '# Codex config\napproval_policy = "never"\n', merge_into=False)
    state = apply.approvals_state(ctx, list(machine.records(catalog).values()))
    assert state["host_tools_match"] is False
