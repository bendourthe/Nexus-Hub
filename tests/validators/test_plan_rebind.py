"""Run rebind (`record rebind`) for schema-1 run records.

Disposable repositories, a throwaway runs directory and synthetic prompt captures prove local
behavior only. They are not genuine production authority. The captures stand in for the host
prompt-submit hook the way the other one-plan fixtures do: a round only approves after its exact
line arrives as a whole prompt rendered later than the page.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

from .test_check_plan_completion import (  # noqa: F401
    PLAN_REL,
    SESSION,
    Fixture,
    _build,
    _git,
    _isolated_git_config,
    _resign,
)

# Fixture imports initialize the repository script path before runtime modules.
# isort: split
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import approval_page  # noqa: E402

NEW = "claude-new-session"
SECTION = "\n## Owner Display Contract\n\nThe owner corrected the display wording.\n"


@pytest.fixture
def run(tmp_path):
    return _build(tmp_path)


def _record(fx: Fixture, path: Path | None = None) -> dict:
    return json.loads((path or fx.record_path()).read_text(encoding="utf-8"))


def _reason(result) -> str:
    return next(
        (line.split(": ", 1)[1] for line in result.stdout.splitlines() if line.startswith("reason: ")), ""
    )


def _preds(fx: Fixture, session: str) -> dict:
    result = fx.run("check", PLAN_REL, "--session", session, "--json")
    line = next(row for row in result.stdout.splitlines() if row.startswith("{"))
    return json.loads(line)["predicates"]


def _rebind(fx: Fixture, session: str = NEW, *extra: str):
    line = fx.paste(session, "--action", "rebind", *extra)
    return fx.run("record", "rebind", PLAN_REL, "--session", session, "--text", line, *extra)


ANCHOR_SEAM = Path(__file__).resolve().parents[1] / "fixtures" / "anchor_seam"
APPROVED_URL = "https://github.com/acme/demo.git"


def _install_anchor(fx: Fixture, remote: Path | None = None) -> Path:
    """Answer the anchor lookup for the approved push URL from a local bare repository (see the seam)."""
    log = fx.tmp / "anchor.log"
    existing = [p for p in fx.env.get("PYTHONPATH", "").split(os.pathsep) if p]
    fx.env.update(
        PYTHONPATH=os.pathsep.join([str(ANCHOR_SEAM), *existing]),
        NEXUS_TEST_ANCHOR_REMOTE=str(remote or fx.remote),
        NEXUS_TEST_SCRIPTS_DIR=str(Path(__file__).resolve().parents[2] / "scripts"),
        NEXUS_TEST_ANCHOR_LOG=str(log),
    )
    return log


def _publish_develop(fx: Fixture, commit: str | None) -> None:
    """Move the protected target branch of the approved repository."""
    if commit is None:
        _git(fx.work, "push", "-q", str(fx.remote), ":refs/heads/develop")
    else:
        _git(fx.work, "push", "-q", "-f", str(fx.remote), f"{commit}:refs/heads/develop")
    _install_anchor(fx)


def _replayed(fx: Fixture) -> dict:
    """The Nexus-AI shape: develop is rewritten (same trees, new ids) and the work is replayed onto it."""
    work = fx.work
    start, old_tip = _git(work, "rev-parse", "HEAD~1"), _git(work, "rev-parse", "HEAD")
    tree = _git(work, "rev-parse", f"{start}^{{tree}}")
    rewritten = _git(work, "commit-tree", tree, "-m", "start (rewritten history)")
    _publish_develop(fx, rewritten)
    _git(work, "checkout", "-q", "-b", "codex/replayed", rewritten)
    _git(work, "cherry-pick", old_tip)
    return {"start": start, "old_tip": old_tip, "rewritten": rewritten, "new_tip": _git(work, "rev-parse", "HEAD")}


def _retire_and_recreate(fx: Fixture) -> Path:
    """What a user had to do before rebind: retire the original, create a new record in another session."""
    retired = fx.run("record", "retire", PLAN_REL, "--session", SESSION)
    assert retired.returncode == 0, retired.stdout + retired.stderr
    approvals = fx.approvals()
    fx.paste(NEW, "--approvals", str(approvals))
    created = fx.run("record", "create", PLAN_REL, "--session", NEW, "--approvals", str(approvals))
    assert created.returncode == 0, created.stdout + created.stderr
    return next((fx.runs / "retired").glob("*.json"))


# --------------------------------------------------------------------------- session


def test_session_only_rebind_keeps_every_saved_field_and_the_new_session_checks(run):
    before = _record(run)
    result = _rebind(run)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("REBOUND plan v0.2.0 ") and "kind session" in result.stdout
    after = _record(run)
    for name in ("approvals", "nonce", "created", "cleanup", "blockers", "pause", "start_head", "plan_sha256", "repo"):
        assert after[name] == before[name], name
    assert after["session_id"] == NEW
    (entry,) = after["rebinds"]
    assert entry["kind"] == "session" and entry["start"] is None and entry["from_session"] == SESSION
    assert after["continuations"][entry["continuation_index"]]["page"]["action"] == "rebind"
    assert run.check(NEW).stdout.startswith("PLAN COMPLETE")
    assert "ignored" in run.check(SESSION).stderr  # the old session no longer owns the record


def test_a_plan_edited_record_is_adopted_and_amended_from_the_new_session(run):
    plan = (run.work / PLAN_REL).read_text(encoding="utf-8")
    run.write(PLAN_REL, plan.rstrip("\n") + "\n" + SECTION)
    assert run.check(SESSION).stdout.splitlines()[0] == "BLOCKED: record-tampered"
    stuck = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "amend-plan")
    assert _reason(stuck) == "session-mismatch"  # the new session cannot amend a record it does not own
    assert _rebind(run).returncode == 0
    line = run.paste(NEW, "--action", "amend-plan")
    amended = run.run("record", "amend-plan", PLAN_REL, "--session", NEW, "--text", line)
    assert amended.returncode == 0, amended.stdout + amended.stderr
    assert run.check(NEW).stdout.startswith("PLAN COMPLETE")


def test_dry_run_prints_what_changes_and_writes_nothing(run):
    before = run.record_path().read_bytes()
    snapshot = sorted(path.name for path in run.runs.rglob("*"))
    result = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    out = result.stdout
    for text in ("rebind-preview " + PLAN_REL, "source live ", "branch unchanged (feat/v0.2.0-demo)",
                 "start unchanged (not mapped)", "displaces none", "unsigned-move repo_root ",
                 "plan-state matches-current yes", "unchanged approvals nonce created cleanup blockers pause",
                 "DRY RUN: nothing written"):
        assert text in out, text
    assert run.record_path().read_bytes() == before
    assert sorted(path.name for path in run.runs.rglob("*")) == snapshot  # no pending round, no moved file


def test_render_page_shows_the_paste_line_and_the_authority_limits(run):
    page = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--page").stdout
    assert "Approve the displayed run rebind for /implement v0.2.0 (approval " in page
    for text in ("What this moves", "What approving does not grant", "A different repository or push remote",
                 "Cleanup of the new branch unless the saved cleanup scope already names it"):
        assert text in page, text
    assert approval_page.plain_line("rebind", "v0.2.0", "ABCDEFGH").startswith("Approve the displayed run rebind")
    assert "rebind" in approval_page.ACTIONS


# --------------------------------------------------------------------------- capture


def test_refused_without_a_captured_approval(run):
    before = run.record_path().read_bytes()
    run.capture(NEW, f"/implement {PLAN_REL}", at=0.0)
    line = run.render(NEW, "--action", "rebind")
    no_capture = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--text", line)
    assert no_capture.returncode != 0 and _reason(no_capture) == "approval-not-captured"
    run.capture(NEW, line.replace("approval ", "approval X"))
    wrong = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--text", line)
    assert _reason(wrong) == "approval-not-captured"
    assert run.record_path().read_bytes() == before


def test_a_paste_in_another_session_cannot_consume_the_round(run):
    run.paste(NEW, "--action", "rebind")
    line = run.render(NEW, "--action", "rebind")
    run.capture("someone-else", f"/implement {PLAN_REL}", at=0.0)
    run.capture("someone-else", line)
    result = run.run("record", "rebind", PLAN_REL, "--session", "someone-else", "--text", line)
    assert result.returncode != 0 and _reason(result) == "session-mismatch"
    assert _record(run)["session_id"] == SESSION


def test_a_captured_round_is_single_use(run):
    line = run.paste(NEW, "--action", "rebind")
    first = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--text", line)
    assert first.returncode == 0, first.stdout + first.stderr
    again = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--text", line)
    assert again.returncode != 0 and _reason(again) in {"code-used", "not-rendered"}
    assert len(_record(run)["rebinds"]) == 1


# --------------------------------------------------------------------------- branch and start


def test_branch_rebind_maps_the_start_and_counts_replayed_work_against_the_original_start(run):
    shape = _replayed(run)
    before = _preds(run, SESSION)
    assert before["task.T001"] == "cannot-verify"  # the saved start is not part of this history
    result = _rebind(run, NEW, "--branch", "codex/replayed", "--replay-of", shape["old_tip"])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "kind branch+start" in result.stdout
    record = _record(run)
    (entry,) = record["rebinds"]
    assert record["start_head"] == shape["start"]  # the signed original is untouched
    assert entry["source_branch"] == "codex/replayed" and entry["from_source_branch"] == "feat/v0.2.0-demo"
    assert entry["start"]["mapped"] == shape["rewritten"] and entry["start"]["proof"] == "equal-tree"
    assert entry["start"]["anchor_tip"] == shape["rewritten"] and entry["start"]["candidates"] == 1
    assert entry["replay"] == {"old_tip": shape["old_tip"], "commits": 1, "final_tree_equal": True}
    assert record["approvals"]["source_branch"] == "feat/v0.2.0-demo"  # saved approvals are not rewritten
    after = _preds(run, NEW)
    assert after["task.T001"] == "met" and after["task.T002"] == "met"


def test_the_nexus_ai_shape_end_to_end(run):
    """Retire plus create left 128 of 138 tasks unmet; rebind, then amend-plan, then check counts the work."""
    shape = _replayed(run)
    plan = (run.work / PLAN_REL).read_text(encoding="utf-8")
    run.write(PLAN_REL, plan.rstrip("\n") + "\n" + SECTION)
    retired = _retire_and_recreate(run)
    replacement = _record(run)
    assert replacement["start_head"] != shape["start"]
    assert _preds(run, NEW)["task.T001"] == "unmet"  # nothing happened after the new start
    original_bytes = retired.read_bytes()
    result = _rebind(run, NEW, "--source", retired.name, "--branch", "codex/replayed", "--replay-of", shape["old_tip"])
    assert result.returncode == 0, result.stdout + result.stderr
    assert retired.read_bytes() == original_bytes  # the retired original is never touched
    record = _record(run)
    assert record["nonce"] == _record(run, retired)["nonce"] and record["session_id"] == NEW
    assert record["rebinds"][0]["source"]["kind"] == "retired"
    assert record["rebinds"][0]["displaced"]["nonce"] == replacement["nonce"]
    assert len(list((run.runs / "retired").glob("*.json"))) == 2  # the original and the displaced replacement
    assert run.check(NEW).stdout.splitlines()[0] == "BLOCKED: record-tampered"  # the plan was edited
    line = run.paste(NEW, "--action", "amend-plan")
    assert run.run("record", "amend-plan", PLAN_REL, "--session", NEW, "--text", line).returncode == 0
    after = _preds(run, NEW)
    assert after["task.T001"] == "met" and after["task.T002"] == "met"


def test_the_branch_must_be_the_checked_out_one_and_not_protected(run):
    _replayed(run)
    assert _reason(run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind",
                           "--branch", "somewhere-else")) == "rebind-branch-not-checked-out"
    _git(run.work, "checkout", "-q", "-B", "develop")
    assert _reason(run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind",
                           "--branch", "develop")) == "rebind-branch-protected"


def test_a_branch_another_live_run_names_is_refused(run):
    _replayed(run)
    other = {"schema": 1, "nonce": "f" * 32, "approvals": {"source_branch": "codex/replayed"}}
    (run.runs / ("a" * 64 + ".json")).write_text(json.dumps(other), encoding="utf-8")
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--branch", "codex/replayed")
    assert _reason(result) == "rebind-branch-claimed"


def test_the_start_proof_refuses_unrelated_target_history(run):
    _replayed(run)
    root = _git(run.work, "commit-tree", _git(run.work, "rev-parse", "HEAD^{tree}"), "-m", "unrelated root")
    _publish_develop(run, root)
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--branch", "codex/replayed")
    assert _reason(result) == "rebind-unrelated-history"


def test_the_start_proof_refuses_a_target_without_the_baseline_content(run):
    shape = _replayed(run)
    squashed = _git(run.work, "commit-tree", _git(run.work, "rev-parse", f"{shape['old_tip']}^{{tree}}"), "-m", "squashed base")
    _publish_develop(run, squashed)
    _git(run.work, "checkout", "-q", "-B", "codex/replayed", squashed)
    run.write("more.txt", "more\n")
    _git(run.work, "add", "-A")
    _git(run.work, "commit", "-q", "-m", "more work")
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--branch", "codex/replayed")
    assert _reason(result) == "rebind-start-unproven"


def test_a_local_commit_with_the_right_tree_that_is_not_on_the_remote_is_not_accepted(run):
    shape = _replayed(run)
    local_only = _git(run.work, "commit-tree", _git(run.work, "rev-parse", f"{shape['start']}^{{tree}}"),
                      "-p", shape["rewritten"], "-m", "forged baseline")
    _git(run.work, "checkout", "-q", "-B", "codex/replayed", local_only)
    _git(run.work, "cherry-pick", shape["old_tip"])
    # Remote develop stays at the rewritten start, whose tree also matches, so only the older
    # commit qualifies; the forged local commit is not an ancestor of the remote tip.
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--branch", "codex/replayed")
    assert result.returncode == 0
    entry_start = _record_start(run, "codex/replayed")
    assert entry_start["mapped"] == shape["rewritten"] and entry_start["mapped"] != local_only


def _record_start(fx: Fixture, branch: str) -> dict:
    line = fx.paste(NEW, "--action", "rebind", "--branch", branch)
    assert fx.run("record", "rebind", PLAN_REL, "--session", NEW, "--text", line, "--branch", branch).returncode == 0
    return _record(fx)["rebinds"][-1]["start"]


def test_the_anchor_must_be_reachable(run):
    _replayed(run)
    _publish_develop(run, None)
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--branch", "codex/replayed")
    assert _reason(result) == "rebind-anchor-unavailable"


def test_a_replay_ref_that_looks_like_an_option_is_refused(run):
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--replay-of", "--output=x")
    assert result.returncode != 0
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--replay-of=-x")
    assert _reason(result) == "rebind-replay-unavailable"


def test_a_replay_that_differs_is_refused(run):
    shape = _replayed(run)
    _git(run.work, "checkout", "-q", "-B", "old-variant", shape["start"])
    run.write("src/a.txt", "changed differently\n")
    _git(run.work, "add", "-A")
    _git(run.work, "commit", "-q", "-m", "variant")
    variant = _git(run.work, "rev-parse", "HEAD")
    _git(run.work, "checkout", "-q", "codex/replayed")
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind",
                     "--branch", "codex/replayed", "--replay-of", variant)
    assert _reason(result) == "rebind-replay-mismatch"


# --------------------------------------------------------------------------- tamper and drift


def _rebound(run) -> dict:
    shape = _replayed(run)
    assert _rebind(run, NEW, "--branch", "codex/replayed").returncode == 0
    return shape


def _tampered(run, session: str = NEW) -> bool:
    return run.check(session).stdout.splitlines()[0] == "BLOCKED: record-tampered"


def test_editing_the_rebind_history_without_the_secret_is_tampering(run):
    _rebound(run)
    record = _record(run)
    record["rebinds"][0]["source_branch"] = "main"
    run.record_path().write_text(json.dumps(record), encoding="utf-8")
    assert _tampered(run)


@pytest.mark.parametrize("change", ["mapped", "delete-entry", "session", "start-head", "drop-continuation", "page-hash"])
def test_a_re_signed_rebind_history_that_no_longer_links_is_still_tampering(run, monkeypatch, change):
    _rebound(run)
    record = _record(run)
    if change == "mapped":
        record["rebinds"][0]["start"]["mapped"] = "1" * 40
    elif change == "delete-entry":
        del record["rebinds"]
    elif change == "session":
        record["session_id"] = "intruder"
    elif change == "start-head":
        record["start_head"] = "2" * 40
    elif change == "drop-continuation":
        record["continuations"] = []
        del record["continuation_format"]
    else:
        record["rebinds"][0]["page_sha256"] = "3" * 64
    try:
        _resign(run, record, monkeypatch)
    except Exception as exc:  # the signer itself refuses a broken continuation history
        assert "continuation-provenance-invalid" in str(exc) and change in {"session", "drop-continuation"}
        return
    assert _tampered(run, record["session_id"])


def test_an_older_reader_without_the_rebind_protocol_fails_closed(run, monkeypatch):
    _rebound(run)
    import importlib.util

    from .test_check_plan_completion import CHECKER

    spec = importlib.util.spec_from_file_location("cpc_old_reader", CHECKER)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    monkeypatch.delattr(module._minor_module(), "REBIND_PROTOCOL")
    with pytest.raises(module.MinorConflict):
        module._sign(_record(run), (run.runs / ".secret").read_bytes())


def test_the_write_guard_keeps_the_history_append_only(run, monkeypatch):
    import importlib.util

    from .test_check_plan_completion import CHECKER

    spec = importlib.util.spec_from_file_location("cpc_write_guard", CHECKER)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    previous = {"rebinds": [{"continuation_index": 0}], "continuations": [{}]}
    module._check_rebind_write(previous, copy.deepcopy(previous))
    with pytest.raises(module.MinorConflict):
        module._check_rebind_write(previous, {"continuations": [{}]})
    with pytest.raises(module.MinorConflict):
        module._check_rebind_write(previous, {"rebinds": [{"continuation_index": 0}, {"continuation_index": 5}],
                                              "continuations": [{}, {}]})


def test_a_mapped_start_that_leaves_the_branch_reads_cannot_verify_never_met(run):
    _rebound(run)
    assert _preds(run, NEW)["task.T001"] == "met"
    unrelated = _git(run.work, "commit-tree", _git(run.work, "rev-parse", "HEAD^{tree}"), "-m", "replaced history")
    _git(run.work, "checkout", "-q", "--detach", unrelated)  # same files, but the mapped commit is not an ancestor
    preds = _preds(run, NEW)
    assert preds["task.T001"] == "cannot-verify" and preds["task.T002"] == "cannot-verify"
    assert "no longer part of this branch" in run.check(NEW).stderr


# --------------------------------------------------------------------------- retired sources and guards


def _retired_original(run) -> Path:
    assert run.run("record", "retire", PLAN_REL, "--session", SESSION).returncode == 0
    return next((run.runs / "retired").glob("*.json"))


def test_a_retired_record_is_revived_from_a_copy_and_stays_in_the_retired_folder(run):
    retired = _retired_original(run)
    before = retired.read_bytes()
    assert not list(run.runs.glob("*.json"))
    result = _rebind(run, NEW, "--source", retired.name)
    assert result.returncode == 0, result.stdout + result.stderr
    assert retired.read_bytes() == before and retired.exists()
    record = _record(run)
    assert record["nonce"] == json.loads(before)["nonce"] and record["rebinds"][0]["source"]["sha256"] == hashlib.sha256(before).hexdigest()
    assert record["rebinds"][0]["source"]["kind"] == "retired"


def test_the_source_must_be_chosen_when_only_retired_records_exist(run):
    _retired_original(run)
    result = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--dry-run")
    assert "candidate retired " in result.stdout and _reason(result) == "rebind-source-ambiguous"


def test_a_completed_source_is_refused(run, monkeypatch):
    record = _record(run)
    record["completed"] = {"at": "2026-12-01T00:00:00+00:00", "head": "0" * 40}
    _resign(run, record, monkeypatch)
    retired = _retired_original(run)
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--source", retired.name)
    assert _reason(result) == "rebind-source-completed"


def test_the_same_run_completed_elsewhere_is_refused(run, monkeypatch):
    retired = _retired_original(run)
    finished = json.loads(retired.read_text(encoding="utf-8"))
    finished["completed"] = {"at": "2026-12-01T00:00:00+00:00", "head": "0" * 40}
    (run.runs / "retired" / ("b" * 64 + ".1700000000." + "c" * 16 + ".json")).write_text(json.dumps(finished), encoding="utf-8")
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--source", retired.name)
    assert _reason(result) == "rebind-nonce-completed"


def test_the_same_run_live_elsewhere_is_refused(run):
    retired = _retired_original(run)
    (run.runs / ("d" * 64 + ".json")).write_bytes(retired.read_bytes())
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--source", retired.name)
    assert _reason(result) == "rebind-nonce-live-elsewhere"


def test_a_newer_record_owned_by_another_session_is_not_displaced(run):
    retired = _retired_original(run)
    approvals = run.approvals()
    run.paste("third-session", "--approvals", str(approvals))
    assert run.run("record", "create", PLAN_REL, "--session", "third-session", "--approvals", str(approvals)).returncode == 0
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--source", retired.name)
    assert _reason(result) == "rebind-target-occupied"
    auto = run.run("record", "render", PLAN_REL, "--session", "auto", "--action", "rebind", "--source", retired.name)
    assert _reason(auto) == "rebind-session-required"


def test_a_different_push_remote_is_refused(run):
    _git(run.work, "remote", "set-url", "--push", "origin", "https://github.com/acme/demo")
    assert _reason(run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind")) == "rebind-remote-mismatch"


# --------------------------------------------------------------------------- interplay


def test_closing_classes_can_be_added_after_a_rebind(run):
    assert _rebind(run).returncode == 0
    line = run.paste(NEW, "--action", "add-class", "--class", "carry-gaps")
    added = run.run("record", "add-class", PLAN_REL, "--session", NEW, "--class", "carry-gaps", "--text", line)
    assert added.returncode == 0, added.stdout + added.stderr
    record = _record(run)
    assert len(record["rebinds"]) == 1 and any(c["class"] == "carry-gaps" for c in record["approvals"]["classes"])
    assert not _tampered(run)
