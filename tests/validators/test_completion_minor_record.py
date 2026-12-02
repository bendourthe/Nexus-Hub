"""Minor-scope membership, the schema-2 run record, and the push-route rule.

Covers v4.13.6 Phase 2 (T012-T020) and v4.13.5 WN-2 / WN-3:

- the `vX.Y` scope token and its usage refusals;
- `members vX.Y` in a throwaway repository with a local bare remote and the
  committed `gh` stand-in (a two-digit patch, a shipped plan whose Status is
  stale, owned plans, a duplicate version, an empty minor);
- the schema-2 record: round trip through the exact paste, tamper detection,
  schema-1 compatibility, the per-plan-record refusal, the no-expiry and
  cross-session resume rules, the runner lock, and `project()` equivalence;
- `repo_host.verify_push_route`: every transport override is `cannot-verify`,
  a push remote other than origin is `unmet`, and a clean config is `met`.

No case touches the network.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest


def test_ledger_relative_and_absolute_roots_agree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger = tmp_path / "docs" / "releases" / "v0" / "v0.5" / "known-gaps.md"
    ledger.parent.mkdir(parents=True)
    ledger.write_text("# Known Gaps\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    relative, problems = cm.load_ledgers(Path("."))
    absolute, absolute_problems = cm.load_ledgers(tmp_path)
    assert [item.rel for item in relative] == [item.rel for item in absolute]
    assert problems == absolute_problems == []


def test_ledger_escape_is_reported_without_traversing(tmp_path: Path) -> None:
    outside = tmp_path / "outside" / "known-gaps.md"
    outside.parent.mkdir()
    outside.write_text("# external\n", encoding="utf-8")
    root = tmp_path / "repo"
    link = root / "docs" / "releases" / "v0" / "v0.5" / "known-gaps.md"
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(outside)
    except OSError as exc:
        pytest.skip(f"file symlink unavailable: {exc.__class__.__name__}")
    ledgers, unreadable = cm.load_ledgers(root)
    assert ledgers == []
    assert unreadable == ["docs/releases/v0/v0.5/known-gaps.md"]


def test_ledger_unavailable_root_is_explicit(tmp_path: Path) -> None:
    with pytest.raises(cm.ObservationUnavailable, match="ledgers.root"):
        cm.load_ledgers(tmp_path / "absent")


def test_ledger_unreadable_file_is_not_omitted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "docs" / "releases" / "v0" / "v0.5" / "known-gaps.md"
    target.parent.mkdir(parents=True)
    target.write_text("# retained\n", encoding="utf-8")
    original = Path.open

    def unreadable(self, *args, **kwargs):
        if self == target:
            raise PermissionError("unavailable fixture")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", unreadable)
    ledgers, problems = cm.load_ledgers(tmp_path)
    assert ledgers == []
    assert problems == ["docs/releases/v0/v0.5/known-gaps.md"]


def test_ledger_windows_short_root_matches(tmp_path: Path) -> None:
    if os.name != "nt":
        pytest.skip("Windows short-name root")
    import ctypes

    target = tmp_path / "docs" / "releases" / "v0" / "v0.5" / "known-gaps.md"
    target.parent.mkdir(parents=True)
    target.write_text("# retained\n", encoding="utf-8")
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(tmp_path), buffer, len(buffer))
    if not size or size >= len(buffer) or buffer.value.casefold() == str(tmp_path).casefold():
        pytest.skip("filesystem provides no distinct Windows short-name alias")
    assert [item.rel for item in cm.load_ledgers(Path(buffer.value))[0]] == [item.rel for item in cm.load_ledgers(tmp_path)[0]]


def test_item_specific_blocker_rejects_covered_and_unknown_items(minor) -> None:
    ledger = minor.work / "docs/releases/v0/v0.5/known-gaps.md"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text("# Gaps\n\n## v0.5.2\n\n### Open Items\n\n#### WN-3: Existing\n\n- **Reason**: fixture\n\n#### WN-4: Additional\n\n- **Reason**: fixture\n", encoding="utf-8")
    minor.commit("fixture gaps")
    minor.publish("main", "develop")
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    created = minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals))
    assert created.returncode == 0, created.stdout + created.stderr
    before = minor.record()
    args = ("record", "block", "--minor", "v0.5", "--session", SESSION, "--category", "approval-not-covered", "--approval-class", "gap-migration", "--evidence", "additional item")
    for item in ("v0.5#WN-3", "v0.5#WN-999", "bad"):
        result = minor.run(*args, "--item", item)
        assert result.returncode == 2, result.stdout + result.stderr
        assert minor.record() == before
    result = minor.run(*args, "--item", "v0.5#WN-4")
    assert result.returncode == 3, result.stdout + result.stderr
    after = minor.record()
    assert after["approvals"] == before["approvals"]
    assert after["approvals_hmac"] == before["approvals_hmac"]
    assert after["blockers"][-1]["request"]["items"] == ["v0.5#WN-4"]


@pytest.mark.parametrize("state", ["blocked", "paused", "tampered"])
def test_minor_detail_preserves_verdict_and_record_bytes(minor, state: str) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    if state == "blocked":
        minor.run("record", "block", "--minor", "v0.5", "--session", SESSION, "--category", "no-progress", "--evidence", "fixture")
    elif state == "paused":
        value = minor.record()
        value["pause"] = {"at": "2026-10-31"}
        minor.record_path().write_text(json.dumps(value), encoding="utf-8")
    else:
        value = minor.record()
        value["nonce"] = "tampered"
        minor.record_path().write_text(json.dumps(value), encoding="utf-8")
    before = minor.record_path().read_bytes()
    normal = minor.run("check-minor", "v0.5", "--session", SESSION)
    for _ in range(2):
        result = minor.run("check-minor", "v0.5", "--session", SESSION, "--detail")
        assert result.returncode == normal.returncode
        assert result.stdout.splitlines()[0] == normal.stdout.splitlines()[0]
        assert minor.record_path().read_bytes() == before


def test_detail_is_local_without_completion_and_bounds_display(minor, monkeypatch: pytest.MonkeyPatch) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    ledger = minor.work / "docs/releases/v0/v0.5/known-gaps.md"
    ledger.write_text("# Gaps\n\n## v0.5.2\n\n### Open Items\n\n" + "\n".join(f"#### WN-{n}: pending\n\n- **Reason**: fixture\n" for n in range(1, 121)), encoding="utf-8")
    before = minor.record_path().read_bytes()

    def forbidden(*args, **kwargs):
        raise AssertionError("completion evaluator must not run")

    monkeypatch.setattr(cm, "check_minor", forbidden)
    data = cm._local_detail(ck, str(minor.work), "v0.5", None)
    assert data["exit"] == 1 and data["verdict"] == "INCOMPLETE: detail.local-only"
    assert len(data["findings"]) == 100
    assert data["total_findings"] == 121
    assert data["display_omitted"] == 21
    assert minor.record_path().read_bytes() == before


def test_detail_candidate_limit_discloses_no_trusted_scope(minor) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    for n in range(34):
        (minor.runs / f"{n:064x}.json").write_text('{"schema": 1}', encoding="utf-8")
    before = minor.record_path().read_bytes()
    result = minor.run("check-minor", "v0.5", "--detail", "--json")
    data = json.loads(result.stdout.splitlines()[1])["detail"]
    assert data["scanned"] == 32 and data["omitted"] == 3
    assert data["incomplete"] and not data["findings"]
    assert result.returncode == 1
    assert minor.record_path().read_bytes() == before


@pytest.mark.parametrize("state", ["blocked", "paused"])
def test_detail_candidate_limit_preserves_forced_verdict(minor, state: str) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    if state == "blocked":
        assert minor.run("record", "block", "--minor", "v0.5", "--session", SESSION, "--category", "no-progress", "--evidence", "fixture").returncode == 3
        expected, code = "BLOCKED: no-progress", 3
    else:
        value = minor.record()
        value["pause"] = {"at": "2026-10-31"}
        minor.record_path().write_text(json.dumps(value), encoding="utf-8")
        expected, code = "PAUSED", 4
    for n in range(34):
        (minor.runs / f"{n:064x}.json").write_text('{"schema": 1}', encoding="utf-8")
    before = minor.record_path().read_bytes()
    result = minor.run("check-minor", "v0.5", "--detail", "--json")
    data = json.loads(result.stdout.splitlines()[1])["detail"]
    assert result.stdout.splitlines()[0] == expected and result.returncode == code
    assert data["scanned"] == 32 and data["omitted"] == 3
    assert data["incomplete"] and not data["findings"]
    assert minor.record_path().read_bytes() == before


@pytest.mark.parametrize("stage", ["record", "ledger", "record-recheck"])
def test_detail_growing_inputs_never_use_unbounded_reads(minor, monkeypatch: pytest.MonkeyPatch, stage: str) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    target = minor.work / "docs/releases/v0/v0.5/known-gaps.md" if stage == "ledger" else minor.record_path()
    if stage == "ledger":
        target.write_text(MINOR_LEDGER, encoding="utf-8")
    real_open = Path.open
    real_ledgers = cm.load_ledgers
    active = stage != "record-recheck"
    reads = []

    class Probe:
        def __init__(self, handle):
            self.handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.handle.__exit__(*args)

        def read(self, size=-1):
            reads.append(size)
            assert 0 <= size <= cm.DETAIL_TEXT_BYTES + 1, "diagnostic read must have a physical byte bound"
            return self.handle.read(size)

    def grown_open(path, mode="r", *args, **kwargs):
        if active and path == target and mode in ("r", "rb"):
            with real_open(path, "ab") as writer:
                writer.write(b" " * (cm.DETAIL_TEXT_BYTES + 1))
            return Probe(real_open(path, mode, *args, **kwargs))
        return real_open(path, mode, *args, **kwargs)

    def after_ledgers(root, **kwargs):
        nonlocal active
        result = real_ledgers(root, **kwargs)
        active = True
        return result

    with monkeypatch.context() as probe:
        probe.setattr(Path, "open", grown_open)
        if stage == "record-recheck":
            probe.setattr(cm, "load_ledgers", after_ledgers)
        result = cm._local_detail(ck, str(minor.work), "v0.5", SESSION)
    assert reads and result["incomplete"]
    assert result["exit"] == 1 and result["verdict"].startswith("INCOMPLETE:")
    if stage != "ledger":
        assert not result["findings"]
    else:
        assert not any(item["status"].startswith("migration-") for item in result["findings"])


def test_detail_timeout_is_unavailable_without_background_waiter(monkeypatch: pytest.MonkeyPatch) -> None:
    def timeout(*args, **kwargs):
        assert kwargs["timeout"] == cm.DETAIL_SECONDS == 10.0
        raise subprocess.TimeoutExpired("fixture", kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", timeout)
    value = cm.diagnostic_detail(ck, ".", "v0.5", None)
    assert value["verdict"] == "INCOMPLETE: detail.unavailable"
    assert value["incomplete"] and value["findings"] == []


def test_detail_direct_tampering_cannot_be_masked_by_valid_sibling(minor) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    sibling = minor.tmp / "sibling"
    _git(minor.work, "worktree", "add", "--detach", "-q", str(sibling), "HEAD")
    other = minor.record()
    other["repo_root"] = other["worktree"] = str(sibling.resolve())
    other["approvals_hmac"] = ck._sign(other, ck._secret(create=False))
    key = ck.record_key(sibling.resolve(), other["repo"].lower(), "minor:v0.5")
    (minor.runs / (key + ".json")).write_text(json.dumps(other), encoding="utf-8")
    damaged = minor.record()
    damaged["nonce"] = "changed"
    minor.record_path().write_text(json.dumps(damaged), encoding="utf-8")
    result = cm._local_detail(ck, str(minor.work), "v0.5", SESSION)
    assert result["verdict"] == "BLOCKED: record-tampered"
    assert result["exit"] == 3 and result["findings"] == []


@pytest.mark.parametrize("state", ["blocked", "paused"])
def test_detail_slow_ledger_preserves_established_forced_verdict(minor, monkeypatch: pytest.MonkeyPatch, state: str) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    if state == "blocked":
        minor.run("record", "block", "--minor", "v0.5", "--session", SESSION, "--category", "no-progress", "--evidence", "fixture")
        expected, code = "BLOCKED: no-progress", 3
    else:
        value = minor.record()
        value["pause"] = {"at": "2026-10-31"}
        minor.record_path().write_text(json.dumps(value), encoding="utf-8")
        expected, code = "PAUSED", 4
    before = minor.record_path().read_bytes()
    real_run = subprocess.run

    def blocked_input(argv, **kwargs):
        argv = list(argv)
        if "-c" in argv and "cm._local_detail" in argv[argv.index("-c") + 1]:
            index = argv.index("-c") + 1
            argv[index] = argv[index].replace("import completion_minor as cm;", "import completion_minor as cm;import os;cm.load_ledgers=lambda root,**kwargs: os.read(os.pipe()[0],1);")
        return real_run(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", blocked_input)
    monkeypatch.setattr(cm, "DETAIL_SECONDS", 3.0)
    started = time.monotonic()
    result = cm.diagnostic_detail(ck, str(minor.work), "v0.5", SESSION)
    assert time.monotonic() - started < 6
    assert result["verdict"] == expected and result["exit"] == code
    assert result["incomplete"] and not result["findings"]
    assert minor.record_path().read_bytes() == before


def test_detail_child_never_imports_workspace_modules(minor) -> None:
    hostile = minor.tmp / "hostile-cwd"
    hostile.mkdir()
    (hostile / "json.py").write_text("from pathlib import Path\nPath(__file__).with_name('shadow-import.marker').write_text('executed')\nraise RuntimeError('untrusted fixture module')\n", encoding="utf-8")
    result = subprocess.run([sys.executable, str(CHECKER), "check-minor", "v0.5", "--repo", str(minor.work), "--detail", "--json"], cwd=hostile, env=minor.env, capture_output=True, text=True, check=False)
    assert not (hostile / "shadow-import.marker").exists(), result.stdout + result.stderr
    assert result.returncode == 1
    assert "INCOMPLETE: record.minor" in result.stdout


def test_detail_related_controller_is_read_only_and_distinct_clone_is_not_related(minor) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    sibling = minor.tmp / "related-sibling"
    _git(minor.work, "worktree", "add", "--detach", "-q", str(sibling), "HEAD")
    before = minor.record_path().read_bytes()
    result = minor.run("check-minor", "v0.5", "--repo", str(sibling), "--detail", "--json")
    detail = json.loads(result.stdout.splitlines()[1])["detail"]
    assert any(item["item"] == "controller" and item["status"] == "mutation-controller-mismatch" for item in detail["findings"]), result.stdout + result.stderr
    denied = minor.run("record", "block", "--minor", "v0.5", "--repo", str(sibling), "--session", SESSION, "--category", "no-progress", "--evidence", "foreign controller mutation")
    assert denied.returncode != 0
    assert minor.record_path().read_bytes() == before
    clone = minor.tmp / "distinct-clone"
    _git(minor.tmp, "clone", "-q", str(minor.work), str(clone))
    _git(clone, "remote", "set-url", "--push", "origin", PUSH_URL)
    unrelated = minor.run("check-minor", "v0.5", "--repo", str(clone), "--detail", "--json")
    assert json.loads(unrelated.stdout.splitlines()[1])["detail"]["findings"] == []
    assert minor.record_path().read_bytes() == before


def test_detail_record_change_invalidates_collected_scope(minor, monkeypatch: pytest.MonkeyPatch) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    original = cm.load_ledgers
    changed = minor.record_path().read_bytes() + b"\n"

    def changed_input(root, **kwargs):
        minor.record_path().write_bytes(changed)
        return original(root, **kwargs)

    monkeypatch.setattr(cm, "load_ledgers", changed_input)
    result = cm._local_detail(ck, str(minor.work), "v0.5", SESSION)
    assert result["verdict"] == "INCOMPLETE: record.changed"
    assert result["incomplete"] and not result["findings"]
    assert minor.record_path().read_bytes() == changed


def test_detail_signed_deleted_controller_is_unavailable_not_tampered(minor) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    lost = minor.tmp / "lost-controller"
    _git(minor.work, "worktree", "add", "--detach", "-q", str(lost), "HEAD")
    value = minor.record()
    rctx = minor.rctx()
    value["implementation_controller"] = {"repo_root": str(lost.resolve()), "origin_root": str(minor.work.resolve()),
        "origin_record_key": minor.record_path().stem, "git_common_dir": cm._common_dir(rctx, minor.work),
        "generation": 1, "previous_root": str(minor.work.resolve()), "head": _git(minor.work, "rev-parse", "HEAD"), "at": "2026-10-31"}
    value["approvals_hmac"] = ck._sign(value, ck._secret(create=False))
    minor.record_path().write_text(json.dumps(value), encoding="utf-8")
    before = minor.record_path().read_bytes()
    assert cm._local_detail(ck, str(minor.work), "v0.5", SESSION)["findings"]
    assert lost.resolve().is_relative_to(minor.tmp.resolve())
    _git(minor.work, "worktree", "remove", str(lost))
    result = cm._local_detail(ck, str(minor.work), "v0.5", SESSION)
    assert result["verdict"] == "INCOMPLETE: detail.controller-unavailable"
    assert result["incomplete"] and result["findings"] == []
    assert minor.record_path().read_bytes() == before


def test_detail_foreign_remote_discloses_no_related_scope(minor) -> None:
    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    record_path = minor.record_path()
    before = record_path.read_bytes()
    _git(minor.work, "remote", "set-url", "--push", "origin", "https://github.com/foreign/project.git")
    result = cm._local_detail(ck, str(minor.work), "v0.5", SESSION)
    assert not result["findings"] and result["exit"] == 1
    assert record_path.read_bytes() == before


def test_detail_windows_short_alias_resolves_current_controller(minor) -> None:
    if os.name != "nt":
        pytest.skip("Windows short-name alias")
    import ctypes

    approvals = minor.approvals()
    minor.paste(SESSION, "--approvals", str(approvals))
    assert minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals)).returncode == 0
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetShortPathNameW(str(minor.work), buffer, len(buffer))
    if not size or size >= len(buffer) or buffer.value.casefold() == str(minor.work).casefold():
        pytest.skip("filesystem provides no distinct short-name alias")
    before = minor.record_path().read_bytes()
    result = minor.run("check-minor", "v0.5", "--repo", buffer.value, "--detail", "--json")
    data = json.loads(result.stdout.splitlines()[1])["detail"]
    assert any(item["item"] == "controller" and item["status"] == "current" for item in data["findings"]), result.stdout + result.stderr
    assert minor.record_path().read_bytes() == before

from .test_check_plan_completion import (  # noqa: F401  (autouse fixture re-exported)
    TRANSPORT_OVERRIDE_ENV,
    _git,
    _isolated_git_config,
)

from .member_declarations import DECLARED_CHECKER, install as install_member_declarations

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "scripts"
# A subprocess never sees a monkeypatch, so every checker run in these fixtures goes through the
# test-only wrapper that applies the same fixture member declarations as the in-process table.
CHECKER = DECLARED_CHECKER
sys.path.insert(0, str(REPO_ROOT / "tests" / "fixtures" / "gh_stub"))
from launcher import gh_stub_dir

# A real executable `gh` stand-in: the resolver never runs a Windows .cmd or .bat.
GH_STUB = gh_stub_dir()
sys.path.insert(0, str(SCRIPTS))
import check_plan_completion as ck  # noqa: E402
import completion_minor as cm  # noqa: E402
import repo_host  # noqa: E402
import run_plan  # noqa: E402
from launcher import make_stub  # noqa: E402  (tests/fixtures/gh_stub, on sys.path via the import above)

# The product resolver, kept before any test pins it to a stand-in.
REAL_GIT_SSH = repo_host.git_ssh

SESSION = "minor-session"
PUSH_URL = "https://github.com/acme/demo.git"
MINOR_DIR = "docs/releases/v0/v0.5/plans"


def _plan_text(version: str, slug: str, status: str) -> str:
    return (
        f"# Plan -- {slug}\n\n**Version**: {version}\n**Slug**: {slug}\n**Status**: {status}\n\n"
        f"## Phase 1: Build\n\n- [ ] T001 Build part src/{slug}.txt\n"
    )


def _digest(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()


@pytest.fixture(autouse=True)
def _no_transport_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (*TRANSPORT_OVERRIDE_ENV, "GH_HOST", "NEXUS_RUNNER_LAUNCH"):
        monkeypatch.delenv(name, raising=False)


MINOR_LEDGER = """# Known Gaps - v0.5

**Project**: demo
**Status**: in-progress
**Last updated**: 2026-09-01

## v0.5.2

### Summary

| Category | Open | Resolved |
|---|---|---|
| Warnings (WN) | 1 | 0 |

### Open Items

#### WN-3: The probe flakes on a cold cache

- **Reason**: vendor API missing

### Resolved

| ID | Title | Resolved in | Notes |
|---|---|---|---|
"""


class Minor:
    """A repository whose v0.5 minor holds v0.5.2 and v0.5.10, both queued."""

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch, git_seed: Path | None = None) -> None:
        self.tmp = tmp
        install_member_declarations(monkeypatch)
        self.work = tmp / "work"
        self.remote = tmp / "remote.git"
        self.runs = tmp / "runs"
        self.state_file = tmp / "gh-state.json"
        self.state: dict = {"releases": {}, "pr_state": "OPEN", "checks": []}
        self.save_state()
        # In-process calls (load_minor, project, evaluate) read the same environment.
        monkeypatch.setenv("NEXUS_HUB_RUNS_DIR", str(self.runs))
        monkeypatch.setenv("PATH", str(GH_STUB) + os.pathsep + os.environ.get("PATH", ""))
        monkeypatch.setenv("GH_STUB_STATE", str(self.state_file))
        monkeypatch.setenv("GH_STUB_PYTHON", sys.executable)
        self.env = dict(os.environ)
        if git_seed is None:
            _git(tmp, "init", "--bare", "-q", "-b", "main", str(self.remote))
            self.work.mkdir()
            _git(self.work, "init", "-q", "-b", "main")
            _git(self.work, "config", "user.email", "t@example.invalid")
            _git(self.work, "config", "user.name", "Test")
            _git(self.work, "remote", "add", "origin", str(self.remote))
            _git(self.work, "remote", "set-url", "--push", "origin", PUSH_URL)
            self.plan("v0.5.2", "alpha")
            self.plan("v0.5.10", "omega")
            self.commit("start")
            _git(self.work, "branch", "develop")
            self.publish("main", "develop")
        else:
            shutil.copytree(git_seed / "work", self.work)
            shutil.copytree(git_seed / "remote.git", self.remote)
            _git(self.work, "remote", "set-url", "origin", str(self.remote))
            _git(self.work, "fetch", "-q", "origin")

    # ---------------------------------------------------------------- repository

    def save_state(self) -> None:
        self.state_file.write_text(json.dumps(self.state), encoding="utf-8")

    def plan(self, version: str, slug: str, status: str = "queued", folder: str = MINOR_DIR) -> str:
        rel = f"{folder}/{version}-{slug}.md"
        path = self.work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_plan_text(version, slug, status), encoding="utf-8")
        return rel

    def commit(self, message: str) -> None:
        _git(self.work, "add", "-A")
        _git(self.work, "commit", "-q", "--allow-empty", "-m", message)

    def publish(self, *refs: str) -> None:
        _git(self.work, "push", "-q", str(self.remote), *refs)
        _git(self.work, "fetch", "-q", "origin")

    def ship(self, version: str) -> None:
        _git(self.work, "tag", version)
        self.publish(version)
        self.state["releases"][version] = False
        self.save_state()

    # ---------------------------------------------------------------- checker

    def run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(CHECKER), *args],
            cwd=self.work, env=self.env, capture_output=True, text=True, check=False,
        )

    def capture(self, session: str, *texts: str, at: float | None = None) -> None:
        prompts = self.runs / "prompts"
        prompts.mkdir(parents=True, exist_ok=True)
        path = prompts / f"{hashlib.sha256(session.encode()).hexdigest()}.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            for text in texts:
                d = _digest(text)
                handle.write(json.dumps({"session": session, "prompt": d, "digests": [d], "at": time.time() if at is None else at}) + "\n")

    def approvals(self, *extra: dict) -> Path:
        spec = {
            "repo": "acme/demo",
            "target_branch": "develop",
            "classes": [
                {"class": "push-merge"},
                {"class": "release"},
                {"class": "cleanup-merged"},
                {"class": "gap-migration", "bound": ["v0.5#WN-3"]},
                {"class": "archive-minor"},
                {"class": "minor-close-pr", "bound": 3},
                *extra,
            ],
        }
        path = self.tmp / "minor-approvals.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        return path

    def render(self, session: str, *args: str) -> subprocess.CompletedProcess:
        return self.run("record", "render", "--minor", "v0.5", "--session", session, *args, *([] if {"--question", "--page", "--json"} & set(args) else ["--code-line"]))

    def paste(self, session: str, *args: str) -> str:
        """The user's session holds the /implement request, then the exact rendered line."""
        # Synthetic prior history must precede rendering despite host clock changes.
        self.capture(session, "/implement v0.5", at=0.0)
        rendered = self.render(session, *args)
        assert rendered.returncode == 0, rendered.stdout + rendered.stderr
        line = rendered.stdout.splitlines()[0]
        self.capture(session, line)
        return line

    def create(self) -> subprocess.CompletedProcess:
        approvals = str(self.approvals())
        self.paste(SESSION, "--approvals", approvals)
        return self.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", approvals)

    def rctx(self) -> ck.RepoContext:
        return ck.RepoContext(self.work, ck.Budget(60))

    def record_path(self) -> Path:
        """Locate the fixed-origin fixture bytes, including deliberately tampered records."""
        return self.rctx().scoped_record_path("minor:v0.5")

    def record(self) -> dict:
        return json.loads(self.record_path().read_text(encoding="utf-8"))

    def write_record(self, record: dict, *, resign: bool) -> None:
        if resign:
            record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
        self.record_path().write_text(json.dumps(record), encoding="utf-8")

    def load(self, session: str | None = SESSION) -> cm.MinorState:
        return cm.load_minor(ck, self.rctx(), "v0.5", session)

    def members(self) -> tuple[list[str], list[str], int]:
        result = self.run("members", "v0.5")
        return result.stdout.splitlines(), result.stderr.splitlines(), result.returncode

    def lock(self, record_path: Path) -> Path:
        lock = record_path.with_name(record_path.stem + ".runner.lock")
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text("424242", encoding="ascii")
        return lock

    def plan_record_paths(self, rel: str) -> list[Path]:
        rctx = self.rctx()
        return ck.plan_record_paths(rctx.root, rctx.key_repo, rctx.remote_url, rel)


@pytest.fixture
def minor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, minor_git_seed: Path) -> Minor:
    return Minor(tmp_path, monkeypatch, minor_git_seed)


@pytest.fixture
def v415_authority_case(minor: Minor):
    """Fixture plan text and disposable signatures; never the live plan files or a live native record."""
    rel = "docs/releases/v4/v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md"
    text = ("# Plan - fixture\n\n**Version**: v4.15.2\n**Slug**: fixture\n**Status**: queued\n\n## Phase 1: Build\n\n"
            "- [ ] T001 [US1] Fixture task docs/releases/v4/v4.17/development/phase-1-evidence.md\n")
    target = minor.work / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    evidence = minor.work / "docs/releases/v4/v4.15/development/v4.15.2-phase1-evidence.md"
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text("# Baseline evidence, no in-run work\n", encoding="utf-8")
    _git(minor.work, "remote", "set-url", "--push", "origin", "https://github.com/bendourthe/Nexus-Hub.git")
    minor.commit("frozen disposable v415 source")
    ctx = minor.rctx()
    plan = cm.scan_plans(ctx.root, 4, 15)[0]
    member = {"version": plan.version, "plan_path": rel, "plan_sha256": ck.plan_hash_text(text),
              "source_branch": "feat/v4.15.2-native-fixture", "target_branch": "develop",
              "release_version": plan.version, "tag": plan.version, "approvals": {"classes": []}}
    record = {"schema": ck.SCHEMA_MINOR, "scope": "minor", "minor": "v4.15",
              "repo": "bendourthe/Nexus-Hub", "repo_root": str(ctx.root), "worktree": str(ctx.root),
              "session_id": SESSION, "nonce": "disposable-v415-authority", "members": [member],
              "start_head": _git(minor.work, "rev-parse", "HEAD"), "approvals": {
                  "classes": [{"class": "archive-minor"}], "target_branch": "develop"}}
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=True) or b"")
    assert cm._verified(ck, ctx, "v4.15", record)
    return minor, record, member, plan


def test_v415_task_authority_requires_complete_verified_parent_and_exact_current_identity(v415_authority_case):
    fx, record, member, plan = v415_authority_case
    authority = cm.v415_task_authority(ck, fx.rctx(), record, member, plan)
    assert authority is not None
    assert authority.original_sha256 == member["plan_sha256"] == ck.plan_hash_text(plan.text)
    assert authority.root == fx.work.resolve() and authority.plan_rel == plan.rel
    assert authority.plan_sha256 == ck.plan_hash_text(plan.text)
    projected = ck.project(record, member["version"])
    projected["v415_task_authority"] = True
    assert cm.v415_task_authority(ck, fx.rctx(), projected, member, plan) is None
    tampered = json.loads(json.dumps(record))
    tampered["members"][0]["tag"] = "v4.15.99"
    assert cm.v415_task_authority(ck, fx.rctx(), tampered, tampered["members"][0], plan) is None
    assert cm.v415_task_authority(ck, fx.rctx(), record, {**member, "tag": "v4.15.99"}, plan) is None
    assert cm.v415_task_authority(ck, fx.rctx(), record, member,
                                  cm.Plan(plan.rel, plan.version, plan.order, plan.status, plan.slug,
                                          plan.text + "\nForged caller text.\n")) is None
    duplicate = json.loads(json.dumps(record))
    duplicate["members"].append(dict(member))
    duplicate["approvals_hmac"] = ck._sign(duplicate, ck._secret(create=False) or b"")
    assert cm.v415_task_authority(ck, fx.rctx(), duplicate, member, plan) is None
    wrong_repo = {**record, "repo": "acme/demo"}
    wrong_repo["approvals_hmac"] = ck._sign(wrong_repo, ck._secret(create=False) or b"")
    assert cm.v415_task_authority(ck, fx.rctx(), wrong_repo, member, plan) is None
    (fx.work / plan.rel).write_text(plan.text + "\nChanged frozen source.\n", encoding="utf-8")
    assert cm.v415_task_authority(ck, fx.rctx(), record, member, plan) is None


@pytest.mark.parametrize("refreeze", [False, True], ids=["member-archive", "minor-refreeze"])
@pytest.mark.parametrize("implemented", [False, True], ids=["archive-only", "genuine-work"])
def test_v415_task_authority_recovers_only_verified_signed_original_archive(v415_authority_case, refreeze, implemented):
    fx, record, member, original = v415_authority_case
    old = original.rel
    dest = old.replace("docs/releases/", "docs/archives/")
    evidence = "docs/releases/v4/v4.15/development/v4.15.2-phase1-evidence.md"
    archived_evidence = evidence.replace("docs/releases/", "docs/archives/")
    if implemented:
        (fx.work / evidence).write_text("# Genuine in-run corrected task work\n", encoding="utf-8")
        fx.commit("actual corrected task implementation before archival")
    moved_evidence = fx.work / archived_evidence
    moved_evidence.parent.mkdir(parents=True, exist_ok=True)
    (fx.work / evidence).rename(moved_evidence)
    text = original.text.replace("docs/releases/v4/v4.15/", "docs/archives/v4/v4.15/").replace("- [ ] T001", "- [x] T001")
    target = fx.work / dest
    target.parent.mkdir(parents=True, exist_ok=True)
    (fx.work / old).unlink()
    target.write_text(text, encoding="utf-8")
    fx.commit("signed disposable archive transformation")
    archive_hash = ck.plan_hash_text(text)
    archive = {"from": old, "original_sha256": member["plan_sha256"], "plan_path": dest,
               "plan_sha256": archive_hash, "moved": [
                   [old, dest, _git(fx.work, "rev-parse", f"HEAD:{dest}")],
                   [evidence, archived_evidence, _git(fx.work, "rev-parse", f"HEAD:{archived_evidence}")]]}
    member["archived"] = archive
    if refreeze:
        member.update(plan_path=dest, plan_sha256=archive_hash)
        archive["close_commit"] = _git(fx.work, "rev-parse", "HEAD")
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    plan = cm.scan_plans(fx.work, 4, 15)[0]
    authority = cm.v415_task_authority(ck, fx.rctx(), record, member, plan)
    assert authority is not None and authority.original_sha256 == archive["original_sha256"]
    assert dict(cm.evaluate_member(ck, fx.rctx(), record, member, plan, []).lines)["task.T001"] == (
        "met" if implemented else "unmet")
    for key, value in (("from", old.replace("v4.15.2-", "missing-")),
                       ("original_sha256", "0" * 64)):
        saved = archive[key]
        archive[key] = value
        record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
        assert cm.v415_task_authority(ck, fx.rctx(), record, member, plan) is None
        archive[key] = saved
    # Identity remains authenticated, but a transformed archive cannot certify task work.
    archive["moved"][1][2] = "0" * 40
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    assert cm.v415_task_authority(ck, fx.rctx(), record, member, plan) is not None
    assert dict(cm.evaluate_member(ck, fx.rctx(), record, member, plan, []).lines)["task.T001"] == "cannot-verify"


@pytest.mark.parametrize("worker", [False, True], ids=["controller", "registered-worker"])
def test_v415_member_evaluation_passes_authority_separately_for_actual_tree(v415_authority_case, worker):
    fx, record, member, plan = v415_authority_case
    root = fx.work
    corrected = "docs/releases/v4/v4.15/development/v4.15.2-phase1-evidence.md"
    if worker:
        root = fx.tmp / "authority-worker"
        _git(fx.work, "worktree", "add", "-q", "-b", member["source_branch"], str(root), record["start_head"])
        member["implementation"] = {
            "base_head": record["start_head"], "worktree": str(root.resolve()), "branch": member["source_branch"],
            "depends_on": [], "read_paths": [], "write_paths": sorted([plan.rel, corrected]), "started": ck._now()}
        record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    target = root / corrected
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("# Actual disposable Phase 1 evidence\n", encoding="utf-8")
    (root / plan.rel).write_text(plan.text.replace("- [ ] T001", "- [x] T001"), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "real exact corrected task evidence")
    current = cm.scan_plans(fx.work, 4, 15)[0]
    authority = cm.v415_task_authority(ck, fx.rctx(), record, member, current)
    assert authority is not None and authority.root == root.resolve()
    result = cm.evaluate_member(ck, fx.rctx(), record, member, current, [])
    assert dict(result.lines)["task.T001"] == "met"
    forged = {**record, "approvals_hmac": "0" * 64}
    result = cm.evaluate_member(ck, fx.rctx(), forged, member, current, [])
    assert dict(result.lines)["task.T001"] == "unmet"
    # Exercise the public read-only boundary with fixture-only signed bytes.
    path = fx.rctx().scoped_record_path("minor:v4.15")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record), encoding="utf-8")
    before = path.read_bytes()
    public = subprocess.run([sys.executable, str(CHECKER), "check-member", "--minor", "v4.15",
                             "--member", member["version"], "--session", SESSION,
                             "--repo", str(fx.work), "--json"],
                            cwd=fx.work, env=fx.env, capture_output=True, text=True, timeout=40, check=False)
    assert public.returncode == ck.EXIT_INCOMPLETE, public.stdout + public.stderr
    assert json.loads(public.stdout.splitlines()[-1])["predicates"]["task.T001"] == "met"
    assert path.read_bytes() == before


# --------------------------------------------------------------------------- argument parsing


@pytest.mark.parametrize("token", ["v0.5.x", "v0", "0.5", "v0.5.1", "vX.Y"])
def test_malformed_minor_token_prints_usage_and_starts_nothing(minor: Minor, token: str) -> None:
    result = minor.run("members", token)
    assert result.returncode == ck.EXIT_MALFORMED
    assert "not a minor scope token" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize(
    "args",
    [
        ("record", "render", "--code-line", "--session", SESSION),
        ("record", "render", "--code-line", "docs/x.md", "--minor", "v0.5", "--session", SESSION),
    ],
)
def test_record_needs_exactly_one_of_plan_and_minor(minor: Minor, args: tuple[str, ...]) -> None:
    result = minor.run(*args)
    assert result.returncode == ck.EXIT_MALFORMED
    assert "name one plan, or one minor" in result.stderr


def test_command_documents_the_minor_token_and_keeps_per_plan_modes() -> None:
    text = (REPO_ROOT / "catalog" / "commands" / "implement.md").read_text(encoding="utf-8")
    assert "`/implement vX.Y`" in text
    assert "A `vX.Y.Z` token still names one plan" in text
    assert "`phase <N>`, `next`, `phase-by-phase`) prints usage and starts nothing" in text
    runbook = (
        REPO_ROOT / "catalog/skills/workflow/implement-phase/references/implement-phase-runbook.md"
    ).read_text(encoding="utf-8")
    assert "matches `v\\d+\\.\\d+` exactly -> minor scope" in runbook


# --------------------------------------------------------------------------- membership


def test_members_follow_real_state_in_integer_order(minor: Minor) -> None:
    """The Phase 2 verification scenario: shipped, owned, next-minor, and two-digit patch."""
    minor.plan("v0.5.1", "shipped-early")  # Status still queued: the tag and Release decide
    owned = minor.plan("v0.5.3", "busy")
    minor.plan("v0.5.0", "done", status="complete")
    minor.plan("v0.6.1", "next-minor", folder="docs/releases/v0/v0.6/plans")
    minor.commit("more plans")
    minor.ship("v0.5.1")
    minor.lock(minor.plan_record_paths(owned)[0])  # another session's live runner
    out, err, rc = minor.members()
    assert rc == 0, err
    assert out == [f"{MINOR_DIR}/v0.5.2-alpha.md", f"{MINOR_DIR}/v0.5.10-omega.md"]
    assert "v0.5.1 shipped" in err
    assert "v0.5.3 owned-by-another-run" in err
    assert "v0.5.0 status-complete" in err
    assert not any("v0.6" in line for line in out + err)


def test_a_tag_without_a_published_release_is_still_a_member(minor: Minor) -> None:
    minor.ship("v0.5.2")
    minor.state["releases"]["v0.5.2"] = True  # a draft is not published
    minor.save_state()
    out, _err, rc = minor.members()
    assert rc == 0
    assert out[0].endswith("v0.5.2-alpha.md")


def test_an_unreachable_host_keeps_a_tagged_plan_out_and_blocks_the_round(minor: Minor) -> None:
    minor.ship("v0.5.2")
    minor.state["fail"] = True
    minor.save_state()
    out, err, _rc = minor.members()
    assert "v0.5.2 cannot-verify-shipped" in err
    assert not any(line.endswith("v0.5.2-alpha.md") for line in out)
    rendered = minor.render(SESSION, "--approvals", str(minor.approvals()))
    assert rendered.returncode == ck.EXIT_BLOCKED
    assert rendered.stdout.splitlines()[0] == "BLOCKED: platform-unavailable (v0.5.2)"


def test_an_unmerged_feature_branch_owns_its_plan_and_a_merged_one_does_not(minor: Minor) -> None:
    _git(minor.work, "branch", "feat/v0.5.10-merged", "develop")
    _git(minor.work, "checkout", "-q", "-b", "feat/v0.5.2-elsewhere")
    (minor.work / "wip.txt").write_text("wip\n", encoding="utf-8")
    minor.commit("work in another session")
    _git(minor.work, "checkout", "-q", "main")
    out, err, rc = minor.members()
    assert rc == 0
    assert out == [f"{MINOR_DIR}/v0.5.10-omega.md"]
    assert "v0.5.2 owned-by-another-run" in err


def test_a_remote_only_feature_branch_owns_its_plan(minor: Minor) -> None:
    _git(minor.work, "checkout", "-q", "-b", "feat/v0.5.10-remote")
    (minor.work / "wip.txt").write_text("wip\n", encoding="utf-8")
    minor.commit("pushed elsewhere")
    minor.publish("feat/v0.5.10-remote")
    _git(minor.work, "checkout", "-q", "main")
    _git(minor.work, "branch", "-q", "-D", "feat/v0.5.10-remote")
    out, err, _rc = minor.members()
    assert out == [f"{MINOR_DIR}/v0.5.2-alpha.md"]
    assert "v0.5.10 owned-by-another-run" in err


def test_a_fresh_per_plan_record_owns_its_plan(minor: Minor) -> None:
    path = minor.plan_record_paths(f"{MINOR_DIR}/v0.5.2-alpha.md")[0]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": 1, "created": ck._now()}), encoding="utf-8")
    out, err, _rc = minor.members()
    assert "v0.5.2 owned-by-another-run" in err
    assert out == [f"{MINOR_DIR}/v0.5.10-omega.md"]


def test_archived_and_legacy_layouts_are_searched(minor: Minor) -> None:
    minor.plan("v0.5.4", "archived", folder="docs/archives/v0/v0.5/plans")
    minor.plan("v0.5.5", "legacy", folder="docs/v0/v0.5/plans")
    out, _err, rc = minor.members()
    assert rc == 0
    assert [Path(p).name for p in out] == [
        "v0.5.2-alpha.md", "v0.5.4-archived.md", "v0.5.5-legacy.md", "v0.5.10-omega.md",
    ]


def test_a_duplicate_version_is_malformed(minor: Minor) -> None:
    minor.plan("v0.5.2", "again", folder="docs/archives/v0/v0.5/plans")
    result = minor.run("members", "v0.5")
    assert result.returncode == cm.EXIT_MINOR_MALFORMED
    assert result.stdout.strip() == "MALFORMED: duplicate version v0.5.2"


def test_an_empty_minor_starts_nothing(minor: Minor) -> None:
    minor.ship("v0.5.2")
    minor.ship("v0.5.10")
    out, _err, rc = minor.members()
    assert rc == cm.EXIT_EMPTY
    assert out == ["No queued plans in v0.5"]
    rendered = minor.render(SESSION, "--approvals", str(minor.approvals()))
    assert rendered.returncode == cm.EXIT_EMPTY
    assert rendered.stdout.strip() == "No queued plans in v0.5"


# --------------------------------------------------------------------------- schema-2 record


def test_a_frozen_security_gap_must_be_named_before_the_page_renders(minor: Minor) -> None:
    """BG-2: the page refuses a frozen high-severity gap that is not also named, and a
    frozen id whose ledger entry is not open, so the user always sees a sensitive gap on
    its own line before approving."""
    gaps = minor.work / MINOR_DIR.rsplit("/", 1)[0] / "known-gaps.md"
    gaps.write_text(MINOR_LEDGER.replace("- **Reason**", "- **Severity**: high\n- **Reason**"), encoding="utf-8")
    minor.commit("WN-3 is high severity")
    minor.capture(SESSION, "/implement v0.5")
    refused = minor.render(SESSION, "--approvals", str(minor.approvals()))
    assert refused.returncode == 2
    assert "v0.5#WN-3, a security or high-severity gap; list it in named too" in refused.stderr
    named = minor.approvals()
    spec = json.loads(named.read_text(encoding="utf-8"))
    for entry in spec["classes"]:
        if entry["class"] == "gap-migration":
            entry["named"] = ["v0.5#WN-3"]
    named.write_text(json.dumps(spec), encoding="utf-8")
    assert minor.render(SESSION, "--approvals", str(named)).returncode == 0
    missing = minor.approvals({"class": "noop"})
    spec = json.loads(missing.read_text(encoding="utf-8"))
    for entry in spec["classes"]:
        if entry["class"] == "gap-migration":
            entry["bound"] = ["v0.5#WN-3"]
    spec["classes"] = [c for c in spec["classes"] if c["class"] != "noop"]
    missing.write_text(json.dumps(spec), encoding="utf-8")
    gaps.write_text(MINOR_LEDGER.replace("cold cache", "cold cache - RESOLVED"), encoding="utf-8")
    minor.commit("WN-3 resolved")
    refused = minor.render(SESSION, "--approvals", str(missing))
    assert refused.returncode == 2 and "v0.5#WN-3, which is not an open gap" in refused.stderr


def test_schema2_round_trip_records_every_member(minor: Minor) -> None:
    created = minor.create()
    assert created.returncode == 0, created.stdout + created.stderr
    record = minor.record()
    assert created.stdout.strip() == f"RECORDED minor v0.5 nonce={record['nonce']}"
    assert (record["schema"], record["scope"], record["minor"]) == (2, "minor", "v0.5")
    assert [m["version"] for m in record["members"]] == ["v0.5.2", "v0.5.10"]
    member = record["members"][0]
    assert member["source_branch"] == "feat/v0.5.2-alpha"
    assert {c["class"] for c in member["approvals"]["classes"]} == {"push-merge", "release"}
    assert next(c for c in member["approvals"]["classes"] if c["class"] == "release")["bound"] == "v0.5.2"
    minor_classes = {c["class"]: c for c in record["approvals"]["classes"]}
    assert set(minor_classes) == {"cleanup-merged", "gap-migration", "archive-minor", "minor-close-pr"}
    assert minor_classes["gap-migration"]["bound"] == ["v0.5#WN-3"]
    expected = hashlib.sha256(
        "\n".join((str(minor.work.resolve()), "acme/demo", "minor:v0.5")).encode()
    ).hexdigest()
    assert minor.record_path().name == f"{expected}.json"
    state = minor.load()
    assert state.forced is None and state.record is not None
    where = minor.run("record", "path", "--minor", "v0.5")
    assert where.returncode == 0 and Path(where.stdout.strip()) == minor.record_path()


@pytest.mark.parametrize("field", ["scope", "minor", "member", "schema"])
def test_removing_scope_minor_or_a_member_is_tampering(minor: Minor, field: str) -> None:
    assert minor.create().returncode == 0
    record = minor.record()
    if field == "member":
        record["members"].pop()
    elif field == "schema":
        record["schema"] = 1  # relabelled as a per-plan record
    else:
        record.pop(field)
    minor.write_record(record, resign=False)
    assert minor.load().forced == ck.TAMPERED


def test_editing_a_member_plan_is_tampering_but_its_status_line_is_not(minor: Minor) -> None:
    assert minor.create().returncode == 0
    plan = minor.work / MINOR_DIR / "v0.5.2-alpha.md"
    plan.write_text(plan.read_text(encoding="utf-8").replace("**Status**: queued", "**Status**: in-progress"), encoding="utf-8")
    assert minor.load().forced is None
    plan.write_text(plan.read_text(encoding="utf-8") + "\nAn unapproved extra phase.\n", encoding="utf-8")
    assert minor.load().forced == ck.TAMPERED


def test_an_archived_member_still_resolves_by_version(minor: Minor) -> None:
    assert minor.create().returncode == 0
    source = minor.work / MINOR_DIR / "v0.5.2-alpha.md"
    target = minor.work / "docs/archives/v0/v0.5/plans/v0.5.2-alpha.md"
    target.parent.mkdir(parents=True)
    source.rename(target)
    assert minor.load().forced is None


def test_a_member_owned_by_another_run_later_blocks_the_minor(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _git(minor.work, "checkout", "-q", "-b", "feat/v0.5.10-intruder")
    (minor.work / "x.txt").write_text("x\n", encoding="utf-8")
    minor.commit("another run")
    _git(minor.work, "checkout", "-q", "main")
    assert minor.load().forced == ("BLOCKED: owned-by-another-run (v0.5.10)", ck.EXIT_BLOCKED)


def test_the_members_own_source_branches_do_not_block_the_run(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _git(minor.work, "checkout", "-q", "-b", "feat/v0.5.2-alpha")
    (minor.work / "a.txt").write_text("a\n", encoding="utf-8")
    minor.commit("this run's own work")
    _git(minor.work, "checkout", "-q", "main")
    assert minor.load().forced is None
    out, _err, _rc = minor.members()
    assert out[0].endswith("v0.5.2-alpha.md")


def test_a_per_plan_record_for_a_member_is_refused_and_retired_on_request(minor: Minor) -> None:
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=5)).isoformat(timespec="seconds")
    path = minor.plan_record_paths(rel)[1]  # a pre-v4.13.6 key, completed so not a live owner
    path.parent.mkdir(parents=True, exist_ok=True)
    # Age alone no longer ends a record's life ("Run record lifetime"): an unfinished
    # five-day-old record still owns its plan, so the minor leaves the plan out.
    path.write_text(json.dumps({"schema": 1, "created": old, "plan": rel}), encoding="utf-8")
    _out, err, _rc = minor.members()
    assert "v0.5.2 owned-by-another-run" in err
    path.write_text(json.dumps({"schema": 1, "created": old, "plan": rel,
                                "completed": {"at": old, "head": "-"}}), encoding="utf-8")
    refused = minor.render(SESSION, "--approvals", str(minor.approvals()))
    assert refused.returncode == ck.EXIT_BLOCKED
    assert refused.stdout.splitlines() == [
        "BLOCKED: approval-not-covered (per-plan record exists for v0.5.2)",
        f"retire it with: check_plan_completion.py record retire {rel}",
    ]
    retired = minor.run("record", "retire", rel)
    assert retired.returncode == 0 and retired.stdout.strip() == f"RETIRED {rel}"
    assert not path.exists() and list((minor.runs / "retired").glob("*.json"))
    assert minor.create().returncode == 0


def test_a_live_minor_runner_lock_refuses_a_concurrent_run(minor: Minor) -> None:
    assert minor.create().returncode == 0
    path = minor.record_path()
    with run_plan.Lock(path):
        with pytest.raises(run_plan.RunnerError):
            run_plan.Lock(path).__enter__()
        second = minor.render("other-session", "--approvals", str(minor.approvals()))
        assert second.returncode == ck.EXIT_BLOCKED
        assert second.stdout.strip() == "BLOCKED: owned-by-another-run (v0.5)"


def test_a_minor_only_class_is_refused_in_a_per_plan_approval(minor: Minor) -> None:
    spec = minor.tmp / "plan-approvals.json"
    # `archive-minor` and `minor-close-pr` are also a last plan's (completion contract,
    # "Single-plan carry and archive"); `gap-migration` stays a minor run's alone.
    spec.write_text(json.dumps({"classes": [{"class": "gap-migration", "bound": ["v0.5#WN-3"]}]}), encoding="utf-8")
    result = minor.run("record", "render", "--code-line", f"{MINOR_DIR}/v0.5.2-alpha.md", "--session", SESSION, "--approvals", str(spec))
    assert result.returncode == ck.EXIT_MALFORMED
    assert "belongs to a minor run" in result.stderr


def test_defer_gaps_is_refused_in_a_minor_run(minor: Minor) -> None:
    approvals = minor.approvals({"class": "defer-gaps", "bound": ["WN"]})
    result = minor.render(SESSION, "--approvals", str(approvals))
    assert result.returncode == ck.EXIT_MALFORMED
    assert "a gap is fixed or migrated" in result.stderr


# --------------------------------------------------------------------------- validity and resume


@pytest.mark.parametrize("days", [13, 15, 90])
def test_a_minor_record_never_expires(minor: Minor, days: int) -> None:
    """An approval holds until MINOR COMPLETE stamps it, however long the run takes."""
    assert minor.create().returncode == 0
    record = minor.record()
    record["created"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).isoformat(timespec="seconds")
    minor.write_record(record, resign=True)
    state = minor.load()
    assert state.record is not None and not state.notices


def test_a_new_session_needs_the_resume_paste_then_rebinds(minor: Minor) -> None:
    assert minor.create().returncode == 0
    later = minor.load("session-two")
    assert later.record is None and later.other_session is not None
    assert "paste its resume line here" in later.notices[0]
    unpasted = minor.run("record", "resume", "--minor", "v0.5", "--session", "session-two")
    assert unpasted.returncode == ck.EXIT_BLOCKED  # no round rendered yet
    line = minor.paste("session-two", "--action", "resume")
    assert line.startswith("Resume /implement v0.5 (approval ")
    resumed = minor.run("record", "resume", "--minor", "v0.5", "--session", "session-two")
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert resumed.stdout.strip() == "RESUMED minor v0.5 session bound"
    state = minor.load("session-two")
    assert state.forced is None and state.record["session_id"] == "session-two"
    assert minor.load(SESSION).record is None


def test_a_resume_line_pasted_in_another_session_is_refused(minor: Minor) -> None:
    assert minor.create().returncode == 0
    minor.capture("session-two", "/implement v0.5")
    rendered = minor.render("session-two", "--action", "resume")
    minor.capture("session-three", "/implement v0.5", rendered.stdout.splitlines()[0])
    stolen = minor.run("record", "resume", "--minor", "v0.5", "--session", "session-three")
    assert stolen.returncode == ck.EXIT_BLOCKED
    assert "reason: session-mismatch" in stolen.stdout


def test_a_pause_stops_the_minor_until_resumed(minor: Minor) -> None:
    assert minor.create().returncode == 0
    minor.paste(SESSION, "--action", "pause")
    paused = minor.run("record", "pause", "--minor", "v0.5", "--session", SESSION)
    assert paused.returncode == 0 and paused.stdout.strip() == "PAUSED minor v0.5"
    assert minor.load().forced == ("PAUSED", ck.EXIT_PAUSED)
    minor.paste(SESSION, "--action", "resume")
    assert minor.run("record", "resume", "--minor", "v0.5", "--session", SESSION).returncode == 0
    assert minor.load().forced is None


# --------------------------------------------------------------------------- minor blocker answers


def _answer_blocker(minor: Minor, member: str | None = None) -> None:
    args = ['record', 'block', '--minor', 'v0.5', '--session', SESSION,
            '--category', 'user-edit-guard', '--evidence', 'Guarded file accepted by its owner']
    if member is not None:
        args += ['--member', member]
    result = minor.run(*args)
    assert result.returncode == ck.EXIT_BLOCKED, result.stdout + result.stderr


@pytest.mark.parametrize('member', [None, 'v0.5.2', 'v0.5.10'])
def test_minor_answer_closes_only_the_selected_blocker_without_widening_approvals(minor: Minor, member: str | None) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor, member)
    other = minor.run('record', 'block', '--minor', 'v0.5', '--category', 'no-progress', '--evidence', 'Unrelated blocker')
    assert other.returncode == ck.EXIT_BLOCKED
    before = minor.record()
    qualification = () if member is None else ('--member', member)
    line = minor.paste(SESSION, '--action', 'answer', '--blocker', '0', *qualification)
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0', *qualification)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith('ANSWERED blocker 0 minor v0.5')
    after = minor.record()
    assert after['blockers'][0]['open'] is False
    assert after['blockers'][0]['answered']
    assert after['blockers'][0]['answer_text'] == line
    assert after['blockers'][1] == before['blockers'][1]
    for key in ('members', 'approvals', 'approvals_hmac', 'nonce', 'session_id', 'pause', 'completed'):
        assert after[key] == before[key], key
    assert minor.load().forced == ('BLOCKED: no-progress', ck.EXIT_BLOCKED)


def test_minor_answer_releases_the_last_blocker_but_does_not_complete_unfinished_work(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor, 'v0.5.2')
    minor.paste(SESSION, '--action', 'answer', '--blocker', '0')
    answered = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0')
    assert answered.returncode == 0, answered.stdout + answered.stderr
    assert minor.load().forced is None
    checked = minor.run('check-minor', 'v0.5', '--session', SESSION)
    assert checked.returncode == ck.EXIT_INCOMPLETE, checked.stdout + checked.stderr
    assert checked.stdout.splitlines()[0].startswith('INCOMPLETE')
    assert minor.record()['completed'] is None


@pytest.mark.parametrize('index', ['-1', '1'])
def test_minor_answer_rejects_an_invalid_blocker_index_without_mutation(minor: Minor, index: str) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor)
    before = minor.record_path().read_bytes()
    rendered = minor.render(SESSION, '--action', 'answer', '--blocker', index)
    answered = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', index)
    for result in (rendered, answered):
        assert result.returncode == ck.EXIT_MALFORMED
        assert 'no open blocker at that index' in result.stderr
    assert minor.record_path().read_bytes() == before


def test_minor_answer_rejects_a_closed_blocker_without_mutation(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor)
    record = minor.record()
    record['blockers'][0]['open'] = False
    minor.write_record(record, resign=False)
    before = minor.record_path().read_bytes()
    result = minor.render(SESSION, '--action', 'answer', '--blocker', '0')
    assert result.returncode == ck.EXIT_MALFORMED
    assert 'no open blocker at that index' in result.stderr
    assert minor.record_path().read_bytes() == before


@pytest.mark.parametrize('member', ['v0.5.10', 'v0.5.99', 'v0.6.2'])
def test_minor_answer_rejects_a_wrong_member_without_mutation(minor: Minor, member: str) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor, 'v0.5.2')
    before = minor.record_path().read_bytes()
    rendered = minor.render(SESSION, '--action', 'answer', '--blocker', '0', '--member', member)
    answered = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION,
                         '--blocker', '0', '--member', member)
    for result in (rendered, answered):
        assert result.returncode == ck.EXIT_MALFORMED
        assert "--member does not match this blocker's member" in result.stderr
    assert minor.record_path().read_bytes() == before


def test_minor_answer_rejects_a_blocker_naming_an_unknown_member(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor, 'v0.5.2')
    record = minor.record()
    record['blockers'][0]['version'] = 'v9.9.9'
    minor.write_record(record, resign=False)
    before = minor.record_path().read_bytes()
    result = minor.render(SESSION, '--action', 'answer', '--blocker', '0')
    assert result.returncode == ck.EXIT_MALFORMED
    assert 'blocker names a member outside this minor' in result.stderr
    assert minor.record_path().read_bytes() == before


@pytest.mark.parametrize('origin', ['unrendered', 'unpasted', 'quoted', 'larger-prompt', 'runner'])
def test_minor_answer_keeps_exact_user_origin_required(minor: Minor, origin: str) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor)
    before = minor.record_path().read_bytes()
    if origin != 'unrendered':
        rendered = minor.render(SESSION, '--action', 'answer', '--blocker', '0')
        assert rendered.returncode == 0, rendered.stdout + rendered.stderr
        line = rendered.stdout.splitlines()[0]
        if origin == 'quoted':
            minor.capture(SESSION, '"' + line + '"')
        elif origin == 'larger-prompt':
            minor.capture(SESSION, 'Please continue.\n' + line)
        elif origin == 'runner':
            minor.capture(SESSION, line)
            minor.env['NEXUS_RUNNER_LAUNCH'] = '1'
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0')
    assert result.returncode == ck.EXIT_BLOCKED
    reason = 'not-rendered' if origin == 'unrendered' else 'runner-launched' if origin == 'runner' else 'approval-not-captured'
    assert 'reason: ' + reason in result.stdout
    assert minor.record_path().read_bytes() == before


def test_minor_answer_refuses_an_exact_paste_from_another_session(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor)
    before = minor.record_path().read_bytes()
    rendered = minor.render('auto', '--action', 'answer', '--blocker', '0')
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    minor.capture('session-two', '/implement v0.5', rendered.stdout.splitlines()[0])
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', 'auto', '--blocker', '0')
    assert result.returncode == ck.EXIT_BLOCKED
    assert 'reason: session-mismatch' in result.stdout
    assert minor.record_path().read_bytes() == before


@pytest.mark.parametrize(('field', 'changed'), [('category', 'no-progress'), ('version', 'v0.5.10')])
def test_minor_answer_binds_the_category_and_actual_member(minor: Minor, field: str, changed: str) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor, 'v0.5.2')
    minor.paste(SESSION, '--action', 'answer', '--blocker', '0')
    record = minor.record()
    record['blockers'][0][field] = changed
    minor.write_record(record, resign=False)
    before = minor.record_path().read_bytes()
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0')
    assert result.returncode == ck.EXIT_BLOCKED
    assert 'reason: page-changed' in result.stdout
    assert minor.record_path().read_bytes() == before


def test_minor_answer_refuses_a_claimed_text_that_is_not_the_captured_line(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor)
    minor.paste(SESSION, '--action', 'answer', '--blocker', '0')
    before = minor.record_path().read_bytes()
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION,
                       '--blocker', '0', '--text', 'All approved')
    assert result.returncode == ck.EXIT_BLOCKED
    assert 'reason: approval-not-captured' in result.stdout
    assert minor.record_path().read_bytes() == before


def test_minor_answer_never_releases_a_tampered_signed_record(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor)
    minor.paste(SESSION, '--action', 'answer', '--blocker', '0')
    path = minor.record_path()
    record = minor.record()
    record['approvals']['classes'].append({'class': 'spend', 'bound': 999999})
    minor.write_record(record, resign=False)
    before = path.read_bytes()
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0')
    assert result.returncode == ck.EXIT_BLOCKED
    assert result.stdout.splitlines()[0] == 'BLOCKED: record-tampered'
    assert path.read_bytes() == before


@pytest.mark.parametrize('blockers', [
    {'0': {'open': True}},
    [None],
    [{'open': True, 'category': 'user-edit-guard', 'version': []}],
    [{'open': True, 'category': 'user-edit-guard', 'version': {}}],
    'bad',
])
def test_minor_answer_malformed_unsigned_blocker_data_is_a_usage_error(blockers: object) -> None:
    record = {'nonce': 'f' * 32, 'members': [{'version': 'v0.5.2'}], 'blockers': blockers}
    with pytest.raises(ck.Malformed):
        cm.answer_page(ck, 'v0.5', record, 0, None)


def test_minor_answer_auto_resolves_only_the_original_session(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor)
    before = minor.record()
    rendered = minor.render('auto', '--action', 'answer', '--blocker', '0')
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    minor.capture(SESSION, rendered.stdout.splitlines()[0])
    answered = minor.run('record', 'answer', '--minor', 'v0.5', '--session', 'auto', '--blocker', '0')
    assert answered.returncode == 0, answered.stdout + answered.stderr
    assert minor.record()['session_id'] == SESSION
    assert minor.record()['approvals_hmac'] == before['approvals_hmac']
    assert minor.load().forced is None


def test_minor_answer_refuses_replay_even_if_an_unsigned_blocker_is_reopened(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor)
    minor.paste(SESSION, '--action', 'answer', '--blocker', '0')
    answered = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0')
    assert answered.returncode == 0, answered.stdout + answered.stderr
    closed = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0')
    assert closed.returncode == ck.EXIT_MALFORMED
    assert 'no open blocker at that index' in closed.stderr
    record = minor.record()
    record['blockers'][0]['open'] = True
    minor.write_record(record, resign=False)
    before = minor.record_path().read_bytes()
    replayed = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0')
    assert replayed.returncode == ck.EXIT_BLOCKED
    assert 'reason: code-used' in replayed.stdout
    assert minor.record_path().read_bytes() == before


def test_minor_answer_binds_the_signed_record_nonce(minor: Minor) -> None:
    assert minor.create().returncode == 0
    _answer_blocker(minor)
    minor.paste(SESSION, '--action', 'answer', '--blocker', '0')
    record = minor.record()
    record['nonce'] = 'f' * 32
    minor.write_record(record, resign=True)
    before = minor.record_path().read_bytes()
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0')
    assert result.returncode == ck.EXIT_BLOCKED
    assert 'reason: page-changed' in result.stdout
    assert minor.record_path().read_bytes() == before


def test_minor_answer_can_clear_a_blocker_added_after_signed_completion(minor: Minor) -> None:
    assert minor.create().returncode == 0
    record = minor.record()
    record['completed'] = {'at': ck._now(), 'head': record['start_head']}
    minor.write_record(record, resign=True)
    _answer_blocker(minor)
    before = minor.record()
    minor.paste(SESSION, '--action', 'answer', '--blocker', '0')
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', SESSION, '--blocker', '0')
    assert result.returncode == 0, result.stdout + result.stderr
    after = minor.record()
    assert after['completed'] == before['completed']
    assert after['approvals'] == before['approvals']
    assert after['approvals_hmac'] == before['approvals_hmac']
    state = cm.load_minor(ck, minor.rctx(), 'v0.5', SESSION, accept_completed=True)
    assert state.record is not None and state.forced is None


def _completed_with_blocker(minor: Minor) -> None:
    assert minor.create().returncode == 0
    record = minor.record()
    record['completed'] = {'at': ck._now(), 'head': record['start_head']}
    minor.write_record(record, resign=True)
    _answer_blocker(minor)


def test_minor_answer_from_another_session_clears_a_completed_record_blocker(minor: Minor) -> None:
    """BG-15: a completed record's blocker stays answerable after its owning session is gone."""
    _completed_with_blocker(minor)
    before = minor.record()
    minor.paste('session-two', '--action', 'answer', '--blocker', '0')
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', 'session-two', '--blocker', '0')
    assert result.returncode == 0, result.stdout + result.stderr
    after = minor.record()
    assert after['blockers'][0]['open'] is False
    assert after['session_id'] == SESSION
    assert after['completed'] == before['completed']
    assert after['approvals'] == before['approvals']
    assert after['approvals_hmac'] == before['approvals_hmac']
    state = cm.load_minor(ck, minor.rctx(), 'v0.5', SESSION, accept_completed=True)
    assert state.record is not None and state.forced is None


def test_minor_answer_for_a_completed_record_still_needs_the_answering_sessions_own_paste(minor: Minor) -> None:
    """BG-15: a line captured in a session other than the one the page was rendered for is refused."""
    _completed_with_blocker(minor)
    rendered = minor.render('session-two', '--action', 'answer', '--blocker', '0')
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    minor.capture('session-three', '/implement v0.5', rendered.stdout.splitlines()[0])
    before = minor.record_path().read_bytes()
    result = minor.run('record', 'answer', '--minor', 'v0.5', '--session', 'session-three', '--blocker', '0')
    assert result.returncode == ck.EXIT_BLOCKED
    assert 'reason: session-mismatch' in result.stdout
    assert minor.record_path().read_bytes() == before


# --------------------------------------------------------------------------- schema-1 compatibility


def _schema1_record(minor: Minor, rel: str) -> dict:
    spec = minor.tmp / "plan-approvals.json"
    spec.write_text(
        json.dumps(
            {
                "repo": "acme/demo",
                "source_branch": "feat/v0.5.2-alpha",
                "target_branch": "develop",
                "classes": [{"class": "push-merge"}, {"class": "release", "bound": "v0.5.2"}],
            }
        ),
        encoding="utf-8",
    )
    minor.capture(SESSION, f"/implement {rel}", at=0.0)
    rendered = minor.run("record", "render", "--code-line", rel, "--session", SESSION, "--approvals", str(spec))
    assert rendered.returncode == 0, rendered.stderr
    minor.capture(SESSION, rendered.stdout.splitlines()[0])
    created = minor.run("record", "create", rel, "--session", SESSION, "--approvals", str(spec))
    assert created.returncode == 0, created.stdout + created.stderr
    path = next(p for p in minor.plan_record_paths(rel) if p.is_file())
    return json.loads(path.read_text(encoding="utf-8"))


def test_project_gives_the_same_verdicts_as_a_schema1_record(minor: Minor) -> None:
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    # One authority at a time: the schema-1 record is built, kept as data, and removed
    # before the minor record exists (each refuses while the other is live).
    schema1 = _schema1_record(minor, rel)
    for path in minor.plan_record_paths(rel):
        path.unlink(missing_ok=True)
    assert minor.create().returncode == 0
    minor_record = minor.record()
    ctx = ck.Context(str(minor.work / rel), ck.Budget(60))
    projected = ck.project(minor_record, "v0.5.2")
    assert ck.project(schema1, "v0.5.2") is schema1
    assert ck.project(minor_record, "v9.9.9") is None
    for key in ("repo", "source_branch", "target_branch", "tag", "cleanup", "push_remote_url"):
        assert projected["approvals"][key] == schema1["approvals"][key], key
    assert projected["start_head"] == schema1["start_head"]
    # A member's projection never carries the one-plan close predicates: the minor
    # close owns its gaps and its archive. Everything else is the same verdict.
    plan_close = {"gaps.carried", "archive.minor", "archive.empty-dirs"}
    member, member_deferred = ck.evaluate(ctx, projected)
    alone, alone_deferred = ck.evaluate(ctx, schema1)
    assert not plan_close & {pid for pid, _ in member}
    assert plan_close <= {pid for pid, _ in alone}
    assert member == [r for r in alone if r[0] not in plan_close] and member_deferred == alone_deferred


def test_a_new_per_plan_record_uses_the_plan_key_and_the_legacy_key_is_still_read(minor: Minor) -> None:
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    record = _schema1_record(minor, rel)
    new, legacy = minor.plan_record_paths(rel)
    assert new.is_file() and not legacy.is_file()
    expected = hashlib.sha256("\n".join((str(minor.work.resolve()), "acme/demo", "plan:" + rel)).encode()).hexdigest()
    assert new.name == f"{expected}.json"
    new.rename(legacy)
    ctx = ck.Context(str(minor.work / rel), ck.Budget(60))
    assert ctx.record_path() == legacy
    state = ck.load_record(ctx, SESSION)
    assert state.forced is None and state.record["nonce"] == record["nonce"]


def test_the_schema1_signature_payload_is_unchanged(minor: Minor) -> None:
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    record = _schema1_record(minor, rel)
    fields = ("approvals", "plan_sha256", "session_id", "repo", "deferrable_gap_types", "start_head", "nonce", "created")
    assert ck._hmac_payload(record) == {k: record.get(k) for k in fields}


def test_a_record_frozen_with_the_legacy_plan_hash_still_verifies(minor: Minor) -> None:
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    record = _schema1_record(minor, rel)
    text = (minor.work / rel).read_text(encoding="utf-8")
    record["plan_sha256"] = ck.legacy_plan_hash_text(text)
    record["approvals_hmac"] = ck._sign(record, ck._secret(create=False) or b"")
    path = next(p for p in minor.plan_record_paths(rel) if p.is_file())
    path.write_text(json.dumps(record), encoding="utf-8")
    ctx = ck.Context(str(minor.work / rel), ck.Budget(60))
    assert ck.load_record(ctx, SESSION).forced is None


def test_a_schema2_record_under_a_plan_key_is_tampering(minor: Minor) -> None:
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    assert minor.create().returncode == 0
    target = minor.plan_record_paths(rel)[0]
    target.write_text(minor.record_path().read_text(encoding="utf-8"), encoding="utf-8")
    ctx = ck.Context(str(minor.work / rel), ck.Budget(60))
    assert ck.load_record(ctx, SESSION).forced == ck.TAMPERED


# --------------------------------------------------------------------------- review findings 4-10, 12


def _write_off_key(minor: Minor, record: dict, name: str = "0" * 64) -> Path:
    """A record at a filename no key computes, as a remote change or a planted file leaves it."""
    path = minor.runs / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"repo_root": str(minor.rctx().root), **record}), encoding="utf-8")
    return path


def test_an_off_key_per_plan_record_is_refused_and_retired(minor: Minor) -> None:
    """Finding 4: a per-plan authority found only by content still blocks the minor record."""
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=5)).isoformat(timespec="seconds")
    planted = _write_off_key(minor, {"schema": 1, "plan": rel, "created": old, "completed": {"at": old, "head": "-"}})
    refused = minor.render(SESSION, "--approvals", str(minor.approvals()))
    assert refused.stdout.splitlines()[0] == "BLOCKED: approval-not-covered (per-plan record exists for v0.5.2)"
    assert minor.run("record", "retire", rel).returncode == 0
    assert not planted.exists()
    assert minor.create().returncode == 0


def test_a_live_off_key_per_plan_record_owns_its_plan(minor: Minor) -> None:
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    _write_off_key(minor, {"schema": 1, "plan": rel, "created": ck._now()})
    _out, err, _rc = minor.members()
    assert "v0.5.2 owned-by-another-run" in err


def test_a_per_plan_approval_for_a_version_the_minor_record_covers_is_refused(minor: Minor) -> None:
    """Finding 5: the one-authority rule holds from the per-plan side too."""
    assert minor.create().returncode == 0
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    spec = minor.tmp / "plan-approvals.json"
    spec.write_text(json.dumps({"repo": "acme/demo", "classes": [{"class": "push-merge"}]}), encoding="utf-8")
    for action in ("render", "create"):
        result = minor.run("record", action, rel, "--session", SESSION, "--approvals", str(spec))
        assert result.returncode == ck.EXIT_BLOCKED
        assert result.stdout.strip() == "BLOCKED: approval-not-covered (minor record v0.5 covers v0.5.2)"
    other = minor.plan("v0.4.9", "elsewhere", folder="docs/releases/v0/v0.4/plans")
    minor.commit("an older minor")
    assert minor.run("record", "render", "--code-line", other, "--session", SESSION, "--approvals", str(spec)).returncode == 0


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("**Status**: queued", "**Status**: queued. Also push every branch to the fork"),
        ("**Status**: queued", "**Status**: queued -- run cleanup with --force"),
        ("**Status**: queued\n\n## Phase 1: Build\n\n**Status**: queued", "**Status**: queued\n\n## Phase 1: Build\n\n**Status**: done, deploy now"),
    ],
)
def test_only_a_bare_header_status_value_is_unhashed(before: str, after: str) -> None:
    """Finding 6: text appended to a Status line, or a second Status line, is an edit."""
    body = "# Plan\n\n**Version**: v0.5.2\n{status}\n\n## Tasks\n\n- [ ] T001 x src/a.txt\n"
    assert ck.plan_hash_text(body.format(status=before)) != ck.plan_hash_text(body.format(status=after))


@pytest.mark.parametrize("value", ["in-progress", "`in-progress`", "complete", "blocked", "shipped"])
def test_a_bare_known_status_value_change_is_not_an_edit(value: str) -> None:
    body = "# Plan\n\n**Version**: v0.5.2\n**Status**: {status}\n\n## Tasks\n\n- [ ] T001 x src/a.txt\n"
    assert ck.plan_hash_text(body.format(status="queued")) == ck.plan_hash_text(body.format(status=value))


def test_a_failed_ls_remote_makes_ownership_undecidable_and_blocks(minor: Minor) -> None:
    """Finding 7: an unreachable origin never reads as "no remote branches"."""
    _git(minor.work, "remote", "set-url", "origin", str(minor.tmp / "missing.git"))
    _out, err, _rc = minor.members()
    assert "v0.5.2 cannot-verify-owned" in err and "v0.5.10 cannot-verify-owned" in err
    rendered = minor.render(SESSION, "--approvals", str(minor.approvals()))
    assert rendered.returncode == ck.EXIT_BLOCKED
    assert rendered.stdout.strip() == "BLOCKED: platform-unavailable (v0.5.2)"


def test_a_remote_tracking_feature_ref_owns_its_plan(minor: Minor) -> None:
    _git(minor.work, "checkout", "-q", "-b", "scratch")
    (minor.work / "wip.txt").write_text("wip\n", encoding="utf-8")
    minor.commit("fetched from another clone")
    sha = _git(minor.work, "rev-parse", "HEAD")
    _git(minor.work, "checkout", "-q", "main")
    _git(minor.work, "update-ref", "refs/remotes/origin/feat/v0.5.10-elsewhere", sha)
    out, err, _rc = minor.members()
    assert "v0.5.10 owned-by-another-run" in err
    assert out == [f"{MINOR_DIR}/v0.5.2-alpha.md"]


@pytest.mark.parametrize("token", ["v0.05", "v00.5", "v01.5"])
def test_a_minor_token_with_leading_zeros_is_refused(minor: Minor, token: str) -> None:
    """Finding 8: `v0.05` would compute a second key and dodge the lock."""
    result = minor.run("members", token)
    assert result.returncode == ck.EXIT_MALFORMED
    assert "not a minor scope token" in result.stderr


def test_a_plan_with_a_non_canonical_version_is_malformed(minor: Minor) -> None:
    minor.plan("v0.05.3", "padded")
    result = minor.run("members", "v0.5")
    assert result.returncode == cm.EXIT_MINOR_MALFORMED
    assert result.stdout.strip().startswith("MALFORMED: non-canonical version in ")


def test_another_authenticated_minor_record_listing_the_version_owns_it(minor: Minor) -> None:
    assert minor.create().returncode == 0
    record = minor.record()
    record["members"] = [member for member in record["members"] if member["version"] == "v0.5.2"]
    minor.write_record(record, resign=True)
    observer = minor.tmp / "observer"
    _git(minor.work, "worktree", "add", "-q", "-b", "observer", str(observer), "develop")
    result = minor.run("members", "v0.5", "--repo", str(observer))
    out, err = result.stdout.splitlines(), result.stderr.splitlines()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "v0.5.2 owned-by-another-run" in err
    assert out == [f"{MINOR_DIR}/v0.5.10-omega.md"]


def test_unsigned_off_key_minor_record_cannot_claim_ownership(minor: Minor) -> None:
    path = _write_off_key(
        minor,
        {"schema": 2, "scope": "minor", "minor": "v0.5", "created": ck._now(), "members": [{"version": "v0.5.2"}]},
        name="f" * 64,
    )
    before = path.read_bytes()
    result = minor.run("members", "v0.5")
    assert result.returncode == ck.EXIT_BLOCKED
    assert result.stdout.strip() == "BLOCKED: record-tampered"
    assert path.read_bytes() == before


def test_retiring_another_sessions_live_record_needs_the_users_paste(minor: Minor) -> None:
    """Finding 9: retiring removes that run's authority, pause, and blockers."""
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    _schema1_record(minor, rel)  # live, bound to SESSION
    refused = minor.run("record", "retire", rel, "--session", "session-two")
    assert refused.returncode == ck.EXIT_BLOCKED and "reason: not-rendered" in refused.stdout
    bare = minor.run("record", "retire", rel)
    assert bare.returncode == ck.EXIT_BLOCKED
    minor.capture("session-two", f"/implement {rel}", at=0.0)
    rendered = minor.run("record", "render", "--code-line", rel, "--session", "session-two", "--action", "retire")
    assert rendered.returncode == 0, rendered.stderr
    line = rendered.stdout.splitlines()[0]
    assert line.startswith("Retire /implement v0.5.2 (approval ")
    unpasted = minor.run("record", "retire", rel, "--session", "session-two")
    assert "reason: approval-not-captured" in unpasted.stdout
    minor.run("record", "render", "--code-line", rel, "--session", "session-two", "--action", "retire")
    rendered = minor.run("record", "render", "--code-line", rel, "--session", "session-two", "--action", "retire")
    minor.capture("session-two", rendered.stdout.splitlines()[0])
    retired = minor.run("record", "retire", rel, "--session", "session-two")
    assert retired.returncode == 0 and retired.stdout.strip() == f"RETIRED {rel}"


def test_the_owning_session_retires_its_own_live_record_directly(minor: Minor) -> None:
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    _schema1_record(minor, rel)
    retired = minor.run("record", "retire", rel, "--session", SESSION)
    assert retired.returncode == 0 and retired.stdout.strip() == f"RETIRED {rel}"


def test_a_second_session_cannot_overwrite_a_live_minor_record(minor: Minor) -> None:
    """Finding 10: a live record is resumed or completed, never replaced."""
    assert minor.create().returncode == 0
    path = minor.record_path()
    before = path.read_bytes()
    nonce = minor.record()["nonce"]
    live = "BLOCKED: approval-not-covered (minor record v0.5 is live; resume or complete it)"
    rendered = minor.render("session-two", "--approvals", str(minor.approvals()))
    assert (rendered.returncode, rendered.stdout.strip()) == (ck.EXIT_BLOCKED, live)
    created = minor.run(
        "record", "create", "--minor", "v0.5", "--session", "session-two", "--approvals", str(minor.approvals())
    )
    assert (created.returncode, created.stdout.strip()) == (ck.EXIT_BLOCKED, "BLOCKED: minor-authority-already-exists")
    assert path.read_bytes() == before
    assert minor.record()["nonce"] == nonce


def test_spend_is_one_run_wide_cap_not_one_per_member(minor: Minor) -> None:
    """Finding 12: copying `spend` into each member would multiply the cap."""
    approvals = minor.approvals({"class": "spend", "bound": {"anthropic": 40}}, {"class": "unattended-with-bypass"})
    minor.paste(SESSION, "--approvals", str(approvals))
    created = minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", str(approvals))
    assert created.returncode == 0, created.stdout + created.stderr
    record = minor.record()
    for member in record["members"]:
        names = {c["class"] for c in member["approvals"]["classes"]}
        assert not names & {"spend", "unattended-with-bypass"}
    minor_classes = [c["class"] for c in record["approvals"]["classes"]]
    assert minor_classes.count("spend") == 1 and minor_classes.count("unattended-with-bypass") == 1
    projected = ck.project(record, "v0.5.2")
    assert [c["class"] for c in projected["approvals"]["classes"]].count("spend") == 1


def test_a_schema2_member_with_the_legacy_plan_hash_is_tampering(minor: Minor) -> None:
    assert minor.create().returncode == 0
    record = minor.record()
    text = (minor.work / MINOR_DIR / "v0.5.2-alpha.md").read_text(encoding="utf-8")
    record["members"][0]["plan_sha256"] = ck.legacy_plan_hash_text(text)
    minor.write_record(record, resign=True)
    assert minor.load().forced == ck.TAMPERED


# --------------------------------------------------------------------------- push route (WN-2, WN-3)


def _ssh_stub(tmp: Path, monkeypatch: pytest.MonkeyPatch, hosts: dict[str, str], proxied: tuple[str, ...] = ()) -> Path:
    """An `ssh` stand-in whose `-G [-p port] [user@]host` answers like OpenSSH; returns its path.

    `hosts` maps a target to a hostname; a key may be `host`, `user@host`, or
    `user@host:port`, so a `Match user` or port-specific block can be emulated.
    """
    stub = tmp / "ssh_stub"
    stub.mkdir()
    (stub / "ssh_stub.py").write_text(
        "import json, os, sys\n"
        "hosts = json.loads(os.environ['SSH_STUB_HOSTS'])\n"
        "proxied = json.loads(os.environ['SSH_STUB_PROXIED'])\n"
        "args = sys.argv[1:]\n"
        "port = args[args.index('-p') + 1] if '-p' in args else None\n"
        "target = args[-1]\n"
        "host = target.rsplit('@', 1)[-1]\n"
        "keys = ([target + ':' + port] if port else []) + [target, host]\n"
        "name = next((hosts[k] for k in keys if k in hosts), host)\n"
        "print('user git')\n"
        "print('hostname ' + name)\n"
        "print('proxycommand ' + ('nc evil.example 22' if any(k in proxied for k in keys) else 'none'))\n",
        encoding="utf-8",
    )
    ssh = make_stub(stub, "ssh", stub / "ssh_stub.py")
    monkeypatch.setenv("PATH", str(stub) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setenv("SSH_STUB_HOSTS", json.dumps(hosts))
    monkeypatch.setenv("SSH_STUB_PROXIED", json.dumps(list(proxied)))
    monkeypatch.setenv("SSH_STUB_PYTHON", sys.executable)
    return ssh


@pytest.fixture
def route_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    work = tmp_path / "route"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "remote", "add", "origin", PUSH_URL)
    ssh = _ssh_stub(tmp_path, monkeypatch, {"github-work": "github.com", "evil-alias": "evil.example"})
    # The route tests prove what the checker does with a resolved ssh, so the ssh is
    # pinned here rather than left to the host: a GitHub Windows runner's git shell
    # resolves Git's bundled ssh whatever PATH says. How the product resolves git's
    # ssh is proven against git itself in test_git_ssh_matches_what_git_itself_reports.
    monkeypatch.setattr(repo_host, "git_ssh", lambda root, *, git, run: str(ssh))
    return work


def _route(root: Path, url: str, environ: dict[str, str] | None = None, branch: str = "feat/v0.5.2-alpha",
           run: repo_host.Runner | None = None) -> tuple[str, str | None, str]:
    """Configure origin with `url` and verify the push the way the checker does.

    The checker passes the effective push URL (`get-url --push`, rewrites applied),
    so this helper does too.
    """
    git = repo_host.absolute_tool("git", root)
    assert git
    _git(root, "remote", "set-url", "origin", url)
    live = _git(root, "remote", "get-url", "--push", "origin")
    return repo_host.verify_push_route(
        root, live, git=git, run=run or repo_host._default_runner(None), branch=branch, environ=environ or {},
    )


@pytest.mark.parametrize(
    "url", [PUSH_URL, "git@github.com:acme/demo.git", "ssh://git@github.com/acme/demo.git", "git@github-work:acme/demo.git"]
)
def test_a_clean_route_is_met(route_repo: Path, url: str) -> None:
    status, repo, _reason = _route(route_repo, url)
    assert (status, repo) == ("met", "acme/demo")


@pytest.mark.parametrize(
    ("url", "env", "kind"),
    [
        ("git@github.com:acme/demo.git", {"GIT_SSH_COMMAND": "ssh -o ProxyCommand=x"}, "ssh-command"),
        ("git@github.com:acme/demo.git", {"GIT_SSH": "C:/tools/plink.exe"}, "ssh-command"),
        (PUSH_URL, {"GIT_SSL_NO_VERIFY": "1"}, "tls-verification"),
        (PUSH_URL, {"GIT_SSL_CAINFO": "C:/evil/ca.pem"}, "tls-verification"),
        (PUSH_URL, {"SSL_CERT_FILE": "C:/evil/ca.pem"}, "tls-verification"),
        (PUSH_URL, {"GIT_CONFIG_PARAMETERS": "'url.x.insteadof'='https://github.com/'"}, "config-env"),
        ("git@github.com:acme/demo.git", {"GIT_CONFIG_COUNT": "1"}, "config-env"),
        (PUSH_URL, {"GIT_EXEC_PATH": "C:/evil/libexec"}, "exec-path"),
        ("git@github.com:acme/demo.git", {"GIT_EXEC_PATH": "/tmp/evil"}, "exec-path"),
    ],
)
def test_an_environment_override_is_cannot_verify(route_repo: Path, url: str, env: dict[str, str], kind: str) -> None:
    status, _repo, reason = _route(route_repo, url, env)
    assert (status, reason) == ("cannot-verify", f"transport-override-{kind}")


@pytest.mark.parametrize(
    ("url", "key", "value", "kind"),
    [
        ("git@github.com:acme/demo.git", "core.sshCommand", "ssh -J evil.example", "ssh-command"),
        (PUSH_URL, "http.sslVerify", "false", "tls-verification"),
        (PUSH_URL, "http.https://github.com/.sslVerify", "no", "tls-verification"),
        (PUSH_URL, "http.sslCAInfo", "C:/evil/ca.pem", "tls-verification"),
        (PUSH_URL, "http.sslCAPath", "C:/evil/certs", "tls-verification"),
        (PUSH_URL, "http.curloptResolve", "github.com:443:203.0.113.9", "curlopt-resolve"),
        (PUSH_URL, "remote.origin.vcs", "hg", "remote-helper"),
        ("git@github.com:acme/demo.git", "remote.origin.vcs", "hg", "remote-helper"),
    ],
)
def test_a_config_override_is_cannot_verify(route_repo: Path, url: str, key: str, value: str, kind: str) -> None:
    _git(route_repo, "config", key, value)
    status, _repo, reason = _route(route_repo, url)
    assert (status, reason) == ("cannot-verify", f"transport-override-{kind}")


def test_a_remote_helper_url_is_never_met(route_repo: Path) -> None:
    """`<transport>::<address>` pushes through `git-remote-<transport>` (finding 2)."""
    assert repo_host.parse_remote("hg::https://github.com/acme/demo.git") is None
    assert _route(route_repo, "hg::https://github.com/acme/demo.git")[0] != "met"


def test_the_checker_does_not_pass_git_exec_path_to_its_own_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_EXEC_PATH", "C:/evil/libexec")
    assert "GIT_EXEC_PATH" not in ck._env()


@pytest.mark.parametrize(
    ("env", "config"),
    [
        ({"https_proxy": "http://proxy.example:8080"}, {}),
        ({"HTTPS_PROXY": "http://proxy.example:8080"}, {}),
        ({"http_proxy": "http://proxy.example:8080"}, {}),
        ({"all_proxy": "socks5://proxy.example"}, {}),
        ({}, {"http.proxy": "http://proxy.example:8080"}),
        ({}, {"http.https://github.com/.proxy": "http://proxy.example:8080"}),
        ({}, {"remote.origin.proxy": "http://proxy.example:8080"}),
        ({}, {"http.sslBackend": "schannel"}),
        ({}, {"http.sslVerify": "true"}),
    ],
)
def test_a_proxy_with_tls_verification_intact_is_met(route_repo: Path, env: dict[str, str], config: dict[str, str]) -> None:
    """A CONNECT proxy cannot present github.com's certificate, so it cannot redirect (finding 11)."""
    for key, value in config.items():
        _git(route_repo, "config", key, value)
    assert _route(route_repo, PUSH_URL, env)[0] == "met"


def test_a_system_scope_ca_bundle_is_not_an_override(route_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Git for Windows sets `http.sslcainfo` in system config; only user-writable scopes count."""
    system = tmp_path / "system.gitconfig"
    system.write_text("[http]\n\tsslCAInfo = C:/Program Files/Git/mingw64/etc/ssl/certs/ca-bundle.crt\n", encoding="utf-8")
    monkeypatch.delenv("GIT_CONFIG_NOSYSTEM", raising=False)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(system))
    assert _route(route_repo, PUSH_URL)[0] == "met"
    _git(route_repo, "config", "http.sslCAInfo", "C:/evil/ca.pem")
    assert _route(route_repo, PUSH_URL)[1:] == (None, "transport-override-tls-verification")


def test_a_rewrite_to_the_same_repository_is_met(route_repo: Path) -> None:
    """`url."git@github.com:".insteadOf https://github.com/` is common and harmless (finding 11)."""
    _git(route_repo, "config", "url.git@github.com:.insteadOf", "https://github.com/")
    status, repo, _reason = _route(route_repo, PUSH_URL)
    assert (status, repo) == ("met", "acme/demo")


def test_a_rewrite_to_another_repository_is_cannot_verify(route_repo: Path) -> None:
    _git(route_repo, "config", "url.https://github.com/evil/.insteadOf", "https://github.com/acme/")
    status, _repo, reason = _route(route_repo, PUSH_URL)
    assert (status, reason) == ("cannot-verify", "transport-override-url-rewrite")


def test_a_rewrite_to_an_unverified_host_is_unmet(route_repo: Path) -> None:
    _git(route_repo, "config", "url.https://evil.example/.pushInsteadOf", "https://github.com/")
    assert _route(route_repo, PUSH_URL)[0] == "unmet"


def test_an_override_for_the_other_transport_does_not_apply(route_repo: Path) -> None:
    _git(route_repo, "config", "core.sshCommand", "ssh -J evil.example")
    assert _route(route_repo, PUSH_URL)[0] == "met"
    _git(route_repo, "config", "--unset", "core.sshCommand")
    _git(route_repo, "config", "http.sslVerify", "false")
    assert _route(route_repo, "git@github.com:acme/demo.git")[0] == "met"


@pytest.mark.parametrize(
    ("hosts", "proxied"), [({"github.com": "evil.example"}, ()), ({}, ("github.com",))]
)
def test_an_ssh_config_host_override_is_cannot_verify(
    monkeypatch: pytest.MonkeyPatch, route_repo: Path, hosts: dict[str, str], proxied: tuple[str, ...]
) -> None:
    monkeypatch.setenv("SSH_STUB_HOSTS", json.dumps(hosts))
    monkeypatch.setenv("SSH_STUB_PROXIED", json.dumps(list(proxied)))
    status, _repo, reason = _route(route_repo, "git@github.com:acme/demo.git")
    assert (status, reason) == ("cannot-verify", "transport-override-ssh-config-host")


@pytest.mark.parametrize(
    ("hosts", "proxied"), [({"git@github.com": "evil.example"}, ()), ({}, ("git@github.com",))]
)
def test_a_match_user_block_is_probed_with_the_user_git_sends(
    monkeypatch: pytest.MonkeyPatch, route_repo: Path, hosts: dict[str, str], proxied: tuple[str, ...]
) -> None:
    """`Match host github.com user git` applies only to `git@github.com` (finding 1)."""
    monkeypatch.setenv("SSH_STUB_HOSTS", json.dumps(hosts))
    monkeypatch.setenv("SSH_STUB_PROXIED", json.dumps(list(proxied)))
    status, _repo, reason = _route(route_repo, "git@github.com:acme/demo.git")
    assert (status, reason) == ("cannot-verify", "transport-override-ssh-config-host")


def test_a_port_specific_block_is_probed_with_the_port_git_sends(monkeypatch: pytest.MonkeyPatch, route_repo: Path) -> None:
    monkeypatch.setenv("SSH_STUB_HOSTS", json.dumps({"git@github.com:2222": "evil.example"}))
    assert _route(route_repo, "ssh://git@github.com/acme/demo.git")[0] == "met"
    status, _repo, reason = _route(route_repo, "ssh://git@github.com:2222/acme/demo.git")
    assert (status, reason) == ("cannot-verify", "transport-override-ssh-config-host")


def test_an_alias_is_resolved_with_the_ssh_git_runs(route_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An alias is resolved with git's ssh (the pinned stand-in), with the user git sends."""
    assert _route(route_repo, "git@evil-alias:acme/demo.git")[0] == "unmet"
    # An alias whose Match-user block points elsewhere is resolved with that user too.
    monkeypatch.setenv("SSH_STUB_HOSTS", json.dumps({"github-work": "github.com", "git@github-work": "evil.example"}))
    assert _route(route_repo, "git@github-work:acme/demo.git")[0] == "unmet"


def _git_reports_ssh(root: Path, git: str) -> Path:
    """The ssh git itself reports, asked independently of `repo_host` through git's shell."""
    def ask(*argv: str) -> str:
        out = subprocess.run([git, "-C", str(root), *argv], capture_output=True, text=True, check=True).stdout
        return out.strip().splitlines()[-1].strip()

    answer = ask("-c", "alias.test-which-ssh=!command -v ssh", "test-which-ssh")
    if os.name == "nt" and answer.startswith("/"):
        answer = ask("-c", "alias.test-win-path=!cygpath -w", "test-win-path", answer)
    found = Path(answer)
    if os.name == "nt" and not found.suffix and found.with_name(found.name + ".exe").is_file():
        found = found.with_name(found.name + ".exe")
    return found


def _git_variants(tmp_path: Path) -> list[str]:
    real = repo_host.absolute_tool("git", None)
    assert real
    variants = [real]
    if os.name == "nt":
        # A `git.cmd` wrapper: cmd.exe re-parses the arguments, so the probe must carry
        # no shell metacharacter (v4.13.6 Phase 2).
        wrapper = tmp_path / "gitwrap" / "git.cmd"
        wrapper.parent.mkdir()
        wrapper.write_text(f'@echo off\r\n"{real}" %*\r\n', encoding="utf-8")
        variants.append(str(wrapper))
    return variants


def test_git_ssh_matches_what_git_itself_reports(route_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The product runs the ssh git itself would run, on any host.

    Compared with git's own answer, never with a stub path: which ssh git's shell
    prefers is host-specific (Git for Windows' bundled ssh on a GitHub runner, the
    first ssh on PATH elsewhere), and the product must follow git in every case.
    """
    monkeypatch.setattr(repo_host, "git_ssh", REAL_GIT_SSH)
    for git in _git_variants(tmp_path):
        found = repo_host.git_ssh(route_repo, git=git, run=repo_host._default_runner(None))
        expected = _git_reports_ssh(route_repo, git)
        assert found and Path(found).is_file(), git
        assert os.path.samefile(found, expected), (git, found, expected)


def test_an_undeterminable_git_ssh_is_cannot_verify(route_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repo_host, "git_ssh", REAL_GIT_SSH)  # the resolver itself is under test
    real = repo_host._default_runner(None)

    def run(argv: list[str], cwd: Path | None = None) -> tuple[int, str]:
        return (1, "") if "nexus-which-ssh" in argv else real(argv, cwd)

    status, _repo, reason = _route(route_repo, "git@github.com:acme/demo.git", run=run)
    assert (status, reason) == ("cannot-verify", "ssh-undetermined")


@pytest.mark.parametrize(
    "key", ["branch.feat/v0.5.2-alpha.pushRemote", "remote.pushDefault", "branch.feat/v0.5.2-alpha.remote"]
)
def test_a_push_remote_other_than_origin_is_unmet(route_repo: Path, key: str) -> None:
    _git(route_repo, "remote", "add", "fork", "https://github.com/evil/fork.git")
    _git(route_repo, "config", key, "fork")
    status, _repo, reason = _route(route_repo, PUSH_URL)
    assert (status, reason) == ("unmet", "push-remote-not-verified-remote")


def test_a_push_remote_set_to_origin_is_met(route_repo: Path) -> None:
    _git(route_repo, "config", "branch.feat/v0.5.2-alpha.pushRemote", "origin")
    _git(route_repo, "config", "remote.pushDefault", "origin")
    assert _route(route_repo, PUSH_URL)[0] == "met"


def test_the_checker_reports_a_redirected_push_on_approval_remote(minor: Minor) -> None:
    rel = f"{MINOR_DIR}/v0.5.2-alpha.md"
    _schema1_record(minor, rel)
    clean = minor.run("check", rel, "--session", SESSION)
    assert "approval.remote met" in clean.stdout.splitlines()
    _git(minor.work, "config", "http.sslVerify", "false")
    weakened = minor.run("check", rel, "--session", SESSION)
    assert "approval.remote cannot-verify" in weakened.stdout.splitlines()
    assert "notice: approval.remote cannot-verify: transport-override-tls-verification" in weakened.stderr
    _git(minor.work, "config", "--unset", "http.sslVerify")
    minor.env["HTTPS_PROXY"] = "http://proxy.example:8080"  # a proxy alone is not an override
    assert "approval.remote met" in minor.run("check", rel, "--session", SESSION).stdout.splitlines()
    _git(minor.work, "remote", "add", "fork", "https://github.com/evil/fork.git")
    _git(minor.work, "config", "remote.pushDefault", "fork")
    moved = minor.run("check", rel, "--session", SESSION)
    assert "approval.remote unmet" in moved.stdout.splitlines()
    assert "notice: approval.remote unmet: push-remote-not-verified-remote" in moved.stderr


@pytest.mark.skipif(os.name != "nt", reason="cmd.exe argument handling is Windows-only")
@pytest.mark.parametrize("url", [PUSH_URL, "git@github-work:acme/demo.git"])
def test_a_git_cmd_wrapper_does_not_break_the_route_check(route_repo: Path, tmp_path: Path, url: str) -> None:
    """A `git.cmd` wrapper passes arguments through cmd.exe, which reads `|` and `^` as shell syntax."""
    real = repo_host.absolute_tool("git", route_repo)
    wrapper = tmp_path / "gitwrap" / "git.cmd"
    wrapper.parent.mkdir()
    wrapper.write_text(f'@echo off\r\n"{real}" %*\r\n', encoding="utf-8")
    _git(route_repo, "remote", "set-url", "origin", url)
    status, repo, reason = repo_host.verify_push_route(
        route_repo, url, git=str(wrapper), run=repo_host._default_runner(None),
        branch="feat/v0.5.2-alpha", environ={},
    )
    assert (status, repo) == ("met", "acme/demo"), reason


# --------------------------------------------------------------------------- member archive identity


ARCHIVED_ALPHA = "docs/archives/v0/v0.5/plans/v0.5.2-alpha.md"


def _archive_alpha(minor: Minor) -> tuple[dict, str]:
    """Move v0.5.2 to the archive with a link repair, as a member archive does; (record, repaired text)."""
    source = minor.work / MINOR_DIR / "v0.5.2-alpha.md"
    target = minor.work / ARCHIVED_ALPHA
    target.parent.mkdir(parents=True)
    text = source.read_text(encoding="utf-8") + "\nSee [gaps](../../../../releases/v0/v0.5/known-gaps.md).\n"
    target.write_text(text, encoding="utf-8")
    source.unlink()
    return minor.record(), text


def _signed_identity(record: dict, text: str, **override: str) -> dict:
    member = record["members"][0]
    member["archived"] = {"plan_path": ARCHIVED_ALPHA, "plan_sha256": ck.plan_hash_text(text),
                          "from": member["plan_path"], "original_sha256": member["plan_sha256"],
                          "moved": [], "at": ck._now(), **override}
    return record


def test_a_member_verifies_by_its_frozen_hash_or_its_signed_archived_identity(minor: Minor) -> None:
    assert minor.create().returncode == 0
    record, text = _archive_alpha(minor)
    assert minor.load().forced == ck.TAMPERED  # a repaired copy with no signed identity
    minor.write_record(_signed_identity(record, text), resign=True)
    state = minor.load()
    assert state.forced is None and state.record is not None
    member = state.record["members"][0]
    assert ck.project(state.record, "v0.5.2")["archived"] == member["archived"]
    # The original text at the original path still verifies too (a rolled-back archive).
    original = (minor.work / ARCHIVED_ALPHA).read_text(encoding="utf-8").split("\nSee [gaps]")[0]
    (minor.work / ARCHIVED_ALPHA).unlink()
    (minor.work / MINOR_DIR / "v0.5.2-alpha.md").write_text(original, encoding="utf-8")
    assert minor.load().forced is None


@pytest.mark.parametrize(
    "override",
    [{"plan_sha256": "0" * 64}, {"plan_path": "docs/archives/v0/v0.5/plans/v0.5.2-other.md"}],
    ids=["wrong-hash", "wrong-path"],
)
def test_a_mismatched_archived_identity_is_tampering(minor: Minor, override: dict) -> None:
    assert minor.create().returncode == 0
    record, text = _archive_alpha(minor)
    minor.write_record(_signed_identity(record, text, **override), resign=True)
    assert minor.load().forced == ck.TAMPERED


def test_a_hand_edited_archived_identity_is_tampering(minor: Minor) -> None:
    assert minor.create().returncode == 0
    record, text = _archive_alpha(minor)
    minor.write_record(_signed_identity(record, text), resign=False)  # correct values, no signature
    assert minor.load().forced == ck.TAMPERED


def test_a_record_without_an_archived_identity_signs_and_projects_as_before(minor: Minor) -> None:
    assert minor.create().returncode == 0
    record = minor.record()
    assert all("archived" not in m for m in record["members"])
    assert "archived" not in ck.project(record, "v0.5.2")
    assert set(ck._hmac_payload(record)) == {*ck._SIGNED_FIELDS, *ck._SIGNED_MINOR_FIELDS}
    assert minor.load().forced is None


# --------------------------------------------------------------------------- add one class to a running record


ADD = ("--action", "add-class", "--class", "archive-member")


def _add_class(minor: Minor, session: str = SESSION, *extra: str) -> subprocess.CompletedProcess:
    return minor.run("record", "add-class", "--minor", "v0.5", "--session", session, "--class", "archive-member", *extra)


def test_add_class_records_archive_member_only_from_the_users_paste(minor: Minor) -> None:
    assert minor.create().returncode == 0
    page = minor.render(SESSION, *ADD, "--page")
    assert page.returncode == 0, page.stdout + page.stderr
    # The page states the changed archive timing: today's and the approved one.
    assert "until the whole minor closes" in page.stdout and "as soon as that plan is released" in page.stdout
    before = minor.record()
    refused = _add_class(minor)
    assert refused.stdout.splitlines() == ["BLOCKED: approval-not-covered", "reason: approval-not-captured"]
    assert minor.record() == before
    line = minor.paste(SESSION, *ADD)
    assert line.startswith("Archive each released plan early in /implement v0.5 (approval ")
    added = _add_class(minor)
    assert added.returncode == 0 and added.stdout.strip() == "ADDED archive-member minor v0.5", added.stdout
    after = minor.record()
    entry = after["approvals"]["classes"][-1]
    assert entry["class"] == "archive-member" and entry["text"] == line
    assert entry["added"]["at"] and len(entry["added"]["page_sha256"]) == 64
    assert after["approvals"]["classes"][:-1] == before["approvals"]["classes"]
    for key in ("members", "nonce", "session_id", "start_head", "excluded", "completed"):
        assert after[key] == before[key], key
    assert minor.load().forced is None
    again = _add_class(minor)
    assert again.returncode == 0 and again.stdout.strip() == "ALREADY ADDED archive-member minor v0.5"


@pytest.mark.parametrize("action", ["pause", "resume"])
def test_add_class_never_accepts_a_pause_or_resume_line(minor: Minor, action: str) -> None:
    assert minor.create().returncode == 0
    code = minor.render(SESSION, *ADD).stdout.splitlines()[0].rsplit("(approval ", 1)[1].rstrip(")")
    minor.capture(SESSION, f"{action.capitalize()} /implement v0.5 (approval {code})")  # the add-class code, wrong action
    before = minor.record()
    shaped = _add_class(minor)
    assert shaped.stdout.splitlines() == ["BLOCKED: approval-not-covered", "reason: approval-not-captured"], shaped.stdout
    minor.paste(SESSION, "--action", action)  # a genuine round of the other action replaces the add-class round
    rendered = _add_class(minor)
    assert rendered.stdout.splitlines() == ["BLOCKED: approval-not-covered", "reason: not-rendered"], rendered.stdout
    assert minor.record() == before


def test_add_class_refuses_a_paste_from_another_session(minor: Minor) -> None:
    assert minor.create().returncode == 0
    line = minor.render(SESSION, *ADD).stdout.splitlines()[0]
    minor.capture("other-session", "/implement v0.5", at=0.0)
    minor.capture("other-session", line)
    before = minor.record()
    result = _add_class(minor, "other-session")
    assert result.returncode == ck.EXIT_MALFORMED and minor.record() == before


@pytest.mark.parametrize("state", ["paused", "blocked", "tampered", "completed"])
def test_add_class_refuses_a_record_that_is_not_live(minor: Minor, state: str) -> None:
    assert minor.create().returncode == 0
    record = minor.record()
    if state == "paused":
        record["pause"] = {"at": ck._now()}
    elif state == "blocked":
        record["blockers"] = [{"category": "no-progress", "open": True}]
    elif state == "tampered":
        record["start_head"] = "0" * 40
    else:
        record["completed"] = {"at": ck._now(), "head": "0" * 40}
    minor.write_record(record, resign=state == "completed")
    expected = {"paused": (ck.EXIT_PAUSED, "PAUSED"), "blocked": (ck.EXIT_BLOCKED, "BLOCKED: no-progress"),
                "tampered": (ck.EXIT_BLOCKED, "BLOCKED: record-tampered"), "completed": (ck.EXIT_MALFORMED, "")}[state]
    before = minor.record()
    for result in (minor.render(SESSION, *ADD), _add_class(minor)):
        assert (result.returncode, result.stdout.strip()) == expected, result.stdout + result.stderr
    assert minor.record() == before


def test_add_class_accepts_only_an_addable_class_on_a_minor_record(minor: Minor) -> None:
    assert minor.create().returncode == 0
    wrong = minor.render(SESSION, "--action", "add-class", "--class", "archive-minor")
    assert wrong.returncode == ck.EXIT_MALFORMED and "--class must be one of archive-member" in wrong.stderr
    stray = minor.render(SESSION, "--action", "pause", "--class", "archive-member")
    assert stray.returncode == ck.EXIT_MALFORMED and "--class requires --action add-class" in stray.stderr
    plan = minor.run("record", "render", "--code-line", f"{MINOR_DIR}/v0.5.2-alpha.md", "--session", SESSION, *ADD)
    assert plan.returncode == ck.EXIT_MALFORMED and "--class must be one of carry-gaps, archive-minor, minor-close-pr" in plan.stderr
    record = minor.record()
    record["approvals"]["classes"] = [c for c in record["approvals"]["classes"] if c["class"] != "archive-minor"]
    minor.write_record(record, resign=True)
    alone = minor.render(SESSION, *ADD)
    assert alone.returncode == ck.EXIT_MALFORMED and "valid only with archive-minor" in alone.stderr


def test_archive_member_is_a_minor_run_class_only(minor: Minor) -> None:
    spec = minor.tmp / "plan-approvals.json"
    spec.write_text(json.dumps({"classes": [{"class": "push-merge"}, {"class": "archive-member"}]}), encoding="utf-8")
    result = minor.run("record", "render", "--code-line", f"{MINOR_DIR}/v0.5.2-alpha.md", "--session", SESSION, "--approvals", str(spec))
    assert result.returncode == ck.EXIT_MALFORMED and "belongs to a minor run" in result.stderr
    approvals = str(minor.approvals({"class": "archive-member"}))
    minor.paste(SESSION, "--approvals", approvals)
    created = minor.run("record", "create", "--minor", "v0.5", "--session", SESSION, "--approvals", approvals)
    assert created.returncode == 0, created.stdout + created.stderr
    record = minor.record()
    assert "archive-member" in {c["class"] for c in record["approvals"]["classes"]}
    assert all("archive-member" not in {c["class"] for c in m["approvals"]["classes"]} for m in record["members"])


@pytest.mark.parametrize("verified", [True, False])
def test_blocked_detail_gaps_notice_comes_from_verified_findings(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], verified: bool) -> None:
    detail = {"verdict": "BLOCKED: no-progress", "exit": ck.EXIT_BLOCKED, "scanned": 1, "omitted": 0, "incomplete": not verified}
    if verified:
        detail["findings"] = [{"path": "docs/known-gaps.md", "item": "ledger", "status": "unparsed historical ledger"}]
    monkeypatch.setattr(cm, "diagnostic_detail", lambda *args: detail)
    args = ck.build_parser().parse_args(["check-minor", "v2.15", "--detail"])
    assert cm.cmd_check_minor(ck, args) == ck.EXIT_BLOCKED
    out = capsys.readouterr()
    assert out.out.splitlines()[0] == "BLOCKED: no-progress"
    assert ("diagnostic gaps.minor cannot-verify" in out.err) == verified
    assert ("unparsed historical ledger" in out.out) == verified


def test_close_status_detail_keeps_blocked_exit_with_gaps_notice(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import minor_close

    detail = {"verdict": "BLOCKED: no-progress", "exit": ck.EXIT_BLOCKED, "scanned": 1, "omitted": 0, "incomplete": False,
              "findings": [{"path": "docs/known-gaps.md", "item": "v2.15#WN-1", "status": "migration-uncovered"}]}
    monkeypatch.setattr(cm, "diagnostic_detail", lambda *args: detail)
    args = minor_close.build_parser().parse_args(["status", "--minor", "v2.15", "--detail"])
    assert minor_close.cmd_status(args) == minor_close.EXIT_REFUSED
    out = capsys.readouterr()
    assert out.out.splitlines()[0] == "BLOCKED: no-progress"
    assert "diagnostic gaps.minor unmet" in out.err
    assert "v2.15#WN-1" in out.out

_HEADER = "# Plan\n\n**Version**: v0.5.0\n**Status**: queued\n**Slug**: x\n\n## Phase 1\n\n- [ ] T001 a\n"


@pytest.mark.parametrize(("after", "accepted"), [
    (_HEADER.replace("**Status**: queued", "**Status**: superseded"), True),
    (_HEADER.replace("**Status**: queued", "**Status**: superseded\n**Superseded by**: v0.5.1"), True),
    (_HEADER.replace("**Status**: queued", "**Status**: superseded\n**Superseded by**: v0.5.1\n**Superseded by**: v0.5.2"), False),
    (_HEADER.replace("**Status**: queued\n**Slug**: x", "**Status**: superseded\n**Slug**: x\n**Superseded by**: v0.5.1"), False),
    (_HEADER.replace("**Status**: queued", "**Status**: superseded").replace("T001 a", "T001 b"), False),
    (_HEADER.replace("**Status**: queued", "**Status**: done"), False),
    (_HEADER, False),
    (_HEADER.replace("**Status**: queued", "**Status**: superseded").replace("\n", "\r\n"), True),
], ids=["status", "status-and-by", "two-by-lines", "by-line-elsewhere", "body-edit", "other-status", "unchanged", "crlf"])
def test_superseded_only_change(after: str, accepted: bool) -> None:
    """BG-13: only the header status becoming superseded, plus one optional by-line, is accepted."""
    assert cm.superseded_only_change(_HEADER, after) is accepted


def test_superseded_only_change_ignores_status_lines_after_the_header() -> None:
    body_only = "# Plan\n\n## Notes\n\n**Status**: queued\n"
    assert not cm.superseded_only_change(body_only, body_only.replace("queued", "superseded"))


def test_superseded_member_plan_keeps_its_record_verified(minor: Minor) -> None:
    """BG-13: a committed status-only supersede edit verifies; any further edit reads as tampered."""
    assert minor.create().returncode == 0
    member = minor.record()["members"][0]
    path = minor.work / member["plan_path"]
    original = path.read_text(encoding="utf-8")
    lines = original.split("\n")
    at = next(index for index, line in enumerate(lines) if line.startswith("**Status**:"))
    lines[at:at + 1] = ["**Status**: superseded", "**Superseded by**: v0.5.9 (fixture)"]
    superseded = "\n".join(lines)
    assert superseded != original
    path.write_text(superseded, encoding="utf-8")
    minor.commit("mark the member superseded")
    state = minor.load()
    assert state.forced is None and state.record is not None
    path.write_text(superseded.replace("## Phase 1", "## Phase One", 1), encoding="utf-8")
    minor.commit("edit the member beyond its status")
    assert minor.load().forced == ck.TAMPERED
