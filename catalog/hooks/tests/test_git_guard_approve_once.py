"""Approve-once for a git command the git guard blocked (v4.15.28 Phase 2).

The owner's rule (2026-12-10): a guard needs an in-chat approve-once path, with no loops and
no repeat asks, and an agent must never grant itself the approval. These tests drive the
real git guard (both siblings, so every case is also a parity check) and the real user-prompt
hook core (`completion_gate.py capture`), with a throwaway home and runs directory. Every key
is a public fixture key; nothing reaches the real ~/.nexus-hub.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_HOOKS = Path(__file__).resolve().parent.parent
_REPO = _HOOKS.parent.parent
_SCRIPTS = _REPO / "scripts"
_HELPER_MODULES = ("git_guard_grant.py", "approval_binding.py", "approval_page.py")
_SESSION = "guard-session"
_FORCE = "git push --force-with-lease origin v4.15.27"
_HIDDEN = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}

sys.path.insert(0, str(_SCRIPTS))
import git_guard_grant

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git-guardrails requires git on PATH")


@pytest.fixture()
def home(tmp_path: Path) -> Path:
    h = tmp_path / "home"
    scripts = h / ".nexus-hub" / "scripts"
    scripts.mkdir(parents=True)
    for name in _HELPER_MODULES:
        shutil.copy2(_SCRIPTS / name, scripts / name)
    return h


def _env(home: Path, *, claude: bool = True) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if k not in ("NEXUS_RUNNER_LAUNCH", "CLAUDECODE", "NEXUS_GUARD_GIT_BYPASS", "NEXUS_PROTECTED_BRANCHES")}
    env["HOME"] = env["USERPROFILE"] = str(home)
    env["NEXUS_HUB_RUNS_DIR"] = str(home / ".nexus-hub" / "runs")
    if claude:
        env["CLAUDECODE"] = "1"
    return env


@pytest.fixture(params=["sh", "ps1"])
def guard(request, home: Path, tmp_path: Path):
    """Run one sibling of the git guard on a Bash payload; return (exit code, stderr)."""
    if request.param == "sh":
        prefix = [request.getfixturevalue("bash_bin"), str(_HOOKS / "git-guardrails.sh")]
    else:
        prefix = [request.getfixturevalue("powershell_bin"), "-NoProfile", "-File", str(_HOOKS / "git-guardrails.ps1")]
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)

    def _run(command: str, *, session: str | None = _SESSION, claude: bool = True) -> tuple[int, str]:
        body: dict[str, object] = {"tool_name": "Bash", "tool_input": {"command": command}}
        if session is not None:
            body["session_id"] = session
        done = subprocess.run(prefix, input=json.dumps(body), text=True, capture_output=True, cwd=str(work),
                              env=_env(home, claude=claude), timeout=120, check=False, **_HIDDEN)
        return done.returncode, done.stderr

    return _run


@pytest.fixture()
def say(home: Path):
    """Submit one user prompt through the real capture hook core; return its parsed stdout, if any."""
    def _say(prompt: str, *, session: str = _SESSION) -> dict | None:
        payload = {"hook_event_name": "UserPromptSubmit", "session_id": session, "prompt": prompt}
        done = subprocess.run([sys.executable, "-B", str(_SCRIPTS / "completion_gate.py"), "capture"],
                              input=json.dumps(payload), text=True, capture_output=True, env=_env(home),
                              timeout=120, check=False, **_HIDDEN)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout) if done.stdout.strip() else None

    return _say


def _grants(home: Path) -> list[str]:
    folder = home / ".nexus-hub" / "runs" / "git-grants"
    return sorted(path.name.split("-")[0] for path in folder.glob("*.json")) if folder.is_dir() else []


# --------------------------------------------------------------------------- the shell flow (both siblings)


def test_an_approving_reply_allows_the_exact_command_once(guard, say, home: Path) -> None:
    code, err = guard(_FORCE)
    assert code == 2 and "BLOCKED" in err and "approves it in their next message" in err
    assert _grants(home) == ["pending"]
    shown = say("Approve")
    assert shown is not None and _FORCE in shown["systemMessage"] and "once" in shown["systemMessage"]
    assert shown["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert _grants(home) == ["grant"]
    code, err = guard(_FORCE)
    assert code == 0 and "ALLOWED ONCE" in err
    code, _err = guard(_FORCE)
    assert code == 2, "the grant is used up"


def test_a_grant_never_covers_a_different_command(guard, say) -> None:
    assert guard(_FORCE)[0] == 2
    say("approve")
    assert guard("git reset --hard HEAD~3")[0] == 2
    assert guard(_FORCE)[0] == 2, "a mismatched command spends the grant"


def test_a_grant_belongs_to_its_session(guard, say) -> None:
    assert guard(_FORCE)[0] == 2
    say("Approve")
    assert guard(_FORCE, session="another-session")[0] == 2
    assert guard(_FORCE)[0] == 0


def test_any_other_reply_shows_the_command_and_the_next_reply_may_approve(guard, say, home: Path) -> None:
    assert guard(_FORCE)[0] == 2
    shown = say("Why was that blocked?")
    assert shown is not None and _FORCE in shown["systemMessage"] and "approve it in your next message" in shown["systemMessage"]
    assert _grants(home) == ["pending"]
    say("Yes")
    assert guard(_FORCE)[0] == 0


def test_a_decline_drops_the_pending_command(guard, say, home: Path) -> None:
    assert guard(_FORCE)[0] == 2
    shown = say("No")
    assert shown is not None and "Declined" in shown["systemMessage"]
    assert _grants(home) == []
    assert guard(_FORCE)[0] == 2


def test_execution_indirection_is_never_approvable(guard, home: Path) -> None:
    code, err = guard("git -c core.hooksPath=/tmp/x status")
    assert code == 2 and "approves it in their next message" not in err
    assert _grants(home) == []


def _plant_grant(home: Path, command: str) -> None:
    """Write a real grant for `command`, as the user-prompt hook would after an Approve."""
    import approval_binding

    runs = home / ".nexus-hub" / "runs"
    secret = approval_binding.run_secret(runs, create=True)
    git_guard_grant.guard(runs, secret, _SESSION, command)
    git_guard_grant.observe_prompt(runs, secret, _SESSION, "Approve")
    assert _grants(home) == ["grant"]


def test_a_grant_never_releases_an_indirection_in_the_same_command(guard, home: Path) -> None:
    """v4.15.29 T004: approve-once applies only when every matched check is approvable."""
    mixed = "git -c core.fsmonitor=x reset --hard"
    _plant_grant(home, mixed)
    code, err = guard(mixed)
    assert code == 2 and "filesystem-monitor" in err and "ALLOWED ONCE" not in err
    assert _grants(home) == ["grant"], "a non-approvable match leaves the grant unconsumed"


def test_a_global_option_command_is_approved_once_then_blocked_again(guard, say) -> None:
    """The owner's v4.15.28 repro: `git -C <path> clean -fdX` is blocked, then allowed once."""
    command = 'git -C "C:/a b" clean -fdX'
    code, err = guard(command)
    assert code == 2 and "Clean -f" in err and "approves it in their next message" in err
    say("Approve")
    assert guard(command)[0] == 0
    assert guard(command)[0] == 2


def test_the_accepted_false_block_clears_with_one_grant(guard, say) -> None:
    """Quoted text that names a destructive command is blocked by the net; one Approve clears it."""
    command = 'git log --grep "reset --hard"'
    assert guard(command)[0] == 2
    say("Approve")
    assert guard(command)[0] == 0


def test_outside_claude_code_or_without_a_session_nothing_changes(guard, home: Path) -> None:
    code, err = guard(_FORCE, claude=False)
    assert code == 2 and "approves it in their next message" not in err
    code, err = guard(_FORCE, session=None)
    assert code == 2 and "approves it in their next message" not in err
    assert _grants(home) == []


# --------------------------------------------------------------------------- the helper's rules (in process)

_SECRET = bytes(range(32))  # Public deterministic fixture key, never a production secret.


def test_an_expired_grant_is_refused_and_spent(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0) is False
    git_guard_grant.observe_prompt(runs, _SECRET, _SESSION, "Approve", now=1001.0)
    late = 1001.0 + git_guard_grant.GRANT_SECONDS + 1
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=late) is False
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=late + 1) is False


def test_a_pending_command_shown_too_long_ago_is_dropped(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0)
    late = 1000.0 + git_guard_grant.PENDING_SECONDS + 1
    assert git_guard_grant.observe_prompt(runs, _SECRET, _SESSION, "Approve", now=late) is None
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=late + 1) is False


def test_a_forged_or_altered_grant_is_refused(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    path = runs / "git-grants" / ("grant-" + git_guard_grant.hashlib.sha256(_SESSION.encode()).hexdigest() + ".json")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"session": _SESSION, "command_sha256": git_guard_grant.command_digest(_FORCE),
                                "expires": 9e18, "mac": "0" * 64}), encoding="utf-8")
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0) is False


@pytest.mark.parametrize("reply", ["go on, but first run the tests", "Approve?", "not yet", "wait"])
def test_only_a_reply_that_means_yes_approves(tmp_path: Path, reply: str) -> None:
    runs = tmp_path / "runs"
    git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0)
    message = git_guard_grant.observe_prompt(runs, _SECRET, _SESSION, reply, now=1001.0)
    assert message is not None and "is waiting" in message
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1002.0) is False


def test_both_shells_digest_the_same_command() -> None:
    assert git_guard_grant.command_digest(_FORCE + "\r\n") == git_guard_grant.command_digest(_FORCE)


@pytest.mark.parametrize("reply", ["I approve", "ok do it", "yes, go ahead", "sure"])
def test_a_reply_that_means_yes_grants_once_v41530(tmp_path: Path, reply: str) -> None:
    """v4.15.30: any reply that means a plain yes grants the blocked command once."""
    runs = tmp_path / "runs"
    git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0)
    message = git_guard_grant.observe_prompt(runs, _SECRET, _SESSION, reply, now=1001.0)
    assert message is not None and "approved this exact git command once" in message
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1002.0) is True
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1003.0) is False


@pytest.mark.parametrize("reply", ["no", "no thanks", "I do not approve"])
def test_a_reply_that_means_no_drops_the_command_v41530(tmp_path: Path, reply: str) -> None:
    runs = tmp_path / "runs"
    git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0)
    message = git_guard_grant.observe_prompt(runs, _SECRET, _SESSION, reply, now=1001.0)
    assert message is not None and "Declined" in message
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1002.0) is False
