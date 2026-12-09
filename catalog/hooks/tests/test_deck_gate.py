"""Turn-end slide deck gate: deck-gate.{sh,ps1} over the installed deck_gate.py core.

Every behavior runs through both adapters (the `run` fixture), so each assertion
is also a sibling-parity check. The home holds the installed core, the shared
continuation emitter and a copy of the pptx-generation skill, as the installers
place them. Payload shapes follow the platform builders in test_usage_guard.py.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[1]
REPO = HOOKS.parents[1]
SKILL = REPO / "catalog/skills/specialized-domains/pptx-generation"
DECKS = REPO / "tests/skills/fixtures/decks"
SESSION = "deck-session"


class Home:
    def __init__(self, tmp: Path) -> None:
        self.root = tmp / "home"
        self.nexus = self.root / ".nexus-hub"
        self.scripts = self.nexus / "scripts"
        self.skill = self.nexus / "skills/specialized-domains/pptx-generation"
        self.work = tmp / "work"
        self.scripts.mkdir(parents=True)
        self.work.mkdir()
        for name in ("deck_gate.py", "hook_continuation.py"):
            shutil.copy(REPO / "scripts" / name, self.scripts / name)
        shutil.copytree(SKILL, self.skill, ignore=shutil.ignore_patterns("__pycache__"))

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("NEXUS_")}
        env.update(HOME=str(self.root), USERPROFILE=str(self.root))
        env.update(extra)
        return env

    def add_deck(self, fixture: str, name: str = "talk.pptx") -> Path:
        target = self.work / name
        shutil.copyfile(DECKS / fixture, target)
        return target

    def rules_hash(self) -> str:
        spec = importlib.util.spec_from_file_location("home_verify_deck", self.skill / "scripts/verify_deck.py")
        module = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(self.skill / "scripts"))
        spec.loader.exec_module(module)
        return module.rules_hash()

    def grade(self, deck: Path, result: str = "pass", **over) -> None:
        sha = hashlib.sha256(deck.read_bytes()).hexdigest()
        record = {"schema_version": 1, "sha256": sha, "deck_path": str(deck), "renderer": "powerpoint",
                  "rules_hash": self.rules_hash(), "allow": [], "result": result, "unverified_checks": [],
                  "findings": [], "warnings": [], "pngs": [], "verifier_version": "1", "dev": False,
                  "graded_at": "2026-12-07T00:00:00+00:00"} | over
        grades = self.nexus / "deck-grades"
        grades.mkdir(parents=True, exist_ok=True)
        (grades / f"{sha}.json").write_text(json.dumps(record), encoding="utf-8")


@pytest.fixture
def home(tmp_path: Path) -> Home:
    return Home(tmp_path)


@pytest.fixture(params=["sh", "ps1"])
def run(request, bash_bin: str, powershell_bin: str, home: Home):
    def _run(mode: str, payload: dict | str, **env: str) -> subprocess.CompletedProcess:
        if request.param == "sh":
            argv = [bash_bin, str(HOOKS / "deck-gate.sh"), mode]
        else:
            argv = [powershell_bin, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HOOKS / "deck-gate.ps1"), mode]
        body = payload if isinstance(payload, str) else json.dumps(payload)
        return subprocess.run(argv, input=body, text=True, capture_output=True, cwd=str(home.work),
                              env=home.env(**env), timeout=180, check=False)

    return _run


def claude(home: Home, event: str, **extra) -> dict:
    body = {"session_id": SESSION, "transcript_path": "/t/x.jsonl", "cwd": str(home.work), "hook_event_name": event}
    if event == "Stop":
        body.update(stop_hook_active=False, last_assistant_message="done")
    return body | extra


def cursor(home: Home, event: str) -> dict:
    return {"conversation_id": SESSION, "generation_id": "g-1", "hook_event_name": event, "cursor_version": "2.4.0",
            "workspace_roots": [str(home.work)], "transcript_path": None, "status": "completed", "loop_count": 0}


def _blocked(result: subprocess.CompletedProcess) -> str:
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["decision"] == "block"
    return data["reason"]


def _silent(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ""


def test_a_lost_prompt_baseline_still_gates_a_recent_deck(run, home) -> None:
    """Regression: on a loaded machine Cursor killed the prompt-time hook after 22 s, no baseline
    was written, and the gate stayed silent for the session while a 12 pt deck was handed over."""
    home.add_deck("inherited-footer.pptx")
    assert "talk.pptx" in _blocked(run("stop", claude(home, "Stop")))


def test_a_lost_prompt_baseline_leaves_older_decks_alone(run, home) -> None:
    deck = home.add_deck("inherited-footer.pptx")
    old = deck.stat().st_mtime - 2 * 3600
    os.utime(deck, (old, old))
    _silent(run("stop", claude(home, "Stop")))


def _drop_from_baseline(home: Home) -> None:
    """Model a prompt-time baseline whose git listing failed: it recorded no deck."""
    (state,) = (home.nexus / "state" / "deck-gate").glob("*.json")
    data = json.loads(state.read_text(encoding="utf-8"))
    data["baseline"] = {}
    state.write_text(json.dumps(data), encoding="utf-8")


def test_an_old_deck_missing_from_the_baseline_stays_silent(run, home) -> None:
    """Regression (2026-12-09): five archived decks untouched since September were flagged as the
    session's work because the prompt-time git listing failed and the baseline missed them."""
    deck = home.add_deck("inherited-footer.pptx")
    old = deck.stat().st_mtime - 30 * 24 * 3600
    os.utime(deck, (old, old))
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    _drop_from_baseline(home)
    _silent(run("stop", claude(home, "Stop")))


def test_a_deck_written_after_an_incomplete_baseline_is_still_gated(run, home) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    _drop_from_baseline(home)
    home.add_deck("inherited-footer.pptx")
    assert "talk.pptx" in _blocked(run("stop", claude(home, "Stop")))


def test_unchanged_workspace_is_silent(run, home) -> None:
    home.add_deck("inherited-footer.pptx")  # exists before the session: not the agent's work
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    _silent(run("stop", claude(home, "Stop")))


def test_a_new_ungraded_deck_blocks_once_per_version(run, home) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    home.add_deck("clean.pptx")
    reason = _blocked(run("stop", claude(home, "Stop")))
    assert "talk.pptx" in reason and "verify_deck.py" in reason and "unverified" in reason
    assert reason.startswith("[Nexus-Hub: deck-gate]")
    _silent(run("stop", claude(home, "Stop")))  # same bytes: already blocked once


def test_a_trusted_passing_grade_is_silent(run, home) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    home.grade(home.add_deck("clean.pptx"))
    _silent(run("stop", claude(home, "Stop")))


def test_a_grade_for_older_bytes_does_not_count(run, home) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    deck = home.add_deck("clean.pptx")
    home.grade(deck)
    shutil.copyfile(DECKS / "odd-size.pptx", deck)
    assert "no grade" in _blocked(run("stop", claude(home, "Stop")))


def test_a_hand_written_pass_cannot_hide_a_size_violation(run, home) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    home.grade(home.add_deck("inherited-footer.pptx"))
    assert "size or shrink" in _blocked(run("stop", claude(home, "Stop")))


@pytest.mark.parametrize(("over", "expected"), [({"dev": True}, "no grade"), ({"rules_hash": "0" * 64}, "no grade"),
                                                ({"schema_version": 2}, "no grade"), ({"result": "fail"}, "no grade")])
def test_untrusted_records_do_not_count(run, home, over, expected) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    home.grade(home.add_deck("clean.pptx"), **over)
    assert expected in _blocked(run("stop", claude(home, "Stop")))


def test_an_unverified_grade_needs_the_reply_to_say_so(run, home) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    home.grade(home.add_deck("clean.pptx"), result="unverified")
    assert "does not say so" in _blocked(run("stop", claude(home, "Stop", last_assistant_message="All done.")))
    home.grade(home.add_deck("clean.pptx", "other.pptx"), result="unverified")
    _silent(run("stop", claude(home, "Stop", last_assistant_message="Deck other.pptx: unverified. Checks not run: overflow.")))


def test_cursor_gets_a_followup_message(run, home) -> None:
    _silent(run("baseline", cursor(home, "beforeSubmitPrompt")))
    home.add_deck("clean.pptx")
    result = run("stop", cursor(home, "stop"))
    assert result.returncode == 0, result.stderr
    assert "talk.pptx" in json.loads(result.stdout)["followup_message"]


@pytest.mark.parametrize("adapter", ["sh", "ps1"])
def test_cursor_running_the_imported_claude_copy_stays_silent(home, bash_bin, powershell_bin, adapter) -> None:
    imported = home.root / ".claude" / "hooks"
    imported.mkdir(parents=True)
    script = imported / f"deck-gate.{adapter}"
    shutil.copy(HOOKS / f"deck-gate.{adapter}", script)
    shell = [bash_bin] if adapter == "sh" else [powershell_bin, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]

    def call(mode: str, payload: dict) -> subprocess.CompletedProcess:
        return subprocess.run([*shell, str(script), mode], input=json.dumps(payload), text=True, capture_output=True,
                              cwd=str(home.work), env=home.env(), timeout=180, check=False)

    _silent(call("baseline", cursor(home, "beforeSubmitPrompt")))
    home.add_deck("clean.pptx")
    _silent(call("stop", cursor(home, "stop")))


def test_the_mode_comes_from_the_event_when_no_argument_is_given(run, home) -> None:
    """Registrations pass no argument: Codex's hook renderer keeps only the runner and the script."""
    _silent(run("", claude(home, "UserPromptSubmit")))
    home.add_deck("clean.pptx")
    assert "talk.pptx" in _blocked(run("", claude(home, "Stop")))


def test_codex_is_gated_with_a_top_level_block(run, home) -> None:
    codex = {"session_id": SESSION, "transcript_path": "/t/x.jsonl", "cwd": str(home.work), "model": "gpt-5-codex",
             "permission_mode": "default", "turn_id": "turn-1"}
    _silent(run("baseline", codex | {"hook_event_name": "UserPromptSubmit"}))
    home.add_deck("clean.pptx")
    assert "talk.pptx" in _blocked(run("stop", codex | {"hook_event_name": "Stop", "stop_hook_active": False}))


@pytest.mark.parametrize("extra", [{"timestamp": "2026-12-07T00:00:00.000Z"},  # Gemini CLI, Copilot
                                   {"session_title": "t", "client_type": "cli"}])  # Kimi
def test_platforms_outside_the_owner_decision_stay_silent(run, home, extra) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit", **extra)))
    home.add_deck("clean.pptx")
    _silent(run("stop", claude(home, "Stop", **extra)))


def test_office_lock_files_are_ignored(run, home) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    home.add_deck("clean.pptx", "~$talk.pptx")
    _silent(run("stop", claude(home, "Stop")))


@pytest.mark.parametrize("env", [{"NEXUS_DISABLED_HOOKS": "x,deck-gate"}, {"NEXUS_HOOK_PROFILE": "minimal"}])
def test_runtime_controls_disable_the_gate(run, home, env) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    home.add_deck("clean.pptx")
    _silent(run("stop", claude(home, "Stop"), **env))


@pytest.mark.parametrize("payload", ["not json", "[]", ""])
def test_a_malformed_payload_allows_the_turn(run, home, payload) -> None:
    _silent(run("stop", payload))


def test_a_missing_core_or_verifier_allows_the_turn(run, home) -> None:
    _silent(run("baseline", claude(home, "UserPromptSubmit")))
    home.add_deck("clean.pptx")
    shutil.rmtree(home.skill)
    _silent(run("stop", claude(home, "Stop")))
    (home.scripts / "deck_gate.py").unlink()
    _silent(run("stop", claude(home, "Stop")))


# --- core functions that subprocess runs cannot reach -------------------------

def _core():
    sys.path.insert(0, str(REPO / "scripts"))
    spec = importlib.util.spec_from_file_location("deck_gate_core", REPO / "scripts/deck_gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_oversized_decks_are_not_hashed(tmp_path, monkeypatch) -> None:
    core = _core()
    deck = tmp_path / "big.pptx"
    deck.write_bytes(b"x" * 64)
    monkeypatch.setattr(core, "MAX_HASH_BYTES", 10)
    assert core.digest(deck) is None


def test_the_scan_reports_when_it_stops_early(tmp_path, monkeypatch) -> None:
    core = _core()
    for n in range(5):
        (tmp_path / f"d{n}.pptx").write_bytes(b"")
    monkeypatch.setattr(core, "MAX_ENTRIES", 2)
    decks, notes = core.scan([tmp_path])
    assert len(decks) <= 2 and notes and "limit" in notes[0]


def _git_repo(path: Path) -> None:
    for args in (["init", "-q"], ["config", "user.email", "t@example.invalid"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True)


def test_git_lists_decks_beyond_the_walk_limits(tmp_path, monkeypatch) -> None:
    """In a large repository the walk stops early; git still lists every tracked or untracked deck."""
    core = _core()
    _git_repo(tmp_path)
    deep = tmp_path.joinpath(*[f"d{n}" for n in range(12)]) / "deep.pptx"
    deep.parent.mkdir(parents=True)
    deep.write_bytes(b"")
    monkeypatch.setattr(core, "MAX_ENTRIES", 3)
    decks, notes = core.scan([tmp_path])
    assert any(p.name == "deep.pptx" for p in decks.values())
    assert notes and "git ignores" in notes[0]


def test_the_walk_finds_decks_in_ignored_output_folders(tmp_path) -> None:
    core = _core()
    _git_repo(tmp_path)
    (tmp_path / ".gitignore").write_text("out/\n", encoding="utf-8")
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "built.pptx").write_bytes(b"")
    decks, _ = core.scan([tmp_path])
    assert any(p.name == "built.pptx" for p in decks.values())


def test_hook_continuation_has_no_import_side_effects() -> None:
    source = (REPO / "scripts/hook_continuation.py").read_text(encoding="utf-8")
    assert "runpy" not in source and "install_no_window_default" not in source
    code = ("import subprocess, sys; before = subprocess.Popen.__init__; sys.path.insert(0, sys.argv[1]); "
            "import hook_continuation; assert subprocess.Popen.__init__ is before")
    assert subprocess.run([sys.executable, "-c", code, str(REPO / "scripts")], check=False).returncode == 0
