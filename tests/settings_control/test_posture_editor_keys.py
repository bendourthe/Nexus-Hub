"""The VS Code and Cursor posture key `claudeCode.initialPermissionMode` and the bypass toggle (plan v4.15.10, DF-27).

The key is mapped (ask=default, accept-edits=acceptEdits, auto=unset, full-auto=bypassPermissions) and admitted on
the vendor documentation (decided 2026-11-29). The toggle `claudeCode.allowDangerouslySkipPermissions` is never written, whatever the
catalog says. Codex in VS Code has no documented lever and is shown as not settable.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from scripts.lib.settings_control import apply, catalog as catalog_mod
from tests.settings_control.conftest import Machine

INITIAL = "claude-vscode.initial_permission_mode"
TOGGLE = "claude-vscode.allow_dangerous"
TOGGLE_KEY = "claudeCode.allowDangerouslySkipPermissions"


def write_of(catalog: dict[str, Any], write_id: str) -> dict[str, Any]:
    return next(w for w in catalog["writes"] if w["id"] == write_id)


def person(ctx: apply.Context) -> apply.Context:
    ctx.is_tty = lambda: True
    ctx.ask = lambda prompt: "yes"
    return ctx


def test_the_real_catalog_maps_the_modes_and_admits_the_key_on_the_vendor_source(
    catalog: dict[str, Any]
) -> None:
    write = write_of(catalog, INITIAL)
    assert write["value_map"] == {
        "ask": "default",
        "accept-edits": "acceptEdits",
        "auto": None,
        "full-auto": "bypassPermissions",
    }
    assert write["surface"] == "vscode-host" and write["takes_effect"] == "New sessions only."
    assert write["admission"] == "admitted" and write["admission_basis"] == "vendor-documented"
    assert write["source"]["url"] == "https://code.claude.com/docs/en/vs-code"
    assert write["weakens_safety"] is True and write["weakening_values"] == ["auto", "full-auto"]


def test_the_toggle_is_never_admitted_and_the_catalog_validator_refuses_it(
    catalog: dict[str, Any]
) -> None:
    assert write_of(catalog, TOGGLE)["admission"] == "not-settable"
    clone = copy.deepcopy(catalog)
    write = write_of(clone, TOGGLE)
    write.update(
        admission="admitted",
        proof=["W10"],
        proven_versions={"min": "0", "max": "99999"},
    )
    findings = catalog_mod.validate_structure(clone)
    assert any("must never be admitted" in f for f in findings), findings


def test_the_toggle_reason_says_in_plain_words_that_the_user_turns_it_on(
    catalog: dict[str, Any]
) -> None:
    reason = write_of(catalog, TOGGLE)["not_settable_reason"]
    assert reason == catalog_mod.NEVER_WRITE_REASON
    assert (
        "never sets this toggle" in reason
        and "turn on" in reason
        and "Allow dangerously skip permissions" in reason
    )


ON = {TOGGLE_KEY: True}


@pytest.mark.parametrize(
    "posture,native,remove,weakens",
    [
        ("ask", "default", False, False),
        ("accept-edits", "acceptEdits", False, False),
        ("auto", None, True, True),
        ("full-auto", "bypassPermissions", False, True),
    ],
)
def test_the_key_is_planned_as_an_editor_write_or_a_removal(
    machine: Machine, catalog: dict[str, Any], posture: str, native: str | None, remove: bool, weakens: bool
) -> None:
    machine.put("claude-user", {})
    ctx = person(machine.context(catalog, editor_state=ON))
    doc = apply.set_control(ctx, "posture", posture, "claude", dry_run=True)
    writes = {e["key"]: e for e in doc["editor_writes"]}
    assert set(writes) == {"claudeCode.initialPermissionMode"}
    entry = writes["claudeCode.initialPermissionMode"]
    assert entry["value"] == native and entry.get("remove", False) is remove
    assert entry["weakens_safety"] is weakens and entry["takes_effect"] == "New sessions only."


def test_without_the_toggle_the_editor_write_falls_back_to_auto_and_says_why(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    machine.put("claude-user", {})
    doc = apply.set_control(person(machine.context(catalog)), "posture", "full-auto", "claude", dry_run=True)
    entry = doc["editor_writes"][0]
    assert entry["remove"] is True and entry["mode"]["effective"] == "auto"
    assert entry["mode"]["preferred_label"] == "Bypass permissions" and "Allow dangerously skip permissions" in entry["mode"]["reason"]


def test_the_toggle_is_never_planned_even_in_a_catalog_that_admits_it(
    machine: Machine, admitted: dict[str, Any]
) -> None:
    machine.put("claude-user", {})
    doc = apply.set_control(
        person(machine.context(admitted)),
        "posture",
        "full-auto",
        "claude",
        dry_run=True,
    )
    assert TOGGLE_KEY not in {e["key"] for e in doc["editor_writes"]}
    skipped = [r for r in doc["results"] if r["write"] == TOGGLE]
    assert skipped and skipped[0]["status"] == "not-settable"
    assert skipped[0]["detail"] == catalog_mod.NEVER_WRITE_REASON


def test_the_set_output_for_the_real_catalog_names_the_toggle_reason(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    machine.put("claude-user", {})
    doc = apply.set_control(
        person(machine.context(catalog, editor_state=ON)), "posture", "full-auto", "claude", dry_run=True
    )
    reasons = {r["write"]: r["detail"] for r in doc["results"] if r["status"] == "not-settable"}
    assert reasons[TOGGLE] == catalog_mod.NEVER_WRITE_REASON
    assert INITIAL not in reasons
    assert [e["key"] for e in doc["editor_writes"]] == ["claudeCode.initialPermissionMode"]


def test_recording_a_removal_keeps_the_previous_value_for_reset(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    ctx = person(machine.context(catalog))
    payload = '{"write": "claude-vscode.initial_permission_mode", "previous": {"present": true, "value": "default"}, "new": null, "removed": true}'
    assert apply.record_editor_write(ctx, payload)["recorded"]
    reset = apply.reset_control(ctx, "posture", "claude")
    restore = reset["editor_restores"][0]
    assert restore["restore"] == {"present": True, "value": "default"} and restore["was"] == {"present": False}


def test_recording_a_toggle_write_is_refused(
    machine: Machine, admitted: dict[str, Any]
) -> None:
    ctx = machine.context(admitted)
    payload = '{"write": "claude-vscode.allow_dangerous", "previous": {"present": false}, "new": true}'
    with pytest.raises(apply.UsageError, match="never written"):
        apply.record_editor_write(ctx, payload)


def test_codex_in_vscode_is_shown_as_not_settable_with_the_plain_reason(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    write = write_of(catalog, "codex-vscode.access_picker")
    assert (
        write["tool"] == "codex"
        and write["surface"] == "vscode-host"
        and write["admission"] == "not-settable"
    )
    assert (
        write["not_settable_reason"]
        == "Select it yourself in Codex: its permissions control lists Ask for approval, Approve for me, Full access and Custom (config.toml), which the vendor describes as using the permissions defined in config.toml. Nexus-Hub writes approval_policy and sandbox_mode to config.toml but cannot select Custom (config.toml) for you, and the vendor does not say whether the other modes ignore those keys."
    )
    assert write["key_path"] == [catalog_mod.NOT_DOCUMENTED] and write["values"] == []
    assert (
        "codex-vscode.access_picker"
        in next(c for c in catalog["controls"] if c["id"] == "posture")["writes"]
    )
    rows = machine.records(catalog)
    assert rows[("posture", "codex", "vscode-host")]["state"] == "not-settable"
    assert catalog_mod.validate_structure(catalog) == []
