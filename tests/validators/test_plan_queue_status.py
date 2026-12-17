"""Status vocabulary and CONTRADICTION tests for the plan-queue enumerator (v4.16.2 Phase 4).

A declared status is a self-asserted string, so the enumerator validates its
leading word against a closed vocabulary and reports a CONTRADICTION when it
disagrees with the task counts. Neither signal may decide queue membership.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import enumerate_plan_queue as epq


def make_plan(
    root: Path,
    version: str,
    *,
    status: str | None,
    open_tasks: int = 0,
    done_tasks: int = 0,
) -> None:
    major, minor, _ = version.lstrip("v").split(".")
    plans = root / "docs" / "releases" / f"v{major}" / f"v{major}.{minor}" / "plans"
    plans.mkdir(parents=True, exist_ok=True)
    lines = ["# Plan", ""]
    if status is not None:
        lines += [f"**Status**: {status}", ""]
    for i in range(open_tasks):
        lines.append(f"- [ ] T{i + 1:03d} Open task scripts/a.py")
    for i in range(done_tasks):
        lines.append(f"- [x] T{open_tasks + i + 1:03d} Done task scripts/a.py")
    (plans / f"{version}-example.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def only(root: Path) -> epq.Plan:
    (plan,) = epq.enumerate_plans(root)
    return plan


def test_no_status_line_keeps_the_existing_note_and_no_error(tmp_path: Path) -> None:
    make_plan(tmp_path, "v9.1.0", status=None, open_tasks=2)
    plan = only(tmp_path)
    assert plan.status == epq.UNKNOWN_STATUS
    assert plan.note == "no Status line; membership is undeclared"
    assert plan.error is None and plan.warning is None and plan.contradiction is None
    assert epq.main(["--root", str(tmp_path)]) == 0


def test_unrecognized_value_warns_and_is_not_coerced(tmp_path: Path) -> None:
    make_plan(
        tmp_path,
        "v9.1.0",
        status="in progress, 3 of 4 tasks",
        open_tasks=1,
        done_tasks=3,
    )
    plan = only(tmp_path)
    assert plan.status == "in progress, 3 of 4 tasks"  # verbatim
    assert plan.warning and "unrecognized status value" in plan.warning
    assert epq.declared_status(plan.status) is None
    assert (
        plan.contradiction is None
    )  # an unrecognized value is never guessed into a signal


@pytest.mark.parametrize(
    "value", ["queued", "in-progress", "complete", "superseded", "shipped", "blocked"]
)
def test_vocabulary_members_are_recognized(value: str) -> None:
    assert epq.declared_status(value) == value
    assert epq.declared_status(f"`{value}`") == value
    assert epq.declared_status(f"{value.upper()} - confirmed") == value


@pytest.mark.parametrize(
    "value", ["done", "draft", "planned", "Authored 2026-09-11", "", "queuedish"]
)
def test_values_outside_the_vocabulary_are_not_accepted(value: str) -> None:
    # Negative control: a status outside the closed set must not be accepted silently.
    assert epq.declared_status(value) is None


def test_complete_with_open_tasks_is_a_contradiction_reporting_both(
    tmp_path: Path,
) -> None:
    make_plan(tmp_path, "v9.1.0", status="complete", open_tasks=3, done_tasks=2)
    plan = only(tmp_path)
    assert (
        plan.contradiction
        and "complete" in plan.contradiction
        and "3" in plan.contradiction
    )
    assert plan.status == "complete"  # the declared side is kept, never overwritten
    assert (plan.open_tasks, plan.done_tasks) == (3, 2)  # the observed side is kept too


def test_queued_with_every_task_checked_is_a_contradiction(tmp_path: Path) -> None:
    make_plan(tmp_path, "v9.1.0", status="queued", open_tasks=0, done_tasks=5)
    assert "all 5" in (only(tmp_path).contradiction or "")


def test_consistent_statuses_raise_no_contradiction(tmp_path: Path) -> None:
    make_plan(tmp_path, "v9.1.0", status="queued", open_tasks=4)
    make_plan(tmp_path, "v9.1.1", status="complete", done_tasks=4)
    make_plan(tmp_path, "v9.1.2", status="in-progress", open_tasks=2, done_tasks=2)
    assert [p.contradiction for p in epq.enumerate_plans(tmp_path)] == [
        None,
        None,
        None,
    ]


def test_contradiction_is_shown_in_table_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    make_plan(tmp_path, "v9.1.0", status="complete", open_tasks=1, done_tasks=1)
    assert epq.main(["--root", str(tmp_path)]) == 0
    assert "CONTRADICTION" in capsys.readouterr().out
    epq.main(["--root", str(tmp_path), "--json"])
    assert json.loads(capsys.readouterr().out)["plans"][0]["contradiction"]


def test_contradiction_does_not_change_the_ordering(tmp_path: Path) -> None:
    make_plan(tmp_path, "v9.1.0", status="complete", open_tasks=2, done_tasks=1)
    make_plan(tmp_path, "v9.10.0", status="queued", open_tasks=1)
    make_plan(tmp_path, "v9.2.0", status="queued", open_tasks=1)
    assert [p.version for p in epq.enumerate_plans(tmp_path)] == [
        "v9.1.0",
        "v9.2.0",
        "v9.10.0",
    ]  # numeric, not lexical


def test_changed_code_never_derives_membership_from_counts() -> None:
    source = (REPO_ROOT / "scripts" / "enumerate_plan_queue.py").read_text(
        encoding="utf-8"
    )
    # Negative control: no function may return or assign a membership value from counts.
    assert not re.search(r"\b(is_queued|queued_plans|membership)\s*=", source)
    assert "never a ranking input and never a membership fallback" in source


def test_agents_md_rule_states_the_author_test_and_no_base_template_named_it() -> None:
    agents = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "#### Cross-harness authoring" in agents
    assert (
        "Author test: would this still be correct on a model without that problem?"
        in agents
    )
    guide = (
        REPO_ROOT / "guides" / "reference" / "CROSS_HARNESS_AUTHORING.md"
    ).read_text(encoding="utf-8")
    assert "50.5 percent to 18.1 percent" in guide
    for template in (REPO_ROOT / "templates" / "ai-instructions").glob("*.md"):
        assert "Cross-harness authoring" not in template.read_text(encoding="utf-8"), (
            template.name
        )


def test_plan_queue_assessment_keeps_its_count_prohibition() -> None:
    text = (
        REPO_ROOT
        / "catalog"
        / "skills"
        / "workflow"
        / "plan-queue-assessment"
        / "SKILL.md"
    ).read_text(encoding="utf-8")
    assert "Do not infer membership from counts." in text
    assert "CONTRADICTION" in text and "never decides membership" in text
