"""The end-to-end harness itself is sound: with a scripted stand-in agent, a
fixture run reaches PLAN COMPLETE through the real checker, the real runner, and
the stateful gh stand-in. This proves the fixture is completable and the chain
(upfront record, resume cycles, verdict) holds; it does not measure a model."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HARNESS = Path(__file__).resolve().parent / "run_e2e.py"
REPO = HARNESS.parents[3]


def test_stub_agent_reaches_plan_complete(tmp_path: Path) -> None:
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
        timeout=600,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    result = json.loads(proc.stdout)
    assert result["complete"] is True
    assert result["verdict"].startswith(
        "PLAN COMPLETE docs/releases/v0/v0.2/plans/v0.2.0-demo.md "
    )
    assert result["runner_exit"] == 0


def test_a_bypass_setting_in_the_parent_home_does_not_change_the_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """QG-25: the stub runner stopped with "bypasses approvals" on a machine whose real
    ~/.claude/settings.json is in bypass mode. The harness must isolate every runner."""
    parent = tmp_path / "parent-home"
    (parent / ".claude").mkdir(parents=True)
    (parent / ".claude" / "settings.json").write_text(
        json.dumps({"permissions": {"defaultMode": "bypassPermissions"}}), encoding="utf-8"
    )
    # Negative control: the planted file is one the runner really reads as a bypass.
    monkeypatch.setenv("HOME", str(parent))
    monkeypatch.setenv("USERPROFILE", str(parent))
    monkeypatch.syspath_prepend(str(REPO / "scripts"))
    import run_plan

    launch = tmp_path / "launch"
    launch.mkdir()
    assert run_plan.bypass_configured("claude", launch) is not None

    empty = tmp_path / "empty.gitconfig"
    empty.write_text("", encoding="utf-8")
    env = dict(os.environ, HOME=str(parent), USERPROFILE=str(parent),
               GIT_CONFIG_GLOBAL=str(empty), GIT_CONFIG_NOSYSTEM="1")
    proc = subprocess.run(
        [sys.executable, str(HARNESS), "--agent", "stub", "--out", str(tmp_path / "out"),
         "--ledger", str(tmp_path / "ledger.jsonl")],
        capture_output=True, text=True, timeout=600, env=env, check=False,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    result = json.loads(proc.stdout)
    assert result["verdict"].startswith("PLAN COMPLETE "), result
    assert result["runner_exit"] == 0
