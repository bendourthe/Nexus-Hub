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


def test_pause_follows_the_mode_in_a_runner_launched_session_when_the_start_was_captured(plan_in_mode) -> None:
    fx = plan_in_mode("auto")  # the run's own approval was a captured answer
    fx.env["NEXUS_RUNNER_LAUNCH"] = "1"
    assert pause(fx).returncode == 0
    assert record_of(fx)["approvals"]["mode_authorizations"][-1]["runner_launched"] is True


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


def test_resume_follows_the_mode_in_a_runner_launched_session_when_the_start_was_captured(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    fx.capture(OTHER, f"/implement {PLAN_REL}", at=0.0)
    fx.env["NEXUS_RUNNER_LAUNCH"] = "1"
    assert resume(fx).returncode == 0
    assert record_of(fx)["approvals"]["mode_authorizations"][-1]["runner_launched"] is True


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


def test_minor_runner_launched_session_follows_the_mode_when_the_start_was_captured(
    minor, tmp_path
) -> None:
    minor_in_mode(minor, tmp_path, "auto")
    minor.env["NEXUS_RUNNER_LAUNCH"] = "1"
    assert mpause(minor).returncode == 0
    assert mrecord(minor)["approvals"]["mode_authorizations"][-1]["runner_launched"] is True


# --------------------------------------------------------------------------- add-class (minor)


def addc(m, session: str = MINOR_SESSION, *extra: str) -> subprocess.CompletedProcess:
    return m.run("record", "add-class", "--minor", "v0.5", "--session", session, "--class", "archive-member", *extra)


def test_add_class_in_manual_asks_and_writes_nothing(minor, tmp_path) -> None:
    minor_in_mode(minor, tmp_path, "manual")
    before = minor.record_path().read_bytes()
    assert asked(addc(minor))
    assert minor.record_path().read_bytes() == before


@pytest.mark.parametrize("damage", ["delete", "edit-byte", "truncate"])
def test_add_class_with_a_forged_mode_file_asks(minor, tmp_path, damage) -> None:
    env = minor_in_mode(minor, tmp_path, "auto")
    path = am.mode_path(env)
    if damage == "delete":
        path.unlink()
    elif damage == "edit-byte":
        path.write_text(path.read_text(encoding="utf-8").replace('"auto"', '"full-auto"'), encoding="utf-8")
    else:
        path.write_text("{", encoding="utf-8")
    before = minor.record_path().read_bytes()
    assert asked(addc(minor))
    assert minor.record_path().read_bytes() == before


def test_add_class_asks_when_the_mode_was_weakened_after_the_run_started(minor, tmp_path) -> None:
    env = minor_in_mode(minor, tmp_path, None)
    am.write("full-auto", am.Proof("presence"), env)
    assert asked(addc(minor))


@pytest.mark.parametrize("how", ["text", "auto-session", "pending-round"])
def test_add_class_keeps_the_captured_flow_when_the_mode_route_does_not_apply(minor, tmp_path, how) -> None:
    minor_in_mode(minor, tmp_path, "auto")
    session, extra = MINOR_SESSION, ()
    if how == "text":
        extra = ("--text", "add it")
    elif how == "auto-session":
        session = "auto"
    else:
        minor.render(MINOR_SESSION, "--action", "add-class", "--class", "archive-member")
    before = minor.record_path().read_bytes()
    assert asked(addc(minor, session, *extra))
    assert minor.record_path().read_bytes() == before


@pytest.mark.parametrize("mode", MODES)
def test_add_class_proceeds_with_a_signed_mode_authorized_entry(minor, tmp_path, mode) -> None:
    minor_in_mode(minor, tmp_path, mode)
    result = addc(minor)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == f"ADDED archive-member minor v0.5 ({mode} mode)"
    record = mrecord(minor)
    entry = record["approvals"]["classes"][-1]
    assert entry["class"] == "archive-member" and entry["added"]["origin"] == "mode-authorized"
    assert "authorization_context" not in entry["added"] and entry["added"]["mode"] == mode
    signed = record["approvals"]["mode_authorizations"][-1]
    assert (signed["action"], signed["class"], signed["mode"]) == ("add-class", "archive-member", mode)
    assert "record-tampered" not in minor.run("check-minor", "v0.5", "--session", MINOR_SESSION).stdout
    again = addc(minor)
    assert again.returncode == 0 and again.stdout.strip() == "ALREADY ADDED archive-member minor v0.5"


def test_add_class_still_refuses_an_unknown_class(minor, tmp_path) -> None:
    minor_in_mode(minor, tmp_path, "auto")
    result = minor.run("record", "add-class", "--minor", "v0.5", "--session", MINOR_SESSION, "--class", "spend")
    assert result.returncode == 2 and "must be one of" in result.stderr


@pytest.mark.parametrize("break_it", ["old-binding", "authority-error"])
def test_add_class_with_a_mixed_bundle_or_an_authority_error_never_proceeds(minor, tmp_path, break_it) -> None:
    minor_in_mode(minor, tmp_path, "auto")
    bundle = tmp_path / "bundle"
    shutil.copytree(SCRIPTS, bundle, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    binding = bundle / "approval_binding.py"
    text = binding.read_text(encoding="utf-8")
    if break_it == "old-binding":
        text = text.replace("def route_by_mode(", "def _gone_route_by_mode(")
    else:
        text = text.replace(
            "def authority(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,",
            "def authority(action, record, facts=None, *, category=None, **_ignored):\n    raise RuntimeError('boom')\n\n\n"
            "def _unused_authority(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,",
        )
    binding.write_text(text, encoding="utf-8")
    before = minor.record_path().read_bytes()
    result = subprocess.run(
        [sys.executable, str(bundle / "check_plan_completion.py"), "record", "add-class", "--minor", "v0.5", "--session",
         MINOR_SESSION, "--class", "archive-member"],
        cwd=minor.work, env=minor.env, capture_output=True, text=True, check=False, timeout=180, creationflags=NOWIN,
    )
    assert result.returncode != 0 and "Traceback" not in result.stderr and "ADDED" not in result.stdout
    assert minor.record_path().read_bytes() == before


# --------------------------------------------------------------------------- retire (plan)


def retire(fx, session: str = OTHER, *extra: str) -> subprocess.CompletedProcess:
    return fx.run("record", "retire", PLAN_REL, "--session", session, *extra)


def test_retiring_another_sessions_live_run_stops_in_full_auto(plan_in_mode) -> None:
    fx = plan_in_mode("full-auto")
    before = fx.record_path().read_bytes()
    result = retire(fx)
    assert stopped(result), result.stdout
    lines = result.stdout.splitlines()
    assert lines[0] == "STOPPED: action (retire)" and "record's own session" in lines[2]
    assert fx.record_path().read_bytes() == before


@pytest.mark.parametrize("mode", ["manual", "auto"])
def test_retiring_another_sessions_live_run_still_asks_in_manual_and_auto(plan_in_mode, mode) -> None:
    fx = plan_in_mode(mode)
    before = fx.record_path().read_bytes()
    result = retire(fx)
    assert result.returncode == 3 and not stopped(result) and result.stdout.startswith("BLOCKED")
    assert fx.record_path().read_bytes() == before


def test_a_mode_weakened_after_the_run_started_stops_a_foreign_retire(plan_in_mode, tmp_path) -> None:
    fx = plan_in_mode(None)
    seal(tmp_path, "full-auto")
    assert stopped(retire(fx))


@pytest.mark.parametrize("damage", ["delete", "edit-byte"])
def test_a_forged_mode_file_never_adds_a_stop_beyond_the_recorded_mode(plan_in_mode, tmp_path, damage) -> None:
    fx = plan_in_mode("auto")
    path = am.mode_path(store_env(tmp_path))
    if damage == "delete":
        path.unlink()
    else:
        path.write_text(path.read_text(encoding="utf-8").replace('"auto"', '"full-auto"'), encoding="utf-8")
    result = retire(fx)
    assert not stopped(result) and result.returncode == 3  # asks, as manual would


def test_a_runner_launched_session_keeps_the_captured_flow_for_retire(plan_in_mode) -> None:
    fx = plan_in_mode("full-auto")
    fx.env["NEXUS_RUNNER_LAUNCH"] = "1"
    assert not stopped(retire(fx))


def test_the_owner_session_still_retires_its_own_run_in_full_auto(plan_in_mode) -> None:
    fx = plan_in_mode("full-auto")
    result = retire(fx, SESSION)
    assert result.returncode == 0 and result.stdout.startswith("RETIRED")


def test_a_completed_run_retires_in_full_auto(plan_in_mode) -> None:
    fx = plan_in_mode("full-auto")
    assert fx.check().returncode == 0  # stamps the record complete
    result = retire(fx)
    assert result.returncode == 0 and result.stdout.startswith("RETIRED")


@pytest.mark.parametrize("break_it", ["old-binding", "authority-error"])
def test_retire_with_a_mixed_bundle_or_an_authority_error_never_stops_or_proceeds_wrongly(plan_in_mode, tmp_path, break_it) -> None:
    fx = plan_in_mode("full-auto")
    bundle = tmp_path / "bundle"
    shutil.copytree(SCRIPTS, bundle, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    binding = bundle / "approval_binding.py"
    text = binding.read_text(encoding="utf-8")
    if break_it == "old-binding":
        text = text.replace("def mode_decision(", "def _gone_mode_decision(")
    else:
        text = text.replace(
            "def authority(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,",
            "def authority(action, record, facts=None, *, category=None, **_ignored):\n    raise RuntimeError('boom')\n\n\n"
            "def _unused_authority(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,",
        )
    binding.write_text(text, encoding="utf-8")
    before = fx.record_path().read_bytes()
    result = subprocess.run(
        [sys.executable, str(bundle / "check_plan_completion.py"), "record", "retire", PLAN_REL, "--session", OTHER],
        cwd=fx.work, env=fx.env, capture_output=True, text=True, check=False, timeout=120, creationflags=NOWIN,
    )
    # the captured-answer flow asks (not-rendered); a failed check is read as ask, never as a retire
    assert result.returncode == 3 and result.stdout.startswith("BLOCKED") and "Traceback" not in result.stderr
    assert fx.record_path().read_bytes() == before


# --------------------------------------------------------------------------- create (plan)


def build_before_create(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str | None, host: bool = True):
    """The repository, plan and approvals file of `_build`, stopping before `record create`."""
    from .test_check_plan_completion import (
        PLAN,
        SIBLING_PLAN,
        SIBLING_REL,
        VERSION_SYNC_STUB,
        Fixture,
        _git,
    )

    monkeypatch.setenv("NEXUS_HUB_HOME", str(tmp_path / "hub"))
    monkeypatch.delenv("NEXUS_RUNNER_LAUNCH", raising=False)
    if host:
        monkeypatch.setenv("CLAUDECODE", "1")
    else:
        monkeypatch.delenv("CLAUDECODE", raising=False)
    if mode:
        seal(tmp_path, mode)
    fx = Fixture(tmp_path)
    _git(tmp_path, "init", "--bare", "-q", "-b", "main", str(fx.remote))
    fx.work.mkdir()
    _git(fx.work, "init", "-q", "-b", "main")
    _git(fx.work, "config", "user.email", "t@example.invalid")
    _git(fx.work, "config", "user.name", "Test")
    _git(fx.work, "remote", "add", "origin", str(fx.remote))
    _git(fx.work, "remote", "set-url", "--push", "origin", "https://github.com/acme/demo.git")
    fx.write(PLAN_REL, PLAN.format(a=" ", b=" "))
    fx.write(SIBLING_REL, SIBLING_PLAN)
    fx.write("CHANGELOG.md", "# Changelog\n")
    fx.write("scripts/check_version_sync.py", VERSION_SYNC_STUB)
    _git(fx.work, "add", "-A")
    _git(fx.work, "commit", "-q", "-m", "start")
    return fx


def create(fx, approvals: Path, session: str = SESSION, *extra: str) -> subprocess.CompletedProcess:
    return fx.run("record", "create", PLAN_REL, "--session", session, "--approvals", str(approvals), *extra)


@pytest.fixture
def before_create(tmp_path, monkeypatch):
    return lambda mode, host=True: build_before_create(tmp_path, monkeypatch, mode, host)


def has_record(fx) -> bool:
    return any(p.name != "approvals-counter.dat" for p in fx.runs.glob("*.json"))


def implement_prompt(fx, session: str = SESSION) -> None:
    fx.capture(session, f"/implement {PLAN_REL}", at=0.0)


@pytest.mark.parametrize("mode", [None, "manual", "auto"])
def test_create_asks_in_manual_and_auto(before_create, mode) -> None:
    fx = before_create(mode)
    implement_prompt(fx)
    assert asked(create(fx, fx.approvals())) and not has_record(fx)


def test_create_in_full_auto_starts_a_baseline_run_with_mode_provenance(before_create) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    result = create(fx, fx.approvals())
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("RECORDED") and result.stdout.strip().endswith("(full-auto mode)")
    record = record_of(fx)
    approvals = record["approvals"]
    assert approvals["authorization_context"] is None and approvals["approval_mode"]["value"] == "full-auto"
    entry = approvals["mode_authorizations"][0]
    assert (entry["origin"], entry["action"], entry["mode"]) == ("mode-authorized", "create", "full-auto")
    assert "capture" not in entry and "code" not in entry
    assert all("no captured answer" in c["text"] for c in approvals["classes"])
    assert len(record["nonce"]) == 32 and record["session_id"] == SESSION
    checked = fx.check()
    assert "record-tampered" not in checked.stdout and checked.stdout.startswith("INCOMPLETE")


def test_a_mode_created_run_then_pauses_and_resumes_under_the_same_mode(before_create) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    assert create(fx, fx.approvals()).returncode == 0
    assert pause(fx).returncode == 0
    implement_prompt(fx, OTHER)
    assert resume(fx).returncode == 0
    assert "record-tampered" not in fx.check(OTHER).stdout


def test_full_auto_create_needs_a_captured_prompt_in_the_session(before_create) -> None:
    fx = before_create("full-auto")
    assert asked(create(fx, fx.approvals())) and not has_record(fx)


def test_full_auto_create_stops_when_a_class_is_above_the_baseline(before_create) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    result = create(fx, fx.approvals({"class": "defer-gaps", "bound": ["DF"], "text": "x"}))
    assert stopped(result) and result.stdout.splitlines()[0] == "STOPPED: action (create)"
    assert not has_record(fx)


def test_full_auto_create_stops_when_the_spec_carries_an_autonomy_policy(before_create) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    path = fx.approvals()
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec["autonomy"] = {"corrections": "within-approved-scope"}
    path.write_text(json.dumps(spec), encoding="utf-8")
    assert stopped(create(fx, path)) and not has_record(fx)


def test_full_auto_without_the_guard_host_is_auto_and_asks(before_create) -> None:
    fx = before_create("full-auto", host=False)
    implement_prompt(fx)
    assert asked(create(fx, fx.approvals())) and not has_record(fx)


@pytest.mark.parametrize("damage", ["delete", "edit-byte", "truncate"])
def test_full_auto_create_with_a_forged_mode_file_asks(before_create, tmp_path, damage) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    path = am.mode_path(store_env(tmp_path))
    if damage == "delete":
        path.unlink()
    elif damage == "edit-byte":
        path.write_text(path.read_text(encoding="utf-8").replace('"full-auto"', '"auto"'), encoding="utf-8")
    else:
        path.write_text("{", encoding="utf-8")
    assert asked(create(fx, fx.approvals())) and not has_record(fx)


@pytest.mark.parametrize("how", ["runner", "auto-session", "pending-round"])
def test_full_auto_create_keeps_the_captured_flow_when_the_route_does_not_apply(before_create, how) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    session = SESSION
    if how == "runner":
        fx.env["NEXUS_RUNNER_LAUNCH"] = "1"
    elif how == "auto-session":
        session = "auto"
    else:
        fx.render(SESSION, "--approvals", str(fx.approvals()))
    assert asked(create(fx, fx.approvals(), session)) and not has_record(fx)


def test_a_captured_create_still_works_in_full_auto(before_create) -> None:
    fx = before_create("full-auto")
    approvals = fx.approvals()
    fx.paste(SESSION, "--approvals", str(approvals))
    result = create(fx, approvals)
    assert result.returncode == 0 and result.stdout.startswith("RECORDED") and "mode)" not in result.stdout
    assert record_of(fx)["approvals"]["authorization_context"] is not None
    assert "mode_authorizations" not in record_of(fx)["approvals"]


@pytest.mark.parametrize("break_it", ["old-binding", "authority-error"])
def test_create_with_a_mixed_bundle_or_an_authority_error_never_proceeds(before_create, tmp_path, break_it) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    bundle = tmp_path / "bundle"
    shutil.copytree(SCRIPTS, bundle, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    binding = bundle / "approval_binding.py"
    text = binding.read_text(encoding="utf-8")
    if break_it == "old-binding":
        text = text.replace("def route_by_mode(", "def _gone_route_by_mode(")
    else:
        text = text.replace(
            "def authority(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,",
            "def authority(action, record, facts=None, *, category=None, **_ignored):\n    raise RuntimeError('boom')\n\n\n"
            "def _unused_authority(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,",
        )
    binding.write_text(text, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(bundle / "check_plan_completion.py"), "record", "create", PLAN_REL, "--session", SESSION,
         "--approvals", str(fx.approvals())],
        cwd=fx.work, env=fx.env, capture_output=True, text=True, check=False, timeout=120, creationflags=NOWIN,
    )
    assert asked(result) and "Traceback" not in result.stderr and not has_record(fx)


def test_a_runner_follows_the_mode_for_a_run_that_a_mode_started_outside_a_runner(before_create) -> None:
    fx = before_create("full-auto")
    implement_prompt(fx)
    assert create(fx, fx.approvals()).returncode == 0
    fx.env["NEXUS_RUNNER_LAUNCH"] = "1"
    assert pause(fx).returncode == 0
    assert record_of(fx)["approvals"]["mode_authorizations"][0]["runner_launched"] is False


def test_a_runner_does_not_follow_the_mode_for_a_run_whose_start_was_not_genuine(plan_in_mode) -> None:
    fx = plan_in_mode("auto")
    record = record_of(fx)
    record["approvals"].pop("authorization_context")  # no captured start, and no signed mode create
    fx.record_path().write_text(json.dumps(record), encoding="utf-8")
    fx.env["NEXUS_RUNNER_LAUNCH"] = "1"
    assert not pause(fx).returncode == 0  # the edited record no longer verifies, so nothing proceeds
