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
