"""Each Nexus-Hub mode maps to the host tool's own mode, with the fallback the files force (plan v4.15.10).

Manual, Auto and Fully automated become a posture value (ask, auto, full-auto). The catalog maps that value to
each tool's setting; `modes.choose` steps down the catalog's fallback chain when a managed file, the editor toggle,
or the configured model rules the preferred mode out. Every test works inside a scratch home and a scratch
managed folder, so the real machine is never read.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scripts.lib.settings_control import apply, modes
from tests.settings_control.conftest import Machine

TOGGLE = {"claudeCode.allowDangerouslySkipPermissions": True}


def person(ctx: apply.Context) -> apply.Context:
    ctx.is_tty = lambda: True
    ctx.ask = lambda prompt: "yes"
    return ctx


def managed(machine: Machine, data: dict[str, Any]) -> None:
    machine.managed.parent.mkdir(parents=True, exist_ok=True)
    machine.managed.write_text(json.dumps(data), encoding="utf-8")


def requirements(machine: Machine, text: str) -> None:
    machine.managed.parent.mkdir(parents=True, exist_ok=True)
    (machine.managed.parent / "requirements.toml").write_text(text, encoding="utf-8")


def read_json(machine: Machine, file_id: str) -> dict[str, Any]:
    return json.loads(machine.path(file_id).read_text(encoding="utf-8"))


def codex_values(machine: Machine) -> dict[str, Any]:
    import tomllib

    data = tomllib.loads(machine.path("codex-user").read_text(encoding="utf-8"))
    return {k: data.get(k) for k in ("approval_policy", "sandbox_mode", "approvals_reviewer")}


def choice(machine: Machine, catalog: dict[str, Any], tool: str, surface: str, value: str, **seams: Any) -> modes.Choice:
    return modes.choose(machine.context(catalog, **seams), tool, surface, value)


# --- Claude Code -------------------------------------------------------------


@pytest.mark.parametrize(
    "posture,native",
    [("ask", "default"), ("auto", "auto"), ("full-auto", "bypassPermissions")],
)
def test_claude_cli_gets_its_own_mode_for_each_posture(machine: Machine, catalog: dict[str, Any], posture: str, native: str) -> None:
    machine.put("claude-user", {"theme": "dark"})
    apply.set_control(person(machine.context(catalog)), "posture", posture, "claude")
    saved = read_json(machine, "claude-user")
    assert saved["permissions"]["defaultMode"] == native and saved["theme"] == "dark"


def test_a_managed_bypass_block_makes_full_auto_fall_back_to_auto_and_names_the_file(machine: Machine, catalog: dict[str, Any]) -> None:
    managed(machine, {"permissions": {"disableBypassPermissionsMode": "disable"}})
    found = choice(machine, catalog, "claude", "cli", "full-auto")
    assert (found.effective, found.label, found.preferred_label) == ("auto", "Auto", "Bypass permissions")
    assert "disableBypassPermissionsMode is set to disable in" in (found.reason or "")
    machine.put("claude-user", {})
    apply.set_control(person(machine.context(catalog)), "posture", "full-auto", "claude")
    assert read_json(machine, "claude-user")["permissions"]["defaultMode"] == "auto"


def test_a_drop_in_file_in_the_managed_folder_counts(machine: Machine, catalog: dict[str, Any]) -> None:
    drop = machine.managed.parent / "managed-settings.d"
    drop.mkdir(parents=True)
    (drop / "10-lock.json").write_text(json.dumps({"permissions": {"disableBypassPermissionsMode": "disable"}}), encoding="utf-8")
    assert choice(machine, catalog, "claude", "cli", "full-auto").effective == "auto"


def test_bypass_and_auto_both_blocked_fall_back_to_edit_automatically(machine: Machine, catalog: dict[str, Any]) -> None:
    managed(machine, {"permissions": {"disableBypassPermissionsMode": "disable", "disableAutoMode": "disable"}})
    found = choice(machine, catalog, "claude", "cli", "full-auto")
    assert (found.effective, found.label) == ("accept-edits", "Edit automatically")
    machine.put("claude-user", {})
    apply.set_control(person(machine.context(catalog)), "posture", "full-auto", "claude")
    assert read_json(machine, "claude-user")["permissions"]["defaultMode"] == "acceptEdits"


@pytest.mark.parametrize("spelling", [{"disableAutoMode": "disable"}, {"permissions": {"disableAutoMode": "disable"}}])
def test_auto_blocked_by_either_spelling_falls_back_to_edit_automatically(machine: Machine, catalog: dict[str, Any], spelling: dict[str, Any]) -> None:
    machine.put("claude-user", spelling, merge_into=False)
    found = choice(machine, catalog, "claude", "cli", "auto")
    assert (found.effective, found.label, found.preferred_label) == ("accept-edits", "Edit automatically", "Auto")


@pytest.mark.parametrize("model", ["claude-sonnet-4-5-20250929", "claude-opus-4-5", "claude-haiku-4-5", "claude-3-5-sonnet-latest"])
def test_auto_falls_back_on_a_model_it_does_not_run_on(machine: Machine, catalog: dict[str, Any], model: str) -> None:
    machine.put("claude-user", {"model": model})
    found = choice(machine, catalog, "claude", "cli", "auto")
    assert found.effective == "accept-edits" and model in (found.reason or "")


def test_a_supported_model_keeps_auto(machine: Machine, catalog: dict[str, Any]) -> None:
    machine.put("claude-user", {"model": "claude-opus-5-5"})
    assert choice(machine, catalog, "claude", "cli", "auto").effective == "auto"


def test_bypass_is_refused_as_root_on_unix(machine: Machine, catalog: dict[str, Any]) -> None:
    found = choice(machine, catalog, "claude", "cli", "full-auto", is_root=lambda: True)
    assert found.effective == "auto" and "root" in (found.reason or "")


def test_vscode_needs_the_editor_toggle_for_bypass_but_the_cli_does_not(machine: Machine, catalog: dict[str, Any]) -> None:
    assert choice(machine, catalog, "claude", "cli", "full-auto").effective == "full-auto"
    off = choice(machine, catalog, "claude", "vscode-host", "full-auto")
    assert off.effective == "auto" and "Allow dangerously skip permissions" in (off.reason or "")
    on = choice(machine, catalog, "claude", "vscode-host", "full-auto", editor_state=TOGGLE)
    assert (on.effective, on.reason) == ("full-auto", None)


def test_the_vscode_key_is_set_for_manual_and_removed_for_auto(machine: Machine, catalog: dict[str, Any]) -> None:
    machine.put("claude-user", {})
    ctx = person(machine.context(catalog, editor_state=TOGGLE))
    manual = apply.set_control(ctx, "posture", "ask", "claude", dry_run=True)["editor_writes"][0]
    auto = apply.set_control(ctx, "posture", "auto", "claude", dry_run=True)["editor_writes"][0]
    assert (manual["value"], manual.get("remove")) == ("default", None)
    assert auto["remove"] is True and "last" in auto["mode"]["note"]


# --- Codex -------------------------------------------------------------------


@pytest.mark.parametrize(
    "posture,expected",
    [
        ("ask", {"approval_policy": "on-request", "sandbox_mode": "workspace-write", "approvals_reviewer": "user"}),
        ("auto", {"approval_policy": "on-request", "sandbox_mode": "workspace-write", "approvals_reviewer": "auto_review"}),
        ("full-auto", {"approval_policy": "never", "sandbox_mode": "danger-full-access", "approvals_reviewer": "user"}),
    ],
)
def test_codex_gets_its_own_three_settings_for_each_posture(machine: Machine, catalog: dict[str, Any], posture: str, expected: dict[str, str]) -> None:
    machine.put("codex-user", 'model = "gpt-6.1-sol"\n')
    apply.set_control(person(machine.context(catalog)), "posture", posture, "codex")
    assert codex_values(machine) == expected
    assert 'model = "gpt-6.1-sol"' in machine.path("codex-user").read_text(encoding="utf-8")


def test_a_requirements_list_without_full_access_makes_full_auto_fall_back_to_approve_for_me(machine: Machine, catalog: dict[str, Any]) -> None:
    requirements(machine, 'allowed_approval_policies = ["on-request", "untrusted"]\nallowed_sandbox_modes = ["workspace-write"]\n')
    machine.put("codex-user", 'model = "gpt-6.1-sol"\n')
    found = choice(machine, catalog, "codex", "cli", "full-auto")
    assert (found.effective, found.label, found.preferred_label) == ("auto", "Approve for me", "Full access")
    assert "allowed_approval_policies" in (found.reason or "")
    apply.set_control(person(machine.context(catalog)), "posture", "full-auto", "codex")
    assert codex_values(machine) == {"approval_policy": "on-request", "sandbox_mode": "workspace-write", "approvals_reviewer": "auto_review"}


def test_a_reviewer_list_without_auto_review_makes_auto_fall_back_to_ask_for_approval(machine: Machine, catalog: dict[str, Any]) -> None:
    requirements(machine, 'allowed_approvals_reviewers = ["user"]\n')
    found = choice(machine, catalog, "codex", "cli", "auto")
    assert (found.effective, found.label) == ("accept-edits", "Ask for approval") and "auto_review" in (found.reason or "")


def test_a_requirements_file_that_allows_the_value_changes_nothing(machine: Machine, catalog: dict[str, Any]) -> None:
    requirements(machine, 'allowed_approval_policies = ["never", "on-request"]\nallowed_sandbox_modes = ["danger-full-access", "workspace-write"]\n')
    assert choice(machine, catalog, "codex", "cli", "full-auto").effective == "full-auto"


# --- Cursor CLI and Antigravity CLI ------------------------------------------


@pytest.mark.parametrize("posture,native", [("ask", "allowlist"), ("auto", "auto-review"), ("full-auto", "unrestricted")])
def test_cursor_cli_keeps_its_allow_list_and_gets_its_own_approval_mode(machine: Machine, catalog: dict[str, Any], posture: str, native: str) -> None:
    machine.put("cursor-cli", {"permissions": {"allow": ["Shell(ls)"]}, "version": 1})
    apply.set_control(person(machine.context(catalog)), "posture", posture, "cursor-cli")
    saved = read_json(machine, "cursor-cli")
    assert saved["approvalMode"] == native and saved["permissions"] == {"allow": ["Shell(ls)"]} and saved["version"] == 1


def test_cursor_cli_is_written_only_when_its_file_exists(machine: Machine, catalog: dict[str, Any]) -> None:
    (machine.home / ".cursor").mkdir()
    doc = apply.set_control(person(machine.context(catalog)), "posture", "auto", "cursor-cli")
    assert not machine.path("cursor-cli").exists()
    assert [r["status"] for r in doc["results"]] == ["skipped"] and "does not exist" in doc["results"][0]["detail"]


@pytest.mark.parametrize(
    "posture,expected",
    [
        ("ask", {"agentMode": "", "toolPermission": "request-review"}),
        ("auto", {"agentMode": "auto", "toolPermission": "request-review"}),
        ("full-auto", {"agentMode": "", "toolPermission": "always-proceed"}),
    ],
)
def test_antigravity_cli_gets_its_own_two_settings_and_keeps_the_rest(machine: Machine, catalog: dict[str, Any], posture: str, expected: dict[str, str]) -> None:
    machine.put("antigravity-cli", {"theme": "dark", "agentMode": "plan"})
    apply.set_control(person(machine.context(catalog)), "posture", posture, "antigravity-cli")
    saved = read_json(machine, "antigravity-cli")
    assert {k: saved[k] for k in expected} == expected and saved["theme"] == "dark"


# --- The three Nexus modes ---------------------------------------------------


def test_setting_auto_reports_each_tool_with_its_vendor_label_and_the_fallback(machine: Machine, catalog: dict[str, Any]) -> None:
    managed(machine, {"disableAutoMode": "disable"})
    machine.put("claude-user", {})
    machine.put("codex-user", 'model = "gpt-6.1-sol"\n')
    doc = apply.set_approvals(person(machine.context(catalog)), "auto")
    by = {(m["tool"], m["surface"]): m for m in doc["modes"]}
    assert doc["derived"] == {"posture": "auto"}
    assert (by[("claude", "cli")]["label"], by[("claude", "cli")]["fallback"]) == ("Edit automatically", True)
    assert by[("claude", "cli")]["preferred_label"] == "Auto" and "disableAutoMode" in by[("claude", "cli")]["reason"]
    assert (by[("codex", "cli")]["label"], by[("codex", "cli")]["fallback"]) == ("Approve for me", False)
    assert read_json(machine, "claude-user")["permissions"]["defaultMode"] == "acceptEdits"


def test_the_state_lists_every_mode_for_every_tool_and_matches_after_a_set(machine: Machine, catalog: dict[str, Any]) -> None:
    machine.put("claude-user", {})
    machine.put("codex-user", 'model = "gpt-6.1-sol"\n')
    ctx = person(machine.context(catalog))
    apply.set_approvals(ctx, "auto")
    state = apply.approvals_state(ctx)
    assert set(state["tools"]) == {"manual", "auto", "full-auto"}
    assert state["host_tools_match"] is True
    apply.set_control(ctx, "posture", "full-auto", "codex")
    assert apply.approvals_state(ctx)["host_tools_match"] is False


def test_codex_on_request_alone_no_longer_counts_as_auto(machine: Machine, catalog: dict[str, Any]) -> None:
    machine.put("claude-user", {})
    machine.put("codex-user", 'approval_policy = "on-request"\nsandbox_mode = "workspace-write"\n')
    ctx = person(machine.context(catalog))
    apply.set_approvals(ctx, "auto")
    machine.put("codex-user", 'approvals_reviewer = "user"\n')
    assert apply.approvals_state(ctx)["host_tools_match"] is False


@pytest.mark.parametrize(
    "tool,file_id,seed,posture",
    [
        ("claude", "claude-user", {}, "auto"),
        ("cursor-cli", "cursor-cli", {}, "auto"),
        ("cursor-cli", "cursor-cli", {}, "full-auto"),
        ("antigravity-cli", "antigravity-cli", {}, "auto"),
        ("antigravity-cli", "antigravity-cli", {}, "full-auto"),
    ],
)
def test_every_mode_that_lowers_a_barrier_is_marked_so_and_needs_a_person(
    machine: Machine, catalog: dict[str, Any], tool: str, file_id: str, seed: dict[str, Any], posture: str
) -> None:
    machine.put(file_id, seed)
    doc = apply.set_control(machine.context(catalog), "posture", posture, tool, dry_run=True)
    assert doc["confirmation"]["required"] is True
    with pytest.raises(apply.Refusal):
        apply.set_control(machine.context(catalog), "posture", posture, tool)


@pytest.mark.parametrize("posture,required", [("auto", True), ("full-auto", True), ("ask", False)])
def test_codex_confirmation_follows_the_mode(machine: Machine, catalog: dict[str, Any], posture: str, required: bool) -> None:
    machine.put("codex-user", 'model = "gpt-6.1-sol"\n')
    doc = apply.set_control(machine.context(catalog), "posture", posture, "codex", dry_run=True)
    assert doc["confirmation"]["required"] is required


def test_the_mode_text_is_ascii_and_names_the_preferred_mode(machine: Machine, catalog: dict[str, Any]) -> None:
    managed(machine, {"permissions": {"disableBypassPermissionsMode": "disable"}})
    machine.put("claude-user", {})
    doc = apply.set_control(person(machine.context(catalog)), "posture", "full-auto", "claude", dry_run=True)
    text = apply.render_text(doc)
    assert "mode Auto (preferred Bypass permissions:" in text and text.isascii()


def test_the_real_managed_folder_is_not_read_when_a_test_redirects_it(machine: Machine, catalog: dict[str, Any], tmp_path: Path) -> None:
    ctx = machine.context(catalog)
    assert ctx.managed_dir == machine.managed.parent


def test_the_cli_accepts_editor_state_only_as_a_small_object_of_booleans_or_text() -> None:
    from scripts import nexus_hub_cli as cli

    assert cli._settings_editor_state(None) == {}
    assert cli._settings_editor_state('{"claudeCode.allowDangerouslySkipPermissions": true}') == TOGGLE
    for bad in ("[1]", "{", '{"k": 1}', '{"k": {"a": 1}}', "{" + '"k": "' + "x" * 5000 + '"}'):
        with pytest.raises(cli.SettingsCliError):
            cli._settings_editor_state(bad)


def test_the_state_validates_against_the_show_schema(machine: Machine, catalog: dict[str, Any]) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    document = json.loads(
        (Path(apply.__file__).parent / "schema" / "show.schema.json").read_text(encoding="utf-8")
    )
    schema = {**document["properties"]["approvals"], "$defs": document["$defs"]}
    machine.put("claude-user", {})
    state = apply.approvals_state(person(machine.context(catalog)))
    jsonschema.validate(state, schema)


INITIAL_KEY = "claudeCode.initialPermissionMode"


def sealed_state(machine: Machine, catalog: dict[str, Any], mode: str, **seams: Any) -> tuple[apply.Context, dict[str, Any]]:
    machine.put("claude-user", {})
    machine.put("codex-user", 'model = "gpt-6.1-sol"\n')
    ctx = person(machine.context(catalog, **seams))
    apply.set_approvals(ctx, mode)
    return ctx, apply.approvals_state(ctx)


def test_the_editor_key_counts_toward_the_match_when_the_panel_reports_it(machine: Machine, catalog: dict[str, Any]) -> None:
    _, state = sealed_state(machine, catalog, "manual", editor_state={INITIAL_KEY: "default"})
    assert state["host_tools_match"] is True and state["mismatches"] == []
    _, wrong = sealed_state(machine, catalog, "manual", editor_state={INITIAL_KEY: "acceptEdits"})
    assert wrong["host_tools_match"] is False
    assert wrong["mismatches"] == [f'Claude Code in VS Code and Cursor: {INITIAL_KEY} is "acceptEdits", expected "default"']


def test_auto_matches_only_when_the_editor_key_is_unset(machine: Machine, catalog: dict[str, Any]) -> None:
    _, unset = sealed_state(machine, catalog, "auto", editor_state={INITIAL_KEY: None})
    assert unset["host_tools_match"] is True
    _, left = sealed_state(machine, catalog, "auto", editor_state={INITIAL_KEY: "default"})
    assert left["host_tools_match"] is False and "expected not set" in left["mismatches"][0]


def test_an_editor_key_the_panel_did_not_report_is_unknown_not_a_mismatch(machine: Machine, catalog: dict[str, Any]) -> None:
    _, state = sealed_state(machine, catalog, "manual")
    assert state["host_tools_match"] is True and state["mismatches"] == []


def test_a_file_key_that_differs_is_named_with_its_value(machine: Machine, catalog: dict[str, Any]) -> None:
    ctx, _ = sealed_state(machine, catalog, "manual")
    machine.put("claude-user", {"permissions": {"defaultMode": "acceptEdits"}})
    state = apply.approvals_state(ctx)
    assert state["host_tools_match"] is False
    assert state["mismatches"] == ['Claude Code: permissions.defaultMode is "acceptEdits", expected "default"']


def test_the_cli_accepts_null_for_an_unset_editor_key() -> None:
    from scripts import nexus_hub_cli as cli

    assert cli._settings_editor_state('{"claudeCode.initialPermissionMode": null}') == {INITIAL_KEY: None}


# --- Backup and vendor labels ------------------------------------------------


def tools_by_mode(machine: Machine, catalog: dict[str, Any], **seams: Any) -> dict[str, dict[str, dict[str, Any]]]:
    machine.put("claude-user", {})
    state = apply.approvals_state(person(machine.context(catalog, **seams)))
    return {mode: {f"{r['tool']}|{r['surface']}": r for r in rows} for mode, rows in state["tools"].items()}


def test_every_tool_entry_reports_its_backup_and_the_backup_label(machine: Machine, catalog: dict[str, Any]) -> None:
    found = tools_by_mode(machine, catalog, editor_state=TOGGLE)
    expected = {
        "manual": {key: (None, None) for key in found["manual"]},
        "auto": {
            "claude|cli": ("accept-edits", "Edit automatically"),
            "claude|vscode-host": ("accept-edits", "Edit automatically"),
            "codex|cli": ("accept-edits", "Ask for approval"),
            "cursor-cli|cli": (None, None),
            "antigravity-cli|cli": (None, None),
        },
        "full-auto": {
            "claude|cli": ("auto", "Auto"),
            "claude|vscode-host": ("auto", "Auto"),
            "codex|cli": ("auto", "Approve for me"),
            "cursor-cli|cli": ("auto", "Auto-review"),
            "antigravity-cli|cli": ("auto", "Auto"),
        },
    }
    for mode, per_tool in expected.items():
        for key, (backup, label) in per_tool.items():
            entry = found[mode][key]
            assert (entry["backup"], entry["backup_label"]) == (backup, label), (mode, key)


def test_the_backup_is_the_next_step_after_a_fallback_already_taken(machine: Machine, catalog: dict[str, Any]) -> None:
    managed(machine, {"permissions": {"disableBypassPermissionsMode": "disable"}})
    entry = tools_by_mode(machine, catalog)["full-auto"]["claude|cli"]
    assert (entry["effective"], entry["backup"], entry["backup_label"]) == ("auto", "accept-edits", "Edit automatically")
    managed(machine, {"permissions": {"disableBypassPermissionsMode": "disable", "disableAutoMode": "disable"}})
    last = tools_by_mode(machine, catalog)["full-auto"]["claude|cli"]
    assert (last["effective"], last["backup"], last["backup_label"]) == ("accept-edits", None, None)


def test_cursor_cli_uses_the_vendor_ui_names(catalog: dict[str, Any]) -> None:
    assert catalog["mode_labels"]["cursor-cli|cli"] == {"ask": "Allowlist", "auto": "Auto-review", "full-auto": "Run Everything"}
