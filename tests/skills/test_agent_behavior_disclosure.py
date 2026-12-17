"""Structural and behavioral tests for the agent-behavior disclosure process (v4.16.2 Phase 3)."""

from __future__ import annotations

import importlib.util
import re
from datetime import date
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_GOV = _ROOT / "catalog" / "skills" / "compliance" / "ai-agent-governance"
_REF = (_GOV / "references" / "agent-behavior-disclosure.md").read_text(
    encoding="utf-8"
)
_SKILL = (_GOV / "SKILL.md").read_text(encoding="utf-8")
_REGISTER = _ROOT / "docs" / "disclosures" / "register.md"

_SPEC = importlib.util.spec_from_file_location(
    "audit_register", _GOV / "scripts" / "audit_disclosure_register.py"
)
assert _SPEC and _SPEC.loader
audit = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(audit)

HEADER = "| Id | Date observed | Lane | Status | Resolution |\n|---|---|---|---|---|\n"


def _register(*rows: str) -> str:
    return HEADER + "\n".join(rows) + "\n"


def test_register_exists_with_header_row_and_audits_clean() -> None:
    header, rows = audit.parse_rows(_REGISTER.read_text(encoding="utf-8"))
    assert header == audit.HEADER and rows
    assert audit.audit(_REGISTER.read_text(encoding="utf-8"), date(2026, 12, 16)) == []


def test_each_lane_declares_a_working_day_deadline() -> None:
    for lane, days in audit.LANE_DAYS.items():
        assert re.search(rf"\| `{lane}` \|.*\| {days} working days \|", _REF), lane


def test_expiry_behavior_is_publish_or_record_why() -> None:
    section = _REF.split("## Expiry: publish or record why", 1)[1].split("\n## ", 1)[0]
    assert (
        "`published`" in section
        and "`deferred`" in section
        and "never expires into silence" in section
    )


def test_out_of_scope_names_the_sibling_skills() -> None:
    scope = _REF.split("## Scope", 1)[1].split("\n## ", 1)[0]
    assert "[[known-gaps-tracker]]" in scope and "[[incident-postmortem]]" in scope
    assert (
        "resolves toward disclosure" in scope
    )  # an ordinary bug does not silently absorb a disclosure


def test_description_carries_the_trigger_phrasing() -> None:
    desc = next(line for line in _SKILL.splitlines() if line.startswith("description:"))
    assert "disclose agent behavior" in desc and "report agent misbehavior" in desc


def test_already_distributed_findings_require_a_release_note() -> None:
    assert "already-distributed" in _REF and "release-note entry" in _REF
    # Negative control: a published row that omits its release-note status fails the audit.
    bad = _register("| DISC-1 | 2026-12-01 | ready | published | Report at docs/x.md |")
    assert any("release-note" in p for p in audit.audit(bad, date(2026, 12, 16)))


def test_open_row_past_deadline_fails() -> None:
    # Negative control: expiry into silence is rejected.
    late = _register("| DISC-1 | 2026-11-02 | ready | open | |")
    assert any(
        "past its ready deadline" in p for p in audit.audit(late, date(2026, 12, 16))
    )
    # Positive twin: the same row inside its deadline is accepted.
    assert audit.audit(late, date(2026, 11, 5)) == []


@pytest.mark.parametrize("status", ["deferred", "closed-no-action"])
def test_deferral_without_reason_fails(status: str) -> None:
    row = _register(f"| DISC-1 | 2026-11-02 | minor | {status} | n/a |")
    assert any(
        "without a recorded reason" in p for p in audit.audit(row, date(2026, 12, 16))
    )


def test_unknown_lane_or_status_fails() -> None:
    row = _register(
        "| DISC-1 | 2026-11-02 | slow | investigating | still looking at this |"
    )
    assert any(
        "unknown lane or status" in p for p in audit.audit(row, date(2026, 12, 16))
    )


def test_missing_header_fails() -> None:
    assert audit.audit("| Id | Lane |\n|---|---|\n", date(2026, 12, 16))


def test_working_days_skip_weekends() -> None:
    assert audit.add_working_days(date(2026, 12, 11), 1) == date(
        2026, 12, 14
    )  # Friday -> Monday


def test_unparseable_date_is_reported_not_a_crash() -> None:
    row = _register("| DISC-9 | 2026-13-45 | ready | open | |")
    assert audit.audit(row, date(2026, 12, 16)) == ["DISC-9: unparseable date"]
