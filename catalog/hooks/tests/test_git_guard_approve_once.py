"""Approve-once for a git command the git guard blocked (v4.15.28 Phase 2, v4.16.14, v4.17.4).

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
# The sentence both guards print when a command can be approved. Tests for its absence use it too, so a
# change of wording can never make them pass.
_HINT = ("To allow this exact command once: end your closing message with this exact command in a code block, "
         "put no text after it and ask nothing else in that message. Any later approving reply from the user "
         "allows it once in this folder; a decline cancels it.")
_REPEAT = "While it waits, end every later closing message the same way."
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

    def _run(command: str, *, session: str | None = _SESSION, claude: bool = True,
             cwd: str | None = None) -> tuple[int, str]:
        body: dict[str, object] = {"tool_name": "Bash", "tool_input": {"command": command}}
        if session is not None:
            body["session_id"] = session
        if cwd is not None:
            body["cwd"] = cwd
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
    assert code == 2 and "BLOCKED" in err and _HINT in err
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
    assert shown is not None and _FORCE in shown["systemMessage"] and "is waiting" in shown["systemMessage"]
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
    assert code == 2 and _HINT not in err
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
    assert code == 2 and "Clean -f" in err and _HINT in err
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
    assert code == 2 and _HINT not in err
    code, err = guard(_FORCE, session=None)
    assert code == 2 and _HINT not in err
    assert _grants(home) == []


# --------------------------------------------------------------------------- the helper's rules (in process)

_SECRET = bytes(range(32))  # Public deterministic fixture key, never a production secret.


def test_a_forged_or_altered_grant_is_refused(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    path = runs / "git-grants" / ("grant-" + git_guard_grant.hashlib.sha256(_SESSION.encode()).hexdigest() + ".json")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"session": _SESSION, "command_sha256": git_guard_grant.command_digest(_FORCE),
                                "items": [{}], "mac": "0" * 64}), encoding="utf-8")
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0) is False


@pytest.mark.parametrize("reply", ["go on, but first run the tests", "Approve?", "not yet", "wait"])
def test_only_a_reply_that_means_yes_approves(tmp_path: Path, reply: str) -> None:
    runs = tmp_path / "runs"
    git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0)
    message = git_guard_grant.observe_prompt(runs, _SECRET, _SESSION, reply)
    assert message is not None and "is waiting" in message
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1002.0) is False


def test_both_shells_digest_the_same_command() -> None:
    assert git_guard_grant.command_digest(_FORCE + "\r\n") == git_guard_grant.command_digest(_FORCE)


@pytest.mark.parametrize("reply", ["I approve", "ok do it", "yes, go ahead", "sure"])
def test_a_reply_that_means_yes_grants_once_v41530(tmp_path: Path, reply: str) -> None:
    """v4.15.30: any reply that means a plain yes grants the blocked command once."""
    runs = tmp_path / "runs"
    git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0)
    message = git_guard_grant.observe_prompt(runs, _SECRET, _SESSION, reply)
    assert message is not None and "approved this exact git command once" in message
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1002.0) is True
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1003.0) is False


@pytest.mark.parametrize("reply", ["no", "no thanks", "I do not approve"])
def test_a_reply_that_means_no_drops_the_command_v41530(tmp_path: Path, reply: str) -> None:
    runs = tmp_path / "runs"
    git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1000.0)
    message = git_guard_grant.observe_prompt(runs, _SECRET, _SESSION, reply)
    assert message is not None and "Declined" in message
    assert git_guard_grant.guard(runs, _SECRET, _SESSION, _FORCE, now=1002.0) is False


# --------------------------------------------------------------------------- v4.17.4: approvals without a time limit
#
# On 2026-12-31 the owner approved one `git clean -fdX` four times before it ran, because every
# reply arrived more than 15 minutes after the command was last shown. No time limit remains;
# these cases cover the plan's Definition of Done items 1 to 8 and 10, and the v4.16.14 rules
# that stay (branch check, combined replies for a shown command).

_NAMES = ("fix/cursor-reset-countdown", "fix/codex-tabs-version-independent", "fix/portable-status-contract",
          "fix/settings-host-matrix", "fix/settings-multiwindow")
_COMBINED = "Approve, and plan the guard fix"
_CLEAN = "git clean -fdX"
_T0 = 1_000_000.0
_LATER = _T0 + 2 * 3600.0
# The start of a real background-task notification, as the host sent it on 2026-12-24.
_NOTIFICATION = ("<task-notification>\n<task-id>bk98xwov9</task-id>\n<status>completed</status>\n"
                 "<summary>Background command \"Approve\" completed (exit code 0)</summary>\n</task-notification>")


def _git(repo: Path, *args: str, stdin: str = "") -> str:
    """Run git plumbing in a fixture repository, without the machine's own git settings or hooks."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
                "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid"})
    done = subprocess.run(["git", "-C", str(repo), *args], input=stdin.encode(), capture_output=True, env=env,
                          timeout=60, check=True, **_HIDDEN)
    return done.stdout.decode().strip()


def _commit(repo: Path, message: str) -> str:
    return _git(repo, "commit-tree", _git(repo, "mktree"), "-m", message)


@pytest.fixture(scope="module")
def _repository(tmp_path_factory: pytest.TempPathFactory) -> Path:
    repo = tmp_path_factory.mktemp("template")
    _git(repo, "init", "-q", "-b", "main")
    base = _commit(repo, "base")
    _git(repo, "update-ref", "--stdin", stdin="".join(f"create refs/heads/{n} {base}\n" for n in ("main", *_NAMES)))
    return repo


@pytest.fixture()
def branches(tmp_path: Path, _repository: Path) -> Path:
    """A throwaway repository that holds the five branches of the 2026-12-24 command."""
    return Path(shutil.copytree(_repository, tmp_path / "a repo"))


def _move(repo: Path, name: str) -> None:
    _git(repo, "update-ref", f"refs/heads/{name}", _commit(repo, "new work"))


def _deletion(repo: Path) -> str:
    return f'cd "{repo.as_posix()}" && git branch -D {" ".join(_NAMES)}'


def _closing(command: str) -> str:
    return f"Nothing else changed.\n\n## Action needed\n\nReply with `Approve` to run:\n\n```\n{command}\n```"


class _Flow:
    """The helper's three entry points on one runs folder."""

    def __init__(self, runs: Path) -> None:
        self.runs = runs

    def block(self, command: str, at: float = _T0, **kw: object) -> bool:
        return git_guard_grant.guard(self.runs, _SECRET, _SESSION, command, now=at, **kw)

    def show(self, message: object) -> None:
        git_guard_grant.observe_display(self.runs, _SECRET, _SESSION, message)

    def reply(self, prompt: str, at: float | None = None) -> str | None:
        """`at` is ignored: a reply counts at any age."""
        return git_guard_grant.observe_prompt(self.runs, _SECRET, _SESSION, prompt)

    def end_turn(self) -> str | None:
        return git_guard_grant.end_turn(self.runs, _SECRET, _SESSION)

    def entry(self) -> dict | None:
        path = git_guard_grant._path(self.runs, "pending", _SESSION)
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def closing(self) -> object:
        return (self.entry() or {}).get("closing")


@pytest.fixture()
def flow(tmp_path: Path) -> _Flow:
    return _Flow(tmp_path / "runs")


@pytest.fixture()
def end_turn(home: Path):
    """End one turn through the real turn-end hook core; return its parsed output, if any."""
    def _end(message: str | None, *, event: str = "Stop") -> dict | None:
        payload: dict[str, object] = {"hook_event_name": event, "session_id": _SESSION, "stop_hook_active": False}
        if message is not None:
            payload["last_assistant_message"] = message
        done = subprocess.run([sys.executable, "-B", str(_SCRIPTS / "completion_gate.py"), "reconcile-stop"],
                              input=json.dumps(payload), text=True, capture_output=True, env=_env(home),
                              timeout=120, check=False, **_HIDDEN)
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout) if done.stdout.strip() else None

    return _end


def test_the_2026_12_31_replay_runs_at_the_first_reply(guard, say, end_turn) -> None:
    """Items 1 and 10: block, closing message, one reply, one run."""
    assert guard(_CLEAN)[0] == 2
    assert end_turn(_closing(_CLEAN)) is None
    shown = say("Approve")
    assert shown is not None and _CLEAN in shown["systemMessage"] and "approved this exact" in shown["systemMessage"]
    code, err = guard(_CLEAN)
    assert code == 0 and "ALLOWED ONCE" in err
    assert guard(_CLEAN)[0] == 2


def test_an_approval_two_hours_after_the_block_runs_once_in_its_folder(flow: _Flow, branches: Path,
                                                                      tmp_path: Path) -> None:
    """Item 1, with an injected clock and a throwaway repository."""
    assert flow.block(_CLEAN, _T0, cwd=str(branches)) is False
    flow.show(_closing(_CLEAN))
    assert "approved this exact" in (flow.reply("Approve") or "")
    assert flow.block(_CLEAN, _LATER, cwd=str(branches)) is True
    assert flow.block(_CLEAN, _LATER + 1, cwd=str(branches)) is False


def test_a_grant_is_refused_in_another_folder_and_both_are_named(flow: _Flow, branches: Path, tmp_path: Path) -> None:
    """Item 6."""
    other = Path(shutil.copytree(branches, tmp_path / "clone"))
    flow.block(_CLEAN, cwd=str(branches))
    flow.reply("Approve")
    notes: list[str] = []
    assert flow.block(_CLEAN, cwd=str(other), notes=notes) is False
    assert str(branches.resolve()) in notes[0] and str(other.resolve()) in notes[0]
    assert "another repository or folder" in notes[0]


def test_a_repository_git_cannot_name_is_never_approved(flow: _Flow, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(git_guard_grant, "_repository", lambda _folder: False)
    flow.block(_CLEAN)
    assert "could not be identified" in (flow.reply("Approve") or "")
    assert flow.block(_CLEAN) is False


def test_an_approval_not_used_in_its_turn_ends_and_the_user_is_told(guard, say, end_turn, home: Path) -> None:
    """Item 6, through the real turn-end hook core."""
    guard(_CLEAN)
    end_turn(_closing(_CLEAN))
    say("Approve")
    assert _grants(home) == ["grant"]
    assert end_turn("Done.", event="SubagentStop") is None and _grants(home) == ["grant"]
    ended = end_turn("Done.")
    assert ended is not None and _CLEAN in ended["systemMessage"] and "not used" in ended["systemMessage"]
    assert _grants(home) == [] and guard(_CLEAN)[0] == 2


def test_each_approval_is_a_new_grant(guard, say, end_turn) -> None:
    """Item 7: approve, use, approve, use, and the third run is blocked."""
    for _round in range(2):
        assert guard(_CLEAN)[0] == 2
        end_turn(_closing(_CLEAN))
        say("Approve")
        assert guard(_CLEAN)[0] == 0
    assert guard(_CLEAN)[0] == 2


@pytest.mark.parametrize(("reply", "allowed"), [("approve 2", (False, True)), ("approve 1", (True, False)),
                                               ("approve all", (True, True)), ("approve 1 and 2", (True, True))])
def test_two_waiting_commands_are_approved_by_name(flow: _Flow, reply: str, allowed: tuple[bool, bool]) -> None:
    """Item 4."""
    commands = ("git stash drop", _CLEAN)
    for command in commands:
        flow.block(command)
    listed = flow.reply("yes") or ""
    assert "Nothing" not in listed.split("waiting")[1] and "2 blocked git commands are waiting" in listed
    assert "1) git stash drop; 2) git clean -fdX" in listed
    assert "approved" in (flow.reply(reply) or "")
    # The approved ones run first; a command left out stays blocked.
    for position in sorted(range(2), key=lambda index: not allowed[index]):
        assert flow.block(commands[position]) is allowed[position]


@pytest.mark.parametrize("reply", ["yes", "approve 3", "Approve, and plan the guard fix"])
def test_two_waiting_commands_need_a_named_one(flow: _Flow, reply: str) -> None:
    flow.block("git stash drop")
    flow.block(_CLEAN)
    assert "are waiting" in (flow.reply(reply) or "")
    assert flow.block(_CLEAN) is False


def test_a_swapped_command_approves_nothing(flow: _Flow) -> None:
    """The closing message shows the first command and the guard stopped a second one in the same turn."""
    flow.block("git stash drop")
    flow.block("git reset --hard")
    flow.show(_closing("git stash drop"))
    message = flow.reply("Approve") or ""
    assert "git stash drop" in message and "git reset --hard" in message and "approved" not in message
    assert flow.block("git reset --hard") is False


@pytest.mark.parametrize("reply", ["go ahead", "run it", "yes please", "that's fine, do it", "sounds good, go",
                                   "go ahead and run it", "you can run it", "ok", "Ok, thanks", "great, thanks",
                                   "lgtm", "do it", "sure thing", "by all means", "works for me", "oui, vas-y",
                                   "you're good to go", "proceed", "yes, run the command", "approved, thank you"])
def test_any_approving_phrasing_approves_the_shown_command(flow: _Flow, reply: str) -> None:
    """Item 2."""
    flow.block(_CLEAN)
    flow.show(_closing(_CLEAN))
    assert "approved this exact" in (flow.reply(reply) or "")


@pytest.mark.parametrize("closing", [
    "Which folder should I look at next?", "Shall I publish the plan", "Please confirm the release.",
    "I need your OK to publish v4.17.0.", "This publishes the package:\n\n```\nnpm publish\n```",
    "```\ngit clean -fdX && echo done\n```", "```\ngit clean -fdX",
    f"Should I also delete main?\n\n```\n{_CLEAN}\n```", f"```\n{_CLEAN}\n```\n\nShall I?",
])
def test_a_yes_after_the_agent_asked_something_else_approves_nothing(flow: _Flow, closing: str) -> None:
    """Items 2 and 5: newest request wins, and a later quiet turn does not undo the question."""
    flow.block(_CLEAN)
    flow.show(closing)
    flow.show("The background check finished.")
    assert flow.closing() == "asked"
    message = flow.reply("great, thanks") or ""
    assert "asked you something else" in message and _CLEAN in message
    assert flow.block(_CLEAN) is False


@pytest.mark.parametrize("closing", ["Want me to publish the docs next.", "Fixed the typo.",
                                     "Docs are ready for publishing, sound good."])
def test_a_yes_after_a_closing_that_did_not_show_the_command_approves_nothing(flow: _Flow, closing: str) -> None:
    """Adversarial pass rows 1 and 2: a plain approval needs the last closing message to show the command."""
    flow.block(_CLEAN)
    flow.show(_closing(_CLEAN))
    flow.reply("also fix the typo in the README")
    flow.show(closing)
    message = flow.reply("yes") or ""
    assert "did not show this command" in message and _CLEAN in message
    assert flow.block(_CLEAN) is False
    flow.show(_closing(_CLEAN))
    assert "approved this exact" in (flow.reply("yes") or "")


def test_a_command_blocked_again_after_a_question_is_approvable(flow: _Flow) -> None:
    flow.block(_CLEAN)
    flow.show("Which folder should I look at next?")
    flow.reply("the first one")
    flow.block(_CLEAN)
    flow.show(_closing(_CLEAN))
    assert "approved this exact" in (flow.reply("Approve") or "")


def test_without_the_closing_text_a_later_reply_must_name_an_approval(flow: _Flow) -> None:
    flow.block(_CLEAN)
    assert "is waiting" in (flow.reply("why was that blocked?") or "")
    assert "does not say approve or yes" in (flow.reply("sounds good") or "")
    assert "approved this exact" in (flow.reply("yes") or "")


def test_an_unrelated_reply_keeps_the_command_waiting_at_any_age(flow: _Flow) -> None:
    flow.block(_CLEAN)
    flow.show(_closing(_CLEAN))
    for prompt in ("What is the weather like?", "and the other folder?", "summarize the run"):
        assert "is waiting" in (flow.reply(prompt) or "")
    assert "approved this exact" in (flow.reply("Approve") or "")


def _open_round(flow: _Flow, activated_at: float) -> None:
    """A sealed question marker and its pending round, as a render would leave them."""
    binding = git_guard_grant.approval_binding
    path = binding.pending_path(flow.runs, "round-key")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")
    binding._write_question_marker(flow.runs, _SECRET, _SESSION,
                                   {"key": "round-key", "nonce": "n", "last_activation_at": activated_at})


def test_a_round_shown_after_the_block_takes_the_reply(flow: _Flow) -> None:
    """Item 5."""
    flow.block(_CLEAN, _T0)
    _open_round(flow, _T0 + 1)
    assert "goes to the round" in (flow.reply("Approve") or "")
    assert flow.block(_CLEAN, _T0 + 2) is False
    flow.show(_closing(_CLEAN))
    assert "approved this exact" in (flow.reply("Approve") or ""), "the newer block wins again"


def test_a_round_older_than_the_block_does_not_take_the_reply(flow: _Flow) -> None:
    _open_round(flow, _T0 - 1)
    flow.block(_CLEAN, _T0)
    assert "approved this exact" in (flow.reply("Approve") or "")


def test_the_reply_that_approves_a_command_can_never_approve_a_round(guard, say, home: Path) -> None:
    """Item 5: the capture hook claims the prompt before it writes the grant."""
    binding = git_guard_grant.approval_binding
    guard(_CLEAN)
    assert "approved this exact" in say("Approve")["systemMessage"]
    runs = home / ".nexus-hub" / "runs"
    (event,) = binding.capture_events(runs, _SESSION)
    assert binding.event_available(runs, _SESSION, event) is False


def test_a_reply_already_used_grants_nothing(flow: _Flow) -> None:
    flow.block(_CLEAN)
    message = git_guard_grant.observe_prompt(flow.runs, _SECRET, _SESSION, "Approve", claim=lambda: False)
    assert "already used" in (message or "") and flow.block(_CLEAN) is False


def test_forget_removes_both_files(flow: _Flow) -> None:
    """Item 8."""
    flow.block(_CLEAN)
    flow.reply("Approve")
    flow.block("git stash drop")
    flow.block("git stash drop")
    folder = flow.runs / "git-grants"
    assert list(folder.glob("pending-*.json"))
    git_guard_grant.forget(flow.runs, _SESSION)
    assert not list(folder.glob("*.json"))
    git_guard_grant.forget(flow.runs, _SESSION)  # nothing left: still silent


@pytest.mark.parametrize("impl", ["sh", "ps1"])
@pytest.mark.parametrize(("hook", "payload", "removed"), [
    ("session-summary", {"hook_event_name": "SessionEnd"}, True),
    ("session-summary", {"hook_event_name": "Stop"}, False),
    ("session-start", {"hook_event_name": "SessionStart", "source": "resume"}, True),
    ("session-start", {"hook_event_name": "SessionStart", "source": "compact"}, False),
])
def test_a_session_end_or_resume_forgets_the_waiting_command(request, guard, home: Path, tmp_path: Path, impl: str,
                                                            hook: str, payload: dict, removed: bool) -> None:
    """Item 8, through both session hooks."""
    assert guard(_CLEAN)[0] == 2
    if impl == "sh":
        argv = [request.getfixturevalue("bash_bin"), str(_HOOKS / f"{hook}.sh")]
    else:
        argv = [request.getfixturevalue("powershell_bin"), "-NoProfile", "-File", str(_HOOKS / f"{hook}.ps1")]
    env = {**_env(home), "NEXUS_SESSION_DIGEST": "off", "NEXUS_HOME": str(home / ".nexus-hub")}
    work = tmp_path / "elsewhere"
    work.mkdir()
    done = subprocess.run(argv, input=json.dumps({**payload, "session_id": _SESSION}), text=True,
                          capture_output=True, cwd=str(work), env=env, timeout=120, check=False, **_HIDDEN)
    assert done.returncode == 0, done.stderr
    assert _grants(home) == ([] if removed else ["pending"])


def test_replaced_commands_are_named_in_the_next_message(flow: _Flow) -> None:
    """No waiting command disappears silently."""
    flow.block("git stash drop")
    flow.block("git stash clear")
    flow.reply("what is this?")
    flow.block(_FORCE)
    message = flow.reply("hello") or ""
    assert "No longer waiting" in message and "git stash drop" in message and "git stash clear" in message
    assert "git stash" not in (flow.reply("hello again") or "")


def test_a_damaged_entry_is_removed_silently(flow: _Flow) -> None:
    flow.block(_FORCE)
    path = git_guard_grant._path(flow.runs, "pending", _SESSION)
    body = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**body, "blocked_at": _T0 + 5}), encoding="utf-8")
    assert flow.reply("Approve") is None and flow.entry() is None


def test_a_moved_branch_keeps_a_deletion_blocked(guard, say, end_turn, home: Path, branches: Path) -> None:
    """The user is told which branch changed."""
    command = _deletion(branches)
    guard(command)
    end_turn(_closing(command))
    say("Approve")
    _move(branches, _NAMES[3])
    code, err = guard(command)
    assert code == 2 and "ALLOWED ONCE" not in err
    assert _NAMES[3] in err.split("BLOCKED", 1)[1].split("\n", 1)[1] and "changed" in err
    assert _HINT in err and _grants(home) == ["pending"]


@pytest.mark.parametrize("lost", ["branch", "repository"])
def test_an_uncheckable_branch_keeps_a_deletion_blocked(flow: _Flow, branches: Path, lost: str) -> None:
    """A branch that is gone, or a repository git cannot read, is not an unchanged branch."""
    command = _deletion(branches)
    flow.block(command)
    flow.reply("Approve")
    if lost == "branch":
        _git(branches, "update-ref", "-d", f"refs/heads/{_NAMES[2]}")
    else:
        (branches / ".git" / "HEAD").unlink()
    notes: list[str] = []
    assert flow.block(command, notes=notes) is False
    assert any("could not be checked again" in note for note in notes)


def test_the_working_directory_identifies_the_repository(guard, say, end_turn, branches: Path) -> None:
    """A deletion without `cd` uses the working directory the host reports."""
    command = f"git branch -D {_NAMES[0]}"
    guard(command, cwd=str(branches))
    end_turn(_closing(command))
    say("Approve")
    assert guard(command, cwd=str(branches))[0] == 0


@pytest.mark.parametrize("message", [
    None, "", "Run `git stash drop`?",
    "```\ngit stash drop && echo done\n```",                         # a longer command
    "```\ngit stash drop\n```\n\n```\ngit status\n```",               # not the last block
    "```\ngit stash drop\n```\n\nShall I?",                           # a question follows
    "<!-- hidden\n```\ngit stash drop\n```\n-->",
    "<details>\n\n```\ngit stash drop\n```\n</details>",
    "```\ngit stash drop",                                            # never closed
])
def test_only_the_exact_last_block_counts_as_shown(flow: _Flow, message: object) -> None:
    flow.block("git stash drop")
    flow.show(message)
    assert flow.closing() != git_guard_grant.command_digest("git stash drop")


@pytest.mark.parametrize(("command", "message"), [
    ("git stash drop", "Text\r\n\r\n```bash\r\ngit stash drop  \r\n```\r\n"),
    ("git stash drop", "1. Approve this:\n\n    ```\n    git stash drop\n    ```\n"),
    ("git reset --hard &&\n  git status", "~~~\ngit reset --hard &&\n  git status\n~~~"),
])
def test_an_exact_block_counts_as_shown(flow: _Flow, command: str, message: str) -> None:
    flow.block(command)
    flow.show(message)
    assert flow.closing() == git_guard_grant.command_digest(command)


def test_an_invisible_character_is_never_shown(flow: _Flow) -> None:
    command = "git stash drop\u200b"
    flow.block(command)
    flow.show(f"```\n{command}\n```")
    assert flow.closing() != git_guard_grant.command_digest(command)


def test_a_decline_drops_the_command(flow: _Flow) -> None:
    flow.block(_FORCE)
    assert "Declined" in (flow.reply("No") or "")
    assert flow.entry() is None


def test_a_host_notification_changes_nothing(flow: _Flow) -> None:
    flow.block(_FORCE)
    flow.show(_closing(_FORCE))
    before = flow.entry()
    assert flow.reply(_NOTIFICATION) is None
    assert flow.entry() == before


@pytest.mark.parametrize("event", ["SubagentStop", "PostToolUse"])
def test_only_the_end_of_a_turn_records_the_display(guard, end_turn, home: Path, event: str) -> None:
    guard(_FORCE)
    end_turn(_closing(_FORCE), event=event)
    path = next((home / ".nexus-hub" / "runs" / "git-grants").glob("pending-*.json"))
    assert "closing" not in json.loads(path.read_text(encoding="utf-8"))


_ACCEPTED = (_COMBINED, "Approve and plan the guard fix", "Approve, and then plan the guard fix",
             "Yes, go ahead and plan the fix", "Yes. Plan the guard fix", "Approve, and commit the docs",
             "Yes, please write the release notes.", "Approve, and implement the new help page.")
_REFUSED = (
    # Requests that touch the work being deleted, come first, hold back or change the command.
    "Approve, and publish the settings host matrix work", "Approve, and publish the matrix fix",
    "Approve, and commit the setting tests", "Approve, and commit the unsaved tests",
    "Approve, and plan a smaller cleanup", "Approve, and implement the safer plan",
    "Approve, and review whether everything is merged", "Approve, and plan the removal for january",
    "Approve, and plan differently", "yes, but keep the notes folder",
    "Go ahead and publish the release", "OK, fix the tests", "Ok thanks, commit the docs",
    "Approve, and delete the two merged ones", "Approve, and use --dry-run", "Approve, and run it tomorrow",
    "Yes, please ask me again tomorrow", "Yes, and make a backup beforehand", "OK, now show me the list",
    "Keep it, and finish the tests", "Approve, and drop the last two from the list",
    "Approve, I'd like the settings ones to survive", "Approve, keep the settings branches", "Yes, but wait",
    "Approve, and is it safe?", "Oui, et fais-le demain", "Approve the plan and write tests",
    "OK, continue and fix the tests", "Approve, and plan the fix, the settings stay",
    "Approve, and plan the fix; settings untouched", "Approve, and fix settings-multiwindow",
    "Approve, and review the branches", "Approve, and plan the fix tomorrow",
    "Approve, and publish everything except drafts", "Approve, and implement 3 items", "Approve, and explain why",
    "No, and plan the guard fix", "Approve, and plan the fix\nbut wait", "Approve, and plan the \u200bfix",
    "Approve, and fix the rest", "Approve, and plan " + "the fix " * 80, "Good, and plan the fix",
    "Approve, and plan the fix - not the settings")


@pytest.mark.parametrize("reply", _ACCEPTED)
def test_a_clear_approval_may_add_a_request(flow: _Flow, branches: Path, reply: str) -> None:
    """Item 3."""
    command = _deletion(branches)
    flow.block(command)
    flow.show(_closing(command))
    message = flow.reply(reply)
    assert message is not None and "approved this exact git command once" in message and "before" in message
    assert flow.block(command) is True


@pytest.mark.parametrize("reply", _REFUSED)
def test_a_reply_that_may_limit_the_command_approves_nothing(flow: _Flow, branches: Path, reply: str) -> None:
    command = _deletion(branches)
    flow.block(command)
    flow.show(_closing(command))
    message = flow.reply(reply)
    assert message is not None and "approved this exact" not in message
    assert flow.block(command) is False


@pytest.mark.parametrize("reply", _ACCEPTED)
def test_a_combined_reply_never_approves_a_command_that_was_not_shown(flow: _Flow, reply: str) -> None:
    flow.block(_FORCE)
    assert "adds a request" in (flow.reply(reply) or "")
    assert flow.block(_FORCE) is False


def test_a_request_that_names_a_command_argument_approves_nothing(flow: _Flow) -> None:
    command = "git push --force origin guard"
    flow.block(command)
    flow.show(_closing(command))
    flow.reply(_COMBINED)
    assert flow.block(command) is False


def test_a_request_may_follow_a_command_that_discards_nothing(flow: _Flow) -> None:
    flow.block(_FORCE)
    flow.show(_closing(_FORCE))
    assert "approved this exact" in (flow.reply(_COMBINED) or "")


@pytest.mark.parametrize("command", ["git reset --hard", _CLEAN, "git checkout -- .", "git restore .",
                                     "git stash drop", "git stash clear", 'git -C "C:/a b" clean -fd'])
@pytest.mark.parametrize("reply", ["Yes, commit the fix", "Approve, and commit the docs", _COMBINED,
                                   "go ahead, but keep the notes folder", "sure, and commit the docs",
                                   "ok, commit the docs", "go ahead and publish the release"])
def test_a_request_is_never_combined_with_a_command_that_discards(flow: _Flow, command: str, reply: str) -> None:
    """Item 3: the guard lets the command run first, so it could discard the work that the request needs."""
    flow.block(command)
    flow.show(_closing(command))
    message = flow.reply(reply) or ""
    assert "adds a request" in message and "is waiting" in message
    assert flow.block(command) is False


def test_both_guards_print_the_same_true_hint(guard) -> None:
    """`guard` runs both siblings; the text is compared with one shared constant."""
    _code, err = guard(_FORCE)
    assert _HINT in err and _REPEAT in err and "hours" not in err and "minutes" not in err


@pytest.mark.parametrize("command", [
    "git branch -D {n} && git push", "git branch -D $(cat x)", "git branch -D *", "git branch -D -r origin/{n}",
    'cd "$HOME" && git branch -D {n}', 'cd "relative/dir" && git branch -D {n}', "git branch -D @{{-1}}",
    "git branch -D", "git branch -f {n} HEAD~1", "git branch -f {n}", "sudo git branch -D {n}", "git branch -D {n}\ngit status",
    "git branch -D @", "git branch -D {n} missing-branch", 'git -C "sub/dir" branch -D {n}'])
def test_only_a_plain_named_deletion_is_checked_against_commits(flow: _Flow, branches: Path, command: str) -> None:
    command = command.format(n=_NAMES[0])
    flow.block(command, cwd=str(branches))
    assert not flow.entry()["commands"][-1].get("branches")


# --------------------------------------------------------------------------- findings of the independent reviews


def test_a_reminded_deletion_is_still_compared_with_its_commits(flow: _Flow, branches: Path) -> None:
    """Showing the command again must not switch off the check of the branches."""
    command = _deletion(branches)
    flow.block(command)
    flow.show(_closing(command))
    _move(branches, _NAMES[3])
    flow.reply("What do they contain?")
    assert "approved this exact" in (flow.reply("Approve") or "")
    notes: list[str] = []
    assert flow.block(command, notes=notes) is False and _NAMES[3] in notes[0]


def test_an_approval_never_moves_to_another_repository(flow: _Flow, branches: Path, tmp_path: Path) -> None:
    command = f"git branch -D {_NAMES[0]}"
    other = Path(shutil.copytree(branches, tmp_path / "clone"))
    flow.block(command, cwd=str(branches))
    flow.reply("Approve")
    notes: list[str] = []
    assert flow.block(command, cwd=str(other), notes=notes) is False and "another repository" in notes[0]


@pytest.mark.parametrize("after", ["Reply Approve to publish v4.17.0.", "I still need your approval to publish v4.17.0.",
                                   "Please confirm the release."])
def test_another_request_after_the_block_is_not_a_display(flow: _Flow, after: str) -> None:
    flow.block(_FORCE)
    flow.show(f"```\n{_FORCE}\n```\n\n{after}")
    assert flow.closing() == "asked"


@pytest.mark.parametrize("message", [
    "The release v4.17.0 is ready and waits for your approval.", "**Reply** Approve to publish v4.17.0.",
    "Send `Approve` to publish v4.17.0.", "This publishes the package:\n\n```\nnpm publish\n```",
    "Just say yes to publish v4.17.0.", "To publish v4.17.0, answer yes.", "Tell me yes and I publish v4.17.0.",
    "Let me know whether to publish v4.17.0.", "I need your OK to publish v4.17.0.",
    "Waiting for your decision on the release.", "```\ngh release create v4.17.0\n```\n\nIt runs after you agree.",
    "```\ngh release create v4.17.0"])
def test_a_later_request_takes_the_reply(flow: _Flow, message: str) -> None:
    flow.block(_FORCE)
    flow.show(_closing(_FORCE))
    flow.show(message)
    assert "asked you something else" in (flow.reply("yes") or "")
    assert flow.block(_FORCE) is False


def test_an_approval_of_the_shown_command_never_reaches_a_newer_one(flow: _Flow, branches: Path) -> None:
    """The user saw the deletion; a background turn was then blocked on a reset that nobody showed."""
    command = _deletion(branches)
    flow.block(command)
    flow.show(_closing(command))
    flow.block("git reset --hard")
    flow.show("The background check finished.")
    message = flow.reply("Approve")
    assert message is not None and "are waiting" in message and "git reset --hard" in message and _NAMES[0] in message
    assert flow.block("git reset --hard") is False


def test_a_decline_cancels_an_unused_approval(guard, say, home: Path) -> None:
    guard(_FORCE)
    say("Approve")
    shown = say("No, cancel")
    assert shown is not None and "Declined" in shown["systemMessage"] and _FORCE in shown["systemMessage"]
    assert _grants(home) == [] and guard(_FORCE)[0] == 2


def test_an_approval_that_was_not_used_is_explained(guard, say) -> None:
    guard(_FORCE)
    say("Approve")
    _code, err = guard("git stash drop")
    assert "was not used" in err and _FORCE in err


def test_a_file_error_never_drops_a_waiting_command(flow: _Flow, monkeypatch: pytest.MonkeyPatch) -> None:
    flow.block(_FORCE)
    before = flow.entry()

    def refuse(*_args: object, **_kw: object) -> None:
        raise PermissionError("busy")

    for owner, name in ((git_guard_grant.approval_binding, "_write_private"), (Path, "read_text"), (Path, "unlink")):
        for reply in ("Approve", "No") if name != "_write_private" else ("Approve",):
            with monkeypatch.context() as patch:
                patch.setattr(owner, name, refuse)
                assert "could not be recorded" in (flow.reply(reply) or ""), "the user always gets an answer"
            assert flow.entry() == before


def test_the_git_directory_option_names_the_repository(flow: _Flow, branches: Path) -> None:
    command = f'git -C "{branches.as_posix()}" branch -D {_NAMES[0]}'
    flow.block(command)
    flow.show(_closing(command))
    flow.reply("Approve")
    assert flow.block(command) is True


def test_a_very_long_message_is_read_quickly() -> None:
    import time

    start = time.perf_counter()
    assert git_guard_grant._last_block("```\nx\n```\n" * 40_000) == ("x", "")
    assert time.perf_counter() - start < 5


def test_a_yes_to_a_command_shown_by_the_reminder_never_reaches_a_newer_one(flow: _Flow) -> None:
    flow.block("git stash drop")
    assert "is waiting" in (flow.reply("what is this?") or "")
    flow.block(_FORCE)
    flow.show("I looked at it.")
    assert "is waiting" in (flow.reply("Approve") or "")
    assert flow.block(_FORCE) is False


@pytest.mark.parametrize("spent", [True, False])
def test_a_yes_to_the_shown_command_never_approves_a_hidden_one(flow: _Flow, spent: bool) -> None:
    """The closing message shows the first command, and the guard stopped another one after it."""
    shown = "git stash drop"
    flow.block(shown)
    if spent:
        flow.reply("Approve")
    flow.block(_FORCE)
    flow.show(_closing(shown))
    assert "waiting" in (flow.reply("Approve") or "")
    assert flow.block(_FORCE) is False


@pytest.mark.parametrize("reply", ["No, don't delete them", "Stop", "No, wait", "stop, do not run it", "No, keep them", "wait", "undo that",
                                   "I changed my mind", "forget it", "skip it", "hang on", "wrong branch!", "actually, do nothing",
                                   "oops, that was a mistake", "revert that", "arr\u00eate", "Thanks, and write the summary"])
def test_a_second_thought_cancels_an_unused_approval(flow: _Flow, reply: str) -> None:
    flow.block(_FORCE)
    flow.reply("Approve")
    assert "cancelled" in (flow.reply(reply) or "")
    assert flow.block(_FORCE) is False


def test_an_unused_approval_is_not_carried_into_a_new_one(flow: _Flow) -> None:
    """Adversarial pass row 3: approving another command ends the first, unused approval, and says so."""
    flow.block("git stash drop")
    flow.block(_CLEAN)
    flow.reply("yes")
    flow.reply("approve 1")
    message = flow.reply("approve 1") or ""
    assert "not used before this message" in message and "approved this exact git command once: " + _CLEAN in message
    assert flow.block(_CLEAN) is True
    assert flow.block("git stash drop") is False


@pytest.mark.parametrize("prompt", ["Approve", "yes, continue", _NOTIFICATION])
def test_a_second_yes_keeps_an_unused_approval(flow: _Flow, prompt: str) -> None:
    flow.block(_FORCE)
    flow.reply("Approve")
    assert flow.reply(prompt) is None
    assert flow.block(_FORCE) is True


@pytest.mark.parametrize(("name", "reply"), [
    ("release/v4.17.0", "Yes, publish the release"), ("docs/setup-page", "Yes, publish the docs"),
    ("docs/setup-page", "Yes, commit the documentation"), ("feature/login", "Yes, implement the feature"),
    ("old-fix", "Yes, publish the fixes"), ("old-fix", "Yes, plan the fix"), ("feat/login", "Yes, implement the feature"),
    ("bugfix/login", "Yes, publish the fix"), ("fix/login", "Yes, commit the fix"), ("fix/ui-layout", "Yes, publish the ui page"),
    ("summaries-v", "Yes, publish the summary"), ("testing-notes", "Yes, commit the tests"),
    ("loginFix", "Yes, publish the login fix"), ("planning/x", "Yes, write the plan")])
def test_a_request_about_the_branch_itself_approves_nothing(flow: _Flow, branches: Path, name: str, reply: str) -> None:
    _git(branches, "update-ref", f"refs/heads/{name}", _commit(branches, "x"))
    command = f'cd "{branches.as_posix()}" && git branch -D {name}'
    flow.block(command)
    flow.show(_closing(command))
    assert "is waiting" in (flow.reply(reply) or "")


def test_the_folder_name_does_not_limit_a_combined_reply(flow: _Flow, branches: Path) -> None:
    """The words of a request are compared with the branches, not with the folder of the repository."""
    repo = Path(shutil.copytree(branches, branches.parent / "git-guard-fix"))
    command = f'cd "{repo.as_posix()}" && git branch -D {_NAMES[0]}'
    flow.block(command)
    flow.show(_closing(command))
    assert "approved this exact" in (flow.reply(_COMBINED) or "")


@pytest.mark.parametrize("word", ["alternative", "recovery", "archive", "merge", "original", "partial"])
def test_a_request_for_another_solution_approves_nothing(flow: _Flow, branches: Path, word: str) -> None:
    command = _deletion(branches)
    flow.block(command)
    flow.show(_closing(command))
    assert "is waiting" in (flow.reply(f"Yes, implement the {word} plan") or "")


def test_two_calls_at_once_never_share_one_approval(flow: _Flow) -> None:
    from concurrent.futures import ThreadPoolExecutor

    for step in range(100):
        flow.block(_FORCE, _T0 + step)
        flow.reply("Approve", _T0 + step)

        def attempt(_number: int, at: float = _T0 + step) -> bool:
            try:
                return flow.block(_FORCE, at)
            except OSError:  # both calls write the waiting entry; the guard then stays closed
                return False

        with ThreadPoolExecutor(4) as pool:
            assert sum(pool.map(attempt, range(4))) <= 1
        git_guard_grant._path(flow.runs, "grant", _SESSION).unlink(missing_ok=True)


def test_markers_of_used_approvals_do_not_pile_up(flow: _Flow) -> None:
    import time

    now = time.time()
    for at in (now, now + 1, now + 2 * 3600):
        flow.block(_FORCE, at)
        flow.reply("Approve", at)
        assert flow.block(_FORCE, at) is True
    assert len(list((flow.runs / "git-grants").glob("used-*"))) == 1


def test_a_name_outside_the_code_page_is_still_explained(guard, say) -> None:
    guard("git push --force origin \u4fee\u6b63")
    say("Approve")
    code, err = guard("git stash drop")
    assert code == 2 and "was not used" in err and "\\u4fee" in err


@pytest.mark.parametrize("damage", ['{"session": "guard-session", "mac": "\u00e9"}', "[" * 200_000], ids=["seal", "nesting"])
def test_any_damage_is_removed(flow: _Flow, damage: str) -> None:
    flow.block(_FORCE)
    git_guard_grant._path(flow.runs, "pending", _SESSION).write_text(damage, encoding="utf-8")
    assert flow.reply("Approve") is None and flow.entry() is None
    assert flow.block(_FORCE) is False


def test_blank_lines_do_not_slow_the_turn_end() -> None:
    import time

    start = time.perf_counter()
    assert git_guard_grant._asks("Done." + "\n" * 50_000 + "x") is False
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize("after", [
    "v4.17.0 is built. I can publish it now if you want.", "v4.17.0 is ready to publish. Your call.",
    "I would publish v4.17.0 next, unless you object.", "Next step: `gh release create v4.17.0`."])
def test_an_offer_after_the_block_is_not_a_display(flow: _Flow, after: str) -> None:
    flow.block(_FORCE)
    flow.show(f"```\n{_FORCE}\n```\n\n{after}")
    assert flow.closing() == "asked"


def test_a_no_counts_even_when_the_approval_file_is_held(flow: _Flow, monkeypatch: pytest.MonkeyPatch) -> None:
    flow.block(_FORCE)
    flow.reply("Approve")

    def refuse(*_args: object, **_kw: object) -> None:
        raise PermissionError("busy")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refuse)
        assert "Declined" in (flow.reply("No") or "")
    assert flow.block(_FORCE) is False
