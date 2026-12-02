"""Mode-authorized provenance helpers in scripts/approval_binding.py (plan v4.15.10 T026/T027).

Unit level, no child process: the mode snapshot copied into a record, the signed
`mode_authorizations` entries, the user-pause rule, the continuation chain with
mode rebinds, and the error wrapper that turns any authority failure into `ask`.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import approval_binding as ab  # noqa: E402
import approval_mode as am  # noqa: E402


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    return {
        "NEXUS_HUB_HOME": str(home),
        "NEXUS_HUB_RUNS_DIR": str(home / "runs"),
        "CLAUDECODE": "1",
    }


def test_host_detection_is_claude_only_when_its_marker_is_set() -> None:
    assert ab.detect_host({"CLAUDECODE": "1"}) == "claude"
    assert ab.detect_host({}) is None


def test_snapshot_of_a_missing_file_is_manual(env) -> None:
    snap = ab.mode_snapshot(env)
    assert (snap["value"], snap["reason"]) == ("manual", "absent")


def test_snapshot_of_a_sealed_mode_carries_value_counter_and_time(env) -> None:
    am.write("auto", am.Proof("presence"), env)
    snap = ab.mode_snapshot(env)
    assert snap["value"] == "auto" and snap["counter"] == 1 and snap["sealed_at"]
    assert ab.mode_from_record({"approvals": {"approval_mode": snap}}) == "auto"


def test_snapshot_never_raises_and_falls_to_manual(monkeypatch, env) -> None:
    monkeypatch.setattr(
        am, "effective", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    assert ab.mode_snapshot(env)["value"] == "manual"


def test_a_forged_snapshot_value_in_a_record_is_ignored_when_unknown() -> None:
    assert (
        ab.mode_from_record({"approvals": {"approval_mode": {"value": "yolo"}}}) is None
    )


def test_the_error_wrapper_turns_any_failure_into_ask(monkeypatch, env) -> None:
    monkeypatch.setattr(
        ab, "authority", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    got = ab.mode_decision("pause", {}, {}, env=env)
    assert (got.result, got.reason) == ("ask", "authority-error")


def test_the_wrapper_passes_a_real_decision_through(env) -> None:
    am.write("auto", am.Proof("presence"), env)
    assert ab.mode_decision("pause", {}, {}, env=env).result == "proceed"


def _record(**approvals: object) -> dict:
    return {"nonce": "n1", "session_id": "s1", "approvals": dict(approvals)}


def test_a_mode_authorization_entry_is_appended_to_the_signed_approvals() -> None:
    record = _record()
    mode = SimpleNamespace(value="auto", requested="auto", counter=3, sealed_at="t")
    decision = ab.Decision(result="proceed", reason="action-table", mode="auto")
    entry = ab.record_mode_authorization(record, "pause", decision, mode, at=12.5)
    assert record["approvals"]["mode_authorizations"] == [entry]
    assert (
        entry["origin"] == "mode-authorized"
        and entry["action"] == "pause"
        and entry["at"] == 12.5
    )
    assert (entry["mode"], entry["counter"], entry["record_nonce"]) == ("auto", 3, "n1")
    assert (
        "capture" not in entry and "code" not in entry
    )  # never claims a captured answer


def test_resume_entry_names_both_sessions_and_the_continuation_count() -> None:
    record = _record()
    record["continuations"] = [object()]
    mode = SimpleNamespace(value="auto", requested="auto", counter=1, sealed_at="t")
    decision = ab.Decision(result="proceed", reason="action-table", mode="auto")
    entry = ab.record_mode_authorization(
        record, "resume", decision, mode, at=1.0, from_session="s1", to_session="s2"
    )
    assert (
        entry["from_session"],
        entry["to_session"],
        entry["after_continuations"],
    ) == ("s1", "s2", 1)


def test_a_pause_is_a_user_pause_unless_a_matching_signed_entry_exists() -> None:
    assert ab.no_user_pause({}) is True
    assert ab.no_user_pause({"pause": {"at": 1, "text_sha256": "x"}}) is False
    forged = {"pause": {"at": 5.0, "origin": "mode-authorized"}, "approvals": {}}
    assert ab.no_user_pause(forged) is False  # origin text alone proves nothing
    real = {
        "pause": {"at": 5.0, "origin": "mode-authorized"},
        "approvals": {
            "mode_authorizations": [
                {"origin": "mode-authorized", "action": "pause", "at": 5.0}
            ]
        },
    }
    assert ab.no_user_pause(real) is True


def _cont(frm: str, to: str) -> dict:
    return {"from_session": frm, "to_session": to}


def test_session_prompt_check_reads_the_capture_log(tmp_path: Path) -> None:
    assert ab.session_has_prompt(tmp_path, "s2") is False


def test_rebind_chain_without_continuations_needs_no_check() -> None:
    record = {
        "nonce": "n",
        "session_id": "s2",
        "approvals": {
            "mode_authorizations": [
                {
                    "origin": "mode-authorized",
                    "action": "resume",
                    "from_session": "s1",
                    "to_session": "s2",
                    "after_continuations": 0,
                }
            ]
        },
    }
    assert ab.continuation_history_valid(record) is True


def test_rebind_chain_helper_accepts_and_rejects(monkeypatch) -> None:
    owners = ab.rebind_owner
    rebinds = [
        {
            "action": "resume",
            "from_session": "b",
            "to_session": "c",
            "after_continuations": 1,
        }
    ]
    assert owners("b", rebinds, 1) == "c"  # applies after the first continuation
    assert owners("b", rebinds, 0) == "b"  # not yet applied before it
    assert (
        owners("x", rebinds, 1) is None
    )  # broken chain: the rebind does not start at the owner
    assert owners("b", [{"action": "pause"}], 1) == "b"


def test_the_runner_reports_the_effective_and_recorded_mode(monkeypatch, env) -> None:
    import run_plan

    for key, value in env.items():
        monkeypatch.setenv(key, value)
    record = {"approvals": {"approval_mode": {"value": "auto"}}}
    assert run_plan.mode_line(record) == "run-plan: approval mode manual (absent); run record mode auto"
    am.write("auto", am.Proof("presence"), env)
    assert run_plan.mode_line({}) == "run-plan: approval mode auto (sealed); run record mode not recorded"


def test_the_runner_line_never_raises(monkeypatch) -> None:
    import run_plan

    monkeypatch.setattr(ab, "current_mode", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert run_plan.mode_line({}) == "run-plan: approval mode manual (mode-not-proven); run record mode not recorded"


def test_start_approval_genuine_needs_a_capture_or_a_signed_non_runner_mode_create() -> None:
    assert ab.start_approval_genuine({}) is False
    assert ab.start_approval_genuine({"approvals": {"authorization_context": {"origin": "agent"}}}) is False
    good = {"origin": "mode-authorized", "action": "create", "runner_launched": False}
    assert ab.start_approval_genuine({"approvals": {"mode_authorizations": [good]}}) is True
    for bad in ({**good, "runner_launched": True}, {**good, "action": "pause"}, {**good, "origin": "captured"}):
        assert ab.start_approval_genuine({"approvals": {"mode_authorizations": [bad]}}) is False
    assert ab.start_approval_genuine({"approvals": {"mode_authorizations": [{"action": "pause"}, good]}}) is False


def test_the_entry_records_whether_a_runner_launched_the_session(monkeypatch) -> None:
    record = _record()
    mode = SimpleNamespace(value="auto", requested="auto", counter=1, sealed_at="t")
    decision = ab.Decision(result="proceed", reason="action-table", mode="auto")
    monkeypatch.delenv("NEXUS_RUNNER_LAUNCH", raising=False)
    assert ab.record_mode_authorization(record, "pause", decision, mode, at=1.0)["runner_launched"] is False
    monkeypatch.setenv("NEXUS_RUNNER_LAUNCH", "1")
    assert ab.record_mode_authorization(record, "pause", decision, mode, at=2.0)["runner_launched"] is True


def test_a_runner_launched_route_skips_without_a_genuine_start(tmp_path) -> None:
    base = {"NEXUS_HUB_HOME": str(tmp_path / "h"), "NEXUS_HUB_RUNS_DIR": str(tmp_path / "h" / "runs")}
    am.write("auto", am.Proof("presence"), base)
    env = {**base, "NEXUS_RUNNER_LAUNCH": "1"}
    record = {"nonce": "n", "session_id": "s", "approvals": {}}
    assert ab.route_by_mode("pause", record, session="s", runs=tmp_path, env=env)[0] == "skip"
    record["approvals"]["mode_authorizations"] = [{"origin": "mode-authorized", "action": "create", "runner_launched": False}]
    assert ab.route_by_mode("pause", record, session="s", runs=tmp_path, env=env)[0] == "proceed"
    assert ab.route_by_mode("create", {}, session="s", runs=tmp_path, env=env, has_record=False)[0] == "skip"
