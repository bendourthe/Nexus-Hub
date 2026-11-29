"""`record answer`, `supplement-scope`, `permit-outputs` and `amend-minor` follow the mode's stop rows.

Their `proceed` rows depend on a condition the checker cannot prove (the evidence behind a
blocker answer, the approved write paths, the approved plan's literal actions), so each fact is
left unevaluated and the table falls to its `otherwise` row. The outcome is therefore `ask`
(the captured-answer flow, unchanged) or `stop` (three plain lines, nothing written). None of
the four ever proceeds without a captured answer; there is no signed variant for them.
"""

from __future__ import annotations

import pytest

from .test_m5_manifest_permission import (  # noqa: F401
    MINOR,
    SESSION,
    VERSION,
    _cli,
    ck,
    permit_case,
)

import approval_mode as am  # noqa: E402

ALL_MODES = ["manual", "auto", "full-auto"]
CATEGORIES = [
    "approval-not-covered",
    "unreproducible-red-check",
    "user-edit-guard",
    "destructive-outside-approval",
    "ci-security-change",
    "no-progress",
    "record-tampered",
    "platform-unavailable",
]
ALWAYS_STOP_IN_AUTO = {
    "user-edit-guard",
    "destructive-outside-approval",
    "record-tampered",
}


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


def invocation(fx, action: str, session: str = SESSION) -> list[str]:
    base = ["--minor", MINOR, "--session", session, "--repo", str(fx.work)]
    if action == "answer":
        return ["record", "answer", *base, "--blocker", "0"]
    if action == "supplement-scope":
        return [
            "record",
            "supplement-scope",
            *base,
            "--member",
            VERSION,
            "--merge",
            "0" * 40,
        ]
    if action == "permit-outputs":
        outputs = fx.tmp / "outputs.json"
        outputs.write_text('{"write_paths": ["MANIFEST.sha256"]}', encoding="utf-8")
        return [
            "record",
            "permit-outputs",
            *base,
            "--member",
            VERSION,
            "--outputs",
            str(outputs),
        ]
    amendment = fx.tmp / "amendment.json"
    amendment.write_text("{}", encoding="utf-8")
    return ["record", "amend-minor", *base, "--amendment", str(amendment)]


def with_blocker(fx, category: str) -> None:
    record = fx.record()
    record["blockers"] = [
        {"category": category, "open": True, "why": "fixture", "purpose": "fixture"}
    ]
    fx.write_record(record, resign=True)


def run(fx, capsys, action: str, *extra: str, session: str = SESSION):
    code, out, err = _cli(capsys, *invocation(fx, action, session), *extra)
    return code, out + err


def stopped(code: int, text: str, action: str) -> bool:
    return code == 3 and text.startswith(f"STOPPED: action ({action})")


@pytest.mark.parametrize("sealed_mode", ALL_MODES, indirect=True)
@pytest.mark.parametrize("category", CATEGORIES)
def test_answer_follows_the_stop_rows_of_the_category(
    sealed_mode, permit_case, capsys, category
) -> None:
    mode, _env = sealed_mode
    fx = permit_case[0]
    with_blocker(fx, category)
    before = fx.record()
    code, text = run(fx, capsys, "answer")
    expect_stop = (mode == "full-auto") or (
        mode == "auto" and category in ALWAYS_STOP_IN_AUTO
    )
    assert stopped(code, text, "answer") == expect_stop, (mode, category, text)
    if expect_stop:
        assert len(text.strip().splitlines()) == 3
    assert fx.record() == before


@pytest.mark.parametrize("sealed_mode", ALL_MODES, indirect=True)
@pytest.mark.parametrize(
    "action", ["supplement-scope", "permit-outputs", "amend-minor"]
)
def test_conditional_actions_stop_only_in_full_auto(
    sealed_mode, permit_case, capsys, action
) -> None:
    mode, _env = sealed_mode
    fx = permit_case[0]
    before = fx.record()
    code, text = run(fx, capsys, action)
    assert stopped(code, text, action) == (mode == "full-auto"), (mode, action, text)
    assert fx.record() == before


@pytest.mark.parametrize("sealed_mode", ["full-auto"], indirect=True)
@pytest.mark.parametrize(
    "action", ["answer", "supplement-scope", "permit-outputs", "amend-minor"]
)
def test_a_damaged_mode_file_reads_as_manual_and_never_stops(
    sealed_mode, permit_case, capsys, action
) -> None:
    _mode, env = sealed_mode
    fx = permit_case[0]
    if action == "answer":
        with_blocker(fx, "record-tampered")
    am.mode_path(env).write_text("{", encoding="utf-8")
    before = fx.record()
    code, text = run(fx, capsys, action)
    assert not stopped(code, text, action) and fx.record() == before


@pytest.mark.parametrize("sealed_mode", ["full-auto"], indirect=True)
@pytest.mark.parametrize(
    "action", ["answer", "supplement-scope", "permit-outputs", "amend-minor"]
)
def test_text_and_an_auto_session_keep_the_captured_flow(
    sealed_mode, permit_case, capsys, action
) -> None:
    fx = permit_case[0]
    if action == "answer":
        with_blocker(fx, "record-tampered")
    before = fx.record()
    code, text = run(fx, capsys, action, "--text", "an answer")
    assert not stopped(code, text, action)
    code, text = run(fx, capsys, action, session="auto")
    assert not stopped(code, text, action)
    assert fx.record() == before


@pytest.mark.parametrize("sealed_mode", ["full-auto"], indirect=True)
def test_a_pending_round_keeps_the_captured_flow(
    sealed_mode, permit_case, capsys
) -> None:
    fx = permit_case[0]
    fx.capture(SESSION, "fixture prior host prompt", at=0.0)
    assert fx.render(SESSION, "--action", "pause").returncode == 0  # a round for this minor is now pending
    before = fx.record()
    code, text = run(fx, capsys, "supplement-scope")
    assert not stopped(code, text, "supplement-scope") and fx.record() == before


@pytest.mark.parametrize("sealed_mode", ["full-auto"], indirect=True)
def test_none_of_the_four_ever_writes_without_a_captured_answer(
    sealed_mode, permit_case, capsys
) -> None:
    fx = permit_case[0]
    before = fx.record()
    for action in ("supplement-scope", "permit-outputs", "amend-minor"):
        code, _text = run(fx, capsys, action)
        assert code != 0
    assert fx.record() == before
