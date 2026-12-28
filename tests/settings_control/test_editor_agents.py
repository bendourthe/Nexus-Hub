"""Approval mode for Cursor's own agent and Antigravity IDE's own agent (plan v4.16.15).

Every test works inside `tmp_path`: the context runs as `linux`, so editor data folders resolve under the
scratch home and nothing on the real machine is read.
"""

from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from scripts.lib.settings_control import apply, editor_agents, writers
from tests.settings_control.conftest import Machine
from tests.settings_control.test_approvals import panel_token, person

PREFIX = {
    "permissionPreset": "AGENT_PERMISSION_PRESET_",
    "autoExecutionPolicy": "CASCADE_COMMANDS_AUTO_EXECUTION_",
    "nonWorkspaceFileAccessPolicy": "AGENT_SETTING_POLICY_",
}


def four(preset: str, run: str, sandbox: bool, files: str) -> dict[str, Any]:
    return {
        "permissionPreset": PREFIX["permissionPreset"] + preset,
        "autoExecutionPolicy": PREFIX["autoExecutionPolicy"] + run,
        "enableTerminalSandbox": sandbox,
        "nonWorkspaceFileAccessPolicy": PREFIX["nonWorkspaceFileAccessPolicy"] + files,
    }


# Manual is the DEFAULT set plus an ask rule: without the rule a real chat ran commands without asking.
FIELDS = four("DEFAULT", "PROCEED_IN_SANDBOX", True, "ASK")
RULE = {"globalPermissionGrants": {"ask": ["command(*)"]}}
MANUAL = {**FIELDS, **RULE}
AUTO = four("AUTO", "AUTO", True, "ASK")
TURBO = four("TURBO", "EAGER", False, "ALLOW")


def install(m: Machine, *editors: str) -> None:
    names = {"cursor": "Cursor", "antigravity": "Antigravity IDE"}
    for editor in editors:
        (m.home / ".config" / names[editor] / "User").mkdir(parents=True)


def cursor_file(m: Machine) -> Path:
    return m.home / ".cursor" / "permissions.json"


def ag_file(m: Machine) -> Path:
    return m.home / ".gemini" / "config" / "config.json"


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def put_ag(m: Machine, user: dict[str, Any], **other: Any) -> None:
    put(ag_file(m), json.dumps({"userSettings": user, **other}, indent=2) + "\n")


def ag_user(m: Machine) -> dict[str, Any]:
    return json.loads(ag_file(m).read_text(encoding="utf-8"))["userSettings"]


def cursor_mode(m: Machine) -> str:
    return editor_agents._parse(cursor_file(m).read_text(encoding="utf-8"))[
        "approvalMode"
    ]


def choose(m: Machine, catalog: dict[str, Any], value: str) -> dict[str, Any]:
    return apply.set_approvals(person(m.context(catalog)), value)


def rows(doc: dict[str, Any], tool: str) -> list[dict[str, Any]]:
    return [r for r in doc["results"] if r["tool"] == tool]


@pytest.mark.parametrize(
    "value,cursor,antigravity",
    [
        ("manual", "manual", MANUAL),
        ("auto", "manual", AUTO),
        ("full-auto", "unrestricted", TURBO),
    ],
)
def test_one_choice_writes_every_installed_editor(
    machine: Machine,
    catalog: dict[str, Any],
    value: str,
    cursor: str,
    antigravity: dict[str, Any],
) -> None:
    install(machine, "cursor", "antigravity")
    put_ag(machine, {"keep": 1}, other={"a": 2})
    doc = choose(machine, catalog, value)
    assert cursor_mode(machine) == cursor
    assert ag_user(machine) == {"keep": 1, **antigravity}
    assert json.loads(ag_file(machine).read_text(encoding="utf-8"))["other"] == {"a": 2}
    assert [rows(doc, t)[0]["status"] for t in ("cursor", "antigravity")] == [
        "written",
        "written",
    ]


def test_an_editor_that_is_not_installed_gets_no_file_and_no_row(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    (machine.home / ".cursor").mkdir()
    doc = choose(machine, catalog, "full-auto")
    assert not cursor_file(machine).exists() and not ag_file(machine).exists()
    assert not rows(doc, "cursor") and not rows(doc, "antigravity")


def test_antigravity_without_its_settings_file_is_not_created(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "antigravity")
    doc = choose(machine, catalog, "full-auto")
    assert not ag_file(machine).exists()
    assert rows(doc, "antigravity")[0]["status"] == "skipped"


def test_comments_and_other_keys_survive(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "cursor")
    text = '{\r\n  // mine\r\n  "terminalAllowlist": ["git", "a // b"],\r\n  "approvalMode": "allowlist", /* why */\r\n}\r\n'
    put(cursor_file(machine), text)
    choose(machine, catalog, "manual")
    assert cursor_file(machine).read_bytes().decode() == text.replace(
        '"allowlist"', '"manual"'
    )


@pytest.mark.parametrize(
    "text",
    ["{ // only a comment\n}\n", "{}", '{\n  "mcpAllowlist": []\n}\n', '{"a": 1}'],
)
def test_a_missing_key_is_added_without_losing_anything(
    machine: Machine, catalog: dict[str, Any], text: str
) -> None:
    install(machine, "cursor")
    put(cursor_file(machine), text)
    choose(machine, catalog, "manual")
    after = cursor_file(machine).read_text(encoding="utf-8")
    assert editor_agents._parse(after) == {
        **editor_agents._parse(text),
        "approvalMode": "manual",
    }
    assert ("only a comment" in text) == ("only a comment" in after)


@pytest.mark.parametrize(
    "editor,text",
    [
        ("cursor", '{"approvalMode": '),
        ("cursor", "[]"),
        ("cursor", '{"approvalMode": "something-new"}'),
        ("antigravity", "{nope"),
        ("antigravity", '{"somethingElse": {}}'),
        (
            "antigravity",
            json.dumps(
                {"userSettings": {"permissionPreset": "AGENT_PERMISSION_PRESET_NEW"}}
            ),
        ),
        ("antigravity", json.dumps({"userSettings": {"enableTerminalSandbox": "yes"}})),
    ],
)
def test_an_unreadable_or_unknown_file_is_left_alone_and_the_others_still_get_stricter(
    machine: Machine, catalog: dict[str, Any], editor: str, text: str
) -> None:
    other = "antigravity" if editor == "cursor" else "cursor"
    install(machine, "cursor", "antigravity")
    put_ag(machine, dict(TURBO))
    put(cursor_file(machine), '{"approvalMode": "unrestricted"}')
    path = cursor_file(machine) if editor == "cursor" else ag_file(machine)
    put(path, text)
    doc = choose(machine, catalog, "manual")
    assert path.read_text(encoding="utf-8") == text
    assert (
        rows(doc, editor)[0]["status"] == "refused"
        and doc["exit_code"] == apply.EXIT_PARTIAL
    )
    assert rows(doc, other)[0]["status"] == "written"
    state = editor_agents.state(machine.context(catalog))[editor]
    # The options stay, so the person can click; the file reads as not known, never as a mode.
    assert state["offers"] and state["selected"] is None and state["custom"] is False


def test_a_failed_rename_never_writes_in_place(
    machine: Machine, catalog: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    install(machine, "cursor", "antigravity")
    put(cursor_file(machine), '{"approvalMode": "unrestricted"}')
    put_ag(machine, dict(TURBO))
    real = writers.replace_file

    def refuse(source: Path, target: Path) -> None:
        if target.name == "permissions.json":
            raise PermissionError("busy")
        real(source, target)

    monkeypatch.setattr(writers, "replace_file", refuse)
    doc = choose(machine, catalog, "manual")
    assert cursor_mode(machine) == "unrestricted"
    assert rows(doc, "cursor")[0]["status"] == "refused"
    assert ag_user(machine) == MANUAL
    assert not list(cursor_file(machine).parent.glob(".nexus-settings-*"))
    assert "cursor" not in apply.load_record(machine.home).get("editor_agents", {})


@pytest.mark.skipif(os.name == "nt", reason="symlinks need a privilege on Windows")
def test_a_symlinked_file_stays_a_symlink(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "cursor")
    target = machine.home / "dotfiles" / "permissions.json"
    put(target, "{}")
    cursor_file(machine).parent.mkdir()
    cursor_file(machine).symlink_to(target)
    choose(machine, catalog, "manual")
    assert cursor_file(machine).is_symlink() and "manual" in target.read_text()


@pytest.mark.parametrize("value", ["auto", "full-auto"])
def test_a_looser_editor_value_needs_a_person(
    machine: Machine, catalog: dict[str, Any], value: str
) -> None:
    install(machine, "antigravity")
    put_ag(machine, dict(MANUAL))
    with pytest.raises(apply.Refusal):
        apply.set_approvals(machine.context(catalog), value)
    assert ag_user(machine) == MANUAL


def test_an_editor_that_would_loosen_needs_a_click_even_when_the_stored_mode_does_not(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    choose(machine, catalog, "full-auto")
    install(machine, "cursor")
    ctx = machine.context(catalog)
    doc = apply.set_approvals(ctx, "full-auto", dry_run=True)
    assert doc["confirmation"] == {"required": True, "kind": None, "editor_only": True}
    skipped = apply.set_approvals(machine.context(catalog), "full-auto")
    assert (
        rows(skipped, "cursor")[0]["status"] == "skipped"
        and not cursor_file(machine).exists()
    )
    panel_token(machine, "full-auto")
    apply.set_approvals(machine.context(catalog), "full-auto")
    assert cursor_mode(machine) == "unrestricted"


def test_a_stricter_choice_without_a_person_skips_only_the_editor_it_would_loosen(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "cursor", "antigravity")
    choose(machine, catalog, "full-auto")
    stricter = four("REQUEST_REVIEW", "OFF", True, "DENY")
    put_ag(machine, stricter)
    doc = apply.set_approvals(machine.context(catalog), "manual")
    assert cursor_mode(machine) == "manual" and ag_user(machine) == stricter
    assert rows(doc, "antigravity")[0]["status"] == "skipped"


def test_a_dry_run_writes_nothing(machine: Machine, catalog: dict[str, Any]) -> None:
    install(machine, "cursor", "antigravity")
    put_ag(machine, dict(MANUAL))
    doc = apply.set_approvals(machine.context(catalog), "full-auto", dry_run=True)
    assert [rows(doc, t)[0]["status"] for t in ("cursor", "antigravity")] == [
        "would-write"
    ] * 2
    assert not cursor_file(machine).exists() and ag_user(machine) == MANUAL


@pytest.mark.parametrize(
    "selected,user",
    [
        ("manual", MANUAL),
        ("auto", AUTO),
        ("full-auto", TURBO),
        (None, FIELDS),
        (None, {**AUTO, **RULE}),
        (None, {**TURBO, **RULE}),
        (None, {}),
    ],
)
def test_the_state_comes_from_the_file(
    machine: Machine,
    catalog: dict[str, Any],
    selected: str | None,
    user: dict[str, Any],
) -> None:
    install(machine, "antigravity")
    put_ag(machine, user)
    state = apply.approvals_state(machine.context(catalog))["editors"]["antigravity"]
    assert state["selected"] == selected
    assert state["custom"] is (selected is None and bool(user))
    assert state["offers"] == ["manual", "auto", "full-auto"]


@pytest.mark.parametrize(
    "text,selected",
    [
        (None, None),
        ('{"approvalMode":"manual"}', "manual"),
        ('{"approvalMode":"unrestricted"}', "full-auto"),
        ('{"approvalMode":"allowlist"}', None),
    ],
)
def test_cursor_offers_two_modes_read_from_its_file(
    machine: Machine, catalog: dict[str, Any], text: str | None, selected: str | None
) -> None:
    install(machine, "cursor")
    if text is not None:
        put(cursor_file(machine), text)
    state = editor_agents.state(machine.context(catalog))["cursor"]
    assert (state["offers"], state["selected"]) == (["manual", "full-auto"], selected)


def test_dropping_a_mode_is_one_line(
    machine: Machine, catalog: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    install(machine, "cursor")
    monkeypatch.delitem(editor_agents.CURSOR_MODES, "full-auto")
    assert editor_agents.state(machine.context(catalog))["cursor"]["offers"] == [
        "manual"
    ]
    choose(machine, catalog, "full-auto")
    assert cursor_mode(machine) == "manual"


@pytest.mark.parametrize("control", ["editor_approvals", "posture"])
def test_reset_never_leaves_a_loose_value(
    machine: Machine, catalog: dict[str, Any], control: str
) -> None:
    install(machine, "cursor", "antigravity")
    put(cursor_file(machine), '{"approvalMode":"unrestricted"}')
    put_ag(machine, dict(AUTO))
    choose(machine, catalog, "manual")
    choose(machine, catalog, "full-auto")
    apply.reset_control(machine.context(catalog), control)
    assert cursor_mode(machine) == "manual" and ag_user(machine) == MANUAL
    held = apply.load_record(machine.home)["editor_agents"]
    assert list(held) == ["antigravity"] and list(held["antigravity"]) == ["rule"]


def test_reset_with_no_previous_cursor_file_keeps_manual(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "cursor", "antigravity")
    put_ag(machine, {"keep": 1})
    choose(machine, catalog, "full-auto")
    apply.reset_control(machine.context(catalog), "editor_approvals")
    assert cursor_mode(machine) == "manual"
    assert ag_user(machine) == {"keep": 1, **MANUAL}


@pytest.mark.parametrize(
    "previous",
    [
        four("REQUEST_REVIEW", "PROCEED_IN_SANDBOX", True, "ASK"),
        four("REQUEST_REVIEW", "OFF", True, "DENY"),
        {**AUTO, **RULE},
    ],
)
def test_undo_writes_manual_unless_the_persons_rule_held_the_earlier_state(
    machine: Machine, catalog: dict[str, Any], previous: dict[str, Any]
) -> None:
    install(machine, "antigravity")
    put_ag(machine, dict(previous))
    choose(machine, catalog, "full-auto")
    apply.reset_control(machine.context(catalog), "editor_approvals")
    assert ag_user(machine) == MANUAL


def test_undo_restores_stricter_fields_the_persons_rule_held(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "antigravity")
    stricter = {**four("REQUEST_REVIEW", "OFF", True, "DENY"), **RULE}
    put_ag(machine, dict(stricter))
    choose(machine, catalog, "full-auto")
    apply.reset_control(machine.context(catalog), "editor_approvals")
    assert ag_user(machine) == stricter


def test_reset_leaves_what_the_person_changed_since(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "cursor", "antigravity")
    put_ag(machine, dict(MANUAL))
    choose(machine, catalog, "full-auto")
    put(cursor_file(machine), '{"approvalMode":"allowlist"}')
    put_ag(machine, dict(AUTO))
    doc = apply.reset_control(machine.context(catalog), "editor_approvals")
    assert cursor_mode(machine) == "allowlist" and ag_user(machine) == AUTO
    assert {r["status"] for r in doc["results"]} == {"drifted"}


def test_a_value_that_was_already_set_is_not_claimed(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "cursor")
    put(cursor_file(machine), '{"approvalMode":"unrestricted"}')
    choose(machine, catalog, "full-auto")
    apply.reset_control(machine.context(catalog), "editor_approvals")
    assert cursor_mode(machine) == "unrestricted"


@pytest.mark.parametrize(
    "platform,parts",
    [
        ("windows", ("AppData", "Roaming")),
        ("macos", ("Library", "Application Support")),
    ],
)
def test_installed_is_the_editors_own_data_folder(
    machine: Machine, catalog: dict[str, Any], platform: str, parts: tuple[str, ...]
) -> None:
    ctx = machine.context(catalog, platform=platform)
    assert not editor_agents.installed(ctx, "cursor")
    machine.home.joinpath(*parts, "Cursor", "User").mkdir(parents=True)
    assert editor_agents.installed(ctx, "cursor")


def test_manual_adds_the_rule_and_keeps_every_other_rule_key_and_comment(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "antigravity")
    text = (
        '{\n  // mine\n  "userSettings": {\n    "globalPermissionGrants": {\n'
        '      "allow": ["command(git)"],\n      "ask": [\n        // why\n        "mcp(x)"\n      ],\n'
        '      "deny": []\n    },\n    "keep": 1\n  }\n}\n'
    )
    put(ag_file(machine), text)
    choose(machine, catalog, "manual")
    after = ag_file(machine).read_text(encoding="utf-8")
    grants = editor_agents._parse(after)["userSettings"]["globalPermissionGrants"]
    assert grants == {
        "allow": ["command(git)"],
        "ask": ["command(*)", "mcp(x)"],
        "deny": [],
    }
    assert "// mine" in after and "// why" in after
    choose(machine, catalog, "full-auto")
    user = editor_agents._parse(ag_file(machine).read_text(encoding="utf-8"))[
        "userSettings"
    ]
    assert user["globalPermissionGrants"]["ask"] == ["mcp(x)"] and user["keep"] == 1
    assert user["permissionPreset"] == TURBO["permissionPreset"]


@pytest.mark.parametrize(
    "grants", [None, {"allow": ["a"]}, {"ask": []}, {"ask": ["mcp(x)"]}]
)
def test_what_manual_created_is_removed_again(
    machine: Machine, catalog: dict[str, Any], grants: dict[str, Any] | None
) -> None:
    install(machine, "antigravity")
    extra = {} if grants is None else {"globalPermissionGrants": grants}
    put_ag(machine, {**TURBO, **extra})
    choose(machine, catalog, "manual")
    assert "command(*)" in ag_user(machine)["globalPermissionGrants"]["ask"]
    choose(machine, catalog, "full-auto")
    assert ag_user(machine) == {**TURBO, **extra}


def test_leaving_manual_is_one_atomic_write(
    machine: Machine, catalog: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    install(machine, "antigravity")
    put_ag(machine, {})
    choose(machine, catalog, "manual")
    seen: list[dict[str, Any]] = []
    real = writers.replace_file

    def record(source: Path, target: Path) -> None:
        if target.name == "config.json":
            seen.append(json.loads(source.read_text(encoding="utf-8"))["userSettings"])
        real(source, target)

    monkeypatch.setattr(writers, "replace_file", record)
    choose(machine, catalog, "auto")
    assert seen == [AUTO]


@pytest.mark.parametrize(
    "value,fields", [("auto", AUTO), ("full-auto", TURBO)]
)
def test_the_persons_own_rule_stays_and_the_click_says_so(
    machine: Machine, catalog: dict[str, Any], value: str, fields: dict[str, Any]
) -> None:
    install(machine, "antigravity")
    put_ag(machine, {**MANUAL})
    doc = choose(machine, catalog, value)
    assert ag_user(machine) == {**fields, **RULE}
    assert rows(doc, "antigravity")[0]["note"] == (
        "Antigravity still asks because of your own command rule."
    )
    state = editor_agents.state(machine.context(catalog))["antigravity"]
    assert state["selected"] is None and state["custom"] is True
    apply.reset_control(machine.context(catalog), "editor_approvals")
    assert ag_user(machine) == MANUAL


def test_our_rule_is_still_ours_after_the_person_changes_a_field(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "antigravity")
    put_ag(machine, {})
    choose(machine, catalog, "manual")
    put_ag(machine, {**TURBO, **RULE})
    apply.reset_control(machine.context(catalog), "editor_approvals")
    assert ag_user(machine) == {**TURBO, **RULE}
    doc = choose(machine, catalog, "full-auto")
    assert ag_user(machine) == TURBO
    assert "note" not in rows(doc, "antigravity")[0]


def test_undo_from_manual_keeps_the_rule_and_a_later_click_still_removes_it(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "antigravity")
    put_ag(machine, dict(FIELDS))
    choose(machine, catalog, "manual")
    apply.reset_control(machine.context(catalog), "editor_approvals")
    assert ag_user(machine) == MANUAL
    assert not apply.reset_control(machine.context(catalog), "editor_approvals")["results"]
    choose(machine, catalog, "auto")
    assert ag_user(machine) == AUTO


@pytest.mark.parametrize(
    "previous",
    [FIELDS, AUTO, TURBO, four("REQUEST_REVIEW", "OFF", False, "ASK")],
)
def test_undo_never_leaves_a_set_that_runs_without_asking(
    machine: Machine, catalog: dict[str, Any], previous: dict[str, Any]
) -> None:
    install(machine, "antigravity")
    put_ag(machine, dict(previous))
    choose(machine, catalog, "full-auto" if previous != TURBO else "auto")
    apply.reset_control(machine.context(catalog), "editor_approvals")
    assert ag_user(machine) == MANUAL


@pytest.mark.parametrize(
    "user",
    [
        {"globalPermissionGrants": []},
        {"globalPermissionGrants": {"ask": "command(*)"}},
    ],
)
def test_an_unexpected_rule_shape_is_not_changed(
    machine: Machine, catalog: dict[str, Any], user: dict[str, Any]
) -> None:
    install(machine, "antigravity")
    put_ag(machine, user)
    doc = choose(machine, catalog, "manual")
    assert ag_user(machine) == user
    assert rows(doc, "antigravity")[0]["status"] == "refused"


@pytest.mark.parametrize(
    "record",
    [
        "{not json",
        {"editor_agents": []},
        {"editor_agents": {"antigravity": "x", "cursor": {"rule": 5}}},
    ],
)
def test_a_damaged_record_never_stops_tightening(
    machine: Machine, catalog: dict[str, Any], record: Any
) -> None:
    install(machine, "cursor", "antigravity")
    put(cursor_file(machine), '{"approvalMode":"unrestricted"}')
    put_ag(machine, {**TURBO, **RULE})
    path = apply.record_path(machine.home)
    if isinstance(record, str):
        put(path, record)
    else:
        put(path, json.dumps({"schema_version": apply.SCHEMA_VERSION, "entries": [], **record}))
    try:
        doc = choose(machine, catalog, "manual")
    except apply.RecordError:
        doc = None  # the host posture may still report the record; the editors must already be tight
    assert cursor_mode(machine) == "manual" and ag_user(machine) == MANUAL
    if doc:
        assert rows(doc, "antigravity")[0]["status"] == "written"
    with pytest.raises(apply.Refusal):
        apply.set_approvals(machine.context(catalog), "full-auto")
    assert ag_user(machine) == MANUAL


def test_an_unreadable_record_does_not_let_a_confirmed_looser_value_through_unrecorded(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "cursor")
    put(cursor_file(machine), '{"approvalMode":"manual"}')
    put(apply.record_path(machine.home), "{not json")
    # Refusing with an error and writing nothing without one are both correct.
    with contextlib.suppress(apply.RecordError):
        choose(machine, catalog, "full-auto")
    assert cursor_mode(machine) == "manual"


def test_a_stricter_pick_made_while_a_looser_one_is_confirmed_wins(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "cursor")
    put(cursor_file(machine), '{"approvalMode":"manual"}')
    ctx = machine.context(catalog)
    planned = editor_agents.plan(ctx, "full-auto")
    choose(machine, catalog, "manual")  # the other window seals Manual; the file already says so
    doc = editor_agents.write(person(ctx), planned, False, "full-auto")
    assert cursor_mode(machine) == "manual"
    assert doc[0]["status"] == "skipped"


def test_an_editor_without_a_value_is_offered_and_not_known(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    install(machine, "cursor", "antigravity")
    state = editor_agents.state(machine.context(catalog))
    for name in ("cursor", "antigravity"):
        assert state[name]["offers"] and state[name]["selected"] is None
        assert state[name]["custom"] is False


def test_manual_writes_an_absent_value_even_when_manual_is_already_sealed(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    choose(machine, catalog, "manual")
    install(machine, "cursor")
    doc = choose(machine, catalog, "manual")
    assert cursor_mode(machine) == "manual"
    assert rows(doc, "cursor")[0]["status"] == "written"


def test_the_state_of_installed_editors_validates_against_the_show_schema(
    machine: Machine, catalog: dict[str, Any]
) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    document = json.loads(
        (Path(apply.__file__).parent / "schema" / "show.schema.json").read_text(encoding="utf-8")
    )
    install(machine, "cursor", "antigravity")
    choose(machine, catalog, "manual")
    state = editor_agents.state(machine.context(catalog))
    assert all(row["installed"] for row in state.values())
    jsonschema.validate(
        state, {**document["properties"]["approvals"]["properties"]["editors"], "$defs": document["$defs"]}
    )
