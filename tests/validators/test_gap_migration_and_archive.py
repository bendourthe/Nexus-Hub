"""Gap migration, the bounded minor gap scope, and the closed-minor archive.

Covers v4.13.6 Phase 4 (T029-T034):

- `minor_close.py migrate`: a listed gap to a new and to an existing target, a
  double migration, a re-run that never duplicates an entry, and the refusals
  (unlisted id, security item not named, gap created during the run, concurrent edit);
- `gaps.minor` in `completion_minor.py`: the scope stops at the run's minor, a
  migrated copy never reopens it, a hand-written marker pair is not accepted, and a
  ledger another run owns or an unmerged branch changes is excluded and reported;
- `gaps.version` of a minor member accepts only a verified migration;
- `minor_close.py archive`: every reference class repaired with zero newly broken
  links, each refusal condition, a failed link check and a locked directory leaving
  the tree unmoved, the record re-frozen, `archive.minor`, and `members` still
  resolving the archived plans.

Every repository is a throwaway with a local bare remote and the committed `gh`
stand-in; no case touches the network.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest

from .test_check_plan_completion import (  # noqa: F401  (autouse fixture re-exported)
    _git,
    _isolated_git_config,
)
from .test_completion_minor_record import (  # noqa: F401  (autouse fixture re-exported)
    SESSION,
    Minor,
    _no_transport_overrides,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "scripts"
CLOSE = SCRIPTS / "minor_close.py"
sys.path.insert(0, str(SCRIPTS))
import check_plan_completion as ck
import completion_minor as cm
import minor_close as mc


def test_operational_reference_inventory_separates_historical_and_live_paths(tmp_path: Path) -> None:
    old, new = "docs/releases/v0/v0.5", "docs/archives/v0/v0.5"
    contents = {
        "config.json": json.dumps({"input": old + "/source.md", "relative": "./" + old + "/other.md", "inputs": {old + "/source.md": "hash"}, "embedded": "history: " + old + "/capture.md", "other": old + "0/source.md"}),
        "docs/handbooks/handbooks.json": json.dumps({"inputs": [old + "/source.md"]}),
        ".gitattributes": '"' + old + '/**" -text\n',
        "docs/evidence/receipt.json": json.dumps({"input": old + "/source.md"}),
        "docs/archives/v0/v0.4/receipt.json": json.dumps({"input": old + "/source.md"}),
        "docs/note.md": "`" + old + "/source.md`\n",
    }
    for rel, text in contents.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    before = {rel: (tmp_path / rel).read_bytes() for rel in contents}
    result = mc.reference_inventory(tmp_path, list(contents), [(old, new)])
    assert not result["incomplete"]
    assert result["blocking"] == 5
    assert {entry["path"] for entry in result["findings"] if entry["category"] == "operational"} == {"config.json", "docs/handbooks/handbooks.json", ".gitattributes"}
    assert any(entry["category"] == "unverified" for entry in result["findings"])
    assert all(entry["line"] > 0 for entry in result["findings"])
    assert {rel: (tmp_path / rel).read_bytes() for rel in contents} == before


def test_reference_inventory_oversize_and_display_limits_are_distinct(tmp_path: Path) -> None:
    old, new = "docs/releases/v0/v0.5", "docs/archives/v0/v0.5"
    target = tmp_path / "live.json"
    target.write_text(json.dumps([old + f"/file-{n}.md" for n in range(120)]), encoding="utf-8")
    result = mc.reference_inventory(tmp_path, ["live.json"], [(old, new)])
    assert result["blocking"] == result["total_findings"] == 120
    assert len(result["findings"]) == 100 and result["display_omitted"] == 20
    assert not result["incomplete"]
    target.write_bytes(b" " * (2 * 1024 * 1024 + 1))
    result = mc.reference_inventory(tmp_path, ["live.json"], [(old, new)])
    assert result["incomplete"] and result["omitted"] == 1


def test_archive_source_repair_preserves_python_comments_and_docstrings(tmp_path: Path) -> None:
    old, new = "docs/releases/v0/v0.5", "docs/archives/v0/v0.5"
    target = tmp_path / "scripts" / "probe.py"
    target.parent.mkdir()
    text = f'# history {old}/source.md\n"""History {old}/source.md"""\nMARK = "#"; LIVE = "{old}/source.md#anchor" # history {old}/source.md\n'
    target.write_text(text, encoding="utf-8")
    text = target.read_bytes().decode("utf-8")
    repairs = mc.plan_moves_repairs(tmp_path, [("scripts/probe.py", "scripts/probe.py", "scripts/probe.py")], [(old, new)])
    assert len(repairs) == 1
    assert repairs[0].repaired == text.replace(f'LIVE = "{old}', f'LIVE = "{new}')


def test_archive_source_alias_cannot_copy_outside_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old, new = "docs/releases/v0/v0.5", "docs/archives/v0/v0.5"
    root = tmp_path / "repo"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "probe.py").write_text(f'SECRET = "{old}/secret.md"\n', encoding="utf-8")
    alias = root / "scripts"
    root.mkdir()
    if sys.platform == "win32":
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(alias), str(outside)], capture_output=True, check=False, **ck.NO_WINDOW)
        if made.returncode:
            pytest.skip("junction unavailable")
    else:
        alias.symlink_to(outside, target_is_directory=True)
    try:
        original = (outside / "probe.py").read_bytes()
        real_open = Path.open

        def forbid_outside(self, *args, **kwargs):
            if self.resolve() == (outside / "probe.py").resolve():
                raise AssertionError("outside contents must never be opened")
            return real_open(self, *args, **kwargs)

        with monkeypatch.context() as guard:
            guard.setattr(Path, "open", forbid_outside)
            repairs = mc.plan_moves_repairs(root, [("scripts/probe.py", "scripts/probe.py", "scripts/probe.py")], [(old, new)])
            assert repairs == []
            result = mc.reference_inventory(root, ["scripts/probe.py"], [(old, new)])
            assert result["incomplete"]
        assert (outside / "probe.py").read_bytes() == original
    finally:
        if sys.platform == "win32":
            alias.rmdir()
        else:
            alias.unlink()


def test_archive_rejects_in_tree_junction_without_path_is_junction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform != "win32":
        pytest.skip("native Windows junction")
    target = tmp_path / "real-programs"
    target.mkdir()
    (target / "probe.py").write_text('LIVE = "docs/releases/v0/v0.5/input.md"\n', encoding="utf-8")
    alias = tmp_path / "scripts"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(alias), str(target)], capture_output=True, check=False, **ck.NO_WINDOW)
    if made.returncode:
        pytest.skip("junction unavailable")
    try:
        with monkeypatch.context() as guard:
            guard.delattr(Path, "is_junction", raising=False)
            assert not mc.safe_reference_path(tmp_path, "scripts/probe.py")
            result = mc.reference_inventory(tmp_path, ["scripts/probe.py"], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
            assert result["incomplete"] and result["omitted"] == 1
    finally:
        alias.rmdir()


@pytest.mark.parametrize("raw", [b"\xff", b'{"bad":'])
def test_reference_inventory_invalid_supported_input_is_incomplete(tmp_path: Path, raw: bytes) -> None:
    (tmp_path / "live.json").write_bytes(raw)
    result = mc.reference_inventory(tmp_path, ["live.json"], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
    assert result["incomplete"] and result["omitted"] == 1
    assert (tmp_path / "live.json").read_bytes() == raw


def test_reference_inventory_unparseable_active_historical_capture_is_scanned_as_text(tmp_path: Path) -> None:
    rel = "docs/releases/v0/v0.4/development/evidence/capture.json"
    raw = b'PASS detector run\n{"source": "docs/releases/v0/v0.5/plan.md"}\n'
    (tmp_path / rel).parent.mkdir(parents=True)
    (tmp_path / rel).write_bytes(raw)
    moves = [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")]
    result = mc.reference_inventory(tmp_path, [rel], moves)
    assert not result["incomplete"] and result["omitted"] == 0 and result["blocking"] == 0
    assert [(f["line"], f["category"]) for f in result["findings"]] == [(2, "historical")]
    assert (tmp_path / rel).read_bytes() == raw
    (tmp_path / rel).write_bytes(b"\xff")
    assert mc.reference_inventory(tmp_path, [rel], moves)["incomplete"]


def test_reference_inventory_binary_file_without_a_mention_is_clear(tmp_path: Path) -> None:
    moves = [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")]
    (tmp_path / "fixture.txt").write_bytes(b"\xb4YU\x00\xff\xfe")
    result = mc.reference_inventory(tmp_path, ["fixture.txt"], moves)
    assert not result["incomplete"] and result["omitted"] == 0 and result["findings"] == []
    (tmp_path / "fixture.txt").write_bytes(b"\xff docs/releases/v0/v0.5/plan.md")
    assert mc.reference_inventory(tmp_path, ["fixture.txt"], moves)["incomplete"]


@pytest.mark.parametrize("suffix", [".ps1", ".psm1"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_reference_inventory_supported_script_text_keeps_path_findings(tmp_path: Path, suffix: str, encoding: str) -> None:
    old, new = "docs/releases/v0/v0.5", "docs/archives/v0/v0.5"
    rel = "job" + suffix
    raw = ('$inputPath = "' + old + '/source.md"\n').encode(encoding)
    (tmp_path / rel).write_bytes(raw)
    result = mc.reference_inventory(tmp_path, [rel], [(old, new)])
    assert not result["incomplete"] and result["omitted"] == result["blocking"] == 0
    assert [(entry["path"], entry["category"]) for entry in result["findings"]] == [(rel, "historical-or-ambiguous")]
    assert (tmp_path / rel).read_bytes() == raw


@pytest.mark.parametrize("rel", ["job.ps1", "job.psm1", "live.json", ".gitattributes"])
@pytest.mark.parametrize("encoding,bom", [
    ("utf-16-le", b"\xff\xfe"), ("utf-16-be", b"\xfe\xff"),
    ("utf-32-le", b"\xff\xfe\x00\x00"), ("utf-32-be", b"\x00\x00\xfe\xff"),
])
def test_reference_inventory_wide_text_encoding_fails_closed(tmp_path: Path, rel: str, encoding: str, bom: bytes) -> None:
    old, new = "docs/releases/v0/v0.5", "docs/archives/v0/v0.5"
    text = json.dumps({"input": old + "/source.md"}) if rel.endswith(".json") else old + "/source.md -text\n"
    raw = bom + text.encode(encoding)
    (tmp_path / rel).write_bytes(raw)
    result = mc.reference_inventory(tmp_path, [rel], [(old, new)])
    assert result["incomplete"] and result["omitted"] == 1
    assert [(entry["path"], entry["category"]) for entry in result["findings"]] == [(rel, "unverified")]
    assert (tmp_path / rel).read_bytes() == raw


@pytest.mark.parametrize("encoding", ["utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
def test_reference_inventory_nul_separated_script_cannot_look_mention_free(tmp_path: Path, encoding: str) -> None:
    old, new = "docs/releases/v0/v0.5", "docs/archives/v0/v0.5"
    raw = ('$inputPath = "' + old + '/source.md"\n').encode(encoding)
    (tmp_path / "job.ps1").write_bytes(raw)
    result = mc.reference_inventory(tmp_path, ["job.ps1"], [(old, new)])
    assert result["incomplete"] and result["omitted"] == 1
    assert (tmp_path / "job.ps1").read_bytes() == raw


@pytest.mark.parametrize("rel", ["job.ps1", "live.json", ".gitattributes"])
@pytest.mark.parametrize("raw", [b"\xff", b"\xef\xbb\xbf\xff", b"\xff\xfe\x00", b"\x00\x00\xfe\xff\x00"])
def test_reference_inventory_malformed_operational_encoding_is_incomplete(tmp_path: Path, rel: str, raw: bytes) -> None:
    (tmp_path / rel).write_bytes(raw)
    result = mc.reference_inventory(tmp_path, [rel], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
    assert result["incomplete"] and result["omitted"] == 1
    assert (tmp_path / rel).read_bytes() == raw


def test_reference_inventory_valid_utf8_runtime_nul_fixture_is_clear(tmp_path: Path) -> None:
    raw = b'["a value with control characters", { value: `abcdefghijklmnop\x00q` }]\n'
    target = tmp_path / "session.test.ts"
    target.write_bytes(raw)
    result = mc.reference_inventory(tmp_path, [target.name], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
    assert not result["incomplete"] and result["omitted"] == 0 and result["findings"] == []
    assert target.read_bytes() == raw


@pytest.mark.parametrize("rel", ["job.ps1", "fixture.txt"])
@pytest.mark.parametrize("encoding", ["utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
def test_reference_inventory_nonascii_wide_reference_without_bom_is_incomplete(tmp_path: Path, rel: str, encoding: str) -> None:
    old, new = "docs/releases/v0/v0.5", "docs/archives/v0/v0.5"
    raw = ('# \u00e9\n$inputPath = "' + old + '/source.md"\n').encode(encoding)
    target = tmp_path / rel
    target.write_bytes(raw)
    result = mc.reference_inventory(tmp_path, [rel], [(old, new)])
    assert result["incomplete"] and result["omitted"] == 1
    assert target.read_bytes() == raw


@pytest.mark.parametrize("archive_root", ["docs/archives", "docs/archive"])
@pytest.mark.parametrize("padding", [0, mc.REFERENCE_MAX_BYTES + 1])
def test_reference_inventory_protected_archive_json_is_metadata_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archive_root: str, padding: int) -> None:
    rel = archive_root + "/v0/v0.4/receipt.json"
    target = tmp_path / rel
    target.parent.mkdir(parents=True)
    raw = json.dumps({"input": "docs/releases/v0/v0.5/source.md", "padding": "x" * padding}).encode()
    target.write_bytes(raw)
    real_open = Path.open

    def forbid_body(self, *args, **kwargs):
        if self == target:
            raise AssertionError("protected archive JSON body must not be opened")
        return real_open(self, *args, **kwargs)

    with monkeypatch.context() as guard:
        guard.setattr(Path, "open", forbid_body)
        result = mc.reference_inventory(tmp_path, [rel], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
    assert result["scanned"] == result["omitted"] == result["total_findings"] == 0
    assert not result["incomplete"] and result["classified_historical"] == 1
    assert len(result["not_read"]) == 1 and result["not_read_display_omitted"] == 0
    assert result["not_read"][0]["path"] == rel and result["not_read"][0]["bytes"] == len(raw)
    assert "protected archive JSON" in result["not_read"][0]["reason"] and "body not read" in result["not_read"][0]["reason"]
    assert target.read_bytes() == raw


@pytest.mark.parametrize("rel", ["live.json", "docs/releases/v0/v0.4/development/receipt.json", "docs/evidence/receipt.json", "docs/archives-lookalike/receipt.json"])
def test_reference_inventory_required_json_over_cap_stays_incomplete(tmp_path: Path, rel: str) -> None:
    target = tmp_path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b" " * (mc.REFERENCE_MAX_BYTES + 1))
    result = mc.reference_inventory(tmp_path, [rel], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
    assert result["incomplete"] and result["omitted"] == 1
    assert result["classified_historical"] == 0 and result["not_read"] == []


def test_reference_inventory_protected_json_hardlink_cannot_hide_live_input(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    live = tmp_path / "live.json"
    live.write_bytes(b'{"input":"docs/releases/v0/v0.5/source.md"}')
    rel = "docs/archives/v0/v0.4/receipt.json"
    target = tmp_path / rel
    target.parent.mkdir(parents=True)
    try:
        os.link(live, target)
    except OSError as exc:
        pytest.skip("private hard-link creation unavailable: " + str(exc))
    assert target.stat().st_nlink > 1
    real_open = Path.open

    def forbid_body(self, *args, **kwargs):
        if self in {live, target}:
            raise AssertionError("aliased protected JSON body must not be opened")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", forbid_body)
    result = mc.reference_inventory(tmp_path, [rel], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
    assert result["incomplete"] and result["omitted"] == 1
    assert result["classified_historical"] == 0 and result["not_read"] == []


def test_reference_inventory_archive_traversal_cannot_classify_live_json(tmp_path: Path) -> None:
    (tmp_path / "docs/archives").mkdir(parents=True)
    (tmp_path / "docs/live.json").write_bytes(b'{"input":"docs/releases/v0/v0.5/source.md"}')
    result = mc.reference_inventory(tmp_path, ["docs/archives/../live.json"], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
    assert result["incomplete"] and result["omitted"] == 1
    assert result["classified_historical"] == 0 and result["not_read"] == []


def test_reference_inventory_protected_metadata_uses_bounded_honest_counts(tmp_path: Path) -> None:
    files = [f"docs/archives/v0/v0.4/receipt-{index:03}.json" for index in range(120)]
    for rel in files:
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"not parsed historical bytes")
    (tmp_path / "live.json").write_bytes(b'{"input":"docs/releases/v0/v0.5/source.md"}')
    result = mc.reference_inventory(tmp_path, [*files, "live.json"], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
    assert not result["incomplete"] and result["scanned"] == 1
    assert result["classified_historical"] == 120 and result["blocking"] == result["total_findings"] == 1
    assert [(entry["path"], entry["category"]) for entry in result["findings"]] == [("live.json", "operational")]
    assert "docs/archives/v0/v0.5/source.md" in result["findings"][0]["remedy"]
    assert len(result["findings"]) + len(result["not_read"]) == mc.REFERENCE_DISPLAY_LIMIT
    assert result["not_read_display_omitted"] == 120 - len(result["not_read"])


def test_reference_inventory_unreadable_input_cannot_authorize_move(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "live.json"
    target.write_text("{}", encoding="utf-8")
    real_open = Path.open

    def unavailable(self, *args, **kwargs):
        if self == target:
            raise PermissionError("fixture unavailable")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", unavailable)
    result = mc.reference_inventory(tmp_path, ["live.json"], [("docs/releases/v0/v0.5", "docs/archives/v0/v0.5")])
    assert result["incomplete"] and result["omitted"] == 1


def test_archive_wide_encoded_script_refuses_before_files_or_record_change(repo) -> None:
    closed_minor(repo)
    script = repo.work / "scripts/job.ps1"
    script.write_bytes(b"\xff\xfe" + f'$inputPath = "{V05}/development/evidence.md"\n'.encode("utf-16-le"))
    repo.commit("private wide encoded source input")
    record_path = cm.record_file(ck, repo.rctx(), "v0.5")
    record_before = (record_path.read_bytes(), record_path.stat().st_mtime_ns)
    tracked = _git(repo.work, "ls-files").splitlines()
    before = {rel: ((repo.work / rel).read_bytes(), (repo.work / rel).stat().st_mtime_ns) for rel in tracked}
    head, index = repo.head(), _git(repo.work, "write-tree")
    refused = archive(repo, "--apply")
    assert refused.returncode == 3, refused.stdout + refused.stderr
    assert "cannot-verify" in refused.stdout and "archive reference inventory incomplete" in refused.stdout
    assert (repo.work / V05).is_dir() and not (repo.work / "docs/archives/v0/v0.5").exists()
    assert (record_path.read_bytes(), record_path.stat().st_mtime_ns) == record_before
    assert {rel: ((repo.work / rel).read_bytes(), (repo.work / rel).stat().st_mtime_ns) for rel in tracked} == before
    assert repo.head() == head and _git(repo.work, "write-tree") == index


@pytest.mark.parametrize("live_oversize", [True, False])
def test_archive_protected_json_metadata_preserves_transaction_boundaries(repo, live_oversize: bool) -> None:
    closed_minor(repo)
    protected = repo.work / "docs/archives/v0/v0.4/receipt.json"
    protected.parent.mkdir(parents=True)
    protected.write_bytes(json.dumps({"input": V05 + "/development/evidence.md", "padding": "x" * (mc.REFERENCE_MAX_BYTES + 1)}).encode() + b"\r\n")
    raw_capture = protected.parent / "capture.log"
    raw_capture.write_bytes(b"\xef\xbb\xbf" + f"historical {V05}/development/evidence.md\r\n".encode())
    destination = "docs/archives/v0/v0.5/development/evidence.md"
    repo.write("live.json", json.dumps({"input": V05 + "/development/evidence.md" if live_oversize else destination,
        "padding": "x" * (mc.REFERENCE_MAX_BYTES + 1) if live_oversize else ""}))
    repo.commit("private protected archive metadata inputs")
    record_path = cm.record_file(ck, repo.rctx(), "v0.5")
    record_before = (record_path.read_bytes(), record_path.stat().st_mtime_ns)
    original = json.loads(record_before[0])
    preserved = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in (protected, raw_capture)}
    capture = repo.work / f"{V05}/development/capture.json"
    capture_before = (capture.read_bytes(), capture.stat().st_mtime_ns)
    tracked = _git(repo.work, "ls-files").splitlines()
    before = {rel: ((repo.work / rel).read_bytes(), (repo.work / rel).stat().st_mtime_ns) for rel in tracked}
    head, index = repo.head(), _git(repo.work, "write-tree")
    result = archive(repo, "--apply")
    reports = [json.loads(line.removeprefix("archive-reference-inventory ")) for line in result.stderr.splitlines()
        if line.startswith("archive-reference-inventory ")]
    assert reports and all(report["classified_historical"] >= 1 for report in reports)
    assert all(any(item["path"] == protected.relative_to(repo.work).as_posix() for item in report["not_read"]) for report in reports)
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in preserved} == preserved
    if live_oversize:
        assert result.returncode == 3 and "archive reference inventory incomplete" in result.stdout, result.stdout + result.stderr
        assert (repo.work / V05).is_dir() and not (repo.work / "docs/archives/v0/v0.5").exists()
        assert (record_path.read_bytes(), record_path.stat().st_mtime_ns) == record_before
        assert {rel: ((repo.work / rel).read_bytes(), (repo.work / rel).stat().st_mtime_ns) for rel in tracked} == before
        assert repo.head() == head and _git(repo.work, "write-tree") == index
    else:
        assert result.returncode == 0 and result.stdout.startswith("ARCHIVED v0.5"), result.stdout + result.stderr
        assert (repo.work / destination).is_file() and not (repo.work / V05).exists()
        moved_capture = repo.work / "docs/archives/v0/v0.5/development/capture.json"
        assert (moved_capture.read_bytes(), moved_capture.stat().st_mtime_ns) == capture_before
        assert record_path.read_bytes() != record_before[0]
        state = repo.load(None)
        assert state.forced is None and state.record is not None
        assert all(state.record[field] == original[field] for field in ("nonce", "session_id", "approvals"))
        assert all(member["plan_path"].startswith("docs/archives/v0/v0.5/") for member in state.record["members"])
        assert _git(repo.work, "status", "--porcelain").strip() == ""


def test_archive_reference_preflight_refuses_then_owner_repair_succeeds(repo) -> None:
    closed_minor(repo)
    destination = "docs/archives/v0/v0.5/development/evidence.md"
    repo.write("live.json", json.dumps({"input": f"{V05}/development/evidence.md"}) + "\n")
    repo.write("docs/archives/v0/v0.4/receipt.md", f"# Receipt\n\n[record](../../../releases/v0/v0.5/development/evidence.md)\n")
    (repo.work / f"{V05}/development/capture.json").write_bytes(b"\xef\xbb\xbf" + json.dumps({"path": f"{V05}/development/evidence.md"}).encode() + b"\r\n")
    (repo.work / f"{V05}/development/capture.log").write_bytes(b"\xef\xbb\xbf" + f"captured {V05}/development/evidence.md\r\n".encode())
    repo.commit("live consumer and historical receipt")
    raw = {name: (repo.work / f"{V05}/development/{name}").read_bytes() for name in ("capture.json", "capture.log")}
    receipt = repo.work / "docs/archives/v0/v0.4/receipt.md"
    receipt_before = receipt.read_bytes()
    refused = archive(repo, "--apply")
    assert refused.returncode == 3 and "archive-reference-unresolved" in refused.stdout, refused.stdout + refused.stderr
    assert (repo.work / V05).is_dir()
    assert not (repo.work / "docs/archives/v0/v0.5").exists()
    assert all((repo.work / f"{V05}/development/{name}").read_bytes() == content for name, content in raw.items())
    repo.write("live.json", json.dumps({"input": destination}) + "\n")
    repo.commit("consumer-owned input repair")
    completed = archive(repo, "--apply")
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert (repo.work / json.loads(repo.read("live.json"))["input"]).is_file()
    assert all((repo.work / f"docs/archives/v0/v0.5/development/{name}").read_bytes() == content for name, content in raw.items())
    assert receipt.read_bytes() == receipt_before.replace(b"../../../releases/v0/v0.5/", b"../v0.5/")
    assert "newly_broken covers Markdown-link comparison only" in completed.stderr


def test_archive_rescans_after_link_baseline_before_any_move(repo, monkeypatch: pytest.MonkeyPatch) -> None:
    closed_minor(repo)
    rctx = repo.rctx()
    files = _git(repo.work, "ls-files").splitlines()
    record_path = cm.record_file(ck, rctx, "v0.5")
    record_before = record_path.read_bytes()
    real_link = mc._link_run
    injected = False

    def baseline_change(*args):
        nonlocal injected
        result = real_link(*args)
        if args[1] == "baseline" and not injected:
            injected = True
            repo.write("late.json", json.dumps({"input": V05 + "/development/evidence.md"}) + "\n")
            _git(repo.work, "add", "--", "late.json")
        return result

    monkeypatch.setattr(mc, "_link_run", baseline_change)
    with pytest.raises(mc.Refused, match="archive-reference-unresolved"):
        mc._apply_moves(rctx, [(V05, "docs/archives/v0/v0.5")], files, LINK_CHECKER, "docs: fixture archive")
    assert injected and (repo.work / V05).is_dir()
    assert not (repo.work / "docs/archives/v0/v0.5").exists()
    assert json.loads(repo.read("late.json"))["input"].startswith(V05)
    assert record_path.read_bytes() == record_before


@pytest.mark.parametrize("rel", ["tests/evidence/capture.py", "scripts/EVIDENCE/receipt.sh", "tests/fixtures/receipt.json"])
def test_raw_captures_win_over_legacy_source_suffixes(tmp_path: Path, rel: str) -> None:
    old, new = "docs/releases/v0/v0.5", "docs/archives/v0/v0.5"
    target = tmp_path / rel
    target.parent.mkdir(parents=True)
    target.write_bytes(f'VALUE = "{old}/capture.md"\r\n'.encode())
    before = target.read_bytes()
    assert mc.plan_moves_repairs(tmp_path, [(rel, rel, rel)], [(old, new)]) == []
    assert target.read_bytes() == before


def test_archive_attribute_owner_repair_preserves_effective_projected_selector(repo) -> None:
    closed_minor(repo)
    target = "docs/archives/v0/v0.5/development/evidence.md"
    repo.write(".gitattributes", f'"{V05}/**" -text\n')
    repo.commit("live old attribute selector")
    refused = archive(repo)
    assert refused.returncode == 3 and "archive-reference-unresolved" in refused.stdout
    repo.write(".gitattributes", '"docs/archives/v0/v0.5/**" -text\n')
    repo.commit("owner repairs projected archive selector")
    before = (repo.work / ".gitattributes").read_bytes()
    result = archive(repo, "--apply")
    assert result.returncode == 0, result.stdout + result.stderr
    assert _git(repo.work, "check-attr", "text", "--", target) == target + ": text: unset"
    assert (repo.work / ".gitattributes").read_bytes() == before

V05 = "docs/releases/v0/v0.5"
V06 = "docs/releases/v0/v0.6"
GAPS05 = f"{V05}/known-gaps.md"
GAPS06 = f"{V06}/known-gaps.md"
LINK_CHECKER = REPO_ROOT / "catalog" / "skills" / "code-cleanup" / "docs-layout-refactor" / "scripts" / "link-baseline.py"


def ledger(minor: str, sections: str, status: str = "in-progress", open_items: int | None = None) -> str:
    extra = f"**Open items**: {open_items}\n" if open_items is not None else ""
    return (
        f"# Known Gaps - {minor}\n\n**Project**: demo\n**Status**: {status}\n"
        f"**Last updated**: 2026-09-01\n{extra}\n{sections}"
    )


def section(version: str, wn_open: int, items: str, bg_open: int = 0) -> str:
    return (
        f"## {version}\n\n### Summary\n\n| Category | Open | Resolved |\n|---|---|---|\n"
        f"| Bugs / regressions (BG) | {bg_open} | 0 |\n| Warnings (WN) | {wn_open} | 0 |\n\n"
        f"### Open Items\n\n{items}### Resolved\n\n| ID | Title | Resolved in | Notes |\n|---|---|---|---|\n"
    )


WN3 = (
    "#### WN-3: The probe flakes on a cold cache\n\n"
    "- **Source phase**: Phase 2\n- **Plan reference**: [plan](plans/v0.5.2-alpha.md)\n"
    "- **Reason**: vendor API missing\n- **Suggested next step**: wait for the vendor\n\n"
)
BG2 = (
    "#### BG-2: Security token is logged at debug level\n\n"
    "- **Source phase**: Phase 1\n- **Reason**: needs the vendor's redaction hook\n\n"
)


class Close(Minor):
    """The Phase 2 two-plan v0.5 fixture plus known-gaps ledgers and forged records."""

    def write(self, rel: str, text: str) -> None:
        path = self.work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def read(self, rel: str) -> str:
        return (self.work / rel).read_text(encoding="utf-8")

    def head(self) -> str:
        return _git(self.work, "rev-parse", "HEAD").strip()

    def forge(self, token: str = "v0.5", bound: tuple[str, ...] = ("v0.5#WN-3",), named: tuple[str, ...] = (),
              archive: bool = True, start_head: str | None = None) -> dict:
        """A signed schema-2 record for `token`, as `record create` would write it."""
        rctx = self.rctx()
        major, minor = cm.parse_minor(ck, token)
        members = [
            {
                "version": p.version, "plan_path": p.rel, "plan_sha256": ck.plan_hash_text(p.text),
                "source_branch": f"feat/{p.version}-{p.slug}", "target_branch": "develop",
                "release_version": p.version, "tag": p.version,
                "approvals": {"classes": [{"class": "push-merge"}], "cleanup": {"branches": [], "worktrees": []}},
            }
            for p in cm.scan_plans(rctx.root, major, minor)
        ]
        classes = [{"class": "gap-migration", "bound": list(bound), "named": list(named)}]
        if archive:
            classes.append({"class": "archive-minor"})
        record = {
            "schema": ck.SCHEMA_MINOR, "scope": "minor", "minor": token, "repo_root": str(rctx.root),
            "remote_url": rctx.remote_url, "repo": "acme/demo", "session_id": SESSION,
            "worktree": str(rctx.root), "start_head": start_head or self.head(), "nonce": "nonce-" + token,
            "created": ck._now(), "members": members, "excluded": [],
            "approvals": {
                "remote_url": rctx.remote_url, "push_remote_url": rctx.push_remote_url, "repo": "acme/demo",
                "target_branch": "develop", "classes": classes, "spend_caps": {}, "page_sha256": "0" * 64,
            },
            "blockers": [], "pause": None, "completed": None,
        }
        record["approvals_hmac"] = ck._sign(record, ck._secret(create=True) or b"")
        path = rctx.scoped_record_path("minor:" + token)
        with ck.minor_creation_lease(rctx, token):
            raw = path.read_bytes() if path.exists() else None
            expected = hashlib.sha256(raw).hexdigest() if raw is not None else None
            with ck.minor_lease(path, expected, rctx):
                ck._write_record(path, record)
        return record

    def close(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(CLOSE), *args, "--repo", str(self.work)],
            cwd=self.work, env=self.env, capture_output=True, text=True, check=False,
        )

    def migrate(self, gap: str = "v0.5#WN-3", token: str = "v0.5", *extra: str) -> subprocess.CompletedProcess:
        return self.close("migrate", "--minor", token, "--id", gap, "--reason", "vendor-feature",
                          "--evidence", "the vendor has not shipped the API", "--date", "2026-09-29", *extra)

    def gaps_minor(self, token: str = "v0.5") -> tuple[str, list[str]]:
        rctx = self.rctx()
        return cm.gaps_minor_status(ck, rctx, token, cm.load_minor(ck, rctx, token, None).record)

    def standard(self, items: str = WN3, wn_open: int = 1, bg_open: int = 0) -> None:
        self.write(GAPS05, ledger("v0.5", section("v0.5.2", wn_open, items, bg_open)))
        self.commit("ledgers")
        self.integrate()

    def integrate(self) -> None:
        """Fast-forward develop to main and publish both, as a merged release would."""
        _git(self.work, "branch", "-f", "develop", "main")
        self.publish("main", "develop")


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, minor_git_seed: Path) -> Close:
    return Close(tmp_path, monkeypatch, minor_git_seed)


# --------------------------------------------------------------------------- migrate


def test_migrate_creates_target_from_template_with_provenance(repo: Close) -> None:
    repo.standard()
    repo.forge()
    result = repo.migrate()
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == f"MIGRATED v0.5#WN-3 -> v0.6#WN-1 (v0.6.0) {GAPS06}"
    target = repo.read(GAPS06)
    assert "**Status**: in-progress" in target and "## v0.6.0" in target
    assert "#### WN-1: The probe flakes on a cold cache" in target
    assert "- **Migrated from**: v0.5#WN-3 on 2026-09-29 (reason: vendor-feature)" in target
    # The copied body's relative link is re-expressed from the target's directory.
    assert "[plan](../v0.5/plans/v0.5.2-alpha.md)" in target
    assert "| Warnings (WN) | 1 | 0 |" in target and "**Open items**: 1" in target
    source = repo.read(GAPS05)
    assert "#### WN-3: The probe flakes on a cold cache - MIGRATED to v0.6.0" in source
    assert "| Warnings (WN) | 0 | 0 |" in source and "**Open items**: 0" in source
    assert repo.gaps_minor() == ("met", [])


@pytest.mark.parametrize("label", ["`plan`", "a `plan` link", "``plan``"])
def test_migration_repoints_code_formatted_link_labels(repo: Close, label: str) -> None:
    repo.standard(WN3.replace("[plan]", f"[{label}]"))
    repo.forge()
    result = repo.migrate()
    assert result.returncode == 0, result.stdout + result.stderr
    target = repo.read(GAPS06)
    assert f"[{label}](../v0.5/plans/v0.5.2-alpha.md)" in target
    assert (repo.work / V06 / "../v0.5/plans/v0.5.2-alpha.md").is_file()
    assert repo.gaps_minor() == ("met", [])


def test_reference_definition_with_code_label_is_repointed() -> None:
    text = "[`plan`]: plans/alpha.md\n"
    fixed, count = mc.rewrite_links(text, V05, V06, lambda path: path)
    assert fixed == "[`plan`]: ../v0.5/plans/alpha.md\n"
    assert count == 1


def test_link_repair_preserves_code_examples_and_label_literals() -> None:
    example = "``[`plan`](plans/alpha.md)``\n"
    fence = "```md\n[`plan`](plans/alpha.md)\n```\n"
    label = f"[`{V05}`](plans/alpha.md)\n"
    text = example + fence + label
    fixed, count = mc.rewrite_links(text, V05, V06, lambda path: path)
    assert fixed == example + fence + label.replace("(plans/", "(../v0.5/plans/")
    assert count == 1
    mentioned, mentions = mc.rewrite_mentions(text, V05, "docs/archives/v0/v0.5", markdown=True)
    assert mentioned == text and mentions == 0


def test_migrate_into_existing_target_takes_the_next_id(repo: Close) -> None:
    repo.write(GAPS06, ledger("v0.6", section("v0.6.0", 1, "#### WN-1: Existing warning\n\n- **Reason**: r\n\n")))
    repo.standard()
    repo.forge()
    result = repo.migrate()
    assert result.returncode == 0, result.stdout
    target = repo.read(GAPS06)
    assert "#### WN-1: Existing warning" in target and "#### WN-2: The probe flakes" in target
    assert target.index("WN-1: Existing") < target.index("WN-2: The probe") < target.index("### Resolved")
    assert "| Warnings (WN) | 2 | 0 |" in target and "**Open items**: 2" in target


def test_double_migration_adds_a_second_provenance_line(repo: Close) -> None:
    repo.plan("v0.6.0", "gamma", folder=f"{V06}/plans")
    repo.standard()
    repo.forge()
    assert repo.migrate().returncode == 0
    repo.commit("migrate v0.5")
    repo.forge(token="v0.6", bound=("v0.6#WN-1",))
    result = repo.migrate("v0.6#WN-1", "v0.6")
    assert result.returncode == 0, result.stdout
    target = repo.read("docs/releases/v0/v0.7/known-gaps.md")
    assert target.count("#### WN-1:") == 1
    assert "- **Migrated from**: v0.5#WN-3 on 2026-09-29 (reason: vendor-feature)" in target
    assert "- **Migrated from**: v0.6#WN-1 on 2026-09-29 (reason: vendor-feature)" in target
    assert "- MIGRATED to v0.7.0" in repo.read(GAPS06)


def test_rerun_after_a_partial_write_never_duplicates_the_entry(repo: Close) -> None:
    repo.standard()
    repo.forge()
    before = repo.read(GAPS05)
    assert repo.migrate().returncode == 0
    migrated_target = repo.read(GAPS06)
    repo.write(GAPS05, before)  # the source write was lost; the target copy exists
    result = repo.migrate()
    assert result.returncode == 0, result.stdout
    assert "v0.6#WN-1" in result.stdout
    assert repo.read(GAPS06) == migrated_target
    assert "- MIGRATED to v0.6.0" in repo.read(GAPS05)



RETAINED_WARNING = WN3 + (
    "- **Origin**: v0.4#WN-2\n"
    "- **Owner**: repository maintainer\n"
    "- **Acceptance**: keep both the cold-cache and retry obligations\n"
    "- **Proving command**: `pytest -q tests/test_probe.py`\n\n"
)


def _damaged_copy(text: str, damage: str) -> str:
    """Damage one real generated copy without changing the source."""
    copy = cm.parse_ledger(text)[0]
    body = RETAINED_WARNING.split("\n", 1)[1].strip("\n").rstrip().replace(
        "(plans/v0.5.2-alpha.md)", "(../v0.5/plans/v0.5.2-alpha.md)"
    )
    provenance = "- **Migrated from**: v0.5#WN-3 on 2026-09-29 (reason: vendor-feature)"
    if damage == "stub":
        return text.replace(body + "\n\n", "")
    if damage in {"origin", "owner", "acceptance", "command"}:
        names = {"origin": "Origin", "owner": "Owner", "acceptance": "Acceptance", "command": "Proving command"}
        line = next(line for line in text.splitlines(keepends=True) if f"**{names[damage]}**:" in line)
        return text.replace(line, "")
    if damage == "altered-command":
        return text.replace("`pytest -q tests/test_probe.py`", "`pytest -q tests/test_probe.py` && true")
    if damage == "title":
        return text.replace("#### WN-1: The probe flakes on a cold cache", "#### WN-1: A different obligation")
    if damage == "wrong-section":
        return text.replace("## v0.6.0", "## v0.6.1")
    if damage == "duplicate":
        duplicate = text[copy.start:copy.end].replace("#### WN-1:", "#### WN-2:", 1)
        return (text[:copy.end] + duplicate + text[copy.end:]).replace(
            "**Open items**: 1", "**Open items**: 2"
        ).replace("| Warnings (WN) | 1 |", "| Warnings (WN) | 2 |")
    if damage == "duplicate-provenance":
        return text.replace(provenance, provenance + "\n" + provenance)
    if damage == "malformed":
        return text.replace("### Resolved", "```\n### Resolved")
    if damage == "reason":
        return text.replace("(reason: vendor-feature)", "(reason: unreviewed)")
    if damage == "comment":
        return text.replace(body, "<!--\n" + body + "\n-->")
    if damage == "fence":
        return text.replace(body, "~~~\n" + body + "\n~~~")
    if damage == "provenance-comment":
        return text.replace(provenance, "<!--\n" + provenance + "\n-->")
    if damage == "provenance-fence":
        return text.replace(provenance, "~~~\n" + provenance + "\n~~~")
    if damage == "provenance-inline":
        return text.replace(provenance, "- Example: `" + provenance + "`")
    if damage == "provenance-multiline":
        return text.replace(provenance, "`\n" + provenance + "\n`")
    if damage == "item-comment":
        return text[:copy.start] + "<!--\n" + text[copy.start:copy.end] + "-->\n" + text[copy.end:]
    if damage == "item-comment-cr":
        return text[:copy.start].replace("\n", "\r") + "<!--\r" + text[copy.start:copy.end] + "-->\n" + text[copy.end:]
    if damage == "section-comment":
        return text.replace("## v0.6.0", "## v0.6.1\n\n<!--\n## v0.6.0\n-->")
    raise AssertionError(damage)


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        ("stub", "migration-body-not-preserved"),
        ("origin", "migration-body-not-preserved"),
        ("owner", "migration-body-not-preserved"),
        ("acceptance", "migration-body-not-preserved"),
        ("command", "migration-body-not-preserved"),
        ("altered-command", "migration-body-not-preserved"),
        ("title", "migration-title-not-preserved"),
        ("wrong-section", "migration-target-wrong-section"),
        ("duplicate", "migration-target-ambiguous"),
        ("duplicate-provenance", "migration-target-ambiguous"),
        ("malformed", "migration-target-malformed"),
        ("reason", "migration-reason-invalid"),
        ("comment", "migration-body-not-preserved"),
        ("fence", "migration-body-not-preserved"),
        ("provenance-comment", "migration-provenance-hidden"),
        ("provenance-fence", "migration-provenance-hidden"),
        ("provenance-inline", "migration-provenance-hidden"),
        ("provenance-multiline", "migration-provenance-hidden"),
        ("item-comment", "migration-target-hidden"),
        ("item-comment-cr", "migration-target-hidden"),
        ("section-comment", "migration-target-hidden"),
    ],
)
def test_incomplete_reuse_refuses_before_either_write_and_never_verifies(
    repo: Close, damage: str, reason: str,
) -> None:
    repo.standard(RETAINED_WARNING)
    repo.forge()
    open_source = repo.read(GAPS05)
    assert repo.migrate().returncode == 0
    migrated_source = repo.read(GAPS05)
    target = _damaged_copy(repo.read(GAPS06), damage)
    repo.write(GAPS05, open_source)  # simulate loss of only the source write
    repo.write(GAPS06, target)
    before = [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)]
    result = repo.migrate()
    assert result.returncode == 3, result.stdout + result.stderr
    refused = "ledger-unparsed" if damage == "malformed" else reason
    assert result.stdout.startswith(f"REFUSED: {refused} "), result.stdout
    assert [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)] == before

    # A forged source marker must not turn the same damaged destination into proof.
    repo.write(GAPS05, migrated_source)
    status, notices = repo.gaps_minor()
    assert status == ("cannot-verify" if damage == "malformed" else "unmet")
    assert f"gaps.minor migration v0.5#WN-3 {reason}" in notices

    # Plan-mode provenance is exact to the source patch, but content proof is shared.
    if damage != "reason":  # historical plan reason policy is unchanged
        repo.write(GAPS06, target.replace("v0.5#WN-3", "v0.5.2#WN-3"))
        ledgers, _ = cm.load_ledgers(repo.work)
        source = next(ledger for ledger in ledgers if ledger.rel == GAPS05)
        assert not cm.plan_migration_met(ledgers, source, source.items[0])


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_complete_reconciled_copy_is_idempotent_with_added_evidence(repo: Close, newline: str) -> None:
    repo.standard(RETAINED_WARNING.replace("\n", newline))
    repo.forge()
    open_source = (repo.work / GAPS05).read_bytes()
    assert repo.migrate().returncode == 0
    path = repo.work / GAPS06
    target = path.read_bytes().decode("utf-8")
    target = target.replace(
        "### Resolved", "- **Later evidence**: retained independently on a second date" + newline + newline + "### Resolved"
    )
    path.write_bytes(target.encode("utf-8"))
    target_before = path.read_bytes()
    (repo.work / GAPS05).write_bytes(open_source)
    result = repo.migrate()
    assert result.returncode == 0, result.stdout + result.stderr
    assert path.read_bytes() == target_before
    assert repo.gaps_minor() == ("met", [])
    for field in ("Origin", "Owner", "Acceptance", "Proving command"):
        assert f"**{field}**:" in target


def test_unmatched_ticks_do_not_hide_later_paragraph_provenance(repo: Close) -> None:
    warning = RETAINED_WARNING + (
        "- **Literal text**: unmatched ` and a different `` run stay literal.\n\n"
        "```text\n` and `` are only examples inside a fence.\n```\n\n"
    )
    repo.standard(warning)
    repo.forge()
    open_source = repo.read(GAPS05)
    assert repo.migrate().returncode == 0
    target = repo.read(GAPS06).replace(
        "### Resolved", "- **Later evidence**: `pytest -q tests/test_probe.py`\n\n### Resolved"
    )
    repo.write(GAPS05, open_source)
    repo.write(GAPS06, target)
    result = repo.migrate()
    assert result.returncode == 0, result.stdout + result.stderr
    assert repo.read(GAPS06) == target and repo.gaps_minor() == ("met", [])


def test_consolidated_owner_requires_an_explicit_complete_original_source_block(repo: Close) -> None:
    repo.standard(RETAINED_WARNING)
    repo.forge()
    open_source = repo.read(GAPS05)
    assert repo.migrate().returncode == 0
    target = repo.read(GAPS06).replace(
        "#### WN-1: The probe flakes on a cold cache",
        "#### AR-1: Several related residual obligations",
    )
    repo.write(GAPS05, open_source)
    repo.write(GAPS06, target + "\nThe earlier title was WN-3: The probe flakes on a cold cache.\n")
    rejected = repo.migrate()
    assert rejected.returncode == 3 and "migration-title-not-preserved" in rejected.stdout
    callout = "##### Original source: WN-3: The probe flakes on a cold cache\n\n"
    target = target.replace("- **Source phase**: Phase 2", callout + "- **Source phase**: Phase 2")
    for spoof in (
        target.replace("##### Original source:", "##### Earlier heading:"),
        target.replace(callout, "<!--\n" + callout + "-->\n"),
        target.replace(callout, "~~~\n" + callout + "~~~\n"),
    ):
        repo.write(GAPS06, spoof)
        before = [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)]
        rejected = repo.migrate()
        assert rejected.returncode == 3 and "migration-title-not-preserved" in rejected.stdout
        assert [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)] == before
    entry = cm.parse_ledger(target)[0]
    hidden = target[:entry.start] + "<!--\n" + target[entry.start:entry.end] + "-->\n" + target[entry.end:]
    repo.write(GAPS06, hidden)
    before = [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)]
    rejected = repo.migrate()
    assert rejected.returncode == 3 and "migration-target-hidden" in rejected.stdout
    assert [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)] == before
    repo.write(GAPS06, target)
    result = repo.migrate()
    assert result.returncode == 0, result.stdout + result.stderr
    assert repo.read(GAPS06) == target and repo.gaps_minor() == ("met", [])
    # H3 source owners with H4 nested source blocks must retain their body on a second migration.
    target = target.replace("#### AR-1:", "### AR-1:").replace("##### Original source:", "#### Original source:")
    repo.write(GAPS06, target)
    repo.commit("complete consolidated owner")
    repo.plan("v0.6.0", "gamma", folder=f"{V06}/plans")
    repo.commit("next minor plan")
    record = repo.forge(token="v0.6", bound=("v0.6#AR-1",))
    onward = repo.migrate("v0.6#AR-1", "v0.6")
    assert onward.returncode == 0, onward.stdout + onward.stderr
    assert "#### Original source: WN-3: The probe flakes on a cold cache" in repo.read(
        "docs/releases/v0/v0.7/known-gaps.md"
    )
    ledgers, _ = cm.load_ledgers(repo.work)
    current = next(ledger for ledger in ledgers if ledger.rel == GAPS06)
    earlier = next(ledger for ledger in ledgers if ledger.rel == GAPS05)
    assert cm.verify_migration(repo.rctx(), record, "v0.6", ledgers, current, current.items[0]) == (
        "met", "approved-migration"
    )
    assert cm.verify_migration(repo.rctx(), record, "v0.6", ledgers, earlier, earlier.items[0]) == (
        "met", "in-scope-copy"
    )


def test_plan_check_accepts_minor_close_label_only_for_one_migrated_id(repo: Close) -> None:
    repo.standard(RETAINED_WARNING)
    repo.forge()
    assert repo.migrate().returncode == 0
    assert "**Migrated from**: v0.5#WN-3" in repo.read(GAPS06)
    ledgers, _ = cm.load_ledgers(repo.work)
    source = next(ledger for ledger in ledgers if ledger.rel == GAPS05)
    assert not source.problems
    assert cm.plan_migration_met(ledgers, source, source.items[0])

    # An open item reusing the id is not a migration, so `v0.5#WN-3` still names one item.
    older = "#### WN-3: An older warning\n\n- **Source phase**: Phase 1\n- **Reason**: unrelated\n\n"
    migrated_text = repo.read(GAPS05)
    assert "**Open items**: 0\n" in migrated_text
    duplicated = migrated_text.replace("**Open items**: 0\n", "**Open items**: 1\n")
    repo.write(GAPS05, duplicated + "\n" + section("v0.5.1", 1, older))
    ledgers, _ = cm.load_ledgers(repo.work)
    source = next(ledger for ledger in ledgers if ledger.rel == GAPS05)
    assert not source.problems
    migrated = next(item for item in source.items if item.state == "migrated")
    assert sum(item.gid == "WN-3" for item in source.items) == 2
    assert cm.plan_migration_met(ledgers, source, migrated)

    # A second migrated item with the id makes `v0.5#WN-3` name two items: only the patch form proves it.
    twice = "#### WN-3: An older warning - MIGRATED to v0.6.0\n\n- **Source phase**: Phase 1\n- **Reason**: unrelated\n\n"
    repo.write(GAPS05, migrated_text + "\n" + section("v0.5.1", 0, twice))
    ledgers, _ = cm.load_ledgers(repo.work)
    source = next(ledger for ledger in ledgers if ledger.rel == GAPS05)
    assert not source.problems
    assert sum(item.gid == "WN-3" and item.state == "migrated" for item in source.items) == 2
    assert not any(cm.plan_migration_met(ledgers, source, item) for item in source.items)


def test_verification_follows_explicit_patch_carry_but_reuse_stays_at_minor_start(repo: Close) -> None:
    warning = RETAINED_WARNING.replace("WN-3: The probe", "WN-3 (v0.5.2): The probe")
    repo.standard(warning)
    repo.forge()
    open_source = repo.read(GAPS05)
    assert repo.migrate().returncode == 0
    text = repo.read(GAPS06)
    copy = cm.parse_ledger(text)[0]
    moved, _ = mc.carry_within(text, copy, "v0.6.1", "v0.6.0", "2026-10-09")
    repo.write(GAPS06, moved)
    assert "(v0.6.1): The probe" in moved and "**Carried from**: v0.6.0#WN-1" in moved
    assert repo.gaps_minor() == ("met", [])
    ledgers, _ = cm.load_ledgers(repo.work)
    source = next(ledger for ledger in ledgers if ledger.rel == GAPS05)
    qualified = moved.replace("v0.5#WN-3", "v0.5.2#WN-3")
    repo.write(GAPS06, qualified)
    assert cm.plan_migration_met(cm.load_ledgers(repo.work)[0], source, source.items[0])
    repo.write(GAPS06, moved.replace("- **Carried from**: v0.6.0#WN-1 on 2026-10-09\n", ""))
    assert "migration-target-wrong-section" in repo.gaps_minor()[1][0]
    carried_line = "- **Carried from**: v0.6.0#WN-1 on 2026-10-09\n"
    for opening, closing in (("<!--\n", "-->\n"), ("~~~\n", "~~~\n")):
        repo.write(GAPS06, moved.replace(carried_line, opening + carried_line + closing))
        assert "migration-target-wrong-section" in repo.gaps_minor()[1][0]
    for bad_lineage in (
        carried_line.replace("#WN-1", "#DF-999"),
        "- Example: `" + carried_line.rstrip() + "`\n",
        "`\n" + carried_line + "`\n",
    ):
        repo.write(GAPS06, moved.replace(carried_line, bad_lineage).replace("v0.5#WN-3", "v0.5.2#WN-3"))
        assert "migration-target-wrong-section" in repo.gaps_minor()[1][0]
        assert not cm.plan_migration_met(cm.load_ledgers(repo.work)[0], source, source.items[0])
    repo.write(GAPS06, moved)
    repo.write(GAPS05, open_source)
    before = [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)]
    result = repo.migrate()
    assert result.returncode == 3 and "migration-target-wrong-section" in result.stdout
    assert [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)] == before


def test_later_target_archive_preserves_proved_repairs_and_refuses_unproved_moves(repo: Close) -> None:
    old = "docs/archives/v0/v0.4/known-gaps.md"
    archive = "docs/archives/v0/v0.6"
    warning = RETAINED_WARNING + (
        "See docs/releases/v0/v0.6/plans/future.md and docs/releases/v0/v0.5/plans/current.md.\n\n"
    )
    repo.write(old, ledger("v0.4", section("v0.4.0", 1, warning)))
    repo.standard("")
    repo.forge(bound=("v0.4#WN-3",))
    assert repo.migrate("v0.4#WN-3").returncode == 0
    old_before = repo.read(old)
    repairs = mc.plan_repairs(
        repo.work, [(old, old, old), (GAPS06, GAPS06, f"{archive}/known-gaps.md")], V06, archive,
    )
    for repair in repairs:
        repo.write(repair.new_rel, repair.repaired)
    (repo.work / GAPS06).unlink()
    assert repo.read(old) == old_before  # archived plain mentions remain historical
    assert "See docs/archives/v0/v0.6/plans/future.md" in repo.read(f"{archive}/known-gaps.md")
    assert repo.gaps_minor() == ("met", [])
    target = repo.read(f"{archive}/known-gaps.md").replace(
        "docs/releases/v0/v0.5/plans/current.md", "docs/archives/v0/v0.5/plans/current.md"
    )
    repo.write(f"{archive}/known-gaps.md", target)
    assert "migration-body-not-preserved" in repo.gaps_minor()[1][0]


def test_active_and_archived_target_ledgers_refuse_before_either_write(repo: Close) -> None:
    repo.standard(RETAINED_WARNING)
    repo.forge()
    source = repo.read(GAPS05)
    assert repo.migrate().returncode == 0
    target = repo.read(GAPS06)
    repo.write(GAPS05, source)
    archived = "docs/archives/v0/v0.6/known-gaps.md"
    repo.write(archived, target)
    before = [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06, archived)]
    result = repo.migrate()
    assert result.returncode == 3 and "target-ledger-ambiguous" in result.stdout
    assert [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06, archived)] == before



def test_unlisted_id_is_refused_and_nothing_is_written(repo: Close) -> None:
    repo.standard(WN3 + "#### WN-4: Another warning\n\n- **Reason**: r\n\n", wn_open=2)
    repo.forge()
    before = repo.read(GAPS05)
    result = repo.migrate("v0.5#WN-4")
    assert result.returncode == 3
    assert result.stdout.strip() == "REFUSED: migration-not-approved (v0.5#WN-4)"
    assert repo.read(GAPS05) == before and not (repo.work / GAPS06).exists()


def test_security_item_needs_individual_naming(repo: Close) -> None:
    repo.standard(WN3 + BG2, bg_open=1)
    repo.forge(bound=("v0.5#WN-3", "v0.5#BG-2"))
    refused = repo.migrate("v0.5#BG-2")
    assert refused.returncode == 3 and refused.stdout.strip() == "REFUSED: security-not-named (v0.5#BG-2)"
    repo.forge(bound=("v0.5#WN-3", "v0.5#BG-2"), named=("v0.5#BG-2",))
    assert repo.migrate("v0.5#BG-2").returncode == 0
    assert "#### BG-1: Security token is logged" in repo.read(GAPS06)


HIGH_WN5 = (
    "#### WN-5: Cache key collides across tenants\n\n"
    "- **Severity**: high\n- **Reason**: needs the vendor fix\n\n"
)


def test_lowering_the_severity_after_approval_does_not_lift_naming(repo: Close) -> None:
    """BG-2 (ADV-2): sensitivity is judged at the record's start too, not only on the
    current text, so editing `**Severity**: high` to low during the run cannot let an
    unnamed high-severity gap migrate."""
    repo.standard(WN3 + HIGH_WN5, wn_open=2)
    repo.forge(bound=("v0.5#WN-3", "v0.5#WN-5"))  # frozen, not named; start_head = the high text
    repo.write(GAPS05, repo.read(GAPS05).replace("**Severity**: high", "**Severity**: low"))
    before = repo.read(GAPS05)
    refused = repo.migrate("v0.5#WN-5")
    assert refused.returncode == 3 and refused.stdout.strip() == "REFUSED: security-not-named (v0.5#WN-5)"
    assert repo.read(GAPS05) == before and "WN-5" not in (repo.read(GAPS06) if (repo.work / GAPS06).exists() else "")


def test_the_verify_path_uses_the_same_baseline(repo: Close) -> None:
    """The minor verdict's gate reads the start text: a named-free migration of a gap that
    was high-severity at the start never verifies, even after its text was lowered."""
    repo.standard(WN3 + HIGH_WN5, wn_open=2)
    record = repo.forge(bound=("v0.5#WN-3", "v0.5#WN-5"))
    rctx = repo.rctx()
    lowered = cm.parse_ledger(repo.read(GAPS05).replace("**Severity**: high", "**Severity**: low"))
    item = next(i for i in lowered if i.gid == "WN-5")
    assert not item.sensitive()
    assert cm.migration_gate(rctx, record, (0, 5), "WN-5", item) == ("unmet", "security-not-named")
    named = repo.forge(bound=("v0.5#WN-3", "v0.5#WN-5"), named=("v0.5#WN-5",))
    assert cm.migration_gate(rctx, named, (0, 5), "WN-5", item) == ("met", "approved")


def test_a_gap_resolved_at_the_start_never_migrates(repo: Close) -> None:
    """An id that was already RESOLVED when the run was approved cannot be reused for a
    gap reopened or created during the run."""
    repo.standard(WN3.replace("#### WN-3: The probe flakes on a cold cache",
                              "#### WN-3: The probe flakes on a cold cache - RESOLVED"), wn_open=0)
    repo.forge(bound=("v0.5#WN-3",))
    repo.write(GAPS05, repo.read(GAPS05).replace(" - RESOLVED", ""))
    refused = repo.migrate("v0.5#WN-3")
    assert refused.returncode == 3 and refused.stdout.strip() == "REFUSED: not-open-at-start (v0.5#WN-3)"


def test_gap_created_during_the_run_never_migrates(repo: Close) -> None:
    repo.standard()
    repo.forge(bound=("v0.5#WN-3", "v0.5#WN-9"))
    text = repo.read(GAPS05).replace("### Resolved", "#### WN-9: Found mid-run\n\n- **Reason**: r\n\n### Resolved")
    repo.write(GAPS05, text.replace("| Warnings (WN) | 1 |", "| Warnings (WN) | 2 |"))
    repo.commit("mid-run gap")
    result = repo.migrate("v0.5#WN-9")
    assert result.returncode == 3 and result.stdout.strip() == "REFUSED: created-during-run (v0.5#WN-9)"


def test_concurrent_edit_of_the_source_writes_nothing(repo: Close) -> None:
    repo.standard()
    record = repo.forge()
    rctx = repo.rctx()
    plan = mc.plan_migration(rctx, "v0.5", record, "v0.5#WN-3", "user-deferred", "e", "2026-09-29")
    repo.write(GAPS05, repo.read(GAPS05) + "\nconcurrent edit\n")
    with pytest.raises(mc.Refused) as refused:
        mc.apply_migration(plan)
    assert refused.value.reason == "source-changed"
    assert not (repo.work / GAPS06).exists()


def test_migrate_without_a_record_is_not_covered(repo: Close) -> None:
    repo.standard()
    result = repo.migrate()
    assert result.returncode == 3 and result.stdout.startswith("REFUSED: approval-not-covered")


# --------------------------------------------------------------------------- gaps.minor


def test_scope_covers_earlier_versions_and_stops_at_the_run_minor(repo: Close) -> None:
    repo.write("docs/archives/v0/v0.4/known-gaps.md", ledger("v0.4", section("v0.4.1", 1, "#### WN-1: Old\n\n")))
    repo.write(GAPS06, ledger("v0.6", section("v0.6.0", 1, "#### WN-1: Later\n\n")))
    repo.standard("")
    repo.forge(bound=())
    status, notices = repo.gaps_minor()
    assert status == "unmet"
    assert notices == ["gaps.minor open v0.4#WN-1"]


OLD04 = "docs/releases/v0/v0.4/known-gaps.md"


def _old_ledger(repo: Close, items: str = "#### WN-1: Old\n\n", wn_open: int = 1) -> None:
    repo.write(OLD04, ledger("v0.4", section("v0.4.1", wn_open, items)))


def test_stale_unmerged_branch_excludes_nothing(repo: Close) -> None:
    _old_ledger(repo)
    repo.standard("")
    _git(repo.work, "checkout", "-q", "-b", "fix/v0.4-gap")
    repo.write(OLD04, repo.read(OLD04) + "\nedit\n")
    repo.commit("edit old ledger")
    _git(repo.work, "checkout", "-q", "main")
    repo.forge(bound=())
    assert repo.gaps_minor() == ("unmet", ["gaps.minor open v0.4#WN-1"])


def test_ledger_changed_on_a_live_branch_with_open_items_cannot_be_verified(repo: Close, tmp_path: Path) -> None:
    _old_ledger(repo)
    repo.standard("")
    _git(repo.work, "branch", "fix/v0.4-gap")
    live = tmp_path / "live"
    _git(repo.work, "worktree", "add", "-q", str(live), "fix/v0.4-gap")
    (live / OLD04).write_text(repo.read(OLD04) + "\nedit\n", encoding="utf-8")
    _git(live, "commit", "-q", "-am", "edit old ledger")
    repo.forge(bound=())
    status, notices = repo.gaps_minor()
    assert status == "cannot-verify"
    assert notices == [f"gaps.minor excluded {OLD04} (changed-on-live-branch)",
                       f"gaps.minor excluded {OLD04} still holds open items"]


def _unrelated_branch(repo: Close, name: str) -> None:
    """A branch sharing no history with `main`, as a history rewrite leaves behind."""
    empty = repo.work.parent / "empty-tree"
    empty.write_bytes(b"")
    tree = _git(repo.work, "hash-object", "-t", "tree", "-w", str(empty))
    root = _git(repo.work, "commit-tree", tree, "-m", "pre-rewrite history")
    _git(repo.work, "branch", name, root)


def test_stale_branch_with_no_shared_history_excludes_nothing(repo: Close) -> None:
    # BG-21: `git diff develop...tip` fails with "no merge base"; that alone must not
    # make the scope undecidable when no live work owns the branch.
    _old_ledger(repo)
    repo.standard("")
    _unrelated_branch(repo, "backup/pre-rewrite")
    repo.forge(bound=())
    assert repo.gaps_minor() == ("unmet", ["gaps.minor open v0.4#WN-1"])


def test_live_branch_with_no_shared_history_leaves_the_scope_undecidable(repo: Close, tmp_path: Path) -> None:
    _old_ledger(repo)
    repo.standard("")
    _unrelated_branch(repo, "backup/pre-rewrite")
    _git(repo.work, "worktree", "add", "-q", str(tmp_path / "live"), "backup/pre-rewrite")
    repo.forge(bound=())
    assert repo.gaps_minor() == ("cannot-verify", ["gaps.minor scope undecidable"])


def test_ledger_of_a_minor_a_live_run_owns_is_excluded(repo: Close) -> None:
    _old_ledger(repo, "#### WN-1: Old - RESOLVED 2026-09-01\n\n", wn_open=0)
    rel = repo.plan("v0.4.1", "legacy", folder="docs/releases/v0/v0.4/plans")
    repo.standard("")
    rctx = repo.rctx()
    path = ck.plan_record_paths(rctx.root, rctx.key_repo, rctx.remote_url, rel)[0]
    ck._write_record(path, {"schema": ck.SCHEMA, "plan": rel, "repo_root": str(rctx.root),
                            "created": ck._now(), "nonce": "other-run"})
    repo.forge(bound=())
    assert repo.gaps_minor() == ("met", [f"gaps.minor excluded {OLD04} (owned-by-another-run)"])


def test_run_own_minor_is_never_excluded(repo: Close, tmp_path: Path) -> None:
    repo.standard()
    _git(repo.work, "branch", "scratch")
    live = tmp_path / "live"
    _git(repo.work, "worktree", "add", "-q", str(live), "scratch")
    (live / GAPS05).write_text(repo.read(GAPS05) + "\nnote\n", encoding="utf-8")
    _git(live, "commit", "-q", "-am", "touch")
    repo.forge(bound=())
    assert repo.gaps_minor() == ("unmet", ["gaps.minor open v0.5#WN-3"])


def test_migrated_copy_in_a_later_minor_never_reopens_the_verdict(repo: Close) -> None:
    repo.standard()
    repo.forge()
    assert repo.migrate().returncode == 0
    assert "#### WN-1:" in repo.read(GAPS06)  # the copy is open in v0.6
    assert repo.gaps_minor() == ("met", [])
    assert repo.gaps_minor("v0.6")[0] == "unmet"  # and stays open in its own minor


def test_hand_written_marker_pair_is_not_accepted(repo: Close) -> None:
    repo.standard(WN3 + "#### WN-4: Unlisted\n\n- **Reason**: r\n\n", wn_open=2)
    repo.forge()
    text = repo.read(GAPS05).replace("#### WN-4: Unlisted", "#### WN-4: Unlisted - MIGRATED to v0.6.0")
    repo.write(GAPS05, text)
    repo.write(GAPS06, ledger("v0.6", section("v0.6.0", 1, (
        "#### WN-1: Unlisted\n\n- **Migrated from**: v0.5#WN-4 on 2026-09-29 (reason: user-deferred)\n\n"
    ))))
    status, notices = repo.gaps_minor()
    assert status == "unmet"
    assert "gaps.minor migration v0.5#WN-4 migration-not-approved" in notices


def test_marker_without_its_target_entry_is_unmet(repo: Close) -> None:
    repo.standard()
    repo.forge()
    repo.write(GAPS05, repo.read(GAPS05).replace("cold cache\n", "cold cache - MIGRATED to v0.6.0\n", 1))
    status, notices = repo.gaps_minor()
    assert status == "unmet" and "gaps.minor migration v0.5#WN-3 migration-target-missing" in notices


def test_unreadable_ledger_cannot_be_verified(repo: Close) -> None:
    repo.standard()
    (repo.work / "docs/archives/v0/v0.3").mkdir(parents=True)
    (repo.work / "docs/archives/v0/v0.3/known-gaps.md").write_bytes(b"\xff\xfe\x00bad")
    repo.forge()
    status, notices = repo.gaps_minor()
    assert status == "cannot-verify"
    assert notices == ["gaps.minor unreadable docs/archives/v0/v0.3/known-gaps.md"]


def test_parser_states_and_the_closed_marker() -> None:
    text = (
        "## v0.5.0\n\n### Open Items\n\n#### WN-1: Open\n\n#### WN-2: Done - RESOLVED 2026-09-01\n\n"
        "#### Warnings\n\n##### WN-3 - OPEN: Reconciled - CLOSED 2026-09-29\n\n"
        "#### NI-4 - CLOSED: status prefix\n\n"
        "#### WN-4: Moved - MIGRATED to v0.6.0\n\n```\n#### WN-5: inside a fence\n```\n\n"
        "### WN-7 - Level three item\n\n###### WN-8: Level six\n\n#### WN-D: Letter id\n\n#### DF-v24: Versioned id\n\n"
        "#### WN-10: Sockets - closed handles leak\n\n#### WN-11: Retry -- Resolved-path lookup fails\n\n"
        "#### WN-12: A - RESOLVED word mid-title stays open\n\n"
        "### Resolved\n\n#### WN-6: Listed under Resolved\n\n## Notes\n\n#### AR-1: Outside Open Items\n"
    )
    items, problems = cm.parse_ledger_full(text)
    assert problems == []
    assert {i.gid: i.state for i in items} == {
        "WN-1": "open", "WN-2": "resolved", "WN-3": "resolved", "NI-4": "resolved", "WN-4": "migrated",
        "WN-7": "open", "WN-8": "open", "WN-D": "open", "DF-v24": "open", "WN-10": "open", "WN-11": "open",
        "WN-12": "open", "WN-6": "resolved", "AR-1": "open",
    }


def test_commonmark_fences() -> None:
    # A backtick fence whose info string holds a backtick is not a fence; a longer fence
    # is not closed by a shorter one; an indented line is not an opener.
    text = (
        "Run ```` ``` `x` ```` like this:\n\n``` `inline` ```\n\n#### WN-7: Visible\n\n"
        "#### WN-1: open\n\n````\n```\n#### WN-2: inside a four-tick fence\n````\n\n#### WN-8: after\n\n"
        "~~~\n#### WN-3: inside tildes\n```\n~~~\n#### WN-9: after tildes\n"
    )
    assert [i.gid for i in cm.parse_ledger(text)] == ["WN-7", "WN-1", "WN-8", "WN-9"]
    assert cm.parse_ledger_full("#### WN-1: a\n\n```\n#### WN-2: hidden\n")[1] == ["unclosed-fence"]


def test_crlf_bom_and_closing_hashes() -> None:
    text = "\ufeff" + ledger("v0.5", section("v0.5.2", 1, WN3)).replace("\n", "\r\n")
    assert [(i.gid, i.state) for i in cm.parse_ledger(text)] == [("WN-3", "open")]
    trailing = cm.parse_ledger("#### WN-9: trailing closing hashes - MIGRATED to v0.6.0 ####\n")
    assert [(i.gid, i.state, i.target) for i in trailing] == [("WN-9", "migrated", "v0.6.0")]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("## WN-3: an item at level two\n", "line 1 heading"),
        ("### Open Items\n\n- WN-4: an item written as a list row\n", "line 3 row"),
        ("### Open Items\n\n| WN-5 | an item written as a table row |\n", "line 3 row"),
        ("**Open items**: 2\n\n## v0.5.0\n\n#### WN-1: only one open\n", "open-items-count"),
    ],
)
def test_ledger_problems(text: str, problem: str) -> None:
    assert problem in cm.parse_ledger_full(text)[1]


def test_rows_under_resolved_and_inside_items_are_not_problems() -> None:
    text = ("### Open Items\n\n#### WN-1: open\n\n- WN-2 is related\n\n"
            "### Resolved\n\n| ID | Title |\n|---|---|\n| WN-3 | fixed |\n")
    assert cm.parse_ledger_full(text)[1] == []


def test_unparsed_ledger_cannot_be_verified(repo: Close) -> None:
    repo.standard("- WN-7: a row that looks like an item\n\n", wn_open=0)
    repo.forge(bound=())
    status, notices = repo.gaps_minor()
    assert status == "cannot-verify"
    assert notices == [f"gaps.minor unparsed {GAPS05} (line 18 row)"]


def test_a_repeated_id_on_unresolved_work_is_ambiguous() -> None:
    assert cm.parse_ledger_full("### Open Items\n\n#### WN-3: first\n\n#### WN-3: second\n")[1] == [
        "duplicate-id WN-3"]
    same_section = "## v0.5.0\n\n#### WN-3: open\n\n#### WN-3: done - RESOLVED\n"
    assert cm.parse_ledger_full(same_section)[1] == ["duplicate-id WN-3"]
    # Patch sections reuse short ids: `v0.5.0#WN-3` and `v0.5.1#WN-3` are distinct items the
    # carry tooling addresses by section, so a repeat across sections is never ambiguous.
    across_sections = "## v0.5.0\n\n#### WN-3: open\n\n## v0.5.1\n\n#### WN-3: also open\n"
    assert cm.parse_ledger_full(across_sections)[1] == []
    resolved_twice = "## v0.5.0\n\n#### WN-3: a - RESOLVED\n\n## v0.5.1\n\n#### WN-3: b - RESOLVED\n"
    assert cm.parse_ledger_full(resolved_twice)[1] == []


def test_a_gap_heading_that_lost_its_id_is_unparsed() -> None:
    template = "### Open Items\n\n" + WN3.replace("WN-3: ", "", 1)
    assert cm.parse_ledger_full(template)[1] == ["line 3 heading-without-id"]
    contract = "### Installer and CLI\n\n### No live smoke\n\n- **Owner**: installer owner\n- **Severity**: low\n"
    assert cm.parse_ledger_full(contract)[1] == ["line 3 heading-without-id"]
    migrated = "### Open Items\n\n#### Moved on - MIGRATED to v0.6.0\n"
    assert cm.parse_ledger_full(migrated)[1] == ["line 3 heading-without-id"]


def test_grouping_and_closed_headings_without_an_id_are_not_problems() -> None:
    text = (
        "## v0.5.0\n\n### Summary\n\n**Status**: shipped\n\n### Installer and CLI\n\n" + WN3
        + "### Notes\n\n- **Reason**: one field alone is prose\n\n```\n- **Owner**: x\n- **Severity**: low\n```\n\n"
        "#### Old finding - RESOLVED 2026-09-01\n\n- **Source phase**: 1\n- **Reason**: fixed\n\n"
        "#### ~~NI-4~~ (RESOLVED in Phase 6.1) - closed\n\n- **Source phase**: 1\n- **Reason**: x\n\n"
        "### Resolved\n\n#### Fixed without an id\n\n- **Source phase**: 1\n- **Reason**: x\n"
    )
    assert cm.parse_ledger_full(text)[1] == []


def test_duplicate_id_is_reported_and_refuses_migration(repo: Close) -> None:
    repo.standard(WN3 + "#### WN-3: An older copy - RESOLVED 2026-09-01\n\n")
    repo.forge()
    status, notices = repo.gaps_minor()
    assert status == "unmet"
    assert notices == [f"gaps.minor unparsed {GAPS05} (duplicate-id WN-3)", "gaps.minor open v0.5#WN-3"]
    before = repo.read(GAPS05)
    result = repo.migrate()
    assert result.returncode == 3, result.stdout + result.stderr
    assert result.stdout.startswith(f"REFUSED: ledger-unparsed ({GAPS05} duplicate-id WN-3)"), result.stdout
    assert repo.read(GAPS05) == before and not (repo.work / GAPS06).exists()


def test_a_gap_that_lost_its_id_keeps_the_minor_from_closing(repo: Close) -> None:
    repo.standard(WN3.replace("WN-3: ", "", 1), wn_open=0)
    repo.forge(bound=())
    status, notices = repo.gaps_minor()
    assert status == "cannot-verify"
    assert notices == [f"gaps.minor unparsed {GAPS05} (line 18 heading-without-id)"]


def test_self_migration_marker_is_not_accepted(repo: Close) -> None:
    prov = "- **Migrated from**: v0.5#WN-3 on 2026-09-29 (reason: user-deferred)\n\n"
    repo.standard("#### WN-3: The probe flakes - MIGRATED to v0.5.0\n\n" + prov, wn_open=0)
    repo.forge(bound=())
    status, notices = repo.gaps_minor()
    assert status == "unmet" and notices == ["gaps.minor migration v0.5#WN-3 migration-not-forward"]


def test_migration_cycle_between_two_in_scope_minors_is_not_accepted(repo: Close) -> None:
    repo.write(OLD04, ledger("v0.4", section("v0.4.0", 0, (
        "#### WN-3: Copy - MIGRATED to v0.5.0\n\n- **Migrated from**: v0.5#WN-3 on 2026-09-29 (reason: user-deferred)\n\n"))))
    repo.standard("#### WN-3: Real open work - MIGRATED to v0.4.0\n\n"
                  "- **Migrated from**: v0.4#WN-3 on 2026-09-29 (reason: user-deferred)\n\n", wn_open=0)
    repo.forge(bound=())
    status, notices = repo.gaps_minor()
    assert status == "unmet"
    assert "gaps.minor migration v0.5#WN-3 migration-not-forward" in notices


def test_an_earlier_run_forward_migration_is_judged_by_its_copy(repo: Close) -> None:
    body = (
        "- **Origin**: v0.3#WN-1\n- **Owner**: repository maintainer\n"
        "- **Acceptance**: the vendor feature must pass the cold-cache probe\n"
        "- **Proving command**: `pytest -q tests/test_probe.py`\n\n"
    )
    repo.write(OLD04, ledger("v0.4", section("v0.4.0", 0, "#### WN-2: Moved on - MIGRATED to v0.5.0\n\n" + body)))
    copy = "#### WN-3: Moved on\n\n" + body + (
        "- **Migrated from**: v0.4#WN-2 on 2026-09-01 (reason: user-deferred)\n"
        "- **Carried from**: v0.5.0#WN-3 on 2026-09-02\n\n"
    )
    repo.standard(copy)
    repo.forge(bound=())
    assert repo.gaps_minor() == ("unmet", ["gaps.minor open v0.5#WN-3"])  # the copy is open work
    repo.write(GAPS05, repo.read(GAPS05).replace("#### WN-3: Moved on", "#### WN-3: Moved on - RESOLVED 2026-09-29"))
    assert repo.gaps_minor() == ("met", [])


def test_duplicate_versions_in_a_historical_minor_do_not_block_the_scope(repo: Close) -> None:
    old = "docs/archives/v0/v0.4"
    repo.write(f"{old}/known-gaps.md", ledger("v0.4", section("v0.4.0", 0, "")))
    repo.plan("v0.4.0", "first", folder=f"{old}/plans")
    repo.plan("v0.4.0", "second", folder=f"{old}/plans")
    repo.standard("")
    repo.forge(bound=())
    assert repo.gaps_minor() == ("met", [])


def test_member_gaps_version_accepts_only_a_verified_migration(repo: Close) -> None:
    repo.standard()
    record = repo.forge()
    assert repo.migrate().returncode == 0
    ctx = ck.Context(str(repo.work / "docs/releases/v0/v0.5/plans/v0.5.2-alpha.md"), ck.Budget(60))
    assert ck._gaps_status(ctx, ck.project(record, "v0.5.2")) == ("met", 0)
    # The same marker in a per-plan run has no migration to verify.
    assert ck._gaps_status(ctx, None)[0] == "unmet"


def test_named_list_must_be_inside_bound(repo: Close) -> None:
    spec = repo.tmp / "spec.json"
    spec.write_text(json.dumps({"classes": [{"class": "gap-migration", "bound": ["v0.5#WN-3"], "named": ["v0.5#BG-2"]}]}))
    with pytest.raises(ck.Malformed):
        cm.minor_spec(ck, str(spec))


# --------------------------------------------------------------------------- archive


def closed_minor(repo: Close) -> None:
    """A v0.5 whose two plans shipped and whose one gap migrated, with every reference class."""
    for version, slug in (("v0.5.2", "alpha"), ("v0.5.10", "omega")):
        rel = f"{V05}/plans/{version}-{slug}.md"
        repo.write(rel, (
            f"# Plan -- {slug}\n\n**Version**: {version}\n**Slug**: {slug}\n**Status**: complete\n\n"
            f"Evidence lives in {V05}/development/evidence.md.\n\n"  # class 1: body prose
            f"## Phase 1: Build\n\n- [x] T001 Build part {V05}/development/evidence.md\n"  # class 4
        ))
    repo.write(f"{V05}/development/evidence.md", (  # class 7: evidence under the tree
        "# Evidence\n\n[policy](../../../../policy/rules.md) and [next](../../v0.6/known-gaps.md)\n"
    ))
    repo.write(f"{V05}/development/capture.json", json.dumps({"path": f"{V05}/development/evidence.md"}) + "\n")
    repo.write("docs/policy/rules.md", "# Rules\n")
    repo.write(f"{V06}/plans/v0.6.0-gamma.md", (  # class 2: a relative link from a sibling tree
        "# Plan -- gamma\n\n**Version**: v0.6.0\n**Slug**: gamma\n**Status**: queued\n\n"
        "Follows [alpha](../../v0.5/plans/v0.5.2-alpha.md).\n\n## Phase 1\n\n- [ ] T001 Build src/g.txt\n"
    ))
    repo.write("docs/todos.md", (
        f"# Todos\n\n## {V05} status\n\n"  # class 6: tracker prose and headings
        "| Minor | Plan |\n|---|---|\n| v0.5 | [alpha](releases/v0/v0.5/plans/v0.5.2-alpha.md) |\n\n"  # class 5
        "See [the omega plan][omega].\n\n"
        "[omega]: releases/v0/v0.5/plans/v0.5.10-omega.md\n"  # class 3: a link-reference definition
    ))
    repo.write("scripts/tool.py", f'LEDGER = "{GAPS05}"\n')
    repo.write(GAPS05, ledger("v0.5", section("v0.5.2", 1, WN3), status="finalized"))
    repo.commit("closed minor")
    repo.integrate()
    repo.forge()
    assert repo.migrate().returncode == 0
    text = repo.read(GAPS05)
    repo.write(GAPS05, text)
    for version in ("v0.5.2", "v0.5.10"):
        repo.ship(version)
    _git(repo.work, "checkout", "-q", "-b", "chore/close-v0.5")
    repo.commit("migrate v0.5#WN-3")


def archive(repo: Close, *extra: str) -> subprocess.CompletedProcess:
    return repo.close("archive", "--minor", "v0.5", "--link-checker", str(LINK_CHECKER), *extra)


@pytest.mark.parametrize("line,unchecked", [
    ("Historical `- [ ]` notation remains evidence.", False),
    ("- [ ] Perform a manual check", True),
    ("  - [ ] Perform a nested manual check", True),
])
def test_archive_register_distinguishes_quoted_checkbox_syntax(repo: Close, line: str, unchecked: bool) -> None:
    closed_minor(repo)
    record = repo.load(None).record
    text = repo.read(GAPS05).replace("\n## ", "\n" + line + "\n\n## ", 1)
    repo.write(GAPS05, text)
    refusals = mc.register_refusals(repo.rctx(), "v0.5", record, V05)
    matches = [r for r in refusals if r.line().startswith("REFUSED: register-unchecked-box")]
    assert bool(matches) is unchecked, [r.line() for r in refusals]


def test_archive_accepts_a_live_released_plan_outside_the_frozen_members(repo: Close) -> None:
    closed_minor(repo)
    record = repo.load(None).record
    assert record is not None
    record = {**record, "members": [m for m in record["members"] if m["version"] != "v0.5.2"]}
    rel = f"{V05}/plans/v0.5.2-alpha.md"
    repo.write(rel, repo.read(rel).replace("**Status**: complete", "**Status**: Released."))
    refusals = mc.plan_refusals(repo.rctx(), "v0.5", record)
    assert refusals == [], [r.line() for r in refusals]


def test_archive_repairs_every_reference_class(repo: Close) -> None:
    closed_minor(repo)
    dry = archive(repo)
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert dry.stdout.startswith(f"WOULD ARCHIVE v0.5 {V05} -> docs/archives/v0/v0.5 ")
    capture = repo.read(f"{V05}/development/capture.json")
    result = archive(repo, "--apply")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith(f"ARCHIVED v0.5 {V05} -> docs/archives/v0/v0.5 commit=")
    assert result.stdout.strip().endswith("newly_broken=0")
    assert not (repo.work / V05).exists()
    new = "docs/archives/v0/v0.5"
    plan = repo.read(f"{new}/plans/v0.5.2-alpha.md")
    assert f"Evidence lives in {new}/development/evidence.md." in plan
    assert f"- [x] T001 Build part {new}/development/evidence.md" in plan
    evidence = repo.read(f"{new}/development/evidence.md")
    assert "[policy](../../../../policy/rules.md)" in evidence
    assert "[next](../../../../releases/v0/v0.6/known-gaps.md)" in evidence
    assert repo.read(f"{new}/development/capture.json") == capture  # point-in-time evidence
    assert "[alpha](../../../../archives/v0/v0.5/plans/v0.5.2-alpha.md)" in repo.read(f"{V06}/plans/v0.6.0-gamma.md")
    todos = repo.read("docs/todos.md")
    assert f"## {new} status" in todos
    assert "[alpha](archives/v0/v0.5/plans/v0.5.2-alpha.md)" in todos
    assert "[omega]: archives/v0/v0.5/plans/v0.5.10-omega.md" in todos
    assert repo.read("scripts/tool.py") == f'LEDGER = "{new}/known-gaps.md"\n'
    assert _git(repo.work, "status", "--porcelain").strip() == ""
    assert _git(repo.work, "log", "-1", "--format=%s").strip() == "docs(archives): archive closed minor v0.5"
    # The record re-froze its members at the archived paths and still verifies.
    state = repo.load(None)
    assert state.forced is None and state.record is not None
    assert {m["plan_path"] for m in state.record["members"]} == {
        f"{new}/plans/v0.5.2-alpha.md", f"{new}/plans/v0.5.10-omega.md"}
    # The source ledger's migration still verifies after its ledger moved.
    assert repo.gaps_minor() == ("met", [])


def test_members_still_resolve_archived_plans(repo: Close) -> None:
    closed_minor(repo)
    assert archive(repo, "--apply").returncode == 0
    out, err, code = repo.members()
    assert code == 1 and out == ["No queued plans in v0.5"]
    assert sorted(err) == ["v0.5.10 status-complete", "v0.5.2 status-complete"]
    rels = [p.rel for p in cm.scan_plans(repo.work, 0, 5)]
    assert rels == ["docs/archives/v0/v0.5/plans/v0.5.2-alpha.md", "docs/archives/v0/v0.5/plans/v0.5.10-omega.md"]


def test_archive_minor_predicate_reads_the_integration_branch(repo: Close) -> None:
    closed_minor(repo)
    rctx = repo.rctx()
    assert cm.archive_minor_status(ck, rctx, "v0.5", repo.load(None).record) == "unmet"
    assert archive(repo, "--apply").returncode == 0
    assert cm.archive_minor_status(ck, rctx, "v0.5", repo.load(None).record) == "unmet"  # not merged yet
    _git(repo.work, "checkout", "-q", "develop")
    _git(repo.work, "merge", "-q", "--no-ff", "-m", "close v0.5", "chore/close-v0.5")
    repo.publish("develop")
    assert cm.archive_minor_status(ck, rctx, "v0.5", repo.load(None).record) == "met"
    # BG-3: a minor completes only once archived, so a missing approval is unmet, never n/a.
    assert cm.archive_minor_status(ck, rctx, "v0.5", None) == "unmet"


@pytest.mark.parametrize(
    ("setup", "expected"),
    [
        ("open-gap", "REFUSED: open-gap (v0.5#WN-8)"),
        ("not-finalized", f"REFUSED: register-not-finalized ({GAPS05})"),
        ("unreleased", "REFUSED: unreleased-member (v0.5.10)"),
        ("queued-outside", "REFUSED: queued-plan-outside-members (v0.5.20)"),
        ("unchecked", "REFUSED: unchecked-task (v0.5.2)"),
        ("worktree", "REFUSED: live-worktree (feat/v0.5.2-alpha)"),
        ("remote-branch", "REFUSED: unmerged-branch-touches-tree (fix/touch-v0.5)"),
        ("dirty", "REFUSED: dirty-worktree (commit or stash first; rollback needs a clean tree)"),
        ("branch", "REFUSED: not-on-closing-branch (main)"),
        ("collision", "REFUSED: archive-collision (docs/archives/v0/v0.5/known-gaps.md)"),
    ],
)
def test_archive_refusals(repo: Close, tmp_path: Path, setup: str, expected: str) -> None:
    closed_minor(repo)
    if setup == "open-gap":
        repo.write(GAPS05, repo.read(GAPS05).replace("### Resolved", "#### WN-8: New\n\n### Resolved"))
        repo.commit("open gap")
    elif setup == "not-finalized":
        repo.write(GAPS05, repo.read(GAPS05).replace("**Status**: finalized", "**Status**: released"))
        repo.commit("status")
    elif setup == "unreleased":
        repo.state["releases"].pop("v0.5.10")
        repo.save_state()
    elif setup == "queued-outside":
        repo.plan("v0.5.20", "late", folder=f"{V05}/plans")
        repo.commit("late plan")
    elif setup == "unchecked":
        rel = f"{V05}/plans/v0.5.2-alpha.md"
        repo.write(rel, repo.read(rel).replace("- [x] T001", "- [ ] T001"))
        repo.commit("untick")
    elif setup == "worktree":
        _git(repo.work, "worktree", "add", "-q", "-b", "feat/v0.5.2-alpha", str(tmp_path / "wt"))
    elif setup == "remote-branch":
        _git(repo.work, "checkout", "-q", "-b", "fix/touch-v0.5", "main")
        repo.write(f"{V05}/development/late.md", "late\n")
        repo.commit("touch")
        repo.publish("fix/touch-v0.5")
        _git(repo.work, "checkout", "-q", "chore/close-v0.5")
    elif setup == "dirty":
        repo.write("scratch.txt", "uncommitted\n")
    elif setup == "branch":
        _git(repo.work, "checkout", "-q", "main")
        _git(repo.work, "merge", "-q", "chore/close-v0.5")
    elif setup == "collision":
        repo.write("docs/archives/v0/v0.5/known-gaps.md", "old\n")
        repo.commit("collide")
    tree_before = _git(repo.work, "ls-files")
    result = archive(repo, "--apply")
    assert result.returncode == 3, result.stdout + result.stderr
    assert expected in result.stdout.splitlines()
    assert _git(repo.work, "ls-files") == tree_before


def test_archive_without_an_approval_is_not_covered(repo: Close) -> None:
    closed_minor(repo)
    repo.forge(archive=False)
    result = archive(repo, "--apply")
    assert result.returncode == 3 and result.stdout.startswith("REFUSED: approval-not-covered")
    assert (repo.work / V05).is_dir()


def test_failed_link_check_leaves_the_tree_unmoved(repo: Close, tmp_path: Path) -> None:
    closed_minor(repo)
    stub = tmp_path / "broken-checker.py"
    stub.write_text(
        "import json, pathlib, sys\n"
        "if sys.argv[1] == 'baseline':\n"
        "    pathlib.Path(sys.argv[sys.argv.index('--out') + 1]).write_text('')\n"
        "else:\n"
        "    print(json.dumps({'totals': {'newly_broken': 1}})); sys.exit(1)\n",
        encoding="utf-8",
    )
    head = repo.head()
    todos = repo.read("docs/todos.md")
    result = repo.close("archive", "--minor", "v0.5", "--apply", "--link-checker", str(stub))
    assert result.returncode == 3 and result.stdout.strip() == "REFUSED: link-check-failed (1 newly broken)"
    assert (repo.work / V05).is_dir() and not (repo.work / "docs/archives/v0/v0.5").exists()
    assert repo.read("docs/todos.md") == todos and repo.head() == head
    assert _git(repo.work, "status", "--porcelain").strip() == ""


def test_locked_directory_stops_with_the_tree_unmoved(repo: Close, monkeypatch: pytest.MonkeyPatch) -> None:
    closed_minor(repo)
    monkeypatch.setattr(mc, "_git_mv", lambda rctx, src, dst: False)
    args = mc.build_parser().parse_args(
        ["archive", "--minor", "v0.5", "--apply", "--link-checker", str(LINK_CHECKER), "--repo", str(repo.work)]
    )
    with pytest.raises(mc.Refused) as refused:
        mc.cmd_archive(args)
    assert refused.value.line() == f"REFUSED: locked-directory ({V05})"
    assert (repo.work / V05).is_dir()
    assert _git(repo.work, "status", "--porcelain").strip() == ""


def test_archive_merges_into_an_existing_archive_directory(repo: Close) -> None:
    closed_minor(repo)
    repo.write("docs/archives/v0/v0.5/development/old-notes.md", "# Old\n")
    repo.commit("existing archive content")
    result = archive(repo, "--apply")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (repo.work / V05).exists()
    assert (repo.work / "docs/archives/v0/v0.5/development/old-notes.md").is_file()
    assert (repo.work / "docs/archives/v0/v0.5/known-gaps.md").is_file()


def _batch_archive(repo: Close, names: list[str]) -> tuple[list[str], str]:
    """An existing destination with only the named files owned by the transaction."""
    for name in names:
        repo.write(f"{V05}/data/{name}", f"payload {name}\n")
    repo.write("docs/archives/v0/v0.5/data/old.md", "existing archive\n")
    repo.commit("batch archive fixture")
    return _git(repo.work, "ls-files").splitlines(), repo.head()


def test_archive_reuses_its_validated_repair_preview(repo: Close, monkeypatch: pytest.MonkeyPatch) -> None:
    closed_minor(repo)
    real = mc.plan_moves_repairs
    calls = []

    def planned(*args, **kwargs):
        calls.append(True)
        return real(*args, **kwargs)

    monkeypatch.setattr(mc, "plan_moves_repairs", planned)
    args = mc.build_parser().parse_args(
        ["archive", "--minor", "v0.5", "--apply", "--link-checker", str(LINK_CHECKER), "--repo", str(repo.work)])
    assert mc.cmd_archive(args) == mc.EXIT_OK
    assert calls == [True]


@pytest.mark.parametrize("change", ["head", "dirty", "raw-bytes", "unreadable"])
def test_stale_prepared_repairs_refuse_before_any_archive_action(
    repo: Close, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:
    _batch_archive(repo, ["payload.txt"])
    repo.write(".gitattributes", "*.md text eol=lf\n")
    repo.write("docs/todos.md", f"Reference {V05}/data/payload.txt\n")
    repo.commit("prepared repair fixture")
    files, head = _git(repo.work, "ls-files").splitlines(), repo.head()
    prefixes = [(V05, "docs/archives/v0/v0.5")]
    repairs = mc.plan_moves_repairs(repo.work, [(rel, rel, mc.map_moves(rel, prefixes)) for rel in files], prefixes)
    todos = repo.work / "docs/todos.md"
    if change == "head":
        _git(repo.work, "commit", "-q", "--allow-empty", "-m", "concurrent commit")
    elif change == "dirty":
        todos.write_bytes(b"concurrent user bytes\n")
    elif change == "raw-bytes":
        todos.write_bytes(todos.read_bytes().replace(b"\n", b"\r\n"))
        _git(repo.work, "update-index", "--assume-unchanged", "--", "docs/todos.md")
        assert _git(repo.work, "status", "--porcelain") == ""
    else:
        original_read = Path.read_bytes

        def unreadable(path):
            if path == todos:
                raise PermissionError("prepared repair locked")
            return original_read(path)

        monkeypatch.setattr(Path, "read_bytes", unreadable)

    def forbidden(*args, **kwargs):
        pytest.fail("invalid prepared repairs must precede every archive action")

    monkeypatch.setattr(mc, "_link_run", forbidden)
    monkeypatch.setattr(mc, "move_prefixes", forbidden)
    monkeypatch.setattr(mc, "_write_atomic", forbidden)
    monkeypatch.setattr(mc, "_restore", forbidden)
    with pytest.raises(mc.Refused):
        mc._apply_moves(repo.rctx(), prefixes, files, LINK_CHECKER, "prepared repair fixture", prepared=(head, repairs))
    assert (repo.work / f"{V05}/data/payload.txt").exists()
    assert not (repo.work / "docs/archives/v0/v0.5/data/payload.txt").exists()


def _apply_batch_archive(repo: Close, files: list[str]) -> None:
    mc._apply_moves(repo.rctx(), [(V05, "docs/archives/v0/v0.5")], files, LINK_CHECKER,
                    "archive batch fixture", own_archive="docs/archives/v0/v0.5")


def test_archive_batches_large_existing_destination_without_moving_ignored_files(
    repo: Close, monkeypatch: pytest.MonkeyPatch,
) -> None:
    files, _head = _batch_archive(repo, [f"payload-{i:04d}.txt" for i in range(820)])
    repo.write(".gitignore", "*.pyc\n")
    repo.commit("ignore generated bytecode")
    files = _git(repo.work, "ls-files").splitlines()
    repo.write(f"{V05}/data/cache.pyc", "private ignored bytes")
    real = mc._git
    calls = []

    def bounded_git(ctx, *args):
        if args[0] == "mv":
            calls.append(args)
            if len(calls) > 40:
                return -1, ""  # Model the process-launch budget without 820 slow launches.
        return real(ctx, *args)

    monkeypatch.setattr(mc, "_git", bounded_git)
    _apply_batch_archive(repo, files)
    assert len(calls) <= 40
    assert len(list((repo.work / "docs/archives/v0/v0.5/data").glob("payload-*.txt"))) == 820
    assert repo.read("docs/archives/v0/v0.5/data/old.md") == "existing archive\n"
    assert repo.read(f"{V05}/data/cache.pyc") == "private ignored bytes"
    assert not (repo.work / "docs/archives/v0/v0.5/data/cache.pyc").exists()
    assert _git(repo.work, "status", "--porcelain") == ""


@pytest.mark.parametrize("fail_batch", [1, 2])
def test_partial_git_batch_before_index_write_recovers_all_paths(
    repo: Close, monkeypatch: pytest.MonkeyPatch, fail_batch: int,
) -> None:
    files, head = _batch_archive(repo, [f"payload-{i:03d}.txt" for i in range(65)])
    before = {p: (repo.work / p).read_bytes() for p in files}
    real = mc._git
    batches = 0

    def partial(ctx, *args):
        nonlocal batches
        if args[0] == "mv" and len(args) > 4:
            batches += 1
            if batches == fail_batch:
                source = args[2]
                destination = args[-1].rstrip("/") + "/" + Path(source).name
                (repo.work / source).rename(repo.work / destination)
                return 128, "fatal: later file locked"
        return real(ctx, *args)

    monkeypatch.setattr(mc, "_git", partial)
    with pytest.raises(mc.Refused) as refused:
        _apply_batch_archive(repo, files)
    assert refused.value.reason == "locked-directory"
    assert batches == fail_batch
    assert repo.head() == head
    assert _git(repo.work, "ls-files").splitlines() == files
    assert {p: (repo.work / p).read_bytes() for p in files} == before
    assert _git(repo.work, "status", "--porcelain") == ""


@pytest.mark.parametrize("conflict", ["unmoved-source", "unattempted-source", "unattempted-destination"])
def test_complete_recovery_set_is_owned_before_any_rollback(
    repo: Close, monkeypatch: pytest.MonkeyPatch, conflict: str,
) -> None:
    files, head = _batch_archive(repo, [f"payload-{i:03d}.txt" for i in range(65)])
    original_index = _git(repo.work, "write-tree")
    real = mc._git
    faulted = []
    mutations = []
    number = 1 if conflict == "unmoved-source" else 50
    victim = (repo.work / ("docs/archives/v0/v0.5" if conflict == "unattempted-destination" else V05)
              / "data" / f"payload-{number:03d}.txt")

    def partial(ctx, *args):
        if args[0] == "mv":
            source = repo.work / args[2]
            source.rename(repo.work / args[-1] / source.name)
            replacement = repo.tmp / "replacement.txt"
            replacement.write_bytes(b"concurrent replacement\n")
            replacement.replace(victim)
            faulted.append(True)
            return 128, "later file locked"
        if faulted and args[0] in {"add", "reset", "checkout", "rm", "mv"}:
            mutations.append(args)
        return real(ctx, *args)

    monkeypatch.setattr(mc, "_git", partial)
    with pytest.raises(mc.RetainState):
        _apply_batch_archive(repo, files)
    assert faulted == [True] and mutations == []
    assert victim.read_bytes() == b"concurrent replacement\n"
    assert (repo.work / "docs/archives/v0/v0.5/data/payload-000.txt").exists()
    assert repo.head() == head and _git(repo.work, "write-tree") == original_index


def test_external_repair_replacement_is_refused_before_writing(repo: Close, monkeypatch: pytest.MonkeyPatch) -> None:
    _batch_archive(repo, ["payload.txt"])
    repo.write("docs/todos.md", f"Reference {V05}/data/payload.txt\n")
    repo.commit("external repair fixture")
    files = _git(repo.work, "ls-files").splitlines()
    head = repo.head()
    real = mc._git
    todos = repo.work / "docs/todos.md"
    original = todos.read_bytes()
    replaced = []
    writes = []

    def interloper(ctx, *args):
        result = real(ctx, *args)
        if args == ("ls-files", "-z"):
            replacement = repo.tmp / "replacement.md"
            replacement.write_bytes(original)
            replacement.replace(todos)
            replaced.append(True)
        return result

    monkeypatch.setattr(mc, "_git", interloper)
    monkeypatch.setattr(mc, "_write_atomic", lambda *args: writes.append(args))
    with pytest.raises(mc.RetainState):
        _apply_batch_archive(repo, files)
    assert replaced and all(replaced) and writes == []
    assert todos.read_bytes() == original and repo.head() == head


@pytest.mark.parametrize("exception", [KeyboardInterrupt, SystemExit])
def test_interrupted_launched_writer_retains_state(repo: Close, monkeypatch: pytest.MonkeyPatch, exception) -> None:
    files, head = _batch_archive(repo, ["a.txt", "b.txt"])
    index = _git(repo.work, "write-tree")
    drained = []

    @contextlib.contextmanager
    def owner(command, root, env, output):
        source = repo.work / command[5]
        source.rename(repo.work / command[-1] / source.name)
        try:
            def interrupted():
                raise exception()
            yield interrupted
        finally:
            drained.append(True)

    def forbidden(*args, **kwargs):
        pytest.fail("interrupted writer must not authorize recovery")

    monkeypatch.setattr(ck, "_v415_gate_process", owner)
    monkeypatch.setattr(mc, "_preflight_undo", forbidden)
    monkeypatch.setattr(mc, "_restore", forbidden)
    monkeypatch.setattr(mc, "_restore_exact", forbidden)
    with pytest.raises(mc.RetainState):
        _apply_batch_archive(repo, files)
    assert drained == [True]
    assert (repo.work / "docs/archives/v0/v0.5/data/a.txt").exists()
    assert repo.head() == head and _git(repo.work, "write-tree") == index


def test_completed_commit_keeps_its_result_when_owner_exit_expires_budget(repo: Close, monkeypatch: pytest.MonkeyPatch) -> None:
    _files, head = _batch_archive(repo, ["payload.txt"])
    expired = []

    class ExitBudget:
        def remaining(self):
            return 0 if expired else 60

    @contextlib.contextmanager
    def owner(command, root, env, output):
        result = subprocess.run(command, cwd=root, env=env, stdout=output, stderr=subprocess.STDOUT, check=False)
        try:
            yield lambda: result.returncode
        finally:
            expired.append(True)

    ctx = repo.rctx()
    ctx.budget = ExitBudget()
    monkeypatch.setattr(ck, "_v415_gate_process", owner)
    code, _out = mc._git(ctx, "commit", "-q", "--allow-empty", "-m", "completed commit fixture")
    assert code == 0 and expired == [True] and repo.head() != head


@pytest.mark.parametrize("directory", [False, True], ids=["file", "directory"])
def test_compensation_rename_never_replaces_an_occupied_target(tmp_path: Path, directory: bool) -> None:
    source, target = tmp_path / "moved", tmp_path / "original"
    if directory:
        source.mkdir()
        target.mkdir()
        (source / "payload.txt").write_bytes(b"transaction bytes")
        (target / "payload.txt").write_bytes(b"concurrent bytes")
    else:
        source.write_bytes(b"transaction bytes")
        target.write_bytes(b"concurrent bytes")
    with pytest.raises(OSError):
        mc._rename_no_replace(source, target)
    assert (source / "payload.txt" if directory else source).read_bytes() == b"transaction bytes"
    assert (target / "payload.txt" if directory else target).read_bytes() == b"concurrent bytes"
    restored = tmp_path / "restored"
    mc._rename_no_replace(source, restored)
    assert (restored / "payload.txt" if directory else restored).read_bytes() == b"transaction bytes"
    assert not source.exists()


def test_unsupported_exclusive_rename_preserves_the_filesystem(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source, target = tmp_path / "moved", tmp_path / "original"
    source.write_bytes(b"transaction bytes")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(mc.ctypes, "CDLL", lambda *args, **kwargs: object())
    with pytest.raises(OSError):
        mc._rename_no_replace(source, target)
    assert source.read_bytes() == b"transaction bytes" and not target.exists()


@pytest.mark.parametrize(("platform", "symbol", "flag"), [("linux", "renameat2", 1), ("darwin", "renamex_np", 4)])
def test_posix_exclusive_rename_uses_the_native_no_replace_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str, symbol: str, flag: int,
) -> None:
    calls = []

    def rename(*args):
        calls.append(args)
        return 0

    class Native:
        pass

    native = Native()
    setattr(native, symbol, rename)
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(mc.ctypes, "CDLL", lambda *args, **kwargs: native)
    source, target = tmp_path / "moved", tmp_path / "original"
    mc._rename_no_replace(source, target)
    expected = (os.fsencode(source), os.fsencode(target), flag)
    assert calls == [(-100, expected[0], -100, expected[1], flag) if platform == "linux" else expected]


def test_a_target_created_during_compensation_is_preserved(repo: Close, monkeypatch: pytest.MonkeyPatch) -> None:
    files, head = _batch_archive(repo, ["payload.txt"])
    real_link, real_rename, real_git = mc._link_run, mc._rename_no_replace, mc._git
    raced, resets = [], []
    baselines = 0

    def race(source, target):
        if target.as_posix().endswith("/data/payload.txt"):
            target.write_bytes(b"concurrent original")
            raced.append(True)
        return real_rename(source, target)

    def broken(checker, *args):
        nonlocal baselines
        if args[0] == "baseline":
            baselines += 1
            if baselines == 2:
                return 1, ""
        return real_link(checker, *args)

    def spy(ctx, *args):
        if raced and args[0] in {"reset", "checkout", "rm"}:
            resets.append(args)
        return real_git(ctx, *args)

    monkeypatch.setattr(mc, "_rename_no_replace", race)
    monkeypatch.setattr(mc, "_link_run", broken)
    monkeypatch.setattr(mc, "_git", spy)
    with pytest.raises(mc.Refused) as refused:
        _apply_batch_archive(repo, files)
    assert refused.value.reason == "rollback-failed" and raced == [True] and resets == []
    assert (repo.work / f"{V05}/data/payload.txt").read_bytes() == b"concurrent original"
    assert (repo.work / "docs/archives/v0/v0.5/data/payload.txt").read_bytes() == b"payload payload.txt\n"
    assert repo.head() == head


def test_ordinary_archive_rollback_preserves_clean_noncanonical_bytes(
    repo: Close, monkeypatch: pytest.MonkeyPatch,
) -> None:
    files, _head = _batch_archive(repo, ["payload.txt"])
    repo.write(".gitattributes", "*.txt text eol=crlf\n")
    repo.write("docs/todos.md", f"A raw reference: {V05}/data/payload.txt\r\n")
    repo.commit("EOL fixture")
    before = (repo.work / f"{V05}/data/payload.txt").read_bytes()
    assert before.endswith(b"\n") and b"\r" not in before
    assert _git(repo.work, "status", "--porcelain") == ""
    files = _git(repo.work, "ls-files").splitlines()
    real = mc._link_run
    baselines = 0

    def broken(checker, *args):
        nonlocal baselines
        if args[0] == "baseline":
            baselines += 1
            if baselines == 2:
                return 1, ""
        return real(checker, *args)

    monkeypatch.setattr(mc, "_link_run", broken)
    with pytest.raises(mc.Refused):
        _apply_batch_archive(repo, files)
    assert (repo.work / f"{V05}/data/payload.txt").read_bytes() == before
    assert (repo.work / "docs/todos.md").read_bytes().endswith(b"\r\n")
    assert _git(repo.work, "status", "--porcelain") == ""


@pytest.mark.parametrize("index_only", [False, True], ids=["content", "index-only"])
def test_exact_content_restore_uses_literal_pathspecs(repo: Close, index_only: bool) -> None:
    _batch_archive(repo, ["[ab].md"])
    repo.write("docs/archives/v0/v0.5/data/a.md", "unrelated matching filename\n")
    repo.commit("literal pathspec fixture")
    head = repo.head()
    old = f"{V05}/data/[ab].md"
    new = "docs/archives/v0/v0.5/data/[ab].md"
    _git(repo.work, "mv", "--", old, new)
    if index_only:
        (repo.work / new).rename(repo.work / old)
    assert mc._restore_exact(repo.rctx(), head, [old, new], index_only=index_only)
    assert repo.read("docs/archives/v0/v0.5/data/a.md") == "unrelated matching filename\n"
    assert not (repo.work / new).exists()
    assert _git(repo.work, "status", "--porcelain") == ""


@pytest.mark.parametrize("conflict", ["occupied-original", "replaced-destination", "removed-destination"])
@pytest.mark.parametrize("whole_prefix", [False, True], ids=["existing-destination", "whole-prefix"])
def test_uncertain_archive_ownership_prevents_every_rollback_mutation(
    repo: Close, monkeypatch: pytest.MonkeyPatch, conflict: str, whole_prefix: bool,
) -> None:
    files, _head = _batch_archive(repo, ["payload.txt", "second.txt"])
    if whole_prefix:
        _git(repo.work, "rm", "--", "docs/archives/v0/v0.5/data/old.md")
        repo.commit("whole prefix ownership fixture")
        files = _git(repo.work, "ls-files").splitlines()
    old = repo.work / f"{V05}/data/payload.txt"
    new = repo.work / "docs/archives/v0/v0.5/data/payload.txt"
    real = mc._git
    unsealed = []
    mutations = []
    conflicting = False

    def fail_commit(ctx, *args):
        nonlocal conflicting
        if args[0] == "commit":
            if conflict == "occupied-original":
                old.parent.mkdir(parents=True, exist_ok=True)
                old.write_bytes(b"new user content\n")
            elif conflict == "removed-destination":
                new.unlink()
            else:
                replacement = repo.work / "replacement.tmp"
                replacement.write_bytes(b"new user content\n")
                replacement.replace(new)
            conflicting = True
            return 1, ""
        if conflicting and args[0] in {"add", "reset", "checkout", "rm", "mv"}:
            mutations.append(args)
        return real(ctx, *args)

    monkeypatch.setattr(mc, "_git", fail_commit)
    with pytest.raises(mc.Refused) as refused:
        mc._apply_moves(repo.rctx(), [(V05, "docs/archives/v0/v0.5")], files, LINK_CHECKER,
                        "archive batch fixture", seal=lambda _repairs: lambda: unsealed.append(True) or True)
    assert refused.value.reason == "rollback-failed"
    assert mutations == [] and unsealed == []
    if conflict == "removed-destination":
        assert not new.exists()
    else:
        assert new.read_bytes() == (b"new user content\n" if conflict == "replaced-destination" else b"payload payload.txt\n")
    if conflict == "occupied-original":
        assert old.read_bytes() == b"new user content\n"


def test_archive_move_batches_bound_complete_encoded_commands(repo: Close, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = repo.rctx()
    monkeypatch.setattr(mc, "MOVE_ARG_UNITS", 1000)
    pairs = [(f"source/{i:03d} {'x' * 55} \U0001f680.txt", f"archive/{i:03d} {'x' * 55} \U0001f680.txt") for i in range(100)]
    batches = list(mc._move_batches(ctx, pairs))
    assert len(batches) > 1 and [p for batch in batches for p in batch] == pairs
    for batch in batches:
        units = len(subprocess.list2cmdline(mc._move_command(ctx, batch)).encode("utf-16-le")) // 2 + 1
        assert len(batch) <= mc.MOVE_BATCH_FILES and units <= 1000


def test_unverified_writer_exit_retains_partial_state_without_rollback(
    repo: Close, monkeypatch: pytest.MonkeyPatch,
) -> None:
    files, head = _batch_archive(repo, ["a.txt", "b.txt"])
    owner = ck._v415_gate_process
    stopped = []

    @contextlib.contextmanager
    def uncertain(command, root, env, output):
        if command[3] != "mv":
            with owner(command, root, env, output) as poll:
                yield poll
            return
        source = root / command[5]
        source.rename(root / command[-1] / source.name)
        yield lambda: 0
        stopped.append(False)
        raise OSError("process-tree drain unavailable")

    def forbidden(*_args, **_kwargs):
        raise AssertionError("recovery ran without verified process termination")

    monkeypatch.setattr(ck, "_v415_gate_process", uncertain)
    monkeypatch.setattr(mc, "_restore", forbidden)
    monkeypatch.setattr(mc, "_restore_exact", forbidden)
    with pytest.raises(mc.RetainState):
        _apply_batch_archive(repo, files)
    assert stopped == [False] and repo.head() == head
    assert not (repo.work / f"{V05}/data/a.txt").exists()
    assert (repo.work / "docs/archives/v0/v0.5/data/a.txt").read_bytes() == b"payload a.txt\n"
    assert f"{V05}/data/a.txt" in _git(repo.work, "ls-files").splitlines()


def test_expired_started_batch_retains_state_after_the_stop_attempt(repo: Close, monkeypatch: pytest.MonkeyPatch) -> None:
    _batch_archive(repo, ["a.txt", "b.txt"])
    ctx = repo.rctx()
    expired = []
    class Budget:
        def remaining(self):
            return 0 if expired else 60
    ctx.budget = Budget()
    stopped = []

    @contextlib.contextmanager
    def expiring(command, root, env, output):
        source = root / command[5]
        source.rename(root / command[-1] / source.name)
        expired.append(True)
        try:
            yield lambda: None
        finally:
            stopped.append(True)

    real_identity = mc._identity

    def observed(path):
        if "/docs/archives/" in path.as_posix():
            raise AssertionError("partial results inspected after unverified timeout")
        return real_identity(path)

    monkeypatch.setattr(ck, "_v415_gate_process", expiring)
    monkeypatch.setattr(mc, "_identity", observed)
    journal = mc.Moves()
    pairs = [(f"{V05}/data/{name}.txt", f"docs/archives/v0/v0.5/data/{name}.txt") for name in ("a", "b")]
    with pytest.raises(mc.RetainState):
        mc._move_batch(ctx, pairs, journal)
    assert stopped == [True] and journal.pairs == [] and journal.attempted == pairs


def test_expired_budget_before_git_launch_does_not_create_a_writer(repo: Close, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = repo.rctx()
    ctx.budget = ck.Budget(0)
    def forbidden(*_args):
        raise AssertionError("a process launched after its budget expired")
    monkeypatch.setattr(ck, "_v415_gate_process", forbidden)
    assert mc._git(ctx, "reset", "--soft", "HEAD") == (-1, "")


def test_failed_filesystem_compensation_never_reaches_index_reset(
    repo: Close, monkeypatch: pytest.MonkeyPatch,
) -> None:
    files, _head = _batch_archive(repo, ["payload.txt"])
    real_rename, real_link, real_git = mc._rename_no_replace, mc._link_run, mc._git
    failed = []
    resets = []
    baselines = 0

    def deny(path, target):
        if str(path).replace("\\", "/").endswith("docs/archives/v0/v0.5/data/payload.txt"):
            failed.append(True)
            raise PermissionError("restore destination locked")
        return real_rename(path, target)

    def broken(checker, *args):
        nonlocal baselines
        if args[0] == "baseline":
            baselines += 1
            if baselines == 2:
                return 1, ""
        return real_link(checker, *args)

    def spy(ctx, *args):
        if failed and args[0] in {"reset", "checkout", "rm"}:
            resets.append(args)
        return real_git(ctx, *args)

    monkeypatch.setattr(mc, "_rename_no_replace", deny)
    monkeypatch.setattr(mc, "_link_run", broken)
    monkeypatch.setattr(mc, "_git", spy)
    with pytest.raises(mc.Refused) as refused:
        _apply_batch_archive(repo, files)
    assert refused.value.reason == "rollback-failed"
    assert failed == [True] and resets == []
    assert (repo.work / "docs/archives/v0/v0.5/data/payload.txt").read_bytes() == b"payload payload.txt\n"


@pytest.mark.skipif(os.name != "nt", reason="Windows file-sharing locks prevent the second native rename")
def test_windows_locked_second_file_recovers_the_first_move_without_an_index_update(repo: Close) -> None:
    import ctypes.wintypes

    files, head = _batch_archive(repo, ["a.txt", "b.txt"])
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.wintypes.LPCWSTR, ctypes.wintypes.DWORD, ctypes.wintypes.DWORD,
                                  ctypes.wintypes.LPVOID, ctypes.wintypes.DWORD, ctypes.wintypes.DWORD,
                                  ctypes.wintypes.HANDLE]
    kernel.CreateFileW.restype = ctypes.wintypes.HANDLE
    kernel.CloseHandle.argtypes = [ctypes.wintypes.HANDLE]
    kernel.CloseHandle.restype = ctypes.wintypes.BOOL
    handle = kernel.CreateFileW(str(repo.work / f"{V05}/data/b.txt"), 0x80000000, 3, None, 3, 0x80, None)
    assert handle != ctypes.c_void_p(-1).value
    try:
        with pytest.raises(mc.Refused) as refused:
            _apply_batch_archive(repo, files)
        assert refused.value.reason == "locked-directory"
    finally:
        kernel.CloseHandle(handle)
    assert repo.head() == head and _git(repo.work, "ls-files").splitlines() == files
    assert repo.read(f"{V05}/data/a.txt") == "payload a.txt\n"
    assert repo.read(f"{V05}/data/b.txt") == "payload b.txt\n"
    assert _git(repo.work, "status", "--porcelain") == ""


def test_launched_git_timeout_retains_state_when_a_hook_writer_is_unverified(repo: Close) -> None:
    marker, started = repo.tmp / "child-finished.txt", repo.tmp / "child-started.txt"
    program = repo.tmp / "slow-hook.py"
    child = (f"import os, time; from pathlib import Path; Path({str(started)!r}).write_text(str(os.getpid())); "
             f"time.sleep(4); Path({str(marker)!r}).write_text('late')")
    program.write_text(
        "import subprocess, sys, time\n"
        f"subprocess.Popen([sys.executable, '-c', {child!r}], creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))\n"
        "time.sleep(5.5)\n", encoding="utf-8")
    hook = repo.work / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable.replace(chr(92), '/'))} {shlex.quote(program.as_posix())}\n", encoding="utf-8")
    hook.chmod(0o755)
    ctx = repo.rctx()
    head = repo.head()
    index = _git(repo.work, "write-tree")
    startup_deadline = time.monotonic() + 20

    class ChildStartedBudget:
        def remaining(self):
            return 0 if started.exists() else max(0, startup_deadline - time.monotonic())

    ctx.budget = ChildStartedBudget()
    with pytest.raises(mc.RetainState):
        mc._git(ctx, "commit", "--allow-empty", "-m", "owned timeout fixture")
    assert started.is_file()
    # A Windows activation broker may let this private child finish. Retention is
    # mandatory in either case; a job-drain observation cannot authorize rollback.
    time.sleep(4.2)
    assert repo.head() == head and _git(repo.work, "write-tree") == index


def test_status_prints_both_predicates(repo: Close) -> None:
    repo.standard()
    repo.forge()
    result = repo.close("status", "--minor", "v0.5")
    assert result.returncode == 0
    assert result.stdout.splitlines() == ["gaps.minor unmet", "archive.minor unmet"]
    assert result.stderr.splitlines() == ["gaps.minor open v0.5#WN-3"]


# --------------------------------------------------------------------------- adversarial review regressions


def test_archive_leaves_urls_code_and_other_archives_byte_exact(repo: Close) -> None:
    closed_minor(repo)
    notes = ("[pinned](https://github.com/acme/demo/blob/0123abc/docs/releases/v0/v0.5/known-gaps.md)\n\n"
             "```bash\ngit log -- docs/releases/v0/v0.5/known-gaps.md\n```\n\n"
             "Inline `docs/releases/v0/v0.5/known-gaps.md` code.\n")
    repo.write("docs/README.md", notes)
    repo.write("docs/archives/v0/v0.4/development/capture.json", '{"path": "docs/releases/v0/v0.5/known-gaps.md"}\n')
    repo.write("docs/archives/v0/v0.4/development/table.csv", "path\ndocs/releases/v0/v0.5/x\n")
    repo.write("docs/archives/v0/v0.4/development/notes.md", "Earlier: docs/releases/v0/v0.5/known-gaps.md\n")
    repo.write("CHANGELOG.md", "Moved docs/releases/v0/v0.5/known-gaps.md.\n")
    repo.commit("more refs")
    result = archive(repo, "--apply")
    assert result.returncode == 0, result.stdout + result.stderr
    assert repo.read("docs/README.md") == notes
    assert repo.read("docs/archives/v0/v0.4/development/capture.json") == '{"path": "docs/releases/v0/v0.5/known-gaps.md"}\n'
    assert repo.read("docs/archives/v0/v0.4/development/table.csv") == "path\ndocs/releases/v0/v0.5/x\n"
    assert repo.read("docs/archives/v0/v0.4/development/notes.md") == "Earlier: docs/releases/v0/v0.5/known-gaps.md\n"
    assert repo.read("CHANGELOG.md") == "Moved docs/releases/v0/v0.5/known-gaps.md.\n"


def test_a_failure_mid_repair_restores_the_tree(repo: Close, monkeypatch: pytest.MonkeyPatch) -> None:
    closed_minor(repo)
    real = mc._write_atomic
    calls = {"n": 0}

    def flaky(path: Path, text: str) -> None:
        calls["n"] += 1
        if calls["n"] == 2:
            raise PermissionError("locked by another process")
        real(path, text)

    monkeypatch.setattr(mc, "_write_atomic", flaky)
    head = repo.head()
    args = mc.build_parser().parse_args(
        ["archive", "--minor", "v0.5", "--apply", "--link-checker", str(LINK_CHECKER), "--repo", str(repo.work)]
    )
    with pytest.raises(mc.Refused) as refused:
        mc.cmd_archive(args)
    assert refused.value.line() == "REFUSED: rolled-back (PermissionError)"
    assert (repo.work / V05).is_dir() and not (repo.work / "docs/archives/v0/v0.5").exists()
    assert repo.head() == head
    assert _git(repo.work, "status", "--porcelain") == ""


def test_confirmed_cannot_override_a_record_without_archive_minor(repo: Close) -> None:
    closed_minor(repo)
    repo.forge(archive=False)
    result = archive(repo, "--apply", "--confirmed")
    assert result.returncode == 3
    assert result.stdout.strip() == "REFUSED: approval-not-covered (the minor record does not carry archive-minor)"
    assert (repo.work / V05).is_dir()
    assert repo.load(None).forced is None  # the record still verifies


def test_archive_refuses_to_rewrite_a_plan_another_live_run_froze(repo: Close) -> None:
    closed_minor(repo)
    _git(repo.work, "checkout", "-q", "main")
    repo.forge(token="v0.6", bound=())
    _git(repo.work, "checkout", "-q", "chore/close-v0.5")
    result = archive(repo, "--apply")
    assert result.returncode == 3
    assert f"REFUSED: plan-bound-by-another-run ({V06}/plans/v0.6.0-gamma.md)" in result.stdout.splitlines()
    assert (repo.work / V05).is_dir()


def test_register_status_and_zero_line_are_read_from_the_header_only(repo: Close) -> None:
    closed_minor(repo)
    text = repo.read(GAPS05)
    text = text.replace("**Status**: finalized", "**Status**: released").replace("**Open items**: 0\n", "")
    text += "\n## Notes\n\n**Status**: finalized\n**Open items**: 0\n"
    repo.write(GAPS05, text)
    repo.commit("status quoted below the header")
    result = archive(repo, "--apply")
    assert result.returncode == 3
    lines = result.stdout.splitlines()
    assert f"REFUSED: register-not-finalized ({GAPS05})" in lines
    assert f"REFUSED: open-items-not-zero ({GAPS05})" in lines


@pytest.mark.parametrize("ending", ["-->", "--!>"], ids=["standard-end", "bang-end"])
@pytest.mark.parametrize("hidden", [False, True], ids=["visible-provenance", "hidden-provenance"])
def test_migration_comment_endings_preserve_visible_only_provenance(repo: Close, ending: str, hidden: bool) -> None:
    """Both HTML endings close comments; a marker inside either comment is never proof."""
    repo.standard(RETAINED_WARNING)
    repo.forge()
    open_source = repo.read(GAPS05)
    assert repo.migrate().returncode == 0
    migrated_source = repo.read(GAPS05)
    provenance = "- **Migrated from**: v0.5#WN-3 on 2026-09-29 (reason: vendor-feature)"
    target = repo.read(GAPS06)
    assert target.count(provenance) == 1
    replacement = ("<!--\n" + provenance + "\n" + ending) if hidden else ("<!-- retained documentation\n" + ending + "\n" + provenance)
    repo.write(GAPS06, target.replace(provenance, replacement))
    repo.write(GAPS05, open_source)  # The generated destination survived a lost source write.
    before = [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)]
    result = repo.migrate()
    if hidden:
        assert result.returncode == 3 and result.stdout.startswith("REFUSED: migration-provenance-hidden "), result.stdout + result.stderr
        assert [(repo.work / rel).read_bytes() for rel in (GAPS05, GAPS06)] == before
    else:
        assert result.returncode == 0, result.stdout + result.stderr
        assert "v0.6#WN-1" in result.stdout
        assert (repo.work / GAPS06).read_bytes() == before[1]
    repo.write(GAPS05, migrated_source)
    status, notices = repo.gaps_minor()
    assert status == ("unmet" if hidden else "met"), notices
    if hidden:
        assert "gaps.minor migration v0.5#WN-3 migration-provenance-hidden" in notices

def test_plan_migration_met_shares_one_proof_cache(repo: Close) -> None:
    """BG-12: a shared proof cache gives the same answer and is reused, not refilled."""
    repo.standard(RETAINED_WARNING)
    repo.forge()
    assert repo.migrate().returncode == 0
    ledgers, _ = cm.load_ledgers(repo.work)
    source = next(ledger for ledger in ledgers if ledger.rel == GAPS05)
    item = source.items[0]
    cache: dict[str, tuple[str, ...]] = {}
    assert cm.plan_migration_met(ledgers, source, item, proof_cache=cache)
    assert cache
    filled = dict(cache)
    assert cm.plan_migration_met(ledgers, source, item, proof_cache=cache)
    assert cache == filled
