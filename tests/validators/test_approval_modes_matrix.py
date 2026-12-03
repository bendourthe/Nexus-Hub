"""The approval-mode table (docs/policy/approval-modes.json) and its generated copy.

The JSON is the single owner of per-action behavior for `manual`, `auto` and
`full-auto`. These tests keep it complete (one row per action and blocker
category found in the code), keep the modes ordered (a stricter mode is never
weaker), pin the exact `auto` ask set, and prove the checker's generated copy
equals the JSON. They launch no child process.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
TABLE = REPO / "docs" / "policy" / "approval-modes.json"
sys.path.insert(0, str(SCRIPTS))
import approval_binding  # noqa: E402
import approval_page  # noqa: E402
import build_approval_modes as builder  # noqa: E402
import check_plan_completion as ck  # noqa: E402

MODES = ("manual", "auto", "full-auto")
VALUES = {"ask", "proceed", "stop"}
# The plan names these five for `auto` (D9, A6, D10). The rest of the unconditional
# asks are author call A10: actions that add scope or re-bind a signed run.
PLAN_AUTO_ASKS = {
    "create",
    "amend-minor",
    "permit-member-execution-paths",
    "retire",
    "ci-security-change",
}
AUTHOR_AUTO_ASKS = {
    "defer-t027-unmeasured",
    "supplement-v415-authority",
    "amend-plan",
    "resolve-legacy-blocker",
    "name-gaps",
    "rebind",
}


def _load() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def _rows(table: dict) -> list[dict]:
    return [*table["actions"], *table["blocker_categories"]]


def _cells(row: dict, mode: str) -> list[str]:
    """The mode's value plus its fallback, when the row has a condition."""
    values = [row[mode]]
    if "condition" in row and mode in row["otherwise"]:
        values.append(row["otherwise"][mode])
    return values


def test_table_is_ascii_and_valid() -> None:
    raw = TABLE.read_bytes()
    raw.decode("ascii")
    table = json.loads(raw)
    assert table["schema_version"] == 1
    assert table["fallback"] == "manual"
    assert table["combine"] == "strictest"


def test_every_cell_is_ask_proceed_or_stop() -> None:
    for row in _rows(_load()):
        for mode in MODES:
            assert row[mode] in VALUES, (row["id"], mode)
            for value in _cells(row, mode):
                assert value in VALUES, (row["id"], mode)


def test_action_rows_equal_the_code() -> None:
    ids = [row["id"] for row in _load()["actions"]]
    assert sorted(ids) == sorted(approval_page.ACTIONS)
    assert len(ids) == len(set(ids))


def test_category_rows_equal_the_code() -> None:
    ids = [row["id"] for row in _load()["blocker_categories"]]
    assert sorted(ids) == sorted(ck.BLOCKER_CATEGORIES)


def test_manual_never_proceeds() -> None:
    for row in _rows(_load()):
        assert "proceed" not in _cells(row, "manual"), row["id"]


def test_full_auto_never_asks() -> None:
    for row in _rows(_load()):
        assert "ask" not in _cells(row, "full-auto"), row["id"]


def test_conditional_rows_name_a_declared_condition_and_a_fallback() -> None:
    table = _load()
    for row in _rows(table):
        if "condition" not in row:
            assert "otherwise" not in row, row["id"]
            continue
        assert row["condition"] in table["conditions"], row["id"]
        assert row["otherwise"], row["id"]
        for mode, value in row["otherwise"].items():
            assert mode in MODES[1:] and value in VALUES, row["id"]


def test_a_stricter_mode_is_never_weaker() -> None:
    """If the stricter mode proceeds, the weaker mode proceeds; a stop stays a stop."""
    for row in _rows(_load()):
        for stricter, weaker in (
            ("manual", "auto"),
            ("auto", "full-auto"),
            ("manual", "full-auto"),
        ):
            if "proceed" in _cells(row, stricter):
                assert "proceed" in _cells(row, weaker), (row["id"], stricter, weaker)
            if "stop" in _cells(row, stricter):
                assert "stop" in _cells(row, weaker), (row["id"], stricter, weaker)


def test_auto_ask_set_is_exact() -> None:
    table = _load()
    unconditional = {
        row["id"]
        for row in _rows(table)
        if row["auto"] == "ask" and "auto" not in row.get("otherwise", {})
    }
    assert unconditional == PLAN_AUTO_ASKS | AUTHOR_AUTO_ASKS
    fallbacks = {
        row["id"]
        for row in _rows(table)
        if "condition" in row and row["otherwise"].get("auto") == "ask"
    }
    assert {"resume", "permit-outputs", "supplement-scope"} <= fallbacks


def test_plan_decisions_hold_exactly() -> None:
    by = {row["id"]: row for row in _load()["actions"]}
    assert (
        by["create"]["full-auto"] == "proceed"
        and by["create"]["condition"] == "baseline-limits-only"
    )
    assert by["create"]["otherwise"] == {"full-auto": "stop"}
    assert by["retire"]["full-auto"] == "stop"
    assert (
        by["resume"]["condition"] == "no-user-pause"
        and by["resume"]["otherwise"]["full-auto"] == "stop"
    )
    assert by["pause"]["auto"] == "proceed"
    for name in ("permit-outputs", "supplement-scope"):
        assert by[name]["condition"] == "paths-within-approved-write-paths"
    for name in ("amend-minor", "permit-member-execution-paths"):
        assert (
            by[name]["full-auto"] == "proceed"
            and by[name]["condition"] == "named-in-approved-plan"
        )
    cats = {row["id"]: row for row in _load()["blocker_categories"]}
    assert cats["ci-security-change"]["full-auto"] == "proceed"
    assert cats["ci-security-change"]["otherwise"] == {"full-auto": "stop"}
    for name in ("destructive-outside-approval", "record-tampered", "user-edit-guard"):
        assert cats[name]["auto"] == "stop" and cats[name]["full-auto"] == "stop"


def test_limits_do_not_claim_spend_is_measured() -> None:
    limits = {item["id"]: item for item in _load()["limits"]}
    assert limits["spend-caps"]["measured"] is False
    assert {"repush-bound", "deletion-rule", "repository-identity"} <= set(limits)


def test_guarded_hosts_are_hosts_that_register_hooks() -> None:
    assert _load()["guarded_hosts"] == ["claude"]


def test_generated_constant_equals_the_json() -> None:
    assert builder.check() == 0
    table = approval_binding.APPROVAL_MODE_TABLE
    source = _load()
    assert set(table["actions"]) == {row["id"] for row in source["actions"]}
    assert set(table["categories"]) == {
        row["id"] for row in source["blocker_categories"]
    }
    assert (
        table["fallback"] == "manual"
        and table["guarded_hosts"] == source["guarded_hosts"]
    )


def test_removing_an_action_row_fails_naming_it(tmp_path: Path) -> None:
    table = _load()
    table["actions"] = [row for row in table["actions"] if row["id"] != "retire"]
    copy = tmp_path / "approval-modes.json"
    copy.write_text(json.dumps(table), encoding="utf-8")
    ids = [row["id"] for row in json.loads(copy.read_text(encoding="utf-8"))["actions"]]
    missing = sorted(set(approval_page.ACTIONS) - set(ids))
    assert missing == ["retire"]


def test_check_reports_drift_and_apply_repairs_it(tmp_path: Path) -> None:
    target = tmp_path / "approval_binding.py"
    original = approval_binding.__file__
    text = Path(original).read_text(encoding="utf-8").replace("\r\n", "\n")
    target.write_text(
        text.replace(
            "'retire': {'manual': 'ask', 'auto': 'ask'",
            "'retire': {'manual': 'ask', 'auto': 'proceed'",
        ),
        encoding="utf-8",
    )
    assert builder.check(target) == 1
    assert builder.apply(target) == 0
    assert builder.check(target) == 0


def test_a_target_without_markers_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "plain.py"
    target.write_text("x = 1\n", encoding="utf-8")
    assert builder.check(target) == 2


@pytest.mark.parametrize("name", ["actions", "blocker_categories"])
def test_generator_refuses_a_malformed_table(tmp_path: Path, name: str) -> None:
    table = _load()
    table[name] = "not a list"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(table), encoding="utf-8")
    with pytest.raises(builder.TableError):
        builder.constant(bad)
