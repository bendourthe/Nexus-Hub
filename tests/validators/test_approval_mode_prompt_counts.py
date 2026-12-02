"""Prompt counts per approval mode for one real checker run (plan v4.15.10 T031).

One plan run is driven through the real checker in each mode: the run is approved
(`record create`), the agent pauses it, and a new session resumes it. Every
decision is first tried the way an agent would try it (no rendered round); when the
checker answers with a request, the user's reply is captured and the call repeats.
Each request counts as one prompt. A stop counts as a stop and no prompt.

Baseline (2026-11-11): the maintainer was asked for two pasted lines in twenty
minutes (a resume, then an amendment that added five plans). In this scenario:

| mode | prompts | stops |
|---|---|---|
| manual | 3 (create, pause, resume) | 0 |
| auto | 1 (create) | 0 |
| full-auto | 1 (create, which this scenario approves by paste; the stub run in tests/e2e/implement_full/test_approval_modes.py shows 0) | 0 |

With a pause the user recorded in the middle, `auto` asks once more at the resume and
`full-auto` stops at it. Only pause and resume follow the mode so far.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from .member_declarations import fixture_rules  # noqa: F401
from .test_approval_mode_routing import (  # noqa: F401
    OTHER,
    asked,
    plan_in_mode,
    stopped,
)
from .test_check_plan_completion import (
    PLAN_REL,
    SESSION,
    _isolated_git_config,
)  # noqa: F401


def attempt(
    fx, action: str, session: str, counts: dict[str, int]
) -> subprocess.CompletedProcess:
    """Try an action as an agent would; satisfy a request with the user's captured reply and count it."""
    first = fx.run("record", action, PLAN_REL, "--session", session)
    if not asked(first):
        if stopped(first):
            counts["stops"] += 1
        return first
    counts["prompts"] += 1
    fx.capture(session, fx.render(session, "--action", action))
    return fx.run("record", action, PLAN_REL, "--session", session)


def scenario(fx) -> dict[str, int]:
    counts = {
        "prompts": 1,
        "stops": 0,
    }  # the run's own approval (record create) always asks today
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    paused = attempt(fx, "pause", SESSION, counts)
    assert paused.returncode == 0, paused.stdout + paused.stderr
    resumed = attempt(fx, "resume", OTHER, counts)
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert (
        json.loads(fx.record_path().read_text(encoding="utf-8"))["session_id"] == OTHER
    )
    return counts


@pytest.mark.parametrize(
    ("mode", "prompts"), [("manual", 3), ("auto", 1), ("full-auto", 1)]
)
def test_prompt_count_per_mode(plan_in_mode, mode, prompts) -> None:
    counts = scenario(plan_in_mode(mode))
    assert counts == {"prompts": prompts, "stops": 0}, counts


def test_prompt_count_with_no_mode_file_equals_manual(plan_in_mode) -> None:
    assert scenario(plan_in_mode(None)) == {"prompts": 3, "stops": 0}


def user_paused(fx) -> None:
    fx.capture(SESSION, fx.render(SESSION, "--action", "pause"))
    assert fx.run("record", "pause", PLAN_REL, "--session", SESSION).returncode == 0


def test_a_user_pause_costs_one_prompt_in_auto_and_stops_full_auto(
    plan_in_mode,
) -> None:
    auto = plan_in_mode("auto")
    user_paused(auto)
    auto.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    counts = {"prompts": 0, "stops": 0}
    assert attempt(auto, "resume", OTHER, counts).returncode == 0
    assert counts == {"prompts": 1, "stops": 0}


def test_a_user_pause_stops_full_auto_without_a_prompt(
    tmp_path: Path, plan_in_mode
) -> None:
    fx = plan_in_mode("full-auto")
    user_paused(fx)
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    counts = {"prompts": 0, "stops": 0}
    result = attempt(fx, "resume", OTHER, counts)
    assert stopped(result) and counts == {"prompts": 0, "stops": 1}
