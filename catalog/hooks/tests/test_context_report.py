"""Tests for catalog/hooks/_context_report.py and _transcript_reader.py (v4.16.3).

Fixtures are synthetic (tests/fixtures/context_report/); no real transcript content is
used. Canary strings sit in a tool result, a user message and an MCP tool name and must
never reach stdout or stderr on any exit path.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS_DIR = Path(__file__).resolve().parent.parent
ROOT = HOOKS_DIR.parent.parent
FIX = ROOT / "tests" / "fixtures" / "context_report"
sys.path.insert(0, str(HOOKS_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _context_report as rep  # noqa: E402
import _transcript_reader as rd  # noqa: E402
import leak_check_context_report as leak  # noqa: E402

CANARIES = ("CANARY-7f3a-DO-NOT-PRINT", "CANARY7f3a")
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    code = rep.main(list(argv))
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def _rows(out: str) -> list[str]:
    return [ln for ln in out.splitlines() if re.match(r"^\d+\s+2026-", ln)]


def test_split_request_counts_usage_once() -> None:
    t = rd.read_transcript(FIX / "session.jsonl")
    assert [r.input_tokens for r in t.requests] == [1000, 11150, 16410, 14000, 14110, 3000]
    assert len(t.requests) == 6


def test_totals_match_hand_computed_values(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = _run(capsys, str(FIX / "session.jsonl"), "--json")
    data = json.loads(out)
    assert [r["input"] for r in data["requests"]] == [1000, 11150, 16410, 14000, 14110, 3000]
    assert [r["output"] for r in data["requests"]] == [50, 60, 40, 30, 25, 8000]
    assert [r["growth_est"] for r in data["requests"]] == [1000, 10100, 5200, 0, 80, 0]


def test_estimates_carry_tilde_and_totals_do_not(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = _run(capsys, str(FIX / "session.jsonl"))
    for row in _rows(out):
        cols = row.split()
        assert not cols[2].startswith("~") and not cols[3].startswith("~")
        assert cols[4].startswith("~")


def test_negative_growth_clamps_to_zero(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = _run(capsys, str(FIX / "session.jsonl"), "--json")
    assert json.loads(out)["requests"][3]["growth_est"] == 0


def test_hook_context_growth_is_unattributed(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = _run(capsys, str(FIX / "session.jsonl"), "--json")
    data = json.loads(out)
    assert data["requests"][2]["unattributed_est"] == 5000
    assert "~unattributed" in _run(capsys, str(FIX / "session.jsonl"))[1]


def test_native_compaction_and_max_tokens_are_marked(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = _run(capsys, str(FIX / "session.jsonl"))
    last = _rows(out)[-1]
    assert "compacted before" in last and "(inferred)" not in last
    assert "cut off (max_tokens)" in last


def test_inferred_compaction_without_native_record(tmp_path: Path) -> None:
    lines = [ln for ln in (FIX / "session.jsonl").read_text().splitlines() if "compact_boundary" not in ln]
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(lines) + "\n")
    assert rd.read_transcript(path).requests[-1].compacted == "inferred"


def test_sidechain_records_are_excluded_and_counted(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = _run(capsys, str(FIX / "session.jsonl"), "--json")
    data = json.loads(out)
    assert data["sidechain_records"] == 2
    assert len(data["requests"]) == 6


def test_top_n_first_entry_is_the_large_tool_result(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, _ = _run(capsys, str(FIX / "session.jsonl"), "--json", "--top", "3")
    top = json.loads(out)["top"]
    assert (top[0]["tool"], top[0]["ordinal"], top[0]["request"]) == ("Read", 1, 2)
    assert len(top) == 3


@pytest.mark.parametrize("name", ["session", "malformed", "empty", "foreign"])
def test_canaries_never_reach_stdout_or_stderr(
    capsys: pytest.CaptureFixture[str], name: str
) -> None:
    _, out, err = _run(capsys, str(FIX / f"{name}.jsonl"))
    for canary in CANARIES:
        assert canary not in out and canary not in err


def test_canaries_absent_on_forced_exception(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_: object) -> None:
        raise RuntimeError(CANARIES[0])

    monkeypatch.setattr(rd, "read_transcript", boom)
    code, out, err = _run(capsys, str(FIX / "session.jsonl"))
    assert code == 1 and err.strip() == "error: internal: RuntimeError"
    assert CANARIES[0] not in out + err


def test_canaries_absent_in_json_output(capsys: pytest.CaptureFixture[str]) -> None:
    _, out, err = _run(capsys, str(FIX / "session.jsonl"), "--json")
    assert not any(c in out + err for c in CANARIES)


def test_json_carries_the_same_numbers_as_the_table(capsys: pytest.CaptureFixture[str]) -> None:
    _, table, _ = _run(capsys, str(FIX / "session.jsonl"))
    _, raw, _ = _run(capsys, str(FIX / "session.jsonl"), "--json")
    data = json.loads(raw)
    for row, req in zip(_rows(table), data["requests"]):
        cols = row.split()
        assert int(cols[2]) == req["input"] and int(cols[3]) == req["output"]
        assert int(cols[4].lstrip("~")) == req["growth_est"]


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("empty", "empty-transcript"),
        ("foreign", "unsupported-format"),
        ("malformed", "no-requests"),
        ("absent", "missing-transcript"),
    ],
)
def test_bad_input_exits_2_with_a_named_error(
    capsys: pytest.CaptureFixture[str], name: str, error: str
) -> None:
    code, out, err = _run(capsys, str(FIX / f"{name}.jsonl"))
    assert code == 2 and out == "" and err.startswith(f"error: {error}:")


def test_foreign_message_names_the_supported_format(capsys: pytest.CaptureFixture[str]) -> None:
    _, _, err = _run(capsys, str(FIX / "foreign.jsonl"))
    assert "only Claude Code transcripts are supported" in err


def test_partial_transcript_prints_a_footer_with_skipped_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "t.jsonl"
    path.write_bytes((FIX / "session.jsonl").read_bytes() + b'{"type":"assistant","mess')
    code, out, _ = _run(capsys, str(path))
    assert code == 0 and "1 records skipped: 1 unparseable, 0 without usage" in out


def test_oversized_line_is_skipped_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rd, "MAX_LINE_BYTES", 64)
    path = tmp_path / "t.jsonl"
    path.write_bytes(b"x" * 500 + b"\n")
    with pytest.raises(rd.NoRequests):
        rd.read_transcript(path)


def test_control_characters_are_stripped_from_tool_names(tmp_path: Path) -> None:
    rec = {
        "type": "assistant", "requestId": "r", "timestamp": "2026-12-01T00:00:00Z",
        "message": {"id": "m", "model": "m", "stop_reason": "tool_use",
                    "usage": {"input_tokens": 5, "output_tokens": 1},
                    "content": [{"type": "tool_use", "id": "t", "name": "Ba\x1b[31msh\x07\n"}]},
    }
    path = tmp_path / "t.jsonl"
    path.write_text(json.dumps(rec) + "\n")
    assert rd.read_transcript(path).requests[0].stop_reason == "tool_use"
    assert rd.safe_tool_name("Ba\x1b[31msh\x07\n") == "Bash"


def test_mcp_server_segment_is_hashed() -> None:
    name = rd.safe_tool_name("mcp__secret-server__fetch")
    assert re.fullmatch(r"mcp:[0-9a-f]{8}:fetch", name) and "secret" not in name


def test_resolve_current_picks_newest_transcript(tmp_path: Path) -> None:
    folder = tmp_path / "projects" / re.sub(r"[^A-Za-z0-9]", "-", "/work/my proj")
    folder.mkdir(parents=True)
    old, new = folder / "a.jsonl", folder / "b.jsonl"
    old.write_text("{}\n")
    new.write_text("{}\n")
    import os

    os.utime(old, (1, 1))
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path), "CLAUDE_PROJECT_DIR": "/work/my proj"}
    assert rd.resolve_current(env) == new
    with pytest.raises(rd.MissingTranscript):
        rd.resolve_current({"CLAUDE_CONFIG_DIR": str(tmp_path), "CLAUDE_PROJECT_DIR": "/nowhere"})


def test_window_prints_a_percentage_only_when_given(capsys: pytest.CaptureFixture[str]) -> None:
    _, plain, _ = _run(capsys, str(FIX / "session.jsonl"))
    _, sized, _ = _run(capsys, str(FIX / "session.jsonl"), "--window", "200000")
    assert "window size unknown" in plain and "%" not in plain
    assert "window: 200000 tokens" in sized and "(6%)" in sized


def test_script_runs_standalone_with_a_hidden_console() -> None:
    proc = subprocess.run(
        [sys.executable, str(HOOKS_DIR / "_context_report.py"), str(FIX / "session.jsonl")],
        capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
        creationflags=_NO_WINDOW,
    )
    assert proc.returncode == 0 and "Read #1 of 1" in proc.stdout


def test_leak_check_passes_on_the_fixture_and_detects_a_planted_leak(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not leak.leaked(FIX / "session.jsonl")
    monkeypatch.setattr(leak, "report_output", lambda _p: "one two three four five six seven eight")
    path = tmp_path / "t.jsonl"
    msg = {"type": "user", "message": {"role": "user", "content": "one two three four five six seven eight nine"}}
    path.write_text(json.dumps(msg) + "\n")
    assert leak.leaked(path)


def test_reader_agrees_with_prune_transcript_on_the_shared_record_shape() -> None:
    sys.path.insert(
        0, str(ROOT / "catalog" / "skills" / "orchestration" / "context-compression" / "scripts")
    )
    import prune_transcript as prune

    dig = prune.collect(prune.read_records(FIX / "session.jsonl"))
    t = rd.read_transcript(FIX / "session.jsonl")
    assert dig.main_count == t.main_records
    assert dig.messages_in - dig.main_count == t.sidechain_records
    assert len([c for c in dig.calls if not c.sidechain]) == t.tool_calls
    assert dig.unknown == 1  # the native compaction record is not a message to either reader


def test_savings_line_reads_the_compressor_summary(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import types

    seen: list[tuple[str | None, str | None]] = []

    def summarize(since: str | None, until: str | None) -> dict[str, object]:
        seen.append((since, until))
        return {"realized": 2, "bytes_in": 1000, "bytes_out": 250, "percent_saved": 75.0}

    fake = types.ModuleType("nexus_context_compressor.savings")
    fake.summarize = summarize  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "nexus_context_compressor", types.ModuleType("nexus_context_compressor"))
    monkeypatch.setitem(sys.modules, "nexus_context_compressor.savings", fake)
    _, out, _ = _run(capsys, str(FIX / "session.jsonl"))
    assert "compressor savings (all sessions in this time window): 2 realized, bytes 1000 -> 250 (75.0% saved)" in out
    assert seen == [("2026-12-01T14:00:01Z", "2026-12-01T14:00:52Z")]


def test_savings_line_has_no_percentage_when_nothing_was_realized() -> None:
    line = rep._savings_line({"realized": 0, "bytes_in": 0, "bytes_out": 0, "percent_saved": 0.0})
    assert line == "compressor savings (all sessions in this time window): none recorded" and "%" not in line


def test_savings_line_says_not_installed_when_the_package_is_absent(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "nexus_context_compressor", None)
    monkeypatch.setitem(sys.modules, "nexus_context_compressor.savings", None)
    _, out, _ = _run(capsys, str(FIX / "session.jsonl"))
    assert "compressor savings: not installed" in out
    _, raw, _ = _run(capsys, str(FIX / "session.jsonl"), "--json")
    assert json.loads(raw)["compressor_savings"] is None
