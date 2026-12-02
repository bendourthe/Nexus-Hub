"""The scripted stub agent drives a whole plan run once per approval mode and counts prompts.

Each decision (create the run, pause it, resume it) is first tried the way an agent
would, with no rendered round; a request counts as one prompt. The run must still
reach PLAN COMPLETE through the real checker and runner in every mode, with the
mode sealed in a scratch Nexus-Hub home (never the real one).

Counts (plan v4.15.10 T031): manual asks at every decision (3), auto asks at the
start only (1), full-auto asks nowhere (0). Baseline (2026-11-11): two pasted lines
in twenty minutes. Not covered here: the `STOPPED: limit (repush)` stop for a fourth
re-push, which is not implemented (known gap DF-102).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HARNESS = Path(__file__).resolve().parent / "run_e2e.py"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run_mode(tmp_path: Path, mode: str) -> dict:
    empty = tmp_path / "empty.gitconfig"
    empty.write_text("", encoding="utf-8")
    env = dict(os.environ, GIT_CONFIG_GLOBAL=str(empty), GIT_CONFIG_NOSYSTEM="1")
    proc = subprocess.run(
        [
            sys.executable,
            str(HARNESS),
            "--agent",
            "stub",
            "--out",
            str(tmp_path / "out"),
            "--ledger",
            str(tmp_path / "ledger.jsonl"),
            "--approval-mode",
            mode,
        ],
        capture_output=True,
        text=True,
        timeout=900,
        env=env,
        check=False,
        creationflags=NO_WINDOW,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    return json.loads(proc.stdout)


@pytest.mark.parametrize(
    ("mode", "prompted"),
    [
        ("manual", ["create", "pause", "resume"]),
        ("auto", ["create"]),
        ("full-auto", []),
    ],
)
def test_prompts_per_mode_through_a_whole_run(
    tmp_path: Path, mode: str, prompted: list[str]
) -> None:
    result = run_mode(tmp_path, mode)
    assert result["complete"] is True and result["verdict"].startswith("PLAN COMPLETE")
    assert result["approval_mode"] == mode
    assert result["prompts"]["decisions"] == ["create", "pause", "resume"]
    assert result["prompts"]["prompted"] == prompted
    assert result["prompts"]["count"] == len(prompted)


def test_the_default_run_has_no_mode_scenario(tmp_path: Path) -> None:
    empty = tmp_path / "empty.gitconfig"
    empty.write_text("", encoding="utf-8")
    env = dict(os.environ, GIT_CONFIG_GLOBAL=str(empty), GIT_CONFIG_NOSYSTEM="1")
    proc = subprocess.run(
        [
            sys.executable,
            str(HARNESS),
            "--agent",
            "stub",
            "--out",
            str(tmp_path / "out"),
            "--ledger",
            str(tmp_path / "ledger.jsonl"),
        ],
        capture_output=True,
        text=True,
        timeout=900,
        env=env,
        check=False,
        creationflags=NO_WINDOW,
    )
    result = json.loads(proc.stdout)
    assert result["approval_mode"] is None and result["prompts"]["decisions"] == []
