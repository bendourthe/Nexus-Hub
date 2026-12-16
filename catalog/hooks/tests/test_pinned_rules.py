"""Tests for catalog/hooks/pinned-rules.{sh,ps1} (v4.16.0).

A rule the user pins with `#pin <rule>` is stored per session and printed back on
`SessionStart` with source `compact`. The load-bearing assertions are the safety
ones: the hook never blocks a prompt (exit 0 on every path), never stores a
secret, never lets a session id escape the store directory, and never writes a BOM.

Every case runs against BOTH implementations via the `run` fixture, so the suite
is also the .sh/.ps1 parity check.

Run from the repo root:
    python -m pytest catalog/hooks/tests/test_pinned_rules.py -v
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

_HOOKS_DIR = Path(__file__).resolve().parent.parent
_HOOK_SH = _HOOKS_DIR / "pinned-rules.sh"
_HOOK_PS1 = _HOOKS_DIR / "pinned-rules.ps1"
_SETTINGS = _HOOKS_DIR / "settings.json"

_FAKE_SECRET = "sk-FAKE0000000000000000000"
_CONTEXT_CAP = 10_000
_TAG = "[Nexus-Hub: pinned-rules]"


@pytest.fixture(params=["sh", "sh-nojq", "ps1"])
def run(request, tmp_path: Path):
    """Invoke either implementation with an isolated pin store.

    `sh` uses jq when the host has it, otherwise the python fallback. `sh-nojq`
    forces the python fallback on a host that has jq, so both parsers are covered
    wherever jq is installed (it is skipped elsewhere, where `sh` already is it).
    """
    if request.param == "sh":
        prefix = [request.getfixturevalue("bash_bin"), str(_HOOK_SH)]
    elif request.param == "sh-nojq":
        if shutil.which("jq") is None:
            pytest.skip("no jq on this host: the sh case already runs the python path")
        source = _HOOK_SH.read_text(encoding="utf-8")
        probe = "command -v jq >/dev/null 2>&1"
        assert source.count(probe) == 1, "jq probe moved; update the nojq fixture"
        copy = tmp_path / "pinned-rules-nojq.sh"
        copy.write_bytes(source.replace(probe, "false").encode("utf-8"))
        prefix = [request.getfixturevalue("bash_bin"), str(copy)]
    else:
        prefix = [
            request.getfixturevalue("powershell_bin"),
            "-NoProfile",
            "-File",
            str(_HOOK_PS1),
        ]
    home = tmp_path / "nexus-home"

    def _run(
        payload: dict | str, env_extra: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess:
        body = (
            payload
            if isinstance(payload, str)
            else json.dumps(payload, ensure_ascii=False)
        )
        env = {**os.environ, "NEXUS_HUB_HOME": str(home)}
        for key in ("NEXUS_DISABLED_HOOKS", "NEXUS_HOOK_PROFILE"):
            env.pop(key, None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            prefix,
            input=body.encode("utf-8"),
            capture_output=True,
            env=env,
            timeout=120,
            check=False,
        )

    _run.pins = home / "state" / "pins"  # type: ignore[attr-defined]
    return _run


def _out(proc: subprocess.CompletedProcess) -> str:
    return proc.stdout.decode("utf-8").replace("\r\n", "\n")


def _pin(prompt: str, session: str = "S1") -> dict:
    return {
        "hook_event_name": "UserPromptSubmit",
        "session_id": session,
        "prompt": prompt,
    }


def _start(source: str, session: str = "S1") -> dict:
    return {
        "hook_event_name": "SessionStart",
        "session_id": session,
        "source": source,
    }


def _store(run, session: str = "S1") -> list[str]:
    f = run.pins / f"{session}.txt"
    if not f.exists():
        return []
    return f.read_text(encoding="utf-8").splitlines()


def test_pin_is_stored_and_acknowledged(run) -> None:
    proc = run(_pin("#pin Never edit src/generated"))
    assert proc.returncode == 0
    assert _store(run) == ["Never edit src/generated"]
    assert _out(proc).strip() == (
        f"{_TAG} Pinned rule recorded for this session: Never edit src/generated"
    )


def test_prefix_is_case_insensitive_and_ignores_leading_space(run) -> None:
    proc = run(_pin("   #PiN keep answers short  "))
    assert proc.returncode == 0
    assert _store(run) == ["keep answers short"]


def test_only_first_line_is_the_rule(run) -> None:
    run(_pin("#pin first line only\nsecond line is not a rule"))
    assert _store(run) == ["first line only"]


def test_non_ascii_rule_round_trips_without_bom(run) -> None:
    run(_pin("#pin r\u00e9pondre en fran\u00e7ais"))
    raw = (run.pins / "S1.txt").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert raw.decode("utf-8").splitlines() == ["r\u00e9pondre en fran\u00e7ais"]
    proc = run(_start("compact"))
    assert "- r\u00e9pondre en fran\u00e7ais" in _out(proc)


@pytest.mark.parametrize(
    "prompt", ["hello", "#pinned is not a pin", "#pin", "#pin    ", "say #pin x"]
)
def test_non_pin_prompt_stores_and_prints_nothing(run, prompt: str) -> None:
    proc = run(_pin(prompt))
    assert proc.returncode == 0
    assert proc.stdout == b""
    assert _store(run) == []


def test_compact_restores_rules_in_order_without_duplicates(run) -> None:
    for rule in ("alpha", "beta", "alpha", "gamma"):
        run(_pin(f"#pin {rule}"))
    proc = run(_start("compact"))
    assert proc.returncode == 0
    assert _out(proc).splitlines() == [
        f"{_TAG} Rules the user pinned earlier in this session, restored after compaction:",
        "- alpha",
        "- beta",
        "- gamma",
    ]


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "fork"])
def test_other_sources_print_nothing(run, source: str) -> None:
    run(_pin("#pin alpha"))
    proc = run(_start(source))
    assert proc.returncode == 0
    assert proc.stdout == b""


def test_compact_with_no_store_prints_nothing(run) -> None:
    proc = run(_start("compact"))
    assert proc.returncode == 0
    assert proc.stdout == b""


def test_sessions_do_not_share_pins(run) -> None:
    run(_pin("#pin only for one", session="A"))
    assert run(_start("compact", session="B")).stdout == b""


@pytest.mark.parametrize("session", ["../escape", "a/b", "a\\b", "..", "x y", ""])
def test_unsafe_session_id_stores_nothing(run, session: str, tmp_path: Path) -> None:
    proc = run(_pin("#pin sneaky", session=session))
    assert proc.returncode == 0
    assert proc.stdout == b""
    assert not any(tmp_path.rglob("*.txt"))


def test_secret_pin_is_refused_without_echo(run) -> None:
    proc = run(_pin(f"#pin use key {_FAKE_SECRET}"))
    assert proc.returncode == 0
    assert _store(run) == []
    text = _out(proc)
    assert "not saved" in text
    assert text.startswith(_TAG)
    assert _FAKE_SECRET not in text


_SECRET_PINS = {
    "anthropic": "use sk-ant-api03-" + "A1b2C3d4" * 4,
    "google": "key AI" + "za" + "A" * 35,
    "unquoted-assignment": "export API_" + "KEY=abcdef1234567890xyz",
    "unquoted-token": "TOK" + "EN=0123456789abcdef0123",
}


@pytest.mark.parametrize("name", sorted(_SECRET_PINS))
def test_each_secret_pattern_is_refused(run, name: str) -> None:
    proc = run(_pin("#pin " + _SECRET_PINS[name]))
    assert proc.returncode == 0
    assert _store(run) == []
    assert "not saved" in _out(proc)


@pytest.mark.parametrize(
    "rule",
    ["Use the key= flag when sorting", "keep API_KEY=short", "monkey patch nothing"],
)
def test_ordinary_rules_with_key_words_are_still_stored(run, rule: str) -> None:
    run(_pin("#pin " + rule))
    assert _store(run) == [rule]


def test_assignment_style_secret_is_refused(run) -> None:
    proc = run(_pin('#pin password = "hunter2hunter2"'))
    assert proc.returncode == 0
    assert _store(run) == []
    assert "hunter2" not in _out(proc)


@pytest.mark.parametrize(
    "payload", ["", "not json", "[]", "{}", "null", '{"session_id":1}']
)
def test_malformed_input_exits_zero_silently(run, payload: str) -> None:
    proc = run(payload)
    assert proc.returncode == 0
    assert proc.stdout == b""


def test_unwritable_store_reports_and_never_blocks(run, tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("a regular file where a directory is needed")
    proc = run(_pin("#pin alpha"), {"NEXUS_HUB_HOME": str(blocker)})
    assert proc.returncode == 0
    assert "not saved" in _out(proc)


@pytest.mark.parametrize(
    "env", [{"NEXUS_DISABLED_HOOKS": "pinned-rules"}, {"NEXUS_HOOK_PROFILE": "minimal"}]
)
def test_runtime_controls_disable_the_hook(run, env: dict[str, str]) -> None:
    proc = run(_pin("#pin alpha"), env)
    assert proc.returncode == 0
    assert proc.stdout == b""
    assert _store(run) == []


def test_output_over_cap_is_truncated_with_omitted_count(run) -> None:
    rules = [f"rule-{i:03d}-" + "x" * 480 for i in range(40)]
    store = run.pins / "S1.txt"
    store.parent.mkdir(parents=True)
    store.write_text("\n".join(rules) + "\n", encoding="utf-8", newline="\n")
    proc = run(_start("compact"))
    text = _out(proc)
    assert proc.returncode == 0
    assert len(text) <= _CONTEXT_CAP
    assert "- rule-000-" in text
    assert "more pinned rules omitted" in text.splitlines()[-1]


def test_old_store_files_are_pruned_on_pin(run) -> None:
    run.pins.mkdir(parents=True)
    old = run.pins / "OLD.txt"
    old.write_text("stale\n", encoding="utf-8")
    eight_days = time.time() - 8 * 86400
    os.utime(old, (eight_days, eight_days))
    fresh = run.pins / "FRESH.txt"
    fresh.write_text("recent\n", encoding="utf-8")
    run(_pin("#pin new"))
    assert not old.exists()
    assert fresh.exists()


def test_restore_dedup_is_case_sensitive(run) -> None:
    run(_pin("#pin Use tabs"))
    run(_pin("#pin use tabs"))
    assert _out(run(_start("compact"))).splitlines()[1:] == ["- Use tabs", "- use tabs"]


def test_session_id_with_trailing_newline_is_rejected(run, tmp_path: Path) -> None:
    proc = run(_pin("#pin sneaky", session="abc\n"))
    assert proc.returncode == 0
    assert proc.stdout == b""
    assert not any(tmp_path.rglob("*.txt"))


def test_over_long_rule_is_refused(run) -> None:
    proc = run(_pin("#pin " + "x" * 1001))
    assert proc.returncode == 0
    assert _store(run) == []
    assert "longer than 1000" in _out(proc)
    run(_pin("#pin " + "y" * 1000))
    assert _store(run) == ["y" * 1000]


def test_old_store_files_are_pruned_on_restore(run) -> None:
    run(_pin("#pin alpha"))
    old = run.pins / "OLD.txt"
    old.write_text("stale\n", encoding="utf-8")
    eight_days = time.time() - 8 * 86400
    os.utime(old, (eight_days, eight_days))
    run(_start("compact"))
    assert not old.exists()
    assert (run.pins / "S1.txt").exists()


@pytest.mark.parametrize(
    "payload",
    [
        {"hook_event_name": "UserPromptSubmit", "session_id": "S1", "prompt": "hi"},
        {"hook_event_name": "SessionStart", "session_id": "S1", "source": "startup"},
    ],
)
def test_irrelevant_payload_exits_before_any_work(run, payload: dict) -> None:
    proc = run(payload)
    assert proc.returncode == 0
    assert proc.stdout == b""
    assert not run.pins.exists()


def test_hook_is_registered_under_both_events() -> None:
    hooks = json.loads(_SETTINGS.read_text(encoding="utf-8"))["hooks"]
    for event in ("UserPromptSubmit", "SessionStart"):
        commands = [
            handler["command"] for group in hooks[event] for handler in group["hooks"]
        ]
        assert "bash .claude/hooks/pinned-rules.sh" in commands, event
        timeouts = [
            handler.get("timeout")
            for group in hooks[event]
            for handler in group["hooks"]
            if handler["command"] == "bash .claude/hooks/pinned-rules.sh"
        ]
        assert timeouts == [5], event
