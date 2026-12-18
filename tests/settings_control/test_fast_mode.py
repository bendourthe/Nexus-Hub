"""The `fast` control: documented Fast keys, the presence gate for turning cost on, and what `show` reports.

The shipped catalog admits `claude.fast_mode` (`fastMode`) and `codex.service_tier` on their vendor documentation
and `internal.fast` (`default_fast` in `~/.nexus-hub/preferences.json`) on a local proof row. A person must be present
to turn Fast on; turning it off, or removing it, is open to an agent session.
"""
from __future__ import annotations

import json
import tomllib
from typing import Any

import pytest

from scripts.lib.settings_control import apply
from tests.settings_control.conftest import Machine

CLAUDE_FILE = '{\n  "model": "sonnet",\n  "env": {"KEEP": "yes"}\n}\n'
CODEX_FILE = '# Codex config\nmodel = "gpt-6.1-sol"   # chosen by hand\n'


def person(ctx: apply.Context) -> apply.Context:
    ctx.is_tty = lambda: True
    ctx.ask = lambda prompt: "yes"
    return ctx


def seed(m: Machine, claude: str = CLAUDE_FILE, codex: str = CODEX_FILE) -> None:
    m.put("claude-user", claude)
    m.put("codex-user", codex)


def claude(m: Machine) -> dict[str, Any]:
    return json.loads(m.path("claude-user").read_text(encoding="utf-8"))


def codex(m: Machine) -> dict[str, Any]:
    return tomllib.loads(m.path("codex-user").read_text(encoding="utf-8"))


def prefs(m: Machine) -> dict[str, Any]:
    return json.loads(m.path("nexus-preferences").read_text(encoding="utf-8"))


def row(m: Machine, catalog: dict[str, Any], tool: str) -> dict[str, Any]:
    return m.records(catalog)[("fast", tool, "cli")]


def test_catalog_lists_fast_with_one_row_per_tool(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)

    records = machine.records(catalog)

    assert {tool for (control, tool, _surface) in records if control == "fast"} == {"internal", "claude", "codex"}


def test_set_on_without_a_person_is_refused_and_writes_nothing(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)
    before = (machine.path("claude-user").read_bytes(), machine.path("codex-user").read_bytes())

    with pytest.raises(apply.Refusal, match="raises cost"):
        apply.set_control(machine.context(catalog), "fast", "on")

    assert (machine.path("claude-user").read_bytes(), machine.path("codex-user").read_bytes()) == before
    assert not machine.path("nexus-preferences").exists()


def test_set_on_is_refused_inside_an_agent_session_even_at_a_terminal(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)
    machine.env["CLAUDECODE"] = "1"

    with pytest.raises(apply.Refusal, match="CLAUDECODE"):
        apply.set_control(person(machine.context(catalog)), "fast", "on")

    assert "fastMode" not in claude(machine)


def test_set_on_with_a_person_writes_the_documented_keys(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)

    doc = apply.set_control(person(machine.context(catalog)), "fast", "on")

    assert doc["exit_code"] == 0 and doc["confirmation"] == {"required": True, "kind": "confirmed", "cost": True}
    assert claude(machine)["fastMode"] is True and claude(machine)["env"] == {"KEEP": "yes"}
    assert codex(machine)["service_tier"] == "fast"
    assert "# chosen by hand" in machine.path("codex-user").read_text(encoding="utf-8")
    assert prefs(machine)["default_fast"] == "on"


def test_dry_run_prints_the_plan_and_changes_no_file(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)
    before = (machine.path("claude-user").read_bytes(), machine.path("codex-user").read_bytes())

    doc = apply.set_control(machine.context(catalog), "fast", "on", dry_run=True)

    assert {r["status"] for r in doc["results"] if r["status"].startswith("would")} == {"would-write"}
    assert (machine.path("claude-user").read_bytes(), machine.path("codex-user").read_bytes()) == before
    assert not machine.path("nexus-preferences").exists()


def test_set_off_needs_no_person_and_removes_the_codex_key(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine, codex=CODEX_FILE + 'service_tier = "fast"\n')

    doc = apply.set_control(machine.context(catalog), "fast", "off")

    assert doc["exit_code"] == 0 and doc["confirmation"]["required"] is False
    assert "service_tier" not in codex(machine)
    assert claude(machine)["fastMode"] is False
    assert prefs(machine)["default_fast"] == "off"


def test_set_off_leaves_a_tier_nexus_does_not_write(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine, codex=CODEX_FILE + 'service_tier = "flex"\n')

    doc = apply.set_control(machine.context(catalog), "fast", "off")

    assert codex(machine)["service_tier"] == "flex"
    assert any(r["write"] == "codex.service_tier" and r["status"] == "skipped" for r in doc["results"])


def test_found_priority_reads_as_on_and_set_outside_nexus(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine, codex=CODEX_FILE + 'service_tier = "priority"\n')

    record = row(machine, catalog, "codex")

    assert record["value"] == "on" and record["state"] == "in-effect"
    assert "matches_default" not in record
    assert any("set outside Nexus-Hub" in note for note in record["caveats"])


def test_vendor_row_disagrees_with_the_nexus_value(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine, codex=CODEX_FILE + 'service_tier = "fast"\n')
    machine.put("nexus-preferences", {"default_fast": "off"})

    record = row(machine, catalog, "codex")

    assert record["value"] == "on" and record["matches_default"] is False


def test_unset_vendor_key_matches_an_off_value(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)
    machine.put("nexus-preferences", {"default_fast": "off"})

    assert row(machine, catalog, "claude")["matches_default"] is True


def test_malformed_claude_file_reports_cannot_detect_and_is_not_written(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine, claude="{not json")
    original = machine.path("claude-user").read_bytes()

    record = row(machine, catalog, "claude")
    doc = apply.set_control(person(machine.context(catalog)), "fast", "on")

    assert record["state"] == "cannot-detect"
    assert machine.path("claude-user").read_bytes() == original
    assert any(r["status"] == "refused" for r in doc["results"])


def test_managed_fast_mode_false_is_reported_as_an_override(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine, claude='{"fastMode": true}\n')
    machine.put("claude-managed", {"fastMode": False})

    record = row(machine, catalog, "claude")

    assert record["state"] == "overridden-by" and "managed" in record["layer"]


def test_reset_that_restores_fast_on_needs_a_person(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine, claude='{"fastMode": true}\n')
    apply.set_control(machine.context(catalog), "fast", "off")

    with pytest.raises(apply.Refusal, match="raises cost"):
        apply.reset_control(machine.context(catalog), "fast", "claude")
    apply.reset_control(person(machine.context(catalog)), "fast", "claude")

    assert claude(machine)["fastMode"] is True


def test_reset_to_off_stays_open_to_an_agent(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)
    apply.set_control(person(machine.context(catalog)), "fast", "on")

    doc = apply.reset_control(machine.context(catalog), "fast")

    assert doc["confirmation"]["required"] is False
    assert "fastMode" not in claude(machine) and "service_tier" not in codex(machine)


def session(m: Machine) -> dict[str, Any]:
    return json.loads((m.path("nexus-preferences").parent / "session-defaults.json").read_text(encoding="utf-8"))


def test_set_on_then_off_keeps_session_defaults_in_step(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)
    folder = machine.path("nexus-preferences").parent
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "session-defaults.json").write_text('{"codexTabs": false}\n', encoding="utf-8")

    apply.set_control(person(machine.context(catalog)), "fast", "on")
    on = session(machine)
    apply.set_control(machine.context(catalog), "fast", "off")
    off = session(machine)
    apply.set_control(machine.context(catalog), "fast", "off")

    assert on["fastMode"] is True and on["codexTabs"] is False
    assert off["fastMode"] is False and off["codexTabs"] is False
    assert off["fastRevision"] != on["fastRevision"]
    assert session(machine) == off  # no change in value keeps the revision


def test_set_off_creates_only_the_fast_keys_when_the_file_is_missing(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)

    apply.set_control(machine.context(catalog), "fast", "off")

    assert set(session(machine)) == {"fastMode", "fastRevision"} and session(machine)["fastMode"] is False


def test_reset_brings_session_defaults_to_the_restored_value(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)
    apply.set_control(person(machine.context(catalog)), "fast", "on")
    assert session(machine)["fastMode"] is True
    prefs_path = machine.path("nexus-preferences")
    prefs_path.write_text(json.dumps({**prefs(machine), "default_fast": "off"}), encoding="utf-8")

    apply.reset_control(machine.context(catalog), "fast")

    assert session(machine)["fastMode"] is False


def test_dry_run_leaves_session_defaults_alone(machine: Machine, catalog: dict[str, Any]) -> None:
    seed(machine)

    apply.set_control(machine.context(catalog), "fast", "off", dry_run=True)

    assert not (machine.path("nexus-preferences").parent / "session-defaults.json").exists()
