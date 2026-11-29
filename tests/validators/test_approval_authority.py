"""The single approval-mode authority function (scripts/approval_binding.authority).

It reads the generated table and returns the strictest of the action row, the
blocker-category row, the mode copied into the run record and the current mode.
Conditions that cannot be evaluated fall to the stricter result, an unprovable
mode acts as `manual`, and full access never makes `manual` automatic. No child
process is launched.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import approval_binding as ab  # noqa: E402
import approval_mode as am  # noqa: E402

TABLE = json.loads(
    (REPO / "docs" / "policy" / "approval-modes.json").read_text(encoding="utf-8")
)
ALL_TRUE = {c: True for c in TABLE["conditions"]}


def _mode(value: str) -> SimpleNamespace:
    return SimpleNamespace(value=value)


def _record(mode: str | None = None, **extra: object) -> dict:
    record: dict = {"approvals": {}, **extra}
    if mode:
        record["approvals"]["approval_mode"] = {"value": mode}
    return record


@pytest.mark.parametrize("mode", ["manual", "auto", "full-auto"])
def test_every_row_matches_the_table_when_its_condition_holds(mode: str) -> None:
    for row in TABLE["actions"]:
        got = ab.authority(row["id"], None, ALL_TRUE, mode=_mode(mode))
        assert got.result == row[mode], (row["id"], mode)
    for row in TABLE["blocker_categories"]:
        got = ab.authority(
            "answer", None, ALL_TRUE, category=row["id"], mode=_mode(mode)
        )
        assert got.result == max(("proceed", row[mode]), key=ab._STRICT.__getitem__), (
            row["id"],
            mode,
        )


@pytest.mark.parametrize("mode", ["manual", "auto", "full-auto"])
def test_a_condition_that_cannot_be_evaluated_falls_to_the_stricter_result(
    mode: str,
) -> None:
    for row in TABLE["actions"]:
        if "condition" not in row:
            continue
        got = ab.authority(row["id"], None, {}, mode=_mode(mode))
        stricter = row.get("otherwise", {}).get(
            mode,
            (
                row[mode]
                if row[mode] != "proceed"
                else ("stop" if mode == "full-auto" else "ask")
            ),
        )
        assert got.result == max((row[mode], stricter), key=ab._STRICT.__getitem__), (
            row["id"],
            mode,
        )
        assert got.result != "proceed"


def test_manual_asks_even_in_a_full_access_host() -> None:
    record = _record()
    record["approvals"]["authorization_context"] = {
        "origin": "host-hook-capture",
        "permission_mode": "bypassPermissions",
        "session_id": "s",
    }
    record["session_id"] = "s"
    for action in ("resume", "add-class", "correct-ci-read", "permit-manifest"):
        assert (
            ab.authority(action, record, ALL_TRUE, mode=_mode("manual")).result == "ask"
        )


def test_rebinding_a_live_unpaused_run_proceeds_in_auto_and_an_added_plan_still_asks() -> (
    None
):
    assert (
        ab.authority(
            "resume",
            _record("auto"),
            {"no-user-pause": ab.no_user_pause({})},
            mode=_mode("auto"),
        ).result
        == "proceed"
    )
    assert (
        ab.authority(
            "amend-minor", _record("auto"), ALL_TRUE, mode=_mode("auto")
        ).result
        == "ask"
    )


def test_a_user_recorded_pause_asks_in_auto_and_stops_in_full_auto() -> None:
    paused = {"pause": {"at": "t", "text_sha256": "x"}}
    facts = {"no-user-pause": ab.no_user_pause(paused)}
    assert facts["no-user-pause"] is False
    assert ab.authority("resume", paused, facts, mode=_mode("auto")).result == "ask"
    assert (
        ab.authority("resume", paused, facts, mode=_mode("full-auto")).result == "stop"
    )
    assert ab.no_user_pause({"pause": {"origin": "mode-authorized", "at": 1}}) is False  # unsigned origin proves nothing


def test_the_stricter_of_the_recorded_mode_and_the_current_mode_governs() -> None:
    """A mode weakened after the run started waits for the next run."""
    assert (
        ab.authority(
            "resume", _record("manual"), ALL_TRUE, mode=_mode("full-auto")
        ).result
        == "ask"
    )
    assert (
        ab.authority(
            "resume", _record("manual"), ALL_TRUE, mode=_mode("full-auto")
        ).mode
        == "manual"
    )
    assert (
        ab.authority(
            "resume", _record("full-auto"), ALL_TRUE, mode=_mode("manual")
        ).result
        == "ask"
    )
    assert (
        ab.authority(
            "retire", _record("auto"), ALL_TRUE, mode=_mode("full-auto")
        ).result
        == "stop"
    )


def test_an_older_record_without_a_stored_mode_follows_the_current_mode() -> None:
    assert ab.mode_from_record({"approvals": {}}) is None
    assert (
        ab.authority(
            "add-class", {"approvals": {}}, ALL_TRUE, mode=_mode("auto")
        ).result
        == "proceed"
    )


def test_an_unprovable_mode_acts_as_manual() -> None:
    got = ab.authority("add-class", None, ALL_TRUE, mode=SimpleNamespace(value=None))
    assert (got.result, got.reason) == ("ask", "mode-not-proven")


def test_a_failing_store_acts_as_manual(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        am, "effective", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    got = ab.authority("add-class", None, ALL_TRUE, env={})
    assert got.result == "ask" and got.reason == "mode-not-proven"


def test_unknown_action_and_category_ask() -> None:
    assert (
        ab.authority("teleport", None, {}, mode=_mode("full-auto")).reason
        == "unknown-action"
    )
    assert (
        ab.authority(
            "answer", None, {}, category="nope", mode=_mode("full-auto")
        ).reason
        == "unknown-category"
    )


def test_destructive_and_tampering_categories_stop_without_asking() -> None:
    for category in (
        "destructive-outside-approval",
        "record-tampered",
        "user-edit-guard",
    ):
        for mode in ("auto", "full-auto"):
            assert (
                ab.authority(
                    "answer", None, ALL_TRUE, category=category, mode=_mode(mode)
                ).result
                == "stop"
            )
        assert (
            ab.authority(
                "answer", None, ALL_TRUE, category=category, mode=_mode("manual")
            ).result
            == "ask"
        )


def test_ci_security_change_follows_the_plan_in_full_auto() -> None:
    planned = {
        "approvals": {
            "autonomy_policy": {
                "planned_actions": [
                    {
                        "class": "ci-security-change",
                        "paths": [".github/workflows/ci.yml"],
                    }
                ]
            }
        }
    }
    inside = ab.named_in_plan(
        planned, "ci-security-change", [".github/workflows/ci.yml"]
    )
    outside = ab.named_in_plan(
        planned, "ci-security-change", [".github/workflows/other.yml"]
    )
    assert (inside, outside) == (True, False)
    assert (
        ab.authority(
            "answer",
            planned,
            {"named-in-approved-plan": inside},
            category="ci-security-change",
            mode=_mode("full-auto"),
        ).result
        == "proceed"
    )
    assert (
        ab.authority(
            "answer",
            planned,
            {"named-in-approved-plan": outside},
            category="ci-security-change",
            mode=_mode("full-auto"),
        ).result
        == "stop"
    )
    assert (
        ab.authority(
            "answer",
            planned,
            {"named-in-approved-plan": inside},
            category="ci-security-change",
            mode=_mode("auto"),
        ).result
        == "ask"
    )


def test_named_in_plan_cannot_be_evaluated_without_a_readable_policy_or_paths() -> None:
    assert (
        ab.named_in_plan(
            {"approvals": {"autonomy_policy": {"bogus": 1}}},
            "ci-security-change",
            ["a"],
        )
        is None
    )
    planned = {
        "approvals": {
            "autonomy_policy": {
                "planned_actions": [{"class": "ci-security-change", "paths": ["a"]}]
            }
        }
    }
    assert ab.named_in_plan(planned, "ci-security-change", None) is None
    assert ab.named_in_plan({"approvals": {}}, "ci-security-change", ["a"]) is False


def test_paths_within_the_approved_write_paths() -> None:
    assert ab.paths_within(["a/b.md"], ["a/b.md", "c.md"]) is True
    assert ab.paths_within(["a/b.md", "z.md"], ["a/b.md"]) is False
    assert ab.paths_within([], ["a"]) is None and ab.paths_within(["a"], None) is None
    assert (
        ab.authority(
            "permit-outputs",
            None,
            {"paths-within-approved-write-paths": True},
            mode=_mode("auto"),
        ).result
        == "proceed"
    )
    assert (
        ab.authority(
            "permit-outputs",
            None,
            {"paths-within-approved-write-paths": False},
            mode=_mode("auto"),
        ).result
        == "ask"
    )
    assert (
        ab.authority(
            "permit-outputs",
            None,
            {"paths-within-approved-write-paths": False},
            mode=_mode("full-auto"),
        ).result
        == "stop"
    )


def test_baseline_limits_only() -> None:
    assert ab.baseline_limits_only(["push-merge", "release", "repush"]) is True
    assert ab.baseline_limits_only(["push-merge", "spend"]) is False
    assert ab.baseline_limits_only("push-merge") is None
    assert (
        ab.authority(
            "create", None, {"baseline-limits-only": True}, mode=_mode("full-auto")
        ).result
        == "proceed"
    )
    assert (
        ab.authority(
            "create", None, {"baseline-limits-only": False}, mode=_mode("full-auto")
        ).result
        == "stop"
    )
    assert (
        ab.authority(
            "create", None, {"baseline-limits-only": True}, mode=_mode("auto")
        ).result
        == "ask"
    )


def test_a_stop_prints_the_limit_why_and_the_continue_command() -> None:
    lines = ab.stop_lines(
        "limit",
        "repush",
        "A run may push again at most three times after a red check.",
        "nexus-hub settings set approvals manual",
    )
    assert (
        lines[0] == "STOPPED: limit (repush)"
        and len(lines) == 3
        and lines[2].startswith("nexus-hub")
    )


def test_the_store_feeds_the_authority_end_to_end(tmp_path: Path) -> None:
    env = {
        "NEXUS_HUB_HOME": str(tmp_path / "h"),
        "NEXUS_HUB_RUNS_DIR": str(tmp_path / "h" / "runs"),
    }
    assert (
        ab.authority("add-class", None, ALL_TRUE, host="claude", env=env).result
        == "ask"
    )  # absent is manual
    am.write("auto", am.Proof("presence"), env)
    assert (
        ab.authority("add-class", None, ALL_TRUE, host="claude", env=env).result
        == "proceed"
    )
    am.write("full-auto", am.Proof("presence"), env)
    assert (
        ab.authority("retire", None, ALL_TRUE, host="claude", env=env).result == "stop"
    )
    assert (
        ab.authority("retire", None, ALL_TRUE, host="codex", env=env).result == "ask"
    )  # no guard: runs as auto
