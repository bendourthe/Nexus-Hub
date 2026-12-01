"""Conditional decline uses captured, bounded native authority, never a skip flag."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_plan_completion as ck
import approval_binding
import completion_minor as cm


@pytest.fixture
def decline(tmp_path, monkeypatch, request):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty-config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    work, remote = tmp_path / "work", tmp_path / "remote.git"
    work.mkdir()

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(work), *args], text=True
        ).strip()

    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    git("init", "-q", "-b", "develop")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    plan = "docs/releases/v0/v0.2/plans/v0.2.0-demo.md"
    evidence = "docs/releases/v0/v0.2/development/result.json"
    proof_reference = " Cite `result.json`." if getattr(request, "param", False) else ""
    text = (
        "# Plan\n\n**Version**: v0.2.0\n**Slug**: demo\n\n## Phase 1\n\n"
        "- [x] T001 Admit candidate src/catalog.json\n\n**Prompt**:\n"
        "> Run only if at least one slot passed every gate. Update `src/catalog.json`."
        f"{proof_reference}\n\n"
        "- [x] T002 Record decision docs/decision.md\n\n**Prompt**:\n"
        "> On a full decline, stop after the merge: no tag, per the owner's release decision.\n"
    )
    for rel, value in ((plan, text), ("src/catalog.json", "{}\n")):
        path = work / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "baseline")
    start = git("rev-parse", "HEAD")
    git("checkout", "-qb", "feat/demo")
    proof = work / evidence
    proof.parent.mkdir(parents=True, exist_ok=True)
    proof.write_text('{"gate":"HOLD","admittedSlots":[]}\n', encoding="utf-8")
    (work / "docs/decision.md").write_text(
        "Declined: runtime gate HOLD.\n", encoding="utf-8"
    )
    git("add", ".")
    git("commit", "-qm", "record decline")
    head = git("rev-parse", "HEAD")
    git("checkout", "-q", "develop")
    git("merge", "--no-ff", "-qm", "merge", "feat/demo")
    merge = git("rev-parse", "HEAD")
    git("remote", "add", "origin", str(remote))
    git("push", "-q", "origin", "develop")
    ctx = ck.Context(str(work / plan), ck.Budget(20))
    view = {
        "schema": 2,
        "start_head": start,
        "plan_sha256": ctx.plan_hash(),
        "approvals": {
            "repo": "acme/demo",
            "source_branch": "feat/demo",
            "target_branch": "develop",
            "tag": "v0.2.0",
        },
    }
    request = {
        "outcome": "declined",
        "plan_sha256": ctx.plan_hash(),
        "condition": "Runtime gate HOLD; zero slots admitted.",
        "tasks": ["T001"],
        "head": head,
        "merge": merge,
        "evidence": [
            {"path": evidence, "sha256": hashlib.sha256(proof.read_bytes()).hexdigest()}
        ],
    }
    pr = {
        "state": "MERGED",
        "headRefName": "feat/demo",
        "baseRefName": "develop",
        "headRefOid": head,
        "mergeCommit": {"oid": merge},
    }
    monkeypatch.setattr(ck, "_approved_remote_status", lambda *a: "met")
    monkeypatch.setattr(ck, "_pr_checks", lambda *a: "met")
    monkeypatch.setattr(
        ck,
        "_gh_json",
        lambda ctx, repo, *a: ck.GH_NOT_FOUND if a[0] == "release" else pr,
    )
    return SimpleNamespace(
        ctx=ctx, view=view, request=request, git=git, work=work, pr=pr
    )


def test_decline_binds_protected_inputs_and_committed_proof(decline):
    result = ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert result["protected_paths"] == ["src/catalog.json"]
    assert result["task_sha256"]["T001"]
    assert result["request"] == decline.request


@pytest.mark.parametrize(
    "change",
    [
        "unconditional",
        "unchecked",
        "duplicate",
        "no-evidence",
        "wrong-digest",
        "traversal",
        "wrong-plan",
        "wrong-head",
        "wrong-merge",
    ],
)
def test_invalid_disposition_is_refused(decline, change):
    req = json.loads(json.dumps(decline.request))
    if change == "unconditional":
        req["tasks"] = ["T002"]
    elif change == "unchecked":
        decline.ctx.tasks = [("T001", False, "src/catalog.json")]
    elif change == "duplicate":
        req["tasks"] *= 2
    elif change == "no-evidence":
        req["evidence"] = []
    elif change == "wrong-digest":
        req["evidence"][0]["sha256"] = "0" * 64
    elif change == "traversal":
        req["evidence"][0]["path"] = "../outside.json"
    elif change == "wrong-plan":
        req["plan_sha256"] = "0" * 64
    elif change == "wrong-head":
        req["head"] = "0" * 40
    elif change == "wrong-merge":
        req["merge"] = "0" * 40
    with pytest.raises(ValueError):
        ck.conditional_request(decline.ctx, decline.view, req)


def test_decline_cannot_hide_changed_catalog(decline):
    (decline.work / "src/catalog.json").write_text(
        '{"admitted":true}\n', encoding="utf-8"
    )
    decline.git("add", ".")
    decline.git("commit", "-qm", "changed catalog")
    with pytest.raises(ValueError, match="protected"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)


@pytest.mark.parametrize("decline", [True], indirect=True)
def test_bound_release_proof_is_not_an_unchanged_application_input(decline):
    assert "Cite `result.json`" in decline.ctx.text
    result = ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert result["protected_paths"] == ["src/catalog.json"]


@pytest.mark.parametrize("state", ["unmet", "cannot-verify"])
def test_decline_keeps_remote_and_green_check_requirements(decline, monkeypatch, state):
    monkeypatch.setattr(ck, "_pr_checks", lambda *a: state)
    with pytest.raises(ValueError):
        ck.conditional_request(decline.ctx, decline.view, decline.request)


def test_decline_rejects_a_release_tag(decline):
    decline.git("tag", "v0.2.0")
    with pytest.raises(ValueError, match="tag"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)


def test_local_restore_cannot_hide_admission_in_approved_merge(decline):
    path = decline.work / "src/catalog.json"
    path.write_text('{"admitted":true}\n', encoding="utf-8")
    decline.git("add", ".")
    decline.git("commit", "-qm", "admit candidate")
    merge = decline.git("rev-parse", "HEAD")
    decline.git("push", "-q", "origin", "develop")
    decline.request.update(head=merge, merge=merge)
    decline.pr.update(headRefOid=merge, mergeCommit={"oid": merge})
    path.write_text("{}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="protected"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)


def test_index_removal_cannot_hide_a_protected_basename(decline):
    path = decline.work / "src/binding.json"
    path.write_text('{"admitted":true}\n', encoding="utf-8")
    decline.git("add", ".")
    decline.git("commit", "-qm", "add referenced binding")
    merge = decline.git("rev-parse", "HEAD")
    decline.git("push", "-q", "origin", "develop")
    decline.request.update(head=merge, merge=merge)
    decline.pr.update(headRefOid=merge, mergeCommit={"oid": merge})
    decline.ctx.text = decline.ctx.text.replace(
        "Update `src/catalog.json`.", "Update `src/catalog.json` and `binding.json`."
    )
    assert "`binding.json`" in decline.ctx.text
    decline.request["plan_sha256"] = decline.ctx.plan_hash()
    decline.view["plan_sha256"] = decline.ctx.plan_hash()
    decline.git("rm", "--cached", "-q", "src/binding.json")
    with pytest.raises(ValueError, match="protected"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)


def test_later_approved_member_can_update_the_same_protected_catalog(decline, monkeypatch):
    binding = ck.conditional_request(decline.ctx, decline.view, decline.request)
    decline.view['approvals']['conditional_outcome'] = ck.conditional_capture(
        {'page': {'conditional_outcome': binding}, 'pasted': 'Approve fixture'})
    prior_merge = decline.request['merge']
    path = decline.work / 'src/catalog.json'
    path.write_text('{"laterApprovedModel":true}\n', encoding='utf-8')
    decline.git('add', '.')
    decline.git('commit', '-qm', 'later approved member')
    later = decline.git('rev-parse', 'HEAD')
    decline.git('push', '-q', 'origin', 'develop')
    decline.view['successors'] = [{'version': 'v0.2.1', 'source_branch': 'feat/later',
                                  'target_branch': 'develop', 'start_head': prior_merge}]
    original = ck._gh_json
    def gh(ctx, repo, *args):
        if args[:3] == ('pr', 'view', 'feat/later'):
            return {'state': 'MERGED', 'headRefName': 'feat/later', 'baseRefName': 'develop',
                    'headRefOid': later, 'mergeCommit': {'oid': later}}
        return original(ctx, repo, *args)
    monkeypatch.setattr(ck, '_gh_json', gh)
    successors = decline.view.pop('successors')
    assert ck.conditional_status(decline.ctx, decline.view)[0] == 'cannot-verify'
    decline.view['successors'] = successors
    successors[0]['target_branch'] = 'main'
    assert ck.conditional_status(decline.ctx, decline.view)[0] == 'cannot-verify'
    successors[0]['target_branch'] = 'develop'
    monkeypatch.setattr(ck, '_pr_checks', lambda ctx, repo, branch, *a: 'unmet' if branch == 'feat/later' else 'met')
    assert ck.conditional_status(decline.ctx, decline.view)[0] == 'cannot-verify'
    monkeypatch.setattr(ck, '_pr_checks', lambda *a: 'met')
    assert ck.conditional_status(decline.ctx, decline.view)[0] == 'met'
    path.write_text('{}\n', encoding='utf-8')
    assert ck.conditional_status(decline.ctx, decline.view)[0] == 'cannot-verify'


def test_no_disposition_preserves_ordinary_release_behavior(decline, monkeypatch):
    assert ck.conditional_status(decline.ctx, decline.view) == ("n/a", None)
    for name in (
        "_tag_status",
        "_changelog_status",
        "_release_status",
        "_main_contains",
    ):
        monkeypatch.setattr(ck, name, lambda *args: "unmet")
    results = dict(ck.evaluate(decline.ctx, decline.view)[0])
    for name in ("release.tag", "release.changelog", "release.github", "release.main"):
        assert results[name] == "unmet"
    assert "release.disposition" not in results


def test_captured_decline_cannot_authorize_a_release(decline, monkeypatch):
    monkeypatch.setattr(
        approval_binding, "full_access_authorization", lambda *args: True
    )
    decline.view["approvals"]["classes"] = [{"class": "release"}]
    decline.view["approvals"]["conditional_outcome"] = {"request": decline.request}
    with pytest.raises(ValueError, match="does not authorize a release"):
        approval_binding.authorization(decline.view, "release", {})


def test_release_appearing_after_capture_invalidates_decline(decline, monkeypatch):
    binding = ck.conditional_request(decline.ctx, decline.view, decline.request)
    decline.view["approvals"]["conditional_outcome"] = ck.conditional_capture(
        {"page": {"conditional_outcome": binding}, "pasted": "Approve fixture"}
    )
    original = ck._gh_json
    monkeypatch.setattr(
        ck,
        "_gh_json",
        lambda ctx, repo, *args: (
            {"tagName": "v0.2.0"}
            if args[0] == "release"
            else original(ctx, repo, *args)
        ),
    )
    assert ck.conditional_status(decline.ctx, decline.view)[0] == "cannot-verify"


def test_signed_disposition_is_rechecked_after_capture(decline):
    binding = ck.conditional_request(decline.ctx, decline.view, decline.request)
    receipt = ck.conditional_capture(
        {"page": {"conditional_outcome": binding}, "pasted": "Approve fixture"}
    )
    decline.view["approvals"]["conditional_outcome"] = receipt
    assert ck.conditional_status(decline.ctx, decline.view)[0] == "met"
    receipt["protected_paths"] = []
    assert ck.conditional_status(decline.ctx, decline.view)[0] == "cannot-verify"


def test_unsigned_blocker_answer_is_not_disposition_authority(decline):
    decline.view["blockers"] = [
        {"open": False, "answer_text": "Approve", "request": decline.request}
    ]
    assert ck.conditional_status(decline.ctx, decline.view) == ("n/a", None)


def test_evidence_requiring_native_archive_link_repair_is_refused(decline):
    path = "docs/decline-proof.md"
    target = decline.work / path
    target.write_text(
        "[plan](releases/v0/v0.2/plans/v0.2.0-demo.md)\n", encoding="utf-8"
    )
    decline.git("add", ".")
    decline.git("commit", "-qm", "record linked proof")
    merge = decline.git("rev-parse", "HEAD")
    decline.git("push", "-q", "origin", "develop")
    decline.request.update(
        head=merge,
        merge=merge,
        evidence=[
            {
                "path": path,
                "sha256": hashlib.sha256(
                    ck._conditional_blob(decline.ctx, merge, path)
                ).hexdigest(),
            }
        ],
    )
    decline.pr.update(headRefOid=merge, mergeCommit={"oid": merge})
    with pytest.raises(ValueError, match="archive repair"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)


@pytest.mark.parametrize("technical_blocker, legacy", [(False, False), (True, False), (False, True)])
def test_native_capture_archive_and_recheck(tmp_path, monkeypatch, technical_blocker, legacy):
    from .test_completion_minor_record import Minor, SESSION, _git
    from .test_gap_migration_and_archive import LINK_CHECKER

    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty-config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    minor = Minor(tmp_path, monkeypatch)
    tree = "docs/releases/v0/v0.5"
    rel = tree + "/plans/v0.5.2-alpha.md"
    (minor.work / (tree + "/plans/v0.5.10-omega.md")).unlink()
    plan = (
        "# Plan\n\n**Version**: v0.5.2\n**Slug**: alpha\n**Status**: queued\n\n## Phase 1\n\n"
        "- [ ] T001 Admit candidate src/catalog.json\n\n**Prompt**:\n"
        "> Run only if at least one slot passed every gate. Update `src/catalog.json`.\n\n"
        "- [ ] T002 Record decision docs/decision.md\n\n**Prompt**:\n"
        "> On a full decline, stop after the merge: no tag, per the owner's release decision.\n"
    )

    legacy_entry = ""
    if legacy:
        from .test_legacy_gap_provenance import FROZEN_PLAN, ENTRY
        plan = plan.replace("## Phase 1\n", "## Phase 1: Preflight\n")
        plan += "\n#### 1.3" + FROZEN_PLAN.split("#### 1.1", 1)[1]
        legacy_entry = ENTRY.replace("#### DF-2", "#### DF-1")
        legacy_entry = "\n".join(line for line in legacy_entry.splitlines() if "**Scope disposition**" not in line) + "\n"
        approvals = minor.approvals
        def legacy_approvals(*extra):
            path = approvals(*extra)
            spec = json.loads(path.read_text(encoding="utf-8"))
            next(c for c in spec["classes"] if c["class"] == "gap-migration")["bound"] = ["v0.5#DF-1"]
            path.write_text(json.dumps(spec), encoding="utf-8")
            return path
        monkeypatch.setattr(minor, "approvals", legacy_approvals)

    def write(path, text):
        target = minor.work / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    write(rel, plan)
    write("src/catalog.json", "{}\n")
    minor.commit("freeze conditional plan")
    _git(minor.work, "checkout", "-q", "develop")
    _git(minor.work, "merge", "--ff-only", "-q", "main")
    minor.publish("main", "develop")
    created = minor.create()
    assert created.returncode == 0, created.stdout + created.stderr
    original = minor.record()
    if legacy:
        started = minor.run("record", "member-start", "--minor", "v0.5", "--member", "v0.5.2", "--session", SESSION, "--head", original["start_head"])
        assert started.returncode == 0, started.stdout + started.stderr
        original = minor.record()
    member = original["members"][0]
    branch = member["source_branch"]
    _git(minor.work, "checkout", "-qb", branch)
    write(rel, plan.replace("- [ ]", "- [x]"))
    proof = tree + "/development/result.json"
    write(proof, '{"gate":"HOLD","admittedSlots":[]}\n')
    write("docs/decision.md", "Declined at runtime gate.\n")
    write("tests/test_decline.py", "def test_record():\n    assert 2 + 2 == 4\n")
    write(
        tree + "/known-gaps.md",
        "# Gaps\n\n**Status**: finalized\n**Open items**: 0\n\n## v0.5.2\n\n### Resolved\n",
    )
    if legacy:
        from .test_gap_migration_and_archive import ledger, section
        write(tree + "/known-gaps.md", ledger("v0.5", section("v0.5.2", 0, legacy_entry)))
    sections = "".join("## " + s + "\n\nDone.\n\n" for s in ck.REQUIRED_SECTIONS)
    sections = sections.replace(
        "## Full-suite testing and stabilization\n\nDone.",
        "## Full-suite testing and stabilization\n\n`pytest -q`: 3 passed, including tests/test_decline.py.",
    )
    write(
        tree + "/development/v0.5.2-last-phase-evidence.md", "# Evidence\n\n" + sections
    )
    minor.commit("record failed admission gate")
    head = _git(minor.work, "rev-parse", "HEAD")
    _git(minor.work, "checkout", "-q", "develop")
    _git(minor.work, "merge", "--no-ff", "-qm", "merge trial", branch)
    merge = _git(minor.work, "rev-parse", "HEAD")
    minor.publish("develop")
    minor.state["pr_by_branch"] = {
        branch: {
            "state": "MERGED",
            "merge_commit": merge,
            "headRefName": branch,
            "baseRefName": "develop",
            "headRefOid": head,
            "checks": [{"name": "ci", "bucket": "pass"}],
        }
    }
    minor.save_state()
    ctx = ck.Context(str(minor.work / rel), ck.Budget(60))
    request = {
        "outcome": "declined",
        "plan_sha256": member["plan_sha256"],
        "condition": "Runtime gate HOLD; zero admitted slots.",
        "tasks": ["T001"],
        "head": head,
        "merge": merge,
        "evidence": [
            {
                "path": proof,
                "sha256": hashlib.sha256(
                    ck._conditional_blob(ctx, merge, proof)
                ).hexdigest(),
            }
        ],
    }
    request_file = tmp_path / "disposition.json"
    request_file.write_text(json.dumps(request), encoding="utf-8")
    extra = ["--conditional-outcome", str(request_file)] if technical_blocker else []
    decision = (
        ["--category", "platform-unavailable"]
        if technical_blocker
        else [
            "--category",
            "approval-not-covered",
            "--approval-class",
            "conditional-outcome",
            "--request",
            json.dumps(request),
        ]
    )
    blocked = minor.run(
        "record",
        "block",
        "--minor",
        "v0.5",
        "--member",
        "v0.5.2",
        "--session",
        SESSION,
        *decision,
        "--evidence",
        "frozen full decline",
    )
    assert blocked.returncode == ck.EXIT_BLOCKED, blocked.stdout + blocked.stderr
    if technical_blocker:
        request_file.write_text("null", encoding="utf-8")
        invalid = minor.render(
            SESSION,
            "--action",
            "answer",
            "--blocker",
            "0",
            "--member",
            "v0.5.2",
            *extra,
        )
        assert invalid.returncode == ck.EXIT_MALFORMED
        assert "JSON object" in invalid.stderr + invalid.stdout
        request_file.write_text(json.dumps(request), encoding="utf-8")
    shown = minor.render(
        SESSION,
        "--action",
        "answer",
        "--blocker",
        "0",
        "--member",
        "v0.5.2",
        "--page",
        *extra,
    )
    assert shown.returncode == 0, shown.stdout + shown.stderr
    assert "The named admission tasks stay unrun" in shown.stdout
    assert proof in shown.stdout and "src/catalog.json" in shown.stdout
    attempt = minor.run(
        "record",
        "answer",
        "--minor",
        "v0.5",
        "--member",
        "v0.5.2",
        "--session",
        SESSION,
        "--blocker",
        "0",
        *extra,
    )
    assert attempt.returncode != 0
    assert "conditional_outcome" not in minor.record()["members"][0]["approvals"]
    minor.paste(
        SESSION, "--action", "answer", "--blocker", "0", "--member", "v0.5.2", *extra
    )
    accepted = minor.run(
        "record",
        "answer",
        "--minor",
        "v0.5",
        "--member",
        "v0.5.2",
        "--session",
        SESSION,
        "--blocker",
        "0",
        *extra,
    )
    assert accepted.returncode == 0, accepted.stdout + accepted.stderr
    captured = minor.record()
    receipt = captured["members"][0]["approvals"]["conditional_outcome"]
    assert receipt["capture"]["origin"] == "native-answer"
    assert captured["nonce"] == original["nonce"]
    assert captured["approvals_hmac"] == ck._sign(captured, ck._secret(False))
    assert ck.conditional_status(ctx, ck.project(captured, "v0.5.2"))[0] == "met"
    for view in (captured, ck.project(captured, "v0.5.2")):
        assert cm.completion_anchor(ck, minor.rctx(), view, captured["members"][0]) == ("met", merge)
    replay = minor.run(
        "record",
        "answer",
        "--minor",
        "v0.5",
        "--member",
        "v0.5.2",
        "--session",
        SESSION,
        "--blocker",
        "0",
    )
    assert replay.returncode != 0
    _git(minor.work, "checkout", "-qb", "chore/close-v0.5")
    def verify_legacy(record):
        ledgers, unreadable = cm.load_ledgers(minor.work)
        assert not unreadable
        source = next(ledger for ledger in ledgers if ledger.minor == (0, 5))
        item = next(i for i in source.items if i.gid == "DF-1")
        for view in (record, ck.project(record, "v0.5.2")):
            assert cm.verify_migration(minor.rctx(), view, "v0.5", ledgers, source, item) == ("met", "approved-migration")
    if legacy:
        migrated = subprocess.run([sys.executable, str(Path(ck.__file__).with_name("minor_close.py")), "migrate", "--minor", "v0.5", "--repo", str(minor.work), "--session", SESSION, "--id", "v0.5#DF-1", "--reason", "user-deferred", "--evidence", "frozen recording task"], env=minor.env, capture_output=True, text=True)
        assert migrated.returncode == 0, migrated.stdout + migrated.stderr
        verify_legacy(minor.record())
        gap_path = minor.work / (tree + "/known-gaps.md")
        write(tree + "/known-gaps.md", gap_path.read_text(encoding="utf-8").replace("**Status**: in-progress", "**Status**: finalized"))
        minor.commit("finalize migrated register")
    result = subprocess.run(
        [
            sys.executable,
            str(Path(ck.__file__).with_name("minor_close.py")),
            "archive",
            "--minor",
            "v0.5",
            "--repo",
            str(minor.work),
            "--session",
            SESSION,
            "--link-checker",
            str(LINK_CHECKER),
            "--apply",
        ],
        env=minor.env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    archived = minor.record()
    moved = archived["members"][0]["plan_path"]
    assert moved.startswith("docs/archives/")
    assert (
        archived["members"][0]["approvals"]["conditional_outcome"]["origin"]
        == receipt["origin"]
    )
    post = ck.Context(str(minor.work / moved), ck.Budget(60))
    assert ck.conditional_status(post, ck.project(archived, "v0.5.2"))[0] == "met"
    for view in (archived, ck.project(archived, "v0.5.2")):
        assert cm.completion_anchor(ck, minor.rctx(), view, archived["members"][0]) == ("met", merge)
    if legacy:
        verify_legacy(archived)
    close_head = _git(minor.work, "rev-parse", "HEAD")
    _git(minor.work, "checkout", "-q", "develop")
    _git(minor.work, "merge", "--ff-only", "-q", "chore/close-v0.5")
    minor.publish("develop")
    minor.state["pr_by_branch"]["chore/close-v0.5"] = {
        "state": "MERGED",
        "merge_commit": close_head,
        "headRefName": "chore/close-v0.5",
        "baseRefName": "develop",
        "headRefOid": close_head,
        "checks": [{"name": "ci", "bucket": "pass"}],
    }
    minor.save_state()
    ledgers, unreadable = cm.load_ledgers(minor.work)
    assert not unreadable
    assert (
        cm.close_pr_status(ck, minor.rctx(), archived, "v0.5", "acme/demo", ledgers, [])
        == "met"
    )
    minor.state["pr_by_branch"]["chore/close-v0.5"]["merge_commit"] = original[
        "start_head"
    ]
    minor.save_state()
    assert (
        cm.close_pr_status(ck, minor.rctx(), archived, "v0.5", "acme/demo", ledgers, [])
        == "unmet"
    )
    # BG-19: marking the archived plan superseded afterwards keeps the decline verified,
    # and any further edit makes it unverifiable again.
    plan_file = minor.work / moved
    lines = plan_file.read_text(encoding="utf-8").split("\n")
    at = next(i for i, line in enumerate(lines) if line.startswith("**Status**:"))
    lines[at:at + 1] = ["**Status**: superseded", "**Superseded by**: v0.5.3"]
    plan_file.write_text("\n".join(lines), encoding="utf-8")
    minor.commit("mark v0.5.2 superseded")
    superseded = ck.Context(str(plan_file), ck.Budget(60))
    assert superseded.plan_hash() != archived["members"][0]["plan_sha256"]
    assert ck.conditional_status(superseded, ck.project(archived, "v0.5.2"))[0] == "met"
    # BG-20: the gap check's decline proof carries the frozen hash, so it still verifies.
    proofs = []
    real_gaps = ck._gaps_status
    monkeypatch.setattr(ck, "_gaps_status", lambda ctx, record, proof=None: (proofs.append(proof), real_gaps(ctx, record, proof))[1])
    ck.evaluate(superseded, ck.project(archived, "v0.5.2"))
    monkeypatch.setattr(ck, "_gaps_status", real_gaps)
    assert len(proofs) == 1 and proofs[0][3] == archived["members"][0]["plan_sha256"]
    assert cm.completion_anchor(ck, superseded, archived, archived["members"][0], _decline_evaluation=proofs[0]) == ("met", merge)
    assert cm.completion_anchor(ck, minor.rctx(), archived, archived["members"][0]) == ("met", merge)
    plan_file.write_text("\n".join(lines).replace("# Plan\n", "# Plan (edited)\n", 1), encoding="utf-8")
    minor.commit("edit the superseded plan")
    assert cm.completion_anchor(ck, minor.rctx(), archived, archived["members"][0]) == ("cannot-verify", None)


@pytest.fixture
def fresh_queries(decline, monkeypatch):
    import threading

    state = SimpleNamespace(calls={}, active=0, peak=0, before=lambda name: None, results={})
    lock = threading.Lock()
    original_run, original_gh, original_checks = ck._run, ck._gh_json, ck._pr_checks

    def observe(name, query):
        with lock:
            state.calls[name] = state.calls.get(name, 0) + 1
            state.active += 1
            state.peak = max(state.peak, state.active)
        try:
            state.before(name)
            if name in state.results:
                result = state.results[name]
                if isinstance(result, Exception):
                    raise result
                return result
            return query()
        finally:
            with lock:
                state.active -= 1

    def run(argv, *args, **kwargs):
        if argv[3:5] == ["ls-remote", "origin"]:
            return observe("branch", lambda: original_run(argv, *args, **kwargs))
        if argv[3:5] == ["ls-remote", "--tags"]:
            return observe("tags", lambda: original_run(argv, *args, **kwargs))
        return original_run(argv, *args, **kwargs)

    monkeypatch.setattr(ck, "_run", run)
    monkeypatch.setattr(ck, "_gh_json", lambda ctx, repo, *args: observe(
        "release" if args[0] == "release" else "pr",
        lambda: original_gh(ctx, repo, *args),
    ))
    monkeypatch.setattr(ck, "_pr_checks", lambda *args: observe(
        "checks", lambda: original_checks(*args),
    ))
    return state


def test_fresh_queries_overlap_with_three_worker_ceiling(decline, fresh_queries):
    import threading

    first_wave = threading.Barrier(3, timeout=5)
    fresh_queries.before = lambda name: first_wave.wait() if name in {"pr", "branch", "checks"} else None
    result = ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert result["request"] == decline.request
    assert fresh_queries.calls == dict.fromkeys(["pr", "branch", "checks", "tags", "release"], 1)
    assert fresh_queries.peak == 3
    assert fresh_queries.active == 0


def test_fresh_queries_require_route_before_scheduling(decline, fresh_queries, monkeypatch):
    monkeypatch.setattr(ck, "_approved_remote_status", lambda *args: "unmet")
    with pytest.raises(ValueError, match="remote"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert fresh_queries.calls == {}


def test_fresh_queries_are_not_reused_between_validations(decline, fresh_queries):
    for _ in range(2):
        decline.ctx.budget = ck.Budget(20)
        ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert fresh_queries.calls == dict.fromkeys(["pr", "branch", "checks", "tags", "release"], 2)
    assert fresh_queries.active == 0


@pytest.mark.parametrize("name, result", [
    ("pr", None), ("pr", {"state": "OPEN"}),
    ("branch", (1, "")), ("branch", (0, "")),
    ("checks", "unmet"), ("checks", "cannot-verify"),
    ("tags", (1, "")), ("tags", (0, "deadbeef refs/tags/v0.2.0")),
    ("release", None), ("release", {"tagName": "v0.2.0"}),
])
def test_fresh_queries_retain_every_remote_refusal(decline, fresh_queries, name, result):
    fresh_queries.results[name] = result
    with pytest.raises(ValueError):
        ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert fresh_queries.active == 0


@pytest.mark.parametrize("name", ["pr", "branch", "checks", "tags", "release"])
@pytest.mark.parametrize("error", [RuntimeError("query failed"), subprocess.TimeoutExpired("query", 0.01)])
def test_fresh_queries_worker_errors_fail_closed_and_join(decline, fresh_queries, name, error):
    fresh_queries.results[name] = error
    with pytest.raises(ValueError):
        ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert fresh_queries.active == 0


def test_fresh_queries_expired_budget_schedules_nothing(decline, fresh_queries):
    decline.ctx.budget = ck.Budget(0)
    with pytest.raises(ValueError):
        ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert fresh_queries.calls == {}


def test_fresh_queries_share_deadline_and_join_on_expiry(decline, fresh_queries):
    import threading

    expired = threading.Event()
    first_wave = threading.Barrier(3, timeout=5)

    class SharedBudget:
        def remaining(self):
            return 0 if expired.is_set() else 20

    shared = SharedBudget()
    decline.ctx.budget = shared

    def before(name):
        assert decline.ctx.budget is shared
        assert name in {"pr", "branch", "checks"}
        first_wave.wait()
        expired.set()

    fresh_queries.before = before
    with pytest.raises(ValueError):
        ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert set(fresh_queries.calls) == {"pr", "branch", "checks"}
    assert fresh_queries.active == 0


@pytest.mark.parametrize("merge", [[], "malformed", False])
def test_fresh_queries_malformed_merge_fails_closed(decline, fresh_queries, merge):
    fresh_queries.results["pr"] = dict(decline.pr, mergeCommit=merge)
    with pytest.raises(ValueError):
        ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert fresh_queries.active == 0


@pytest.mark.parametrize("key, value", [
    ("state", "OPEN"), ("headRefName", "feat/unapproved"),
    ("baseRefName", "main"), ("headRefOid", "f" * 40),
    ("mergeCommit", {"oid": "f" * 40}),
])
def test_fresh_queries_wrong_pr_identity_fails_closed(decline, fresh_queries, key, value):
    fresh_queries.results["pr"] = dict(decline.pr, **{key: value})
    with pytest.raises(ValueError):
        ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert fresh_queries.active == 0


def test_fresh_queries_worker_error_cannot_verify_captured_outcome(decline, fresh_queries):
    binding = ck.conditional_request(decline.ctx, decline.view, decline.request)
    decline.view["approvals"]["conditional_outcome"] = ck.conditional_capture(
        {"page": {"conditional_outcome": binding}, "pasted": "Approve fixture"}
    )
    fresh_queries.results["checks"] = RuntimeError("query failed")
    assert ck.conditional_status(decline.ctx, decline.view)[0] == "cannot-verify"
    assert fresh_queries.active == 0


def test_fresh_queries_real_subprocesses_stop_at_shared_deadline(decline, fresh_queries, tmp_path):
    import os
    import threading
    import time

    class SharedBudget:
        deadline = None

        def start(self):
            self.deadline = time.monotonic() + 1.5

        def remaining(self):
            return 20 if self.deadline is None else max(0, self.deadline - time.monotonic())

    budget = SharedBudget()
    decline.ctx.budget = budget
    first_wave = threading.Barrier(3, action=budget.start, timeout=5)
    codes = []

    def before(name):
        assert name in {"pr", "branch", "checks"}
        first_wave.wait()
        marker = tmp_path / (name + ".pid")
        script = ("import os,time; from pathlib import Path; "
                  f"Path({str(marker)!r}).write_text(str(os.getpid())); time.sleep(10)")
        rc, _ = ck._run([sys.executable, "-c", script], budget)
        codes.append(rc)

    fresh_queries.before = before
    started = time.monotonic()
    with pytest.raises(ValueError):
        ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert time.monotonic() - started < 4
    assert codes == [-1, -1, -1]
    assert fresh_queries.active == 0
    for name in ("pr", "branch", "checks"):
        pid = int((tmp_path / (name + ".pid")).read_text())
        if sys.platform == "win32":
            import ctypes

            import ctypes.wintypes as wintypes

            assert pid > 0
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            kernel.OpenProcess.restype = wintypes.HANDLE
            kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
            kernel.GetExitCodeProcess.restype = wintypes.BOOL
            kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
            kernel.CloseHandle.restype = wintypes.BOOL
            ctypes.set_last_error(0)
            handle = kernel.OpenProcess(0x1000, False, pid)
            if not handle:
                # Known nonzero child PID: only ERROR_INVALID_PARAMETER proves absence.
                assert ctypes.get_last_error() == 87, "process lookup failed; absence is unproved"
                continue
            try:
                exit_code = wintypes.DWORD()
                assert kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)), ctypes.get_last_error()
                assert exit_code.value != 259
            finally:
                assert kernel.CloseHandle(handle), ctypes.get_last_error()
        else:
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)


def _copy_commit(decline, commit, parents, *, email=None, message=None):
    """Re-create `commit` on new parents with the same tree, people and dates."""
    import os

    def raw(*args):
        return subprocess.check_output(["git", "-C", str(decline.work), *args])

    fields = raw(
        "show", "-s", "--date=raw",
        "--format=%an%x00%ae%x00%ad%x00%cn%x00%ce%x00%cd", commit,
    ).decode().strip().split("\0")
    body = raw("cat-file", "commit", commit).split(b"\n\n", 1)[1] if message is None else message
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": fields[0], "GIT_AUTHOR_EMAIL": email or fields[1], "GIT_AUTHOR_DATE": fields[2],
        "GIT_COMMITTER_NAME": fields[3], "GIT_COMMITTER_EMAIL": fields[4], "GIT_COMMITTER_DATE": fields[5],
    }
    argv = ["git", "-C", str(decline.work), "commit-tree", commit + "^{tree}"]
    for parent in parents:
        argv += ["-p", parent]
    return subprocess.check_output(argv, input=body, env=env).decode().strip()


def _rewrite(decline, *, email="rewritten@example.invalid", merge_message=None, swap_parents=False):
    """Give start, head and merge new ids, as a history rewrite does."""
    start = _copy_commit(decline, decline.view["start_head"], [], email=email)
    head = _copy_commit(decline, decline.request["head"], [start])
    parents = [head, start] if swap_parents else [start, head]
    return start, head, _copy_commit(decline, decline.request["merge"], parents, message=merge_message)


def _land(decline, commit):
    decline.git("reset", "-q", "--hard", commit)
    decline.git("push", "-q", "-f", "origin", commit + ":refs/heads/develop")


def test_rewritten_merge_is_accepted_through_its_faithful_twin(decline):
    *_, twin = _rewrite(decline)
    _land(decline, twin)
    assert twin != decline.request["merge"]
    with pytest.raises(subprocess.CalledProcessError):
        decline.git("merge-base", "--is-ancestor", decline.request["merge"], twin)
    binding = ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert binding["request"] == decline.request


@pytest.mark.parametrize("change", ["message", "parent-order"])
def test_rewritten_merge_that_differs_from_the_signed_merge_is_refused(decline, change):
    *_, twin = _rewrite(
        decline,
        merge_message=b"merge (edited)\n" if change == "message" else None,
        swap_parents=change == "parent-order",
    )
    _land(decline, twin)
    with pytest.raises(ValueError, match="ancestry"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)


def _body(decline, commit):
    return subprocess.check_output(["git", "-C", str(decline.work), "cat-file", "commit", commit]).split(b"\n\n", 1)[1]


@pytest.mark.parametrize("extra", [b"\n", b"\n\n"])
def test_rewritten_merge_whose_message_only_gained_trailing_newlines_is_accepted(decline, extra):
    """BG-18: git normalizes trailing newlines, so a rewrite may add one."""
    *_, twin = _rewrite(decline, merge_message=_body(decline, decline.request["merge"]) + extra)
    assert _body(decline, twin) != _body(decline, decline.request["merge"])
    _land(decline, twin)
    binding = ck.conditional_request(decline.ctx, decline.view, decline.request)
    assert binding["request"] == decline.request


@pytest.mark.parametrize("suffix", [b" ", b"\n ", b".\n"])
def test_rewritten_merge_whose_message_gained_more_than_newlines_is_refused(decline, suffix):
    *_, twin = _rewrite(decline, merge_message=_body(decline, decline.request["merge"]) + suffix)
    _land(decline, twin)
    with pytest.raises(ValueError, match="ancestry"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)


def _freeze_with_status(decline, frozen_text=None):
    """Commit the plan with a header status and freeze `frozen_text` (default: that plan)."""
    path = decline.work / decline.ctx.rel
    text = path.read_text(encoding="utf-8").replace("**Slug**: demo\n", "**Slug**: demo\n**Status**: complete\n", 1)
    path.write_text(text, encoding="utf-8")
    decline.git("commit", "-qam", "freeze the plan")
    frozen = ck.plan_hash_text(text if frozen_text is None else frozen_text(text))
    return path, text, {**decline.view, "plan_sha256": frozen}, {**decline.request, "plan_sha256": frozen}


def _supersede(decline, path, text, extra=None):
    marked = text.replace("**Status**: complete\n", "**Status**: superseded\n**Superseded by**: v0.2.1\n", 1)
    if extra:
        marked = marked.replace(*extra, 1)
    path.write_text(marked, encoding="utf-8")
    decline.git("commit", "-qam", "mark the plan superseded")
    return ck.Context(str(path), ck.Budget(20))


def test_superseded_plan_keeps_its_conditional_outcome(decline):
    """BG-19: a frozen plan marked superseded afterwards still binds its decline."""
    path, text, view, request = _freeze_with_status(decline)
    ctx = _supersede(decline, path, text)
    assert ctx.plan_hash() != request["plan_sha256"]
    assert ck.conditional_request(ctx, view, request)["request"] == request


@pytest.mark.parametrize("change", ["extra-edit", "uncommitted-freeze", "record-differs"])
def test_superseded_plan_with_any_other_difference_is_refused(decline, change):
    draft = (lambda text: text.replace("# Plan\n", "# Plan (draft)\n", 1)) if change == "uncommitted-freeze" else None
    path, text, view, request = _freeze_with_status(decline, draft)
    if change == "record-differs":
        view = {**view, "plan_sha256": ck.plan_hash_text(text + "\n")}
    ctx = _supersede(decline, path, text, ("# Plan\n", "# Plan (edited)\n") if change == "extra-edit" else None)
    with pytest.raises(ValueError, match="frozen plan"):
        ck.conditional_request(ctx, view, request)


def test_faithful_twin_off_the_target_branch_is_refused(decline):
    start, _, twin = _rewrite(decline)
    decline.git("branch", "side", twin)
    _land(decline, start)
    with pytest.raises(ValueError, match="ancestry"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)


def test_two_faithful_twins_on_the_target_branch_are_refused(decline):
    *_, first = _rewrite(decline)
    *_, second = _rewrite(decline, email="other@example.invalid")
    tip = decline.git("commit-tree", first + "^{tree}", "-p", first, "-p", second, "-m", "join")
    _land(decline, tip)
    with pytest.raises(ValueError, match="ancestry"):
        ck.conditional_request(decline.ctx, decline.view, decline.request)
