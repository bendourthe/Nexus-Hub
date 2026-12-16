"""Tests for catalog/skills/orchestration/context-compression/scripts/prune_transcript.py.

The script turns a session transcript into a Markdown handoff digest. The
load-bearing cases are the guarantees: the input is never modified, the output is
never overwritten, an errored or non-reproducible result never reaches the ledger,
and the ledger never holds raw content. Assertions are on exit codes, structure,
and counts, not on prose.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = (
    _ROOT
    / "catalog"
    / "skills"
    / "orchestration"
    / "context-compression"
    / "scripts"
    / "prune_transcript.py"
)
_FIXTURE = _ROOT / "tests" / "fixtures" / "prune_transcript" / "long_session.jsonl"
_SECRET = "sk-test-FAKE0000000000000000"
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_ON_WINDOWS = sys.platform == "win32"


def _cli(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
        cwd=cwd,
        creationflags=_NO_WINDOW,
    )


def _digest(
    tmp_path: Path, source: Path, *extra: str
) -> tuple[subprocess.CompletedProcess[str], Path]:
    out = tmp_path / "digest.md"
    return _cli([str(source), "--out", str(out), *extra]), out


def _section(text: str, heading: str) -> str:
    head = f"## {heading}\n"
    start = text.index(head) + len(head)
    end = text.find("\n## ", start)
    return text[start:] if end < 0 else text[start:end]


def _ledger(out: Path) -> list[str]:
    body = _section(out.read_text(encoding="utf-8"), "Omission ledger")
    return [ln for ln in body.splitlines() if ln.startswith("- ") and ln != "- none"]


class Transcript:
    """Build a small linked transcript for one case."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.prev: str | None = None

    def add(self, role: str, content: Any, side: bool = False) -> None:
        uid = f"u{len(self.records) + 1:03d}"
        self.records.append(
            {
                "parentUuid": None if side else self.prev,
                "isSidechain": side,
                "type": role,
                "uuid": uid,
                "message": {"role": role, "content": content},
            }
        )
        if not side:
            self.prev = uid

    def call(
        self, cid: str, name: str, args: dict[str, Any], out: str, err: bool = False
    ) -> None:
        self.add(
            "assistant", [{"type": "tool_use", "id": cid, "name": name, "input": args}]
        )
        res: dict[str, Any] = {
            "type": "tool_result",
            "tool_use_id": cid,
            "content": out,
        }
        if err:
            res["is_error"] = True
        self.add("user", [res])

    def filler(self, count: int) -> None:
        for i in range(count):
            self.add("assistant", f"step {i}")

    def write(self, path: Path) -> Path:
        path.write_text(
            "".join(json.dumps(r) + "\n" for r in self.records), encoding="utf-8"
        )
        return path


def _run_case(tmp_path: Path, build, *extra: str) -> list[str]:
    t = Transcript()
    t.add("user", "start")
    build(t)
    t.filler(30)
    proc, out = _digest(tmp_path, t.write(tmp_path / "in.jsonl"), *extra)
    assert proc.returncode == 0, proc.stderr
    return _ledger(out)


def test_r1_fires_on_later_successful_edit(tmp_path: Path) -> None:
    def build(t: Transcript) -> None:
        t.call("r1", "Read", {"file_path": "/p/a.py"}, "short content")
        t.call("e1", "Edit", {"file_path": "/p/a.py"}, "edited")

    lines = _run_case(tmp_path, build, "--pin-recent", "1")
    assert [ln.split()[3] for ln in lines] == ["r1"]
    assert "rule=R1" in lines[0] and "truncated" in lines[0]


def test_r1_does_not_fire_on_failed_edit(tmp_path: Path) -> None:
    def build(t: Transcript) -> None:
        t.call("r1", "Read", {"file_path": "/p/a.py"}, "short content")
        t.call("e1", "Edit", {"file_path": "/p/a.py"}, "not found", err=True)

    assert _run_case(tmp_path, build, "--pin-recent", "1") == []


def test_partial_later_read_does_not_supersede_full_read(tmp_path: Path) -> None:
    def build(t: Transcript) -> None:
        t.call("full", "Read", {"file_path": "/p/a.py"}, "whole file")
        t.call(
            "part", "Read", {"file_path": "/p/a.py", "offset": 5, "limit": 3}, "lines"
        )

    assert _run_case(tmp_path, build, "--pin-recent", "1") == []


def test_covering_later_read_supersedes_partial_read(tmp_path: Path) -> None:
    def build(t: Transcript) -> None:
        t.call(
            "part", "Read", {"file_path": "/p/a.py", "offset": 5, "limit": 3}, "lines"
        )
        t.call("full", "Read", {"file_path": "/p/a.py"}, "whole file")

    lines = _run_case(tmp_path, build, "--pin-recent", "1")
    assert [ln.split()[3] for ln in lines] == ["part"]


def test_windows_and_forward_slash_paths_are_one_path(tmp_path: Path) -> None:
    def build(t: Transcript) -> None:
        t.call("r1", "Read", {"file_path": "C:\\Repo\\Src\\a.py"}, "content")
        t.call("e1", "Write", {"file_path": "c:/repo/src/a.py"}, "written")

    lines = _run_case(tmp_path, build, "--pin-recent", "1")
    assert [ln.split()[3] for ln in lines] == ["r1"]


def test_r2_fires_on_long_old_result_only(tmp_path: Path) -> None:
    def build(t: Transcript) -> None:
        t.call("long", "Grep", {"pattern": "x"}, "y" * 2500)
        t.call("short", "Grep", {"pattern": "z"}, "y" * 100)

    lines = _run_case(tmp_path, build, "--pin-recent", "1")
    assert [ln.split()[3] for ln in lines] == ["long"]
    assert "rule=R2" in lines[0] and "chars=2500->300" in lines[0]


def test_r3_fires_only_on_byte_identical_results(tmp_path: Path) -> None:
    def build(t: Transcript) -> None:
        t.call("a1", "Grep", {"pattern": "same"}, "result")
        t.call("a2", "Grep", {"pattern": "same"}, "result")
        t.call("b1", "Grep", {"pattern": "diff"}, "first")
        t.call("b2", "Grep", {"pattern": "diff"}, "second")

    lines = _run_case(tmp_path, build, "--pin-recent", "1")
    assert [ln.split()[3] for ln in lines] == ["a1"]
    assert lines[0].startswith("- omitted:") and "rule=R3" in lines[0]


def test_never_touched_results_stay_out_of_the_ledger(tmp_path: Path) -> None:
    def build(t: Transcript) -> None:
        big = "z" * 2600
        t.call("err", "Read", {"file_path": "/p/m.py"}, big, err=True)
        t.call("bash", "Bash", {"command": "pytest"}, big)
        t.call("web", "WebFetch", {"url": "https://example.invalid"}, big)
        t.call("log", "Read", {"file_path": "/p/app.log"}, big)
        t.call("logs", "Read", {"file_path": "/p/logs/out.txt"}, big)
        t.call("mcp", "mcp__srv__tool", {}, big)

    assert _run_case(tmp_path, build, "--pin-recent", "1") == []


def test_fixture_ledger_pairs_parallel_blocks_and_excludes_protected(
    tmp_path: Path,
) -> None:
    proc, out = _digest(tmp_path, _FIXTURE)
    assert proc.returncode == 0, proc.stderr
    ids = {ln.split()[3]: ln for ln in _ledger(out)}
    assert set(ids) == {"tu_read1", "tu_grep1", "tu_dup1"}
    assert "chars=2500->300" in ids["tu_read1"] and "chars=2600->300" in ids["tu_grep1"]


def test_sidechain_is_pinned_and_unknown_records_are_counted(tmp_path: Path) -> None:
    proc, out = _digest(tmp_path, _FIXTURE)
    summary = json.loads(proc.stdout)
    assert "tu_side" not in "\n".join(_ledger(out))
    assert summary["unknown_records"] == 2
    assert {
        "status",
        "messages_in",
        "user_messages_kept",
        "ledger_lines",
        "est_tokens_before",
        "est_tokens_after",
    } <= set(summary)
    assert summary["ledger_lines"] == len(_ledger(out))


def test_every_user_message_is_verbatim_and_secret_stays_out_of_ledger(
    tmp_path: Path,
) -> None:
    proc, out = _digest(tmp_path, _FIXTURE)
    digest = out.read_text(encoding="utf-8")
    expected = []
    for line in _FIXTURE.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        content = (
            rec.get("message", {}).get("content") if rec.get("type") == "user" else None
        )
        if isinstance(content, str):
            expected.append(content)
    assert expected and all(text in digest for text in expected)
    assert _SECRET in digest
    assert _SECRET not in _section(digest, "Omission ledger")
    assert json.loads(proc.stdout)["user_messages_kept"] >= len(expected)


def test_malformed_input_exits_2_naming_the_line(tmp_path: Path) -> None:
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"type": "user"}\nnot json\n', encoding="utf-8")
    proc, out = _digest(tmp_path, bad)
    assert proc.returncode == 2 and "2" in proc.stderr and not out.exists()


def test_missing_input_exits_2(tmp_path: Path) -> None:
    proc, _ = _digest(tmp_path, tmp_path / "absent.jsonl")
    assert proc.returncode == 2


def test_existing_output_is_not_overwritten(tmp_path: Path) -> None:
    out = tmp_path / "digest.md"
    out.write_text("keep me", encoding="utf-8")
    proc = _cli([str(_FIXTURE), "--out", str(out)])
    assert proc.returncode == 2
    assert out.read_text(encoding="utf-8") == "keep me"


def test_output_equal_to_input_exits_2(tmp_path: Path) -> None:
    source = tmp_path / "in.jsonl"
    source.write_text(_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    before = source.read_bytes()
    assert _cli([str(source), "--out", str(source)]).returncode == 2
    assert source.read_bytes() == before


def test_output_inside_git_worktree_needs_the_flag(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    out = repo / "digest.md"
    assert _cli([str(_FIXTURE), "--out", str(out)]).returncode == 2
    assert not out.exists()
    assert _cli([str(_FIXTURE), "--out", str(out), "--allow-in-repo"]).returncode == 0
    assert out.exists()


@pytest.mark.skipif(
    _ON_WINDOWS, reason="creating symlinks needs elevated rights on Windows"
)
def test_symlinked_output_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.md"
    link = tmp_path / "link.md"
    link.symlink_to(target)
    assert _cli([str(_FIXTURE), "--out", str(link)]).returncode == 2
    assert not target.exists()


def test_input_is_never_modified(tmp_path: Path) -> None:
    before = hashlib.sha256(_FIXTURE.read_bytes()).hexdigest()
    proc, _ = _digest(tmp_path, _FIXTURE)
    assert proc.returncode == 0
    assert hashlib.sha256(_FIXTURE.read_bytes()).hexdigest() == before


@pytest.mark.skipif(_ON_WINDOWS, reason="POSIX mode bits do not apply on Windows")
def test_output_mode_is_0600(tmp_path: Path) -> None:
    _, out = _digest(tmp_path, _FIXTURE)
    assert (out.stat().st_mode & 0o777) == 0o600


def test_default_output_goes_under_nexus_hub_home(tmp_path: Path) -> None:
    home = tmp_path / "home"
    env_before = os.environ.get("NEXUS_HUB_HOME")
    os.environ["NEXUS_HUB_HOME"] = str(home)
    try:
        proc = _cli([str(_FIXTURE)])
    finally:
        if env_before is None:
            os.environ.pop("NEXUS_HUB_HOME")
        else:
            os.environ["NEXUS_HUB_HOME"] = env_before
    assert proc.returncode == 0, proc.stderr
    assert (home / "state" / "handoffs" / "long_session-digest.md").is_file()


def _rec(uid: str, parent: str | None, role: str, content: Any, **extra: Any) -> dict:
    rec: dict[str, Any] = {
        "parentUuid": parent,
        "isSidechain": False,
        "type": role,
        "uuid": uid,
        "message": {"role": role, "content": content},
    }
    rec.update(extra)
    return rec


def test_compact_boundary_keeps_earlier_messages_and_labels_summary(
    tmp_path: Path,
) -> None:
    boundary = {
        "type": "system",
        "subtype": "compact_boundary",
        "uuid": "b1",
        "parentUuid": None,
        "logicalParentUuid": "a2",
        "isSidechain": False,
    }
    records = [
        _rec("a1", None, "user", "#pin keep tabs in Makefile"),
        _rec("a2", "a1", "assistant", "ok"),
        boundary,
        _rec("c1", "b1", "user", "SUMMARY-OF-EARLIER-WORK", isCompactSummary=True),
        _rec("c2", "c1", "user", "META-CAVEAT-TEXT", isMeta=True),
        _rec("c3", "c2", "user", "message after the boundary"),
        _rec("c4", "c3", "assistant", "done"),
    ]
    source = tmp_path / "in.jsonl"
    source.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    proc, out = _digest(tmp_path, source)
    assert proc.returncode == 0, proc.stderr
    text = out.read_text(encoding="utf-8")
    users = _section(text, "User messages")
    assert "#pin keep tabs in Makefile" in users
    assert "message after the boundary" in users
    assert "SUMMARY-OF-EARLIER-WORK" not in users
    assert "META-CAVEAT-TEXT" not in text
    assert "keep tabs in Makefile" in _section(text, "Pinned rules")
    summaries = _section(text, "Compaction summaries")
    assert "SUMMARY-OF-EARLIER-WORK" in summaries
    assert json.loads(proc.stdout)["user_messages_kept"] == 2
