"""Tests for the completion-gate and approval-capture hooks (v4.13.2 Phase 4).

Both adapters are thin: they call the installed core
`~/.nexus-hub/scripts/completion_gate.py`. Each test installs that core into a
throwaway home beside a STUB checker whose verdict comes from the environment, so
the gate's own decisions are tested without building git fixtures (the real
checker has its own suite in tests/validators/test_check_plan_completion.py).

The `run` fixture is parametrized over both implementations, so every behavioral
assertion is also a `.sh` / `.ps1` parity assertion.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
REPO = HOOKS.parents[1]
CORE = REPO / "scripts" / "completion_gate.py"
SESSION = "gate-session"

STUB_CHECKER = '''
# Unit-only gate-status API: no key, HMAC, signed authority or native history.
import json
from pathlib import Path
from types import SimpleNamespace

class Malformed(ValueError):
    pass

def resolve_plan_controller(path, session=None):
    import os
    if os.environ.get("GATE_STUB_UNVERIFIED"):
        raise Malformed("unit fixture: record cannot be verified")
    record = json.loads(Path(path).read_text(encoding="utf-8"))
    if record.get("schema") != 1 or record.get("session_id") != session:
        raise Malformed("unit fixture owner mismatch")
    return SimpleNamespace(root=Path(record["repo_root"])), record

def main():
    import json, os, sys
    log = os.environ.get("GATE_STUB_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(sys.argv[1:]) + "\\n")
    command = sys.argv[1]
    if command == "check":
        print(os.environ.get("GATE_STUB_LINE", "INCOMPLETE: task.T002 gaps.version"))
        sys.exit(int(os.environ.get("GATE_STUB_RC", "1")))
    if command == "score":
        print(os.environ.get("GATE_STUB_SCORE", "3 abc -"))
        sys.exit(0)
    sys.exit(3)

if __name__ == "__main__":
    main()
'''


class Home:
    def __init__(self, tmp: Path) -> None:
        self.root = tmp / "home"
        self.scripts = self.root / ".nexus-hub" / "scripts"
        self.runs = self.root / ".nexus-hub" / "runs"
        self.repo = tmp / "repo"
        self.log = tmp / "checker.log"
        self.scripts.mkdir(parents=True)
        self.runs.mkdir(parents=True)
        self.repo.mkdir()
        shutil.copy(CORE, self.scripts / "completion_gate.py")
        shutil.copy(REPO / "scripts" / "nexus_process.py", self.scripts / "nexus_process.py")
        shutil.copy(REPO / "scripts" / "hook_continuation.py", self.scripts / "hook_continuation.py")
        (self.scripts / "check_plan_completion.py").write_text(STUB_CHECKER, encoding="utf-8")
        record = {"schema": 1, "session_id": SESSION, "repo_root": str(self.repo),
                  "plan": "docs/releases/v0/v0.2/plans/v0.2.0-demo.md"}
        (self.runs / "abc.json").write_text(json.dumps(record), encoding="utf-8")

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("NEXUS_", "GATE_STUB"))}
        env.update(HOME=str(self.root), USERPROFILE=str(self.root), GATE_STUB_LOG=str(self.log))
        env.update(extra)
        return env

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def home(tmp_path: Path) -> Home:
    return Home(tmp_path)


@pytest.fixture(params=["sh", "ps1"])
def run(request, bash_bin: str, powershell_bin: str, home: Home):
    def _run(hook: str, payload: dict | str, cwd: Path | None = None, **env: str):
        if request.param == "sh":
            argv = [bash_bin, str(HOOKS / f"{hook}.sh")]
        else:
            argv = [powershell_bin, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HOOKS / f"{hook}.ps1")]
        body = payload if isinstance(payload, str) else json.dumps(payload)
        return subprocess.run(argv, input=body, text=True, capture_output=True, cwd=str(cwd or home.repo),
                              env=home.env(**env), timeout=120, check=False)

    return _run


def claude_stop(**extra) -> dict:
    return {"hook_event_name": "Stop", "session_id": SESSION, "stop_hook_active": False, **extra}


def test_incomplete_run_blocks_with_top_level_decision(run) -> None:
    result = run("completion-gate", claude_stop())
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["decision"] == "block"
    assert "task.T002 gaps.version" in out["reason"]


def test_stop_hook_active_never_releases(run) -> None:
    result = run("completion-gate", claude_stop(stop_hook_active=True))
    assert json.loads(result.stdout)["decision"] == "block"


@pytest.mark.parametrize(
    ("payload", "key", "value"),
    [
        ({"hook_event_name": "stop", "conversation_id": SESSION, "cursor_version": "2.4", "loop_count": 0},
         "followup_message", None),
        ({"hook_event_name": "AfterAgent", "session_id": SESSION}, "decision", "deny"),
    ],
    ids=["cursor", "gemini-cli"],
)
def test_payload_shape_selects_the_documented_format(run, payload: dict, key: str, value) -> None:
    out = json.loads(run("completion-gate", payload).stdout)
    assert key in out
    if value is not None:
        assert out[key] == value


def test_kimi_payload_continues_with_exit_2(run) -> None:
    payload = {"hook_event_name": "Stop", "session_id": SESSION, "session_title": "t", "client_type": "cli", "cwd": "."}
    result = run("completion-gate", payload)
    assert result.returncode == 2
    assert result.stdout.strip() == ""
    assert "task.T002" in result.stderr


@pytest.mark.parametrize(
    ("fmt", "probe"),
    [
        ("vscode-hook-specific-output", lambda o: o["hookSpecificOutput"]["decision"] == "block"),
        ("antigravity-continue", lambda o: o["decision"] == "continue"),
    ],
)
def test_explicit_format_overrides_inference(run, fmt: str, probe) -> None:
    result = run("completion-gate", claude_stop(), NEXUS_GATE_FORMAT=fmt)
    assert probe(json.loads(result.stdout))


@pytest.mark.parametrize(("rc", "line"), [("0", "PLAN COMPLETE p h n"), ("3", "BLOCKED: no-progress"), ("4", "PAUSED")])
def test_terminal_verdicts_allow_the_stop(run, rc: str, line: str) -> None:
    result = run("completion-gate", claude_stop(), GATE_STUB_RC=rc, GATE_STUB_LINE=line)
    assert result.returncode == 0
    assert result.stdout.strip() == ""


def test_other_session_is_never_touched(run, home: Home) -> None:
    result = run("completion-gate", claude_stop(session_id="someone-else"))
    assert result.returncode == 0
    assert result.stdout.strip() == ""
    assert home.calls() == []
    assert result.stderr.strip() == ""


def test_malformed_payload_is_ignored(run) -> None:
    result = run("completion-gate", "not json")
    assert result.returncode == 0
    assert result.stdout.strip() == ""
    assert result.stderr.strip() == ""


def test_no_progress_releases_and_writes_a_blocker(run, home: Home) -> None:
    decisions = [run("completion-gate", claude_stop()).stdout.strip() for _ in range(4)]
    assert all(json.loads(d)["decision"] == "block" for d in decisions[:3])
    assert decisions[3] == ""
    blocks = [c for c in home.calls() if c[:2] == ["record", "block"]]
    assert blocks and "no-progress" in blocks[0]


def test_unverifiable_record_blocks_once_then_allows(run, home: Home) -> None:
    # A record the agent may not edit and the gate cannot verify must never trap
    # the session: report once, then let every later stop through.
    first = run("completion-gate", claude_stop(), GATE_STUB_UNVERIFIED="1")
    assert first.returncode == 0, first.stderr
    assert json.loads(first.stdout)["decision"] == "block"
    assert "Plan controller verification failed" in first.stdout
    for _ in range(2):
        again = run("completion-gate", claude_stop(stop_hook_active=True), GATE_STUB_UNVERIFIED="1")
        assert again.returncode == 0, again.stderr
        assert again.stdout.strip() == "", "a reported unverifiable record must not block again"
        assert "allowing stop" in again.stderr and "record retire" in again.stderr


def test_unverifiable_record_blocks_again_after_it_changes(run, home: Home) -> None:
    assert json.loads(run("completion-gate", claude_stop(), GATE_STUB_UNVERIFIED="1").stdout)["decision"] == "block"
    path = home.runs / "abc.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["note"] = "changed"
    path.write_text(json.dumps(record), encoding="utf-8")
    changed = run("completion-gate", claude_stop(), GATE_STUB_UNVERIFIED="1")
    assert json.loads(changed.stdout)["decision"] == "block"


def test_unknown_schema_blocks_once_then_allows(run, home: Home) -> None:
    path = home.runs / "abc.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["schema"] = 9
    path.write_text(json.dumps(record), encoding="utf-8")
    assert json.loads(run("completion-gate", claude_stop()).stdout)["decision"] == "block"
    assert run("completion-gate", claude_stop()).stdout.strip() == ""


def test_malformed_plan_writes_record_tampered(run, home: Home) -> None:
    result = run("completion-gate", claude_stop(), GATE_STUB_RC="2", GATE_STUB_LINE="error")
    assert result.returncode == 0
    assert any("record-tampered" in c for c in home.calls() if c[:2] == ["record", "block"])


def test_missing_checker_allows_the_stop(run, home: Home) -> None:
    (home.scripts / "check_plan_completion.py").unlink()
    result = run("completion-gate", claude_stop())
    assert result.returncode == 0
    assert result.stdout.strip() == ""
    assert "allowing stop" in result.stderr


def test_missing_pending_owner_bundle_is_visible_without_consuming_state(run, home: Home) -> None:
    session = "pending-observer-unit-fixture"
    marker = home.runs / "questions" / (hashlib.sha256(session.encode()).hexdigest() + ".json")
    marker.parent.mkdir()
    marker.write_text("{}", encoding="utf-8")  # An untrusted lookup hint, not authority.
    record = home.runs / "abc.json"
    before = record.read_bytes(), marker.read_bytes()
    result = run("completion-gate", claude_stop(session_id=session))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""
    assert "native helper bundle unavailable (approval_binding)" in result.stderr
    assert "native run remains unresolved" in result.stderr
    assert (record.read_bytes(), marker.read_bytes()) == before
    assert home.calls() == []
    assert list(home.runs.glob("*.gate.json")) == []


@pytest.mark.parametrize("control", [("NEXUS_DISABLED_HOOKS", "completion-gate"), ("NEXUS_HOOK_PROFILE", "minimal")])
def test_runtime_controls_disable_the_gate(run, home: Home, control: tuple[str, str]) -> None:
    result = run("completion-gate", claude_stop(), **{control[0]: control[1]})
    assert result.returncode == 0
    assert result.stdout.strip() == ""
    assert home.calls() == []


def test_a_planted_core_in_the_repository_never_runs(run, home: Home) -> None:
    marker = home.repo / "planted-ran"
    planted = home.repo / "scripts"
    planted.mkdir()
    (planted / "completion_gate.py").write_text(
        f"open({str(marker)!r}, 'w').write('x')\n", encoding="utf-8"
    )
    run("completion-gate", claude_stop(), cwd=home.repo)
    assert not marker.exists()


def _captured(home: Home) -> list[dict]:
    path = home.runs / "prompts" / f"{hashlib.sha256(SESSION.encode()).hexdigest()}.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_capture_stores_digests_not_text(run, home: Home) -> None:
    prompt = "Yes, push and merge.\nAlso release v0.2.0."
    result = run("approval-capture", {"hook_event_name": "UserPromptSubmit", "session_id": SESSION, "prompt": prompt})
    assert result.returncode == 0
    assert result.stdout.strip() == ""
    entries = _captured(home)
    assert entries and entries[0]["session"] == SESSION
    whole = hashlib.sha256(b"Yes, push and merge. Also release v0.2.0.").hexdigest()
    assert entries[0]["prompt"] == whole
    # WN-9: a line inside a longer prompt is never stored, so it can never back an approval.
    line = hashlib.sha256(b"Also release v0.2.0.").hexdigest()
    assert line not in json.dumps(entries)
    assert "release" not in json.dumps(entries)


def test_capture_skips_a_runner_launched_session(run, home: Home) -> None:
    payload = {"hook_event_name": "UserPromptSubmit", "session_id": SESSION,
               "prompt": "Approve /implement v0.2.0 (approval ABCDEFGH)"}
    result = run("approval-capture", payload, NEXUS_RUNNER_LAUNCH="1")
    assert result.returncode == 0, result.stderr
    assert _captured(home) == []
    # The same prompt from the user's own session is captured.
    assert run("approval-capture", payload).returncode == 0
    assert len(_captured(home)) == 1


@pytest.mark.parametrize("impl", ["sh", "ps1"])
def test_runner_launched_capture_drains_a_large_payload(
    impl: str, bash_bin: str, powershell_bin: str, home: Home
) -> None:
    # subprocess.run swallows a broken stdin pipe, so write the payload directly:
    # a hook that exits without reading it breaks the host's pipe above the buffer size.
    argv = (
        [bash_bin, str(HOOKS / "approval-capture.sh")]
        if impl == "sh"
        else [powershell_bin, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
              str(HOOKS / "approval-capture.ps1")]
    )
    body = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": SESSION,
                       "prompt": "x" * 400_000}).encode("utf-8")
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, cwd=str(home.repo),
                            env=home.env(NEXUS_RUNNER_LAUNCH="1"))
    try:
        assert proc.stdin is not None
        proc.stdin.write(body)
        proc.stdin.close()
    finally:
        rc = proc.wait(timeout=120)
    assert rc == 0
    assert _captured(home) == []


def test_cursor_capture_answers_with_continue(run) -> None:
    payload = {"hook_event_name": "beforeSubmitPrompt", "conversation_id": SESSION, "cursor_version": "2.4",
               "prompt": "go"}
    assert json.loads(run("approval-capture", payload).stdout) == {"continue": True}


def test_capture_is_disabled_by_name(run, home: Home) -> None:
    run("approval-capture", {"session_id": SESSION, "prompt": "go"}, NEXUS_DISABLED_HOOKS="approval-capture")
    assert _captured(home) == []


def test_plugin_format_answers_continue(run) -> None:
    out = json.loads(run("completion-gate", claude_stop(), NEXUS_GATE_FORMAT="plugin").stdout)
    assert out == {"decision": "continue", "reason": out["reason"]}
    assert "task.T002" in out["reason"]


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell console input encoding")
@pytest.mark.parametrize("hook", ["completion-gate", "approval-capture"])
def test_ps1_hooks_work_under_a_utf8_console_input_encoding(
    powershell_bin: str, home: Home, tmp_path: Path, hook: str
) -> None:
    """Regression (v4.13.2 PR #365): on the hosted Windows runner the console input encoding
    is UTF-8, reading the payload through [Console]::In left a byte-order mark the core could
    not parse, and both hooks silently did nothing."""
    source = (HOOKS / f"{hook}.ps1").read_text(encoding="utf-8")
    anchor = "$psi = New-Object System.Diagnostics.ProcessStartInfo"
    assert source.count(anchor) == 1
    forced = "[Console]::InputEncoding = New-Object System.Text.UTF8Encoding($true)\n" + anchor
    copy = tmp_path / f"{hook}.ps1"
    copy.write_text(source.replace(anchor, forced), encoding="utf-8")
    payload = claude_stop() if hook == "completion-gate" else {
        "hook_event_name": "UserPromptSubmit", "session_id": SESSION, "prompt": "Approve the full run."}
    result = subprocess.run(
        [powershell_bin, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(copy)],
        input=json.dumps(payload), text=True, capture_output=True, cwd=str(home.repo),
        env=home.env(), timeout=120, check=False,
    )
    assert result.returncode == 0, result.stderr
    if hook == "completion-gate":
        assert json.loads(result.stdout)["decision"] == "block"
    else:
        assert list((home.runs / "prompts").glob("*.jsonl")), "no approval digest was captured"


# --------------------------------------------------------------------------- git approvals at the turn end (v4.17.4)

_CLEAN = "git clean -fdX"


def _git_grant(home: Home, monkeypatch: pytest.MonkeyPatch, *, approve: bool):
    """A waiting git command in the home's runs folder, approved by the user when asked."""
    for name in ("git_guard_grant.py", "approval_binding.py", "approval_page.py"):
        shutil.copy(REPO / "scripts" / name, home.scripts / name)
    monkeypatch.syspath_prepend(str(REPO / "scripts"))
    import approval_binding
    import git_guard_grant

    secret = approval_binding.run_secret(home.runs, create=True)
    git_guard_grant.guard(home.runs, secret, SESSION, _CLEAN)
    if approve:
        git_guard_grant.observe_prompt(home.runs, secret, SESSION, "Approve")
    return git_guard_grant


def _entries(home: Home, kind: str) -> list[Path]:
    return list((home.runs / "git-grants").glob(f"{kind}-*.json"))


@pytest.mark.parametrize(("rc", "blocked"), [("1", True), ("0", False)])
def test_turn_end_ends_an_unused_git_approval_and_says_so(
    run, home: Home, monkeypatch: pytest.MonkeyPatch, rc: str, blocked: bool
) -> None:
    """The notice joins the gate's own decision, so the output stays one JSON object."""
    _git_grant(home, monkeypatch, approve=True)
    result = run("completion-gate", claude_stop(), CLAUDECODE="1", GATE_STUB_RC=rc)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert _CLEAN in out["systemMessage"] and "not used" in out["systemMessage"]
    assert ("decision" in out) is blocked
    assert _entries(home, "grant") == []


def test_turn_end_ends_an_unused_approval_when_the_display_record_fails(
    home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Adversarial pass row 3: a display record that raises never keeps an unused approval."""
    grant = _git_grant(home, monkeypatch, approve=True)
    import completion_gate

    def held_open(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("the pending file is held open")

    monkeypatch.setenv("NEXUS_HUB_RUNS_DIR", str(home.runs))
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.delenv("NEXUS_RUNNER_LAUNCH", raising=False)
    monkeypatch.setattr(grant, "observe_display", held_open)
    note = completion_gate._observe_git_turn_end({"hook_event_name": "Stop", "last_assistant_message": "Done."}, SESSION)
    assert note is not None and _CLEAN in note and "not used" in note
    assert _entries(home, "grant") == []


@pytest.mark.parametrize(("event", "claude"), [("SubagentStop", "1"), ("Stop", "")])
def test_only_a_claude_code_turn_end_ends_an_approval(
    run, home: Home, monkeypatch: pytest.MonkeyPatch, event: str, claude: str
) -> None:
    _git_grant(home, monkeypatch, approve=True)
    result = run("completion-gate", claude_stop(hook_event_name=event), CLAUDECODE=claude, GATE_STUB_RC="0")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""
    assert len(_entries(home, "grant")) == 1


def test_turn_end_records_the_command_the_closing_message_showed(
    run, home: Home, monkeypatch: pytest.MonkeyPatch
) -> None:
    helper = _git_grant(home, monkeypatch, approve=False)
    closing = f"Done.\n\n```\n{_CLEAN}\n```"
    result = run("completion-gate", claude_stop(last_assistant_message=closing), CLAUDECODE="1", GATE_STUB_RC="0")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""
    (path,) = _entries(home, "pending")
    assert json.loads(path.read_text(encoding="utf-8"))["closing"] == helper.command_digest(_CLEAN)
