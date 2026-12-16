"""Behavioral tests for the durable-knowledge ledger (v4.16.2 Phase 2).

The load-bearing case: reject a candidate, and the artifact returns to its prior
bytes while the knowledge entry and the ledger line persist and name the
rejected approach. The negative controls are cases the implementation rejects.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_CL = _ROOT / "catalog" / "skills" / "workflow" / "continuous-learning"
_SPEC = importlib.util.spec_from_file_location(
    "learning_ledger", _CL / "scripts" / "learning_ledger.py"
)
assert _SPEC and _SPEC.loader
ledger = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ledger)

APPROACH = "inline retries on every edit"


def run(root: Path, *argv: str) -> int:
    return ledger.main(["--root", str(root), "--release", "v4.16.2", *argv])


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    inst = tmp_path / ".nexus" / "instincts"
    inst.mkdir(parents=True)
    (inst / "batched-tests.yaml").write_bytes(
        b"id: batched-tests\r\nconfidence: 0.6\r\n"
    )
    return tmp_path


def _target(root: Path) -> Path:
    return root / ".nexus" / "instincts" / "batched-tests.yaml"


def _propose_and_edit(
    root: Path, pid: str = "CAND-1", approach: str = APPROACH
) -> bytes:
    before = _target(root).read_bytes()
    assert (
        run(
            root,
            "propose",
            "--id",
            pid,
            "--approach",
            approach,
            "--target",
            str(_target(root)),
        )
        == 0
    )
    _target(root).write_bytes(before + b"behavior: inline retry\n")
    return before


def _reject(root: Path, pid: str = "CAND-1", klass: str = "validated-worse") -> int:
    return run(
        root,
        "reject",
        "--id",
        pid,
        "--reason-class",
        klass,
        "--reason",
        "replay lowered pass rate",
        "--lesson",
        "retry-per-edit hides the failing edit",
    )


def test_reject_restores_bytes_and_keeps_knowledge_and_ledger(project: Path) -> None:
    before = _propose_and_edit(project)
    assert _reject(project) == 0
    assert _target(project).read_bytes() == before
    entry = json.loads((project / ".nexus" / "knowledge" / "CAND-1.json").read_text())
    assert entry["approach"] == APPROACH and entry["schema"] == "nexus-knowledge/1"
    log = (project / ".nexus" / "ledger" / "proposals.jsonl").read_text()
    assert '"event": "rejected"' in log and "inline retries" in log


def test_validated_worse_blocks_reproposal(project: Path) -> None:
    _propose_and_edit(project)
    _reject(project)
    assert run(project, "check", "--approach", APPROACH) == 3
    assert (
        run(
            project,
            "propose",
            "--id",
            "CAND-2",
            "--approach",
            APPROACH,
            "--target",
            str(_target(project)),
        )
        == 3
    )


def test_environment_failure_does_not_block(project: Path) -> None:
    _propose_and_edit(project)
    _reject(project, klass="environment-failure")
    assert run(project, "check", "--approach", APPROACH) == 0


def test_supersede_lifts_the_block(project: Path) -> None:
    _propose_and_edit(project)
    _reject(project)
    assert run(project, "supersede", "--id", "CAND-1", "--note", "gate flake") == 0
    assert run(project, "check", "--approach", APPROACH) == 0


def test_stale_rejection_is_advisory(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _propose_and_edit(project)
    _reject(project)
    capsys.readouterr()
    code = ledger.main(
        [
            "--root",
            str(project),
            "--release",
            "v4.20.0",
            "check",
            "--approach",
            APPROACH,
        ]
    )
    assert code == 0 and json.loads(capsys.readouterr().out)["status"] == "advisory"


def test_rollback_never_removes_knowledge_but_confirmed_prune_does(
    project: Path,
) -> None:
    _propose_and_edit(project)
    _reject(project)
    path = project / ".nexus" / "knowledge" / "CAND-1.json"
    assert path.exists()  # survived the rollback
    assert run(project, "prune", "--id", "CAND-1") == 2  # unconfirmed prune refuses
    assert path.exists()
    assert run(project, "prune", "--id", "CAND-1", "--confirm") == 0
    assert not path.exists()


def test_unrecognized_schema_is_skipped_not_coerced(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    kdir = project / ".nexus" / "knowledge"
    kdir.mkdir(parents=True)
    raw = json.dumps({"schema": "nexus-knowledge/99", "id": "X"})
    (kdir / "X.json").write_text(raw)
    run(project, "knowledge")
    out = json.loads(capsys.readouterr().out)
    assert out["entries"] == [] and "unrecognized schema" in out["skipped"][0]
    assert (kdir / "X.json").read_text() == raw  # never rewritten


def test_absent_or_partial_index_is_unverified_not_clear(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(project, "check", "--approach", APPROACH)
    assert json.loads(capsys.readouterr().out)["status"] == "unverified"
    idx = project / ".nexus" / "ledger" / "rejected-index.json"
    idx.parent.mkdir(parents=True, exist_ok=True)
    idx.write_text('{"schema": "nexus-ledger-index/1", "rejected": {')  # truncated
    run(project, "check", "--approach", APPROACH)
    assert json.loads(capsys.readouterr().out)["status"] == "unverified"


def test_duplicate_proposal_id_fails_closed(project: Path) -> None:
    _propose_and_edit(project)
    assert (
        run(
            project,
            "propose",
            "--id",
            "CAND-1",
            "--approach",
            "x",
            "--target",
            str(_target(project)),
        )
        == 2
    )


def test_secrets_are_redacted_before_write(project: Path) -> None:
    secret = "sk-abcdefghijklmnopqrstuvwxyz123456"
    _propose_and_edit(project, approach=f"use key {secret}")
    run(
        project,
        "reject",
        "--id",
        "CAND-1",
        "--reason-class",
        "validated-worse",
        "--reason",
        f"leaked {secret}",
        "--lesson",
        "password=hunter2 was echoed",
    )
    for f in (project / ".nexus").rglob("*"):
        if f.is_file() and "rollback" not in f.parts:
            text = f.read_text(errors="ignore")
            assert secret not in text and "hunter2" not in text


def test_restore_mismatch_is_detected(project: Path) -> None:
    _propose_and_edit(project)
    kept = project / ".nexus" / "ledger" / "rollback" / "CAND-1" / "batched-tests.yaml"
    kept.write_bytes(b"tampered")  # the saved copy no longer matches the recorded hash
    assert _reject(project) == 4


# Ownership table: exactly one owner per concern across the five cluster skills.
_REF = (_CL / "references" / "durable-knowledge-and-ledger.md").read_text(
    encoding="utf-8"
)
CLUSTER = {
    "continuous-learning",
    "agent-memory",
    "solution-knowledge-base",
    "known-gaps-tracker",
    "solution-refresh",
}


def _rows() -> list[tuple[str, str]]:
    block = _REF.split("## Rule ownership", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(
        r"^\| (?!Concern|---)(.+?) \| `([a-z-]+)` \|", block, re.MULTILINE
    )
    return rows


def test_ownership_table_names_one_owner_per_concern_across_all_five() -> None:
    rows = _rows()
    concerns = [c for c, _ in rows]
    assert len(concerns) == len(set(concerns)) and len(rows) >= 7
    assert {o for _, o in rows} == CLUSTER


# Independent-review regressions (v4.16.2).


def _ledger_dir(root: Path) -> Path:
    return root / ".nexus" / "ledger"


def _log_events(root: Path) -> list[dict]:
    path = _ledger_dir(root) / "proposals.jsonl"
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]


def test_traversal_and_absolute_ids_are_refused_and_nothing_outside_is_touched(
    project: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("outside")
    victim = outside / "victim.json"
    victim.write_text("keep")
    rel = "../../../" + outside.name + "/victim"
    for bad in (rel, str(outside / "victim"), "..", ".hidden", "a/b", ""):
        for cmd in ("prune", "propose", "reject", "accept", "supersede"):
            extra = {
                "prune": ["--confirm"],
                "propose": ["--approach", "x", "--target", str(_target(project))],
                "reject": [
                    "--reason-class",
                    "validated-worse",
                    "--reason",
                    "r",
                ],
                "accept": [],
                "supersede": ["--note", "n"],
            }[cmd]
            with pytest.raises(SystemExit) as exc:
                run(project, cmd, "--id", bad, *extra)
            assert exc.value.code == 2
    assert victim.read_text() == "keep"
    assert not (project / ".nexus" / "ledger").exists()


def test_store_safe_refuses_a_path_outside_the_base(project: Path) -> None:
    store = ledger.Store(project)
    with pytest.raises(ValueError):
        store.safe(project / "elsewhere.json")


def test_reject_after_accept_or_reject_is_refused(project: Path) -> None:
    _propose_and_edit(project)
    assert run(project, "accept", "--id", "CAND-1") == 0
    edited = _target(project).read_bytes()
    assert _reject(project) == 2
    assert _target(project).read_bytes() == edited  # accepted work not rolled back
    _target(project).write_bytes(b"id: other\n")
    _propose_and_edit_second = run(
        project,
        "propose",
        "--id",
        "CAND-2",
        "--approach",
        "other approach",
        "--target",
        str(_target(project)),
    )
    assert _propose_and_edit_second == 0
    assert _reject(project, "CAND-2") == 0
    assert _reject(project, "CAND-2") == 2  # second reject of the same id


def test_overlapping_open_proposal_is_refused(project: Path) -> None:
    _propose_and_edit(project)
    code = run(
        project,
        "propose",
        "--id",
        "CAND-2",
        "--approach",
        "another approach",
        "--target",
        str(_target(project)),
    )
    assert code == 2
    assert run(project, "accept", "--id", "CAND-1") == 0  # now it is no longer open
    assert (
        run(
            project,
            "propose",
            "--id",
            "CAND-2",
            "--approach",
            "another approach",
            "--target",
            str(_target(project)),
        )
        == 0
    )


def test_reject_keeps_a_pre_restore_copy_and_records_its_hash(project: Path) -> None:
    _propose_and_edit(project)
    edited = _target(project).read_bytes()
    assert _reject(project) == 0
    pre = (
        _ledger_dir(project) / "rollback" / "CAND-1" / "batched-tests.yaml.pre-restore"
    )
    assert pre.read_bytes() == edited
    rejected = next(e for e in _log_events(project) if e["event"] == "rejected")
    assert rejected["pre_restore_sha256"] == ledger.hashlib.sha256(edited).hexdigest()


def test_relative_target_resolves_against_root_not_cwd(
    project: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    decoy = elsewhere / ".nexus" / "instincts"
    decoy.mkdir(parents=True)
    (decoy / "batched-tests.yaml").write_bytes(b"decoy")
    monkeypatch.chdir(elsewhere)
    rel = ".nexus/instincts/batched-tests.yaml"
    before = _target(project).read_bytes()
    code = run(
        project, "propose", "--id", "CAND-1", "--approach", APPROACH, "--target", rel
    )
    assert code == 0
    _target(project).write_bytes(before + b"edit\n")
    assert _reject(project) == 0
    assert _target(project).read_bytes() == before
    assert (decoy / "batched-tests.yaml").read_bytes() == b"decoy"


def test_target_outside_root_is_refused(
    project: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    other = tmp_path_factory.mktemp("other") / "f.yaml"
    other.write_bytes(b"x")
    for target in (str(other), "../" + other.parent.name + "/f.yaml"):
        code = run(
            project, "propose", "--id", "CAND-1", "--approach", "x", "--target", target
        )
        assert code == 2


@pytest.mark.parametrize(
    "damage",
    [
        '{"schema": "nexus-ledger-index/2", "rejected": {}}',
        '{"schema": "nexus-ledger-index/1", "rejected": {',
        "[]",
    ],
)
def test_damaged_index_is_rebuilt_from_the_ledger_not_replaced(
    project: Path, damage: str
) -> None:
    _propose_and_edit(project)
    assert _reject(project) == 0
    idx = _ledger_dir(project) / "rejected-index.json"
    idx.write_text(damage, encoding="utf-8")
    _target(project).write_bytes(b"id: second\n")
    assert (
        run(
            project,
            "propose",
            "--id",
            "CAND-2",
            "--approach",
            "second approach",
            "--target",
            str(_target(project)),
        )
        == 0
    )
    assert _reject(project, "CAND-2") == 0
    rebuilt = json.loads(idx.read_text(encoding="utf-8"))
    assert rebuilt["schema"] == "nexus-ledger-index/1"
    assert {v["id"] for v in rebuilt["rejected"].values()} == {"CAND-1", "CAND-2"}
    assert (_ledger_dir(project) / "rejected-index.json.bak").read_text() == damage
    assert run(project, "check", "--approach", APPROACH) == 3  # prior rejection kept


def test_write_atomic_replaces_whole_file_and_cleans_up_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "d" / "f.json"
    ledger.write_atomic(path, b"one")
    ledger.write_atomic(path, b"two")
    assert path.read_bytes() == b"two"

    def boom(src: str, dst: object) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(ledger.os, "replace", boom)
    with pytest.raises(OSError):
        ledger.write_atomic(path, b"three")
    assert path.read_bytes() == b"two"
    assert [p.name for p in path.parent.iterdir()] == ["f.json"]


def test_lock_is_exclusive_between_holders(project: Path) -> None:
    store = ledger.Store(project)
    with store.lock(), pytest.raises(OSError), store.lock(timeout=0.2):
        pass
    with store.lock(timeout=0.2):  # released, so it can be taken again
        pass


def test_wrong_shape_and_non_utf8_state_is_reported_not_a_crash(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    led = _ledger_dir(project)
    led.mkdir(parents=True)
    bad = bytes([0xFF, 0xFE, 0x0A])
    good = json.dumps({"schema": "nexus-ledger/1", "id": "A", "event": "accepted"})
    (led / "proposals.jsonl").write_bytes(b"[1, 2]\n" + bad + good.encode() + b"\n")
    (led / "rejected-index.json").write_text("[]", encoding="utf-8")
    kdir = project / ".nexus" / "knowledge"
    kdir.mkdir(parents=True)
    (kdir / "a.json").write_text("[]", encoding="utf-8")
    (kdir / "b.json").write_bytes(bad)
    recs, notes = ledger.Store(project).records()
    assert [r["id"] for r in recs] == ["A"] and len(notes) == 2
    assert run(project, "check", "--approach", APPROACH) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "unverified"
    assert run(project, "knowledge") == 0
    out = json.loads(capsys.readouterr().out)
    assert out["entries"] == [] and len(out["skipped"]) == 2
