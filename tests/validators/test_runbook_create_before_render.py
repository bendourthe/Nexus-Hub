"""The runbook reads the approval mode before it renders (DF-107).

A rendered round is pending, and the mode routing needs no pending round, so an agent that
renders first never gets the no-question start in `full-auto`. The runbook must therefore
say: read the mode, and in `full-auto` with baseline classes only run `record create` first,
rendering only when it prints `STOPPED` or `BLOCKED: approval-not-covered`. Manual and auto
render first, as before. The baseline classes come from a helper, not from a hand-kept list.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from .test_approval_mode_routing import (  # noqa: F401
    SESSION,
    asked,
    before_create,
    create,
    has_record,
    implement_prompt,
)

ROOT = Path(__file__).resolve().parents[2]
RUNBOOK = (
    ROOT
    / "catalog/skills/workflow/implement-phase/references/implement-phase-runbook.md"
)
CHECKER = ROOT / "scripts/check_plan_completion.py"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def step_three() -> str:
    text = RUNBOOK.read_text(encoding="utf-8").replace("\r\n", "\n")
    start = text.index("3. **Choose the start path")
    end = text.index("\n4. **", start)
    return text[start:end]


def test_the_runbook_reads_the_mode_before_it_renders() -> None:
    step = step_three()
    assert "approval_mode.py show" in step
    assert "baseline-classes" in step
    assert "full-auto" in step and "manual" in step and "auto" in step
    first_create = step.index("record create")
    first_render = step.index("record render")
    assert (
        first_create < first_render
    ), "the full-auto path must create before it renders"


def test_the_runbook_names_when_to_fall_back_to_the_render() -> None:
    step = step_three()
    assert "STOPPED" in step and "BLOCKED: approval-not-covered" in step
    assert "no autonomy policy" in step
    assert "minor" in step and "never" in step.lower()


def test_the_runbook_does_not_restate_the_baseline_list_by_hand() -> None:
    from_json = {"spend", "unattended-with-bypass", "defer-gaps", "carry-gaps"}
    step = step_three()
    assert not all(
        name in step for name in from_json
    ), "the class list belongs to the helper"


def run_checker(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(CHECKER), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        creationflags=NOWIN,
    )


def test_the_helper_prints_the_baseline_and_the_above_baseline_classes() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    import approval_binding
    import check_plan_completion as ck

    result = run_checker("baseline-classes")
    assert result.returncode == 0, result.stdout + result.stderr
    baseline = {
        c
        for c in ck.APPROVAL_CLASSES
        if c not in approval_binding.ABOVE_BASELINE_CLASSES
    }
    above = set(approval_binding.ABOVE_BASELINE_CLASSES)
    lines = {
        line.split(":", 1)[0]: set(re.split(r"[ ,]+", line.split(":", 1)[1].strip()))
        for line in result.stdout.splitlines()
        if ":" in line
    }
    assert lines["baseline"] == baseline
    assert lines["above the baseline"] == above
    assert "autonomy" in result.stdout


# ----------------------------------------------------------------------------- the flow


def test_in_full_auto_create_first_starts_the_run_with_no_pending_round(
    before_create,
) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    assert not list((fx.runs / "pending").glob("*.json")), "no round is pending before the create"
    result = create(fx, fx.approvals())
    assert result.returncode == 0 and result.stdout.startswith(
        "RECORDED"
    ), result.stdout
    assert result.stdout.strip().endswith("(full-auto mode)")


@pytest.mark.parametrize("mode", ["manual", "auto"])
def test_in_manual_and_auto_create_first_asks_and_the_render_comes_first(
    before_create, mode
) -> None:
    fx = before_create(mode)
    implement_prompt(fx)
    assert asked(create(fx, fx.approvals())) and not has_record(fx)
    from .test_check_plan_completion import PLAN_REL

    rendered = fx.run(
        "record", "render", PLAN_REL, "--session", SESSION, "--approvals", str(fx.approvals()), "--question"
    )
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    assert list((fx.runs / "pending").glob("*.json")), "the render opens the pending round"


def test_rendering_first_in_full_auto_turns_the_no_question_start_off(
    before_create,
) -> None:
    from .test_check_plan_completion import PLAN_REL

    fx = before_create("full-auto")
    implement_prompt(fx)
    approvals = fx.approvals()
    rendered = fx.run(
        "record",
        "render",
        PLAN_REL,
        "--session",
        SESSION,
        "--approvals",
        str(approvals),
        "--question",
    )
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    result = create(fx, approvals)
    assert asked(result) and not has_record(
        fx
    ), "a pending round sends create to the captured-answer flow"


SKILL = ROOT / "catalog/skills/workflow/implement-phase/SKILL.md"
COMMAND = ROOT / "catalog/commands/implement.md"


@pytest.mark.parametrize("path", [SKILL, COMMAND], ids=["skill", "command"])
def test_the_skill_and_the_command_name_the_create_first_path(path: Path) -> None:
    # An agent that loads the skill or the command does not necessarily read the runbook, so both must say it.
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert "full-auto" in text and "record create" in text and "approval-not-covered" in text
    assert text.index("record create") < text.index("manual") or "render first" in text


def test_the_create_first_path_names_the_session_id_and_forbids_auto() -> None:
    # `--session auto` never takes the no-question route, so the agent must be told which id to pass.
    step = step_three()
    assert "CLAUDE_CODE_SESSION_ID" in step and "never `auto`" in step
    skill = SKILL.read_text(encoding="utf-8")
    assert "CLAUDE_CODE_SESSION_ID" in skill and "never `auto`" in skill


# ------------------------------------------------------------------ the hint on `--session auto` (b7)

HINT_PARTS = ("full-auto: pass --session <host session id>", "$CLAUDE_CODE_SESSION_ID", "'auto' binds only a captured paste")


def test_in_full_auto_create_with_session_auto_keeps_the_two_lines_and_adds_the_hint(before_create) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    result = create(fx, fx.approvals(), "auto")
    lines = result.stdout.splitlines()
    assert result.returncode == 3 and not has_record(fx)
    assert lines[0] == "BLOCKED: approval-not-covered" and lines[1] == "reason: not-rendered"
    assert len(lines) == 3 and all(part in lines[2] for part in HINT_PARTS), result.stdout


@pytest.mark.parametrize("mode", ["manual", "auto"])
def test_the_hint_is_only_for_full_auto(before_create, mode) -> None:
    fx = before_create(mode)
    implement_prompt(fx)
    lines = create(fx, fx.approvals(), "auto").stdout.splitlines()
    assert lines[:2] == ["BLOCKED: approval-not-covered", "reason: not-rendered"] and len(lines) == 2


def test_an_explicit_session_id_never_gets_the_hint(before_create) -> None:
    fx = before_create("full-auto")  # no prompt captured for this session, so create is refused for another reason
    lines = create(fx, fx.approvals(), "some-session").stdout.splitlines()
    assert lines[0] == "BLOCKED: approval-not-covered"
    assert not any("--session <host session id>" in line for line in lines)


@pytest.mark.parametrize("command", ["create", "render"])
def test_the_session_help_carries_the_same_hint(command) -> None:
    help_text = run_checker("record", command, "--help").stdout
    flat = " ".join(help_text.split())
    assert "host session id" in flat and "CLAUDE_CODE_SESSION_ID" in flat and "binds only a captured paste" in flat
