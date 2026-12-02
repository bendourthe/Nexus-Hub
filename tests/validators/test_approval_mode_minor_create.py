"""Minor `record create` never proceeds without a captured answer; `full-auto` stops it.

Every minor run must carry `archive-minor` and `minor-close-pr`, both above the catalog
baseline, so the table's `baseline-limits-only` condition is false for every minor run. The
outcome is `ask` (the captured-answer flow, unchanged) in manual and auto, and `stop` (three
plain lines, nothing written) in full-auto.
"""

from __future__ import annotations

import pytest

from .test_completion_minor_record import SESSION, Minor, ck

import approval_mode as am  # noqa: E402

ALL_MODES = ["manual", "auto", "full-auto"]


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


@pytest.fixture
def bare(sealed_mode, tmp_path, monkeypatch, minor_git_seed):
    return Minor(tmp_path, monkeypatch, minor_git_seed)


def create(fx, capsys, session: str = SESSION):
    capsys.readouterr()
    code = ck.main(
        [
            "record",
            "create",
            "--minor",
            "v0.5",
            "--session",
            session,
            "--approvals",
            str(fx.approvals()),
            "--repo",
            str(fx.work),
        ]
    )
    out = capsys.readouterr()
    return code, out.out + out.err


@pytest.mark.parametrize("sealed_mode", ALL_MODES, indirect=True)
def test_minor_create_stops_only_in_full_auto_and_never_writes(
    sealed_mode, bare, capsys
) -> None:
    mode, _env = sealed_mode
    code, text = create(bare, capsys)
    stopped = code == 3 and text.startswith("STOPPED: action (create)")
    assert stopped == (mode == "full-auto"), (mode, text)
    if stopped:
        assert len(text.strip().splitlines()) == 3
    assert not bare.record_path().exists()


@pytest.mark.parametrize("sealed_mode", ["full-auto"], indirect=True)
def test_a_damaged_mode_file_reads_as_manual_and_asks(
    sealed_mode, bare, capsys
) -> None:
    _mode, env = sealed_mode
    am.mode_path(env).write_text("{", encoding="utf-8")
    code, text = create(bare, capsys)
    assert (
        code != 0 and not text.startswith("STOPPED") and not bare.record_path().exists()
    )


@pytest.mark.parametrize("sealed_mode", ["full-auto"], indirect=True)
def test_a_session_of_auto_and_a_pending_round_keep_the_captured_flow(
    sealed_mode, bare, capsys
) -> None:
    code, text = create(bare, capsys, session="auto")
    assert not text.startswith("STOPPED") and not bare.record_path().exists()
    bare.capture(SESSION, "fixture prior host prompt", at=0.0)
    assert bare.render(SESSION, "--approvals", str(bare.approvals())).returncode == 0
    code, text = create(bare, capsys)
    assert not text.startswith("STOPPED") and not bare.record_path().exists()


@pytest.mark.parametrize("sealed_mode", ["full-auto"], indirect=True)
def test_a_captured_answer_still_creates_the_run_in_full_auto(
    sealed_mode, bare, capsys
) -> None:
    approvals = str(bare.approvals())
    bare.paste(
        SESSION, "--approvals", approvals
    )  # the user's rendered, captured approval
    code, text = create(bare, capsys)
    assert code == 0 and text.startswith("RECORDED minor v0.5"), text
    assert bare.record_path().exists()
