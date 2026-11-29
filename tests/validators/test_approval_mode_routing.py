"""`record pause` and `record resume` follow the approval mode (plan v4.15.10 T026/T027).

Real checker subprocesses against a created run record (one plan and one minor). For
every outcome of the authority function: ask (the existing captured-answer flow
runs and nothing is written), proceed (a signed `mode-authorized` entry, never a
claimed captured answer) and stop (three plain lines, nothing written). Fail-closed
cases: a missing, hand-edited, replayed or unreadable mode file, a mode weakened or
strengthened after the run started, a runner-launched session, a bundle that mixes
this checker with an older approval_binding.py, and an authority error.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from .member_declarations import fixture_rules  # noqa: F401
from .test_check_plan_completion import (
    PLAN_REL,
    SESSION,
    _build,
    _isolated_git_config,
)  # noqa: F401
from .test_completion_minor_record import (  # noqa: F401
    SESSION as MINOR_SESSION,
    _no_transport_overrides,
    minor,
)

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))
import approval_mode as am  # noqa: E402

NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
OTHER = "session-two"
MODES = ("auto", "full-auto")


def store_env(tmp_path: Path) -> dict[str, str]:
    return {
        "NEXUS_HUB_HOME": str(tmp_path / "hub"),
        "NEXUS_HUB_RUNS_DIR": str(tmp_path / "runs"),
    }


def seal(tmp_path: Path, mode: str) -> None:
    am.write(mode, am.Proof("presence"), store_env(tmp_path))


@pytest.fixture
def plan_in_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Build a run record whose creation saw the given mode (or none) on a Claude Code host."""

    def build(mode: str | None, host: bool = True):
        monkeypatch.setenv("NEXUS_HUB_HOME", str(tmp_path / "hub"))
        monkeypatch.delenv("NEXUS_RUNNER_LAUNCH", raising=False)
        if host:
            monkeypatch.setenv("CLAUDECODE", "1")
        else:
            monkeypatch.delenv("CLAUDECODE", raising=False)
        if mode:
            seal(tmp_path, mode)
        return _build(tmp_path)

    return build


def record_of(fx) -> dict:
    return json.loads(fx.record_path().read_text(encoding="utf-8"))


def asked(result: subprocess.CompletedProcess) -> bool:
    return result.returncode == 3 and result.stdout.startswith(
        "BLOCKED: approval-not-covered"
    )


def stopped(result: subprocess.CompletedProcess) -> bool:
    lines = result.stdout.splitlines()
    return (
        result.returncode == 3
        and len(lines) == 3
        and lines[0].startswith("STOPPED: action (")
    )


def pause(fx, session: str = SESSION, *extra: str) -> subprocess.CompletedProcess:
    return fx.run("record", "pause", PLAN_REL, "--session", session, *extra)


def resume(fx, session: str = OTHER, *extra: str) -> subprocess.CompletedProcess:
    return fx.run("record", "resume", PLAN_REL, "--session", session, *extra)


# --------------------------------------------------------------------------- record create


@pytest.mark.parametrize("mode", [None, "auto", "full-auto"])
def test_create_copies_the_mode_through_the_native_writer(plan_in_mode, mode) -> None:
    approvals = record_of(plan_in_mode(mode))["approvals"]["approval_mode"]
    assert approvals["value"] == (mode or "manual")
    assert approvals["reason"] == ("sealed" if mode else "absent")


# --------------------------------------------------------------------------- pause: ask


def test_pause_in_manual_asks_and_writes_nothing(plan_in_mode) -> None:
    fx = plan_in_mode("manual")
    before = fx.record_path().read_bytes()
    assert asked(pause(fx))
    assert fx.record_path().read_bytes() == before


def test_pause_with_no_mode_file_asks(plan_in_mode) -> None:
    fx = plan_in_mode(None)
    assert asked(pause(fx))


@pytest.mark.parametrize(
    "damage",
    ["delete", "edit-byte", "truncate", "replay-older"],
)
def test_pause_with_a_missing_or_forged_mode_file_asks(
    plan_in_mode, tmp_path, damage
) -> None:
    fx = plan_in_mode("auto")
    path = am.mode_path(store_env(tmp_path))
    if damage == "replay-older":
        older = path.read_bytes()
        seal(tmp_path, "auto")
        path.write_bytes(older)
    elif damage == "delete":
        path.unlink()
    elif damage == "edit-byte":
        path.write_text(
            path.read_text(encoding="utf-8").replace('"auto"', '"full-auto"'),
            encoding="utf-8",
        )
    else:
        path.write_text("{", encoding="utf-8")
    before = fx.record_path().read_bytes()
    assert asked(pause(fx))
    assert fx.record_path().read_bytes() == before


def test_pause_asks_when_the_mode_was_weakened_after_the_run_started(
    plan_in_mode, tmp_path
) -> None:
    fx = plan_in_mode(None)  # the record was created in manual
    seal(tmp_path, "full-auto")
    assert asked(pause(fx))


def test_pause_asks_when_the_mode_was_strengthened_after_the_run_started(
    plan_in_mode, tmp_path
) -> None:
    fx = plan_in_mode("auto")
    seal(tmp_path, "manual")
    assert asked(pause(fx))


def test_pause_asks_in_a_runner_launched_session(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    fx.env["NEXUS_RUNNER_LAUNCH"] = "1"
    assert asked(pause(fx))


@pytest.mark.parametrize("extra", [("--text", "pause please")])
def test_pause_with_user_text_stays_on_the_captured_flow(plan_in_mode, extra) -> None:
    fx = plan_in_mode("auto")
    assert asked(pause(fx, SESSION, *extra))


def test_pause_from_a_session_that_is_not_the_owner_never_proceeds(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    before = fx.record_path().read_bytes()
    result = pause(fx, OTHER)
    assert result.returncode != 0 and "PAUSED" not in result.stdout
    assert fx.record_path().read_bytes() == before


# --------------------------------------------------------------------------- pause: proceed


@pytest.mark.parametrize("mode", MODES)
def test_pause_proceeds_with_a_signed_mode_authorized_entry(plan_in_mode, mode) -> None:
    fx = plan_in_mode(mode)
    result = pause(fx)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == f"PAUSED ({mode} mode)"
    record = record_of(fx)
    entry = record["approvals"]["mode_authorizations"][-1]
    assert (
        entry["origin"] == "mode-authorized"
        and entry["action"] == "pause"
        and entry["mode"] == mode
    )
    assert (
        record["pause"]["origin"] == "mode-authorized"
        and record["pause"]["at"] == entry["at"]
    )
    assert "capture" not in entry and "code" not in entry
    checked = fx.check()
    assert checked.stdout.splitlines()[0].startswith(
        "PAUSED"
    ), checked.stdout  # the record still verifies


def test_full_auto_without_the_guard_host_pauses_as_auto(plan_in_mode) -> None:
    fx = plan_in_mode("full-auto", host=False)
    result = pause(fx)
    assert result.returncode == 0 and result.stdout.strip() == "PAUSED (auto mode)"


def test_a_tampered_record_is_refused_not_paused(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    fx.edit_record(repo="evil/fork")
    result = pause(fx)
    assert result.returncode != 0 and "approval-mode" not in result.stdout


# --------------------------------------------------------------------------- resume


def test_resume_in_manual_asks(plan_in_mode) -> None:
    fx = plan_in_mode("manual")
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    assert asked(resume(fx))


@pytest.mark.parametrize("mode", MODES)
def test_resume_rebinds_a_live_run_to_a_new_session_with_mode_provenance(
    plan_in_mode, mode
) -> None:
    fx = plan_in_mode(mode)
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    result = resume(fx)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip().endswith(
        f"({mode} mode)"
    ) and result.stdout.startswith("RESUMED")
    record = record_of(fx)
    entry = record["approvals"]["mode_authorizations"][-1]
    assert (entry["action"], entry["from_session"], entry["to_session"]) == (
        "resume",
        SESSION,
        OTHER,
    )
    assert record["session_id"] == OTHER and record["pause"] is None
    checked = fx.check(OTHER)
    assert "record-tampered" not in checked.stdout


def test_resume_chain_survives_a_second_rebind_back(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    fx.capture(SESSION, "another prompt", at=0.0)
    assert resume(fx, OTHER).returncode == 0
    assert resume(fx, SESSION).returncode == 0
    assert record_of(fx)["session_id"] == SESSION
    assert "record-tampered" not in fx.check(SESSION).stdout


def test_resume_into_a_session_with_no_user_prompt_asks(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    before = fx.record_path().read_bytes()
    assert asked(resume(fx))
    assert fx.record_path().read_bytes() == before


def user_pause(fx, session: str = SESSION) -> None:
    """The user's own pause: a rendered round, their captured answer, then the native write."""
    line = fx.render(session, "--action", "pause")
    fx.capture(session, line)
    done = pause(fx, session)
    assert done.returncode == 0, done.stdout + done.stderr
    assert record_of(fx)["pause"].get("text_sha256")


def test_a_rendered_round_keeps_the_captured_flow_even_in_auto(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    fx.render(SESSION, "--action", "pause")  # a pending round exists but the user has not answered
    result = pause(fx)
    assert asked(result) and "approval-not-captured" in result.stdout
    assert not record_of(fx)["pause"]


def test_resume_in_auto_over_a_user_pause_asks(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    user_pause(fx)
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    before = fx.record_path().read_bytes()
    assert asked(resume(fx))
    assert fx.record_path().read_bytes() == before


def test_resume_in_full_auto_over_a_user_pause_stops_with_three_lines(plan_in_mode) -> None:
    fx = plan_in_mode("full-auto")
    user_pause(fx)
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    before = fx.record_path().read_bytes()
    result = resume(fx)
    assert stopped(result), result.stdout
    assert result.stdout.splitlines()[0] == "STOPPED: action (resume)"
    assert "record render" in result.stdout.splitlines()[2]
    assert fx.record_path().read_bytes() == before


def test_a_mode_resume_over_a_mode_pause_is_allowed(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    assert pause(fx).returncode == 0
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    assert resume(fx).returncode == 0


def test_resume_with_forged_mode_asks_and_writes_nothing(
    plan_in_mode, tmp_path
) -> None:
    fx = plan_in_mode("auto")
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    path = am.mode_path(store_env(tmp_path))
    path.write_text(
        path.read_text(encoding="utf-8").replace('"auto"', '"full-auto"'),
        encoding="utf-8",
    )
    before = fx.record_path().read_bytes()
    assert asked(resume(fx))
    assert fx.record_path().read_bytes() == before


def test_resume_asks_for_a_runner_launched_session(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    fx.env["NEXUS_RUNNER_LAUNCH"] = "1"
    assert asked(resume(fx))


def test_resume_with_session_auto_never_uses_the_mode_route(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    assert asked(resume(fx, "auto"))


# --------------------------------------------------------------------------- old helper, new checker


@pytest.mark.parametrize("action", ["pause", "resume"])
def test_a_mixed_bundle_with_an_older_binding_never_proceeds(
    plan_in_mode, tmp_path, action
) -> None:
    fx = plan_in_mode("auto")
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    bundle = tmp_path / "bundle"
    shutil.copytree(
        SCRIPTS, bundle, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    binding = bundle / "approval_binding.py"
    text = binding.read_text(encoding="utf-8").replace(
        "def mode_decision(", "def _gone_mode_decision("
    )
    binding.write_text(text, encoding="utf-8")
    session = SESSION if action == "pause" else OTHER
    before = fx.record_path().read_bytes()
    result = subprocess.run(
        [
            sys.executable,
            str(bundle / "check_plan_completion.py"),
            "record",
            action,
            PLAN_REL,
            "--session",
            session,
        ],
        cwd=fx.work,
        env=fx.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
        creationflags=NOWIN,
    )
    assert result.returncode != 0 and "Traceback" not in result.stderr
    assert fx.record_path().read_bytes() == before


def test_an_authority_error_asks(plan_in_mode, tmp_path) -> None:
    fx = plan_in_mode("auto")
    bundle = tmp_path / "bundle"
    shutil.copytree(
        SCRIPTS, bundle, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    binding = bundle / "approval_binding.py"
    text = binding.read_text(encoding="utf-8").replace(
        "def authority(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,",
        "def authority(action, record, facts=None, *, category=None, **_ignored):\n    raise RuntimeError('boom')\n\n\ndef _unused_authority(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,",
    )
    binding.write_text(text, encoding="utf-8")
    before = fx.record_path().read_bytes()
    result = subprocess.run(
        [
            sys.executable,
            str(bundle / "check_plan_completion.py"),
            "record",
            "pause",
            PLAN_REL,
            "--session",
            SESSION,
        ],
        cwd=fx.work,
        env=fx.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
        creationflags=NOWIN,
    )
    assert asked(result) and "Traceback" not in result.stderr
    assert fx.record_path().read_bytes() == before


# --------------------------------------------------------------------------- minor records


def minor_in_mode(minor_fixture, tmp_path: Path, mode: str | None, host: bool = True):
    env = store_env(tmp_path)
    env["NEXUS_HUB_RUNS_DIR"] = str(minor_fixture.runs)
    minor_fixture.env["NEXUS_HUB_HOME"] = env["NEXUS_HUB_HOME"]
    if host:
        minor_fixture.env["CLAUDECODE"] = "1"
    else:
        minor_fixture.env.pop("CLAUDECODE", None)
    minor_fixture.env.pop("NEXUS_RUNNER_LAUNCH", None)
    if mode:
        am.write(mode, am.Proof("presence"), env)
    created = minor_fixture.create()
    assert created.returncode == 0, created.stdout + created.stderr
    return env


def mpause(m, session: str = MINOR_SESSION, *extra: str) -> subprocess.CompletedProcess:
    return m.run("record", "pause", "--minor", "v0.5", "--session", session, *extra)


def mresume(m, session: str = OTHER, *extra: str) -> subprocess.CompletedProcess:
    return m.run("record", "resume", "--minor", "v0.5", "--session", session, *extra)


def mrecord(m) -> dict:
    return m.record()


def test_minor_create_copies_the_mode(minor, tmp_path) -> None:
    minor_in_mode(minor, tmp_path, "auto")
    assert mrecord(minor)["approvals"]["approval_mode"]["value"] == "auto"


def test_minor_pause_in_manual_asks_and_writes_nothing(minor, tmp_path) -> None:
    minor_in_mode(minor, tmp_path, "manual")
    before = minor.record_path().read_bytes()
    assert asked(mpause(minor))
    assert minor.record_path().read_bytes() == before


@pytest.mark.parametrize("damage", ["delete", "edit-byte"])
def test_minor_pause_with_a_forged_mode_file_asks(minor, tmp_path, damage) -> None:
    env = minor_in_mode(minor, tmp_path, "auto")
    path = am.mode_path(env)
    if damage == "delete":
        path.unlink()
    else:
        path.write_text(
            path.read_text(encoding="utf-8").replace('"auto"', '"full-auto"'),
            encoding="utf-8",
        )
    before = minor.record_path().read_bytes()
    assert asked(mpause(minor))
    assert minor.record_path().read_bytes() == before


@pytest.mark.parametrize("mode", MODES)
def test_minor_pause_proceeds_with_mode_provenance(minor, tmp_path, mode) -> None:
    minor_in_mode(minor, tmp_path, mode)
    result = mpause(minor)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == f"PAUSED minor v0.5 ({mode} mode)"
    record = mrecord(minor)
    assert record["approvals"]["mode_authorizations"][-1]["action"] == "pause"
    assert record["pause"]["origin"] == "mode-authorized"
    assert minor.run(
        "check-minor", "v0.5", "--session", MINOR_SESSION
    ).stdout.startswith("PAUSED")


@pytest.mark.parametrize("mode", MODES)
def test_minor_resume_rebinds_with_mode_provenance(minor, tmp_path, mode) -> None:
    minor_in_mode(minor, tmp_path, mode)
    minor.capture(OTHER, "/implement v0.5", at=0.0)
    result = mresume(minor)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == f"RESUMED minor v0.5 session bound ({mode} mode)"
    record = mrecord(minor)
    entry = record["approvals"]["mode_authorizations"][-1]
    assert (entry["action"], entry["from_session"], entry["to_session"]) == (
        "resume",
        MINOR_SESSION,
        OTHER,
    )
    assert record["session_id"] == OTHER
    assert (
        "record-tampered"
        not in minor.run("check-minor", "v0.5", "--session", OTHER).stdout
    )


def test_minor_amendment_still_asks_in_auto(minor, tmp_path) -> None:
    minor_in_mode(minor, tmp_path, "auto")
    # amend-minor stays an ask in auto (D9, A6): nothing in the mode route proceeds for it.
    import approval_binding as ab

    assert (
        ab.authority(
            "amend-minor", mrecord(minor), {}, mode=type("M", (), {"value": "auto"})()
        ).result
        == "ask"
    )


def test_minor_resume_in_manual_asks(minor, tmp_path) -> None:
    minor_in_mode(minor, tmp_path, "manual")
    minor.capture(OTHER, "/implement v0.5", at=0.0)
    assert asked(mresume(minor))


def test_minor_resume_without_a_user_prompt_asks(minor, tmp_path) -> None:
    minor_in_mode(minor, tmp_path, "auto")
    assert asked(mresume(minor))


def test_minor_resume_over_a_user_pause_asks_in_auto(minor, tmp_path) -> None:
    minor_in_mode(minor, tmp_path, "auto")
    minor.capture(MINOR_SESSION, "pause it")
    minor.paste(MINOR_SESSION, "--action", "pause")
    assert (
        minor.run(
            "record", "pause", "--minor", "v0.5", "--session", MINOR_SESSION
        ).returncode
        == 0
    )
    assert mrecord(minor)["pause"].get("text_sha256")
    minor.capture(OTHER, "/implement v0.5", at=0.0)
    before = minor.record_path().read_bytes()
    assert asked(mresume(minor))
    assert minor.record_path().read_bytes() == before


def test_minor_runner_launched_session_never_uses_the_mode_route(
    minor, tmp_path
) -> None:
    minor_in_mode(minor, tmp_path, "auto")
    minor.env["NEXUS_RUNNER_LAUNCH"] = "1"
    assert asked(mpause(minor))
