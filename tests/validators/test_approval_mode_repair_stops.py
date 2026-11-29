"""The repair actions that can never prove a `proceed` follow the mode's stop rows.

`permit-member-execution-paths`, `permit-member-paths`, `reconcile-member-checkpoint`,
`defer-t027-unmeasured`, `supplement-v415-authority`, `amend-plan` and
`resolve-legacy-blocker` either ask in `auto` and stop in `full-auto` by their own row, or
depend on a condition the checker cannot prove (the approved write paths, the approved
plan's literal actions). Each is `ask` (the captured-answer flow, unchanged) in `manual` and
`auto`, and `stop` (three plain lines, nothing written) in `full-auto`.
"""

from __future__ import annotations

import json

import pytest

from .test_check_plan_completion import PLAN_REL, SESSION as PLAN_SESSION, _build
from .test_m5_manifest_permission import (  # noqa: F401
    MINOR,
    SESSION,
    VERSION,
    _cli,
    ck,
    cm,
    permit_case,
    v415_outputs_case,
)
from .test_plan_amendment import NEW_TASK, SECTION
from .test_legacy_blocker_resolution import EVIDENCE, SAVED

import approval_mode as am  # noqa: E402

ALL_MODES = ["manual", "auto", "full-auto"]
MINOR_ACTIONS = [
    "permit-member-execution-paths",
    "permit-member-paths",
    "reconcile-member-checkpoint",
    "defer-t027-unmeasured",
]


@pytest.fixture
def sealed_mode(request, tmp_path, monkeypatch):
    mode = getattr(request, "param", "auto")
    monkeypatch.setenv("NEXUS_HUB_HOME", str(tmp_path / "hub"))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.delenv("NEXUS_RUNNER_LAUNCH", raising=False)
    env = {
        "NEXUS_HUB_HOME": str(tmp_path / "hub"),
        "NEXUS_HUB_RUNS_DIR": str(tmp_path / "runs"),
    }
    am.write(mode, am.Proof("presence"), env)
    return mode, env


def stopped(code: int, text: str, action: str) -> bool:
    return code == 3 and text.startswith(f"STOPPED: action ({action})")


def minor_invocation(fx, action: str, session: str = SESSION) -> list[str]:
    base = [
        "--minor",
        MINOR,
        "--session",
        session,
        "--repo",
        str(fx.work),
        "--member",
        VERSION,
    ]
    data = fx.tmp / "payload.json"
    data.write_text('{"write_paths": ["src/owned.txt"]}', encoding="utf-8")
    extra = {
        "permit-member-execution-paths": ["--execution", str(data)],
        "permit-member-paths": ["--paths", str(data)],
        "reconcile-member-checkpoint": ["--head", "0" * 40, "--scope", str(data)],
        "defer-t027-unmeasured": ["--gap", "DF-1"],
    }[action]
    return ["record", action, *base, *extra]


def run_minor(fx, capsys, action: str, *more: str, session: str = SESSION):
    code, out, err = _cli(capsys, *minor_invocation(fx, action, session), *more)
    return code, out + err


@pytest.mark.parametrize("sealed_mode", ALL_MODES, indirect=True)
@pytest.mark.parametrize("action", MINOR_ACTIONS)
def test_minor_repair_actions_stop_only_in_full_auto(
    sealed_mode, permit_case, capsys, action
) -> None:
    mode, _env = sealed_mode
    fx = permit_case[0]
    before = fx.record()
    code, text = run_minor(fx, capsys, action)
    assert stopped(code, text, action) == (mode == "full-auto"), (mode, action, text)
    if mode == "full-auto":
        assert len(text.strip().splitlines()) == 3
    assert fx.record() == before


@pytest.mark.parametrize("sealed_mode", ["full-auto"], indirect=True)
@pytest.mark.parametrize("action", MINOR_ACTIONS)
def test_a_damaged_mode_file_text_and_an_auto_session_never_stop(
    sealed_mode, permit_case, capsys, action
) -> None:
    _mode, env = sealed_mode
    fx = permit_case[0]
    before = fx.record()
    code, text = run_minor(fx, capsys, action, "--text", "an answer")
    assert not stopped(code, text, action)
    code, text = run_minor(fx, capsys, action, session="auto")
    assert not stopped(code, text, action)
    am.mode_path(env).write_text("{", encoding="utf-8")
    code, text = run_minor(fx, capsys, action)
    assert not stopped(code, text, action)
    assert fx.record() == before


@pytest.mark.parametrize("sealed_mode", ALL_MODES, indirect=True)
@pytest.mark.parametrize("v415_outputs_case", ["v4.15.0"], indirect=True)
def test_supplement_v415_authority_stops_only_in_full_auto(
    sealed_mode, v415_outputs_case, capsys
) -> None:
    mode, _env = sealed_mode
    fx, _worker, _base, _version, path = v415_outputs_case
    payload = fx.tmp / "authority.json"
    payload.write_text("{}", encoding="utf-8")
    before = path.read_bytes()
    try:
        code, out, err = _cli(
            capsys, "record", "supplement-v415-authority", "--minor", "v4.15", "--session", SESSION,
            "--repo", str(fx.work), "--authority", str(payload))
    except cm.MinorMalformed:
        # The captured-answer flow went on to read the payload, so nothing stopped it.
        assert mode != "full-auto"
        code, out, err = 1, "", ""
    assert stopped(code, out + err, "supplement-v415-authority") == (mode == "full-auto"), (mode, out + err)
    assert path.read_bytes() == before


# ---------------------------------------------------------------------------------- plan scope


@pytest.fixture
def plan_run(sealed_mode, tmp_path):
    return _build(tmp_path)


def plan_amend(fx):
    plan = fx.work / PLAN_REL
    fx.write(
        PLAN_REL,
        plan.read_text(encoding="utf-8").rstrip("\n")
        + "\n"
        + SECTION
        + "\n"
        + NEW_TASK,
    )
    return fx.run("record", "amend-plan", PLAN_REL, "--session", PLAN_SESSION)


def plan_legacy(fx):
    fx.write(EVIDENCE, '{"identity": "verified"}\n')
    blocked = fx.run(
        "record",
        "block",
        PLAN_REL,
        "--session",
        PLAN_SESSION,
        "--category",
        "platform-unavailable",
        "--evidence",
        SAVED,
    )
    assert blocked.returncode == 3, blocked.stdout + blocked.stderr
    return fx.run(
        "record",
        "resolve-legacy-blocker",
        PLAN_REL,
        "--session",
        PLAN_SESSION,
        "--blocker",
        "0",
        "--evidence",
        EVIDENCE,
    )


@pytest.mark.parametrize("sealed_mode", ALL_MODES, indirect=True)
@pytest.mark.parametrize(
    "action,drive",
    [("amend-plan", plan_amend), ("resolve-legacy-blocker", plan_legacy)],
)
def test_plan_repair_actions_stop_only_in_full_auto(
    sealed_mode, plan_run, action, drive
) -> None:
    mode, _env = sealed_mode
    result = drive(plan_run)
    text = result.stdout + result.stderr
    assert stopped(result.returncode, text, action) == (mode == "full-auto"), (
        mode,
        action,
        text,
    )
    if mode == "full-auto":
        assert len(result.stdout.strip().splitlines()) == 3


@pytest.mark.parametrize("sealed_mode", ["full-auto"], indirect=True)
def test_a_damaged_mode_file_keeps_the_plan_repair_captured_flow(
    sealed_mode, plan_run
) -> None:
    _mode, env = sealed_mode
    am.mode_path(env).write_text("{", encoding="utf-8")
    result = plan_amend(plan_run)
    assert not stopped(result.returncode, result.stdout + result.stderr, "amend-plan")
    assert json.loads(plan_run.record_path().read_text(encoding="utf-8"))["plan_sha256"]
