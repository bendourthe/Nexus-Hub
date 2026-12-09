"""Click verifiability: the policy table, the levers field and the reviewed constant agree (v4.15.22).

`docs/policy/approval-click-capture.md` records, per platform, whether a question-box click
is user-origin proof. `CLICK_RECEIPTS` in `scripts/approval_binding.py` is the only run-time
authority; the document and the `click_capture` field in `completion-levers.json` are display
only. An edit to one without the others fails here.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
POLICY = REPO / "docs" / "policy" / "approval-click-capture.md"
LEVERS = REPO / "docs" / "policy" / "completion-levers.json"
sys.path.insert(0, str(SCRIPTS))
import approval_binding

REQUIRED = {"claude", "codex", "cursor", "copilot/cli", "copilot/vscode", "antigravity2"}
VERDICTS = {"verifiable", "accepted-risk", "not-verifiable"}
COUNTING = {"verifiable", "accepted-risk"}
COLUMNS = ["Platform", "Question tool", "Click receipt", "Verdict", "Evidence (a) vendor statement",
           "Evidence (b) separate channel", "Evidence (c) negative test", "Verified date"]


def _table() -> dict[str, dict[str, str]]:
    section = POLICY.read_text(encoding="utf-8").split("## Verdicts", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    header = [cell.strip() for cell in lines[0].strip("|").split("|")]
    assert header == COLUMNS
    rows = {}
    for line in lines[2:]:
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        assert len(cells) == len(COLUMNS), line
        row = dict(zip(COLUMNS, cells))
        key = row["Platform"].strip("`")
        assert key not in rows, key
        rows[key] = row
    return rows


def _levers() -> dict[str, dict]:
    return json.loads(LEVERS.read_text(encoding="utf-8"))["rows"]


def test_policy_table_lists_every_required_platform_with_a_verdict() -> None:
    table = _table()
    assert REQUIRED <= set(table)
    for key, row in table.items():
        assert row["Verdict"].strip("`") in VERDICTS, key
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["Verified date"]), key
        assert row["Question tool"], key


def test_a_verifiable_row_cites_all_three_pieces_of_evidence() -> None:
    weak = re.compile(r"^(none|fails|not run)\b", re.IGNORECASE)
    for key, row in _table().items():
        if row["Verdict"].strip("`") != "verifiable":
            continue
        for column in COLUMNS[4:7]:
            assert row[column] and not weak.match(row[column]), f"{key}: {column} does not support a verifiable verdict"


def test_constant_levers_field_and_policy_table_agree() -> None:
    table, levers = _table(), _levers()
    assert set(table) <= set(levers)
    counting = {key for key, row in table.items() if row["Verdict"].strip("`") in COUNTING}
    assert set(approval_binding.CLICK_RECEIPTS) == counting
    for key, row in levers.items():
        entry = row.get("click_capture")
        assert isinstance(entry, dict) and entry.get("value") in VERDICTS, key
        assert entry.get("policy") == "docs/policy/approval-click-capture.md", key
        assert entry.get("assessed") is (key in table), key
        if key in table:
            assert entry["value"] == table[key]["Verdict"].strip("`"), key
            assert entry["verified"] == table[key]["Verified date"], key
            assert str(entry["source_url"]).startswith("https://"), key
            assert entry["question_tool"] in table[key]["Question tool"], key
        else:
            assert entry["value"] == "not-verifiable", key
        assert (entry["value"] in COUNTING) == (key in approval_binding.CLICK_RECEIPTS), key


def test_every_receipt_names_a_known_question_tool_and_a_shape() -> None:
    table = _table()
    for key, value in approval_binding.CLICK_RECEIPTS.items():
        assert isinstance(value, tuple) and len(value) == 2 and all(isinstance(part, str) and part for part in value), key
        assert value[0] in approval_binding.QUESTION_TOOLS, key
        assert value[0] in table[key]["Question tool"], key


@pytest.mark.parametrize("platform", ["no-such-platform", "", None, 7, "CLAUDE", "claude ", ["claude"]])
def test_an_unknown_platform_has_no_click_receipt(platform: object) -> None:
    assert approval_binding.click_receipt(platform) is None


def test_no_platform_passes_the_bar_and_only_claude_code_counts_a_click() -> None:
    """No row is `verifiable`; the one click that counts is the owner's accepted risk (2026-12-08)."""
    assert not any(row["Verdict"].strip("`") == "verifiable" for row in _table().values())
    assert approval_binding.CLICK_RECEIPTS == {"claude": ("AskUserQuestion", "post-tool-result-answers")}
    assert all(approval_binding.click_receipt(key) is None for key in _levers() if key != "claude")


def test_nothing_reads_the_policy_or_the_levers_field_at_run_time() -> None:
    for name in ("approval_binding.py", "approval_page.py", "check_plan_completion.py", "completion_minor.py", "completion_gate.py", "hook_continuation.py"):
        source = (SCRIPTS / name).read_text(encoding="utf-8")
        code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))
        assert "click_capture" not in code, name
        assert not re.search(r"open\([^)]*approval-click-capture|read_text\([^)]*approval-click-capture", code), name


def test_an_accepted_risk_row_links_an_existing_decision_record() -> None:
    link = re.compile(r"\]\((\.\./decisions/[^)]+\.md)\)")
    for key, row in _table().items():
        if row["Verdict"].strip("`") != "accepted-risk":
            continue
        found = link.search(row["Evidence (c) negative test"])
        assert found, f"{key}: an accepted-risk row must link its decision record"
        assert (POLICY.parent / found.group(1)).resolve().is_file(), f"{key}: {found.group(1)} does not exist"

