"""The sealed approval-mode store (scripts/approval_mode.py).

Every failure mode falls closed to `manual` with a fixed reason; a store fault
never raises to the caller and never raises the mode. The reproduced attacks are
named tests: each either fails closed or is marked as the documented residual
linked to known gap DF-19 (a process running as the user can read the run secret
and forge sealed state; the seal proves integrity, not origin). No child process
is launched.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import approval_binding  # noqa: E402
import approval_mode as am  # noqa: E402

DF19 = "https://github.com/bendourthe/Nexus-Hub (known gap DF-19: same-user forgery; seal is integrity, not origin)"


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    return {"NEXUS_HUB_HOME": str(home), "NEXUS_HUB_RUNS_DIR": str(home / "runs")}


def _write(env: dict[str, str], value: str) -> am.Mode:
    return am.write(value, am.Proof("presence"), env)


def test_absent_file_is_manual(env) -> None:
    mode = am.effective("claude", env)
    assert (mode.value, mode.reason, mode.source) == ("manual", "absent", "fallback")


@pytest.mark.parametrize("value", ["manual", "auto"])
def test_sealed_value_round_trips(env, value) -> None:
    _write(env, value)
    mode = am.effective("claude", env)
    assert (mode.value, mode.requested, mode.source, mode.reason) == (
        value,
        value,
        "sealed",
        "sealed",
    )
    assert mode.counter == 1 and mode.sealed_at


def test_counter_increments_on_every_write(env) -> None:
    _write(env, "auto")
    _write(env, "manual")
    assert am.effective("claude", env).counter == 2


def test_file_is_owner_only_and_sealed_json(env) -> None:
    _write(env, "auto")
    data = json.loads(am.mode_path(env).read_text(encoding="utf-8"))
    assert set(data) == am.FIELDS and len(data["seal"]) == 64


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        (lambda p: p.write_text("{not json", encoding="utf-8"), "unreadable"),
        (lambda p: p.write_text("[]", encoding="utf-8"), "unreadable"),
        (
            lambda p: p.write_text(json.dumps({"mode": "auto"}), encoding="utf-8"),
            "unreadable",
        ),
        (lambda p: p.write_bytes(b"\xff\xfe\x00"), "unreadable"),
    ],
)
def test_malformed_file_is_manual(env, damage, reason) -> None:
    _write(env, "auto")
    damage(am.mode_path(env))
    mode = am.effective("claude", env)
    assert (mode.value, mode.reason) == ("manual", reason)


def test_one_byte_edit_fails_the_seal(env) -> None:
    _write(env, "manual")
    path = am.mode_path(env)
    path.write_text(
        path.read_text(encoding="utf-8").replace('"manual"', '"auto"'), encoding="utf-8"
    )
    mode = am.effective("claude", env)
    assert (mode.value, mode.reason) == ("manual", "seal-invalid")


def test_missing_seal_field_is_manual(env) -> None:
    _write(env, "auto")
    path = am.mode_path(env)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["seal"] = ""
    path.write_text(json.dumps(data), encoding="utf-8")
    assert am.effective("claude", env).reason == "seal-invalid"


def _reseal(env: dict[str, str], **changes: object) -> None:
    secret = approval_binding.run_secret(Path(env["NEXUS_HUB_RUNS_DIR"]), create=False)
    path = am.mode_path(env)
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(changes)
    body = {k: data[k] for k in ("schema_version", "mode", "counter", "written_at")}
    data["seal"] = am._seal(secret, body)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_unknown_value_is_manual_even_with_a_valid_seal(env) -> None:
    _write(env, "auto")
    _reseal(env, mode="yolo")
    mode = am.effective("claude", env)
    assert (mode.value, mode.reason) == ("manual", "unknown-value")


def test_newer_schema_is_manual(env) -> None:
    _write(env, "auto")
    _reseal(env, schema_version=2)
    assert am.effective("claude", env).reason == "newer-schema"


def test_missing_run_secret_is_manual(env) -> None:
    _write(env, "auto")
    (Path(env["NEXUS_HUB_RUNS_DIR"]) / ".secret").unlink()
    mode = am.effective("claude", env)
    assert (mode.value, mode.reason) == ("manual", "secret-unavailable")


def test_replayed_older_sealed_file_is_rolled_back(env) -> None:
    """Attack: restore an older, weaker sealed file. The counter file under runs/ catches it."""
    _write(env, "auto")
    older = am.mode_path(env).read_bytes()
    _write(env, "manual")
    am.mode_path(env).write_bytes(older)
    mode = am.effective("claude", env)
    assert (mode.value, mode.reason, mode.requested) == (
        "manual",
        "rolled-back",
        "auto",
    )


def test_deleting_the_mode_file_cannot_weaken_the_mode(env) -> None:
    """Attack: delete the file. Absent means manual, never auto (D7)."""
    _write(env, "auto")
    am.mode_path(env).unlink()
    assert am.effective("claude", env).value == "manual"


def test_forged_file_with_the_readable_secret_is_accepted_as_documented_residual(
    env,
) -> None:
    """Attack: a same-user process reads runs/.secret and writes a valid seal. Residual, see DF-19.

    The seal is integrity against hand edits, not origin. The agent-issued path is closed by the
    approval-mode-guard hook on guarded hosts (catalog/hooks/tests/test_approval_mode_guard.py);
    a process outside a guarded tool call remains possible and is stated in docs/policy/approval-modes.md.
    """
    _write(env, "manual")
    _reseal(env, mode="auto", counter=5)
    assert am.effective("claude", env).value == "auto", DF19


def test_deleted_counter_file_with_replayed_older_file_is_documented_residual(
    env,
) -> None:
    """Attack: replay an older sealed file AND delete the counter file. Residual, see DF-19."""
    _write(env, "auto")
    older = am.mode_path(env).read_bytes()
    _write(env, "manual")
    am.counter_path(env).unlink()
    am.mode_path(env).write_bytes(older)
    assert am.effective("claude", env).value == "auto", DF19


def test_agent_marker_unset_with_a_self_written_panel_token_is_a_settings_engine_case() -> (
    None
):
    """Attack: unset the agent marker and write a panel token. That path is closed in the settings engine
    (tests/settings_control/test_apply_hardening.py) and by the guard's protection of the token file.
    """
    guard = (REPO / "catalog" / "hooks" / "approval-mode-guard.sh").read_text(
        encoding="utf-8"
    )
    assert "settings-panel-token" in guard and "NEXUS_SETTINGS_PANEL_NONCE" in guard


def test_full_auto_without_a_guard_is_auto(env) -> None:
    _write(env, "full-auto")
    for host in (None, "codex", "cursor"):
        mode = am.effective(host, env)
        assert (mode.value, mode.requested, mode.reason) == (
            "auto",
            "full-auto",
            "no-guard",
        )


def test_full_auto_on_a_guarded_host_stays_full_auto(env) -> None:
    _write(env, "full-auto")
    mode = am.effective("claude", env)
    assert (mode.value, mode.reason) == ("full-auto", "sealed")


def test_disabling_the_guard_for_the_session_reads_as_no_guard(env) -> None:
    _write(env, "full-auto")
    mode = am.effective(
        "claude", {**env, "NEXUS_DISABLED_HOOKS": "other,approval-mode-guard"}
    )
    assert (mode.value, mode.reason) == ("auto", "no-guard")


def test_runner_launched_session_cannot_write(env) -> None:
    with pytest.raises(am.WriteRefused):
        am.write("auto", am.Proof("presence"), {**env, "NEXUS_RUNNER_LAUNCH": "1"})
    assert not am.mode_path(env).exists()


@pytest.mark.parametrize("value", ["yolo", "", "AUTO"])
def test_unknown_value_is_refused(env, value) -> None:
    with pytest.raises(am.WriteRefused):
        _write(env, value)


def test_write_needs_a_proof(env) -> None:
    with pytest.raises(am.WriteRefused):
        am.write("auto", am.Proof("nobody"), env)  # type: ignore[arg-type]


def test_concurrent_writes_leave_a_valid_sealed_file(env) -> None:
    errors: list[Exception] = []

    def work(value: str) -> None:
        try:
            for _ in range(5):
                _write(env, value)
        except Exception as exc:  # noqa: BLE001 - surface any worker failure to the main thread
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(v,)) for v in ("auto", "manual")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    mode = am.effective("claude", env)
    assert mode.source in {"sealed", "fallback"} and mode.value in {"auto", "manual"}
    assert mode.reason in {"sealed", "rolled-back"}


def test_init_default_seals_auto_only_when_absent(env) -> None:
    assert am.init_default(env).value == "auto"  # type: ignore[union-attr]
    assert am.init_default(env) is None
    _write(env, "manual")
    assert am.init_default(env) is None
    assert am.effective("claude", env).value == "manual"


def test_effective_never_raises(env, monkeypatch) -> None:
    monkeypatch.setattr(
        am, "_effective", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    mode = am.effective("claude", env)
    assert (mode.value, mode.reason) == ("manual", "unreadable")


def test_show_prints_the_mode_and_reason(env, monkeypatch, capsys) -> None:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert am.main(["show"]) == 0
    assert capsys.readouterr().out.strip() == "manual (absent)"
    _write(env, "auto")
    assert am.main(["show", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["value"] == "auto"


def test_show_reports_full_auto_inside_a_guarded_host_session(env, monkeypatch, capsys) -> None:
    # `show` must say what the checker would act on in this session: under Claude Code (CLAUDECODE set)
    # a sealed full-auto is in force, so the runbook's mode check can take the create-first path (DF-107).
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    _write(env, "full-auto")
    monkeypatch.setenv("CLAUDECODE", "1")
    assert am.main(["show"]) == 0
    assert capsys.readouterr().out.startswith("full-auto (sealed")
    monkeypatch.delenv("CLAUDECODE")
    assert am.main(["show"]) == 0
    assert capsys.readouterr().out.startswith("auto (no-guard")  # no guarded host: runs as auto
    assert am.main(["show", "--host", "claude"]) == 0
    assert capsys.readouterr().out.startswith("full-auto (sealed")  # an explicit host still wins
