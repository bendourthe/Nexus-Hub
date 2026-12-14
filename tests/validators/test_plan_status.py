"""The progress table and the next-plan handoff are derived, never hand-written.

The selection rule carries the interesting assertion. "Next plan" means the next
one to WORK ON, not the oldest file with unticked boxes: plans from shipped
cycles keep open checkboxes forever, some predating the convention and some
closed without anyone ticking them. An unfiltered scan proposed v3.0.0 while the
repository sat at v4.11.0, which is archaeology rather than a queue.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/plan_status.py"
_spec = importlib.util.spec_from_file_location("plan_status", SCRIPT)
ps = importlib.util.module_from_spec(_spec)
sys.modules["plan_status"] = ps
_spec.loader.exec_module(ps)

PLAN = """# Plan - Example

**Version**: v9.1.0
**Slug**: example

## Current model map

| Tier | Anthropic | OpenAI |
|---|---|---|
| frontier | `a-frontier` | `o-frontier` |
| strong | `a-strong` | `o-strong` |

**Model map status**: fresh as of 2026-09-13; sources cited below.

## Phase 1: First

**Recommended model tier**: standard
**Recommended effort level**: low

- [x] T001 done
- [x] T002 done

## Phase 2: Second

**Recommended model tier**: frontier
**Recommended effort level**: max

- [x] T003 done
- [ ] T004 open

## Phase 3: Third

**Recommended model tier**: strong
**Recommended effort level**: high

- [ ] T005 open
"""


@pytest.fixture
def plan(tmp_path: Path) -> "ps.Plan":
    target = tmp_path / "v9.1.0-example.md"
    target.write_text(PLAN, encoding="utf-8")
    return ps.Plan(target)


def test_phase_status_is_derived_from_the_checkboxes(plan) -> None:
    table = ps.progress_table(plan)
    assert "| 1. First | complete | 2/2 |" in table
    assert "| 2. Second | in progress | 1/2 |" in table
    assert "| 3. Third | not started | 0/1 |" in table
    assert "1 of 3 phases complete; 3 of 5 tasks." in table


def test_the_recommendation_is_the_hardest_phase_not_the_average(plan) -> None:
    """in-full runs every phase, so the setting must carry the worst one."""
    tier, effort = plan.hardest()
    assert (tier, effort) == ("frontier", "max"), (
        "the plan contains standard/low, frontier/max and strong/high; a single "
        "recommendation for a full run must be the maximum of each"
    )


def test_the_handoff_names_the_command_and_one_setting(plan) -> None:
    text = ps.handoff(plan)
    assert "/implement v9.1.0 in-full" in text
    assert "frontier tier at max effort" in text
    assert "| Anthropic | `a-frontier` | max |" in text
    assert "| OpenAI | `o-frontier` | max |" in text


def test_a_plan_without_a_model_map_offers_no_invented_id(tmp_path: Path) -> None:
    """A confidently wrong model id is worse than none."""
    stripped = PLAN[: PLAN.index("## Current model map")] + PLAN[PLAN.index("## Phase 1"):]
    target = tmp_path / "v9.1.0-nomap.md"
    target.write_text(stripped, encoding="utf-8")
    text = ps.handoff(ps.Plan(target))
    assert "frontier tier at max effort" in text
    assert "no concrete model id" in text
    assert "`a-frontier`" not in text


def _repo(tmp_path: Path, released: str, plans: dict[str, str]) -> Path:
    (tmp_path / ".claude-plugin").mkdir(parents=True)
    (tmp_path / ".claude-plugin/plugin.json").write_text(
        json.dumps({"version": released}), encoding="utf-8"
    )
    for name, body in plans.items():
        directory = tmp_path / "docs/releases/v9/v9.1/plans"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / name).write_text(body, encoding="utf-8")
    return tmp_path


def test_a_shipped_cycle_is_not_proposed_as_next(tmp_path: Path) -> None:
    """The defect the first version had: it offered v3.0.0 at v4.11.0."""
    old = PLAN.replace("**Version**: v9.1.0", "**Version**: v1.0.0")
    root = _repo(tmp_path, "9.1.0", {"v1.0.0-ancient.md": old})
    assert ps.next_plan(root) is None, (
        "a plan below the released version has open boxes because nobody ticked "
        "them, not because it is queued"
    )


def test_the_lowest_queued_version_at_or_above_the_release_wins(tmp_path: Path) -> None:
    later = PLAN.replace("**Version**: v9.1.0", "**Version**: v9.3.0")
    root = _repo(
        tmp_path, "9.1.0",
        {"v9.1.0-example.md": PLAN, "v9.3.0-later.md": later},
    )
    chosen = ps.next_plan(root)
    assert chosen is not None and chosen.version == "v9.1.0"


def test_a_clear_queue_says_so_rather_than_guessing(tmp_path: Path) -> None:
    done = PLAN.replace("- [ ] T004 open", "- [x] T004 done").replace(
        "- [ ] T005 open", "- [x] T005 done"
    )
    root = _repo(tmp_path, "9.1.0", {"v9.1.0-done.md": done})
    assert ps.next_plan(root) is None
    assert ps.main(["--next", "--root", str(root)]) == ps.EXIT_NO_PLAN


def test_a_missing_plan_file_is_an_error_not_an_empty_table(tmp_path: Path) -> None:
    assert ps.main(["--plan", str(tmp_path / "nope.md")]) == ps.EXIT_UNREADABLE


def test_the_real_repository_parses(tmp_path: Path) -> None:
    """The script must work on this repository's actual plans, not only fixtures."""
    plans = ps.find_plans(ROOT)
    assert plans, "no plans found; the glob no longer matches this repository"
    parsed = [ps.Plan(p) for p in plans[:20]]
    assert any(p.phases for p in parsed), "no plan yielded phases"


CHECK_PLAN = """# Plan - Check

**Version**: v9.1.0

## Phase 1: One

**Recommended model tier**: strong
**Recommended effort level**: high
{field}
- [ ] T001 open in scripts/x.py
"""


def _write_check_plan(tmp_path: Path, field: str) -> Path:
    path = tmp_path / "check-plan.md"
    path.write_text(CHECK_PLAN.format(field=field), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("field", "code", "err"),
    (
        ("", 0, ""),
        ("**Recommended verification effort**: high", 0, ""),
        ("**Recommended verification effort**: max", 0, ""),
        (
            "**Recommended verification effort**: medium",
            3,
            "phase 1: verification effort medium below effort high\n",
        ),
        (
            "**Recommended verification effort**: xhigh",
            3,
            "phase 1: invalid verification effort xhigh\n",
        ),
    ),
)
def test_check_reports_each_verification_effort_violation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], field: str, code: int, err: str
) -> None:
    assert ps.main(["--check", str(_write_check_plan(tmp_path, field))]) == code
    assert capsys.readouterr().err == err
    assert ps.EXIT_CONTRACT == 3


def test_check_skips_the_comparison_for_a_legacy_phase(tmp_path: Path) -> None:
    legacy = CHECK_PLAN.replace("**Recommended effort level**: high\n", "")
    path = tmp_path / "legacy.md"
    path.write_text(legacy.format(field="**Recommended verification effort**: low"), encoding="utf-8")
    assert ps.contract_violations(ps.Plan(path)) == []
    path.write_text(legacy.format(field="**Recommended verification effort**: ultra"), encoding="utf-8")
    assert ps.contract_violations(ps.Plan(path)) == ["phase 1: invalid verification effort ultra"]


@pytest.mark.parametrize("other", (["--digest"], ["--next"], ["--plan", "PLAN"]))
def test_check_is_its_own_mode(tmp_path: Path, other: list[str]) -> None:
    path = _write_check_plan(tmp_path, "**Recommended verification effort**: medium")
    extra = [str(path) if arg == "PLAN" else arg for arg in other]
    with pytest.raises(SystemExit) as exit_info:
        ps.main(["--check", str(path), *extra])
    assert exit_info.value.code == 2


def test_check_on_a_missing_plan_is_unreadable(tmp_path: Path) -> None:
    assert ps.main(["--check", str(tmp_path / "nope.md")]) == ps.EXIT_UNREADABLE


def test_the_field_changes_neither_the_table_nor_the_hardest_effort(tmp_path: Path) -> None:
    without = ps.Plan(_write_check_plan(tmp_path, ""))
    with_field = ps.Plan(_write_check_plan(tmp_path, "**Recommended verification effort**: max"))
    assert ps.progress_table(with_field) == ps.progress_table(without)
    assert with_field.hardest() == without.hardest() == ("strong", "high")


def test_check_passes_on_every_repository_plan() -> None:
    # Tracked plans only: a filesystem glob walks archived evidence trees whose paths
    # exceed the Windows MAX_PATH limit and fail under some interpreters.
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z", "--", "docs"],
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8").split("\0")
    plan_re = re.compile(r"docs/(?:[^/]+/)*plans/[^/]+\.md")
    plans = sorted(ROOT / p for p in listed if plan_re.fullmatch(p))
    assert plans
    assert [v for p in plans for v in ps.contract_violations(ps.Plan(p))] == []


FLAT = """# Plan - Flat

**Version**: v9.2.0

## Task List

- [x] T001 First
- [ ] T002 Second
- [ ] T003 Third

## Phase 1: Build

Work described here; the tasks live in the list above.

## Phase 2: Ship

Release.
"""


def test_a_flat_task_list_before_the_phases_is_counted(tmp_path: Path) -> None:
    """v4.15.10 lists its 39 tasks in one section and reported 0 of 0."""
    path = tmp_path / "v9.2.0-flat.md"
    path.write_text(FLAT, encoding="utf-8")
    plan = ps.Plan(path)
    assert (plan.total_tasks, plan.open_tasks) == (3, 2)
    table = ps.progress_table(plan)
    assert "| Task list (not grouped by phase) | - | 1/3 |" in table
    assert table.endswith("**0 of 2 phases complete; 1 of 3 tasks.**")
