"""Security review findings for `record rebind`: each test names the finding it pins.

M1 effective branch in authorization, M2 anchor and range, M3 branch validation and gh option
termination, M4 stale or completed state, L1 to L4 hardening. Disposable repositories only.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from .test_check_plan_completion import (  # noqa: F401
    CHECKER,
    PLAN,
    PLAN_REL,
    SESSION,
    Fixture,
    _build,
    _git,
    _isolated_git_config,
    _resign,
)
from .test_plan_rebind import (
    NEW,
    _reason,
    _rebind,
    _rebound,
    _record,
    _replayed,
    _retire_and_recreate,
    _retired_original,
)

# isort: split
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import approval_binding  # noqa: E402


@pytest.fixture
def run(tmp_path):
    return _build(tmp_path)


def _render(run, *extra: str, session: str = NEW):
    return run.run("record", "render", PLAN_REL, "--session", session, "--action", "rebind", *extra)


def _module(monkeypatch, name: str = "cpc_review"):
    spec = importlib.util.spec_from_file_location(name, CHECKER)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def _in_process(run, monkeypatch):
    for key, value in run.env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(run.work)
    return _module(monkeypatch)


# --------------------------------------------------------------------------- M1


def test_m1_after_a_branch_rebind_only_the_new_branch_is_authorized(run, monkeypatch):
    _rebound(run)
    record = _record(run)
    monkeypatch.setattr(approval_binding, "full_access_authorization", lambda *_a, **_k: True)
    accepted = approval_binding.authorization(record, "push-merge", {"source_branch": "codex/replayed"}, {})
    assert accepted["scope"]["source_branch"] == "codex/replayed"
    with pytest.raises(ValueError, match="frozen approval scope"):
        approval_binding.authorization(record, "push-merge", {"source_branch": "feat/v0.2.0-demo"}, {})


def test_m1_an_unrebound_record_still_authorizes_its_approved_branch(run, monkeypatch):
    monkeypatch.setattr(approval_binding, "full_access_authorization", lambda *_a, **_k: True)
    event = approval_binding.authorization(_record(run), "push-merge", {"source_branch": "feat/v0.2.0-demo"}, {})
    assert event["scope"]["source_branch"] == "feat/v0.2.0-demo"


# --------------------------------------------------------------------------- M2


def test_m2_a_redirected_fetch_url_cannot_supply_the_anchor(run):
    shape = _replayed(run)
    forged_tree = _git(run.work, "rev-parse", f"{shape['start']}^{{tree}}")
    forged = _git(run.work, "commit-tree", forged_tree, "-m", "forged baseline")
    evil = run.tmp / "evil.git"
    _git(run.tmp, "init", "--bare", "-q", str(evil))
    _git(run.work, "push", "-q", str(evil), f"{forged}:refs/heads/develop")
    _git(run.work, "remote", "set-url", "origin", str(evil))  # fetch URL points at an attacker repository
    run.state["refs"] = {}  # the approved repository has no answer for develop
    run.save_state()
    assert _reason(_render(run, "--branch", "codex/replayed")) == "rebind-anchor-unavailable"
    run.state["refs"] = {"develop": shape["rewritten"]}
    run.save_state()
    line = run.paste(NEW, "--action", "rebind", "--branch", "codex/replayed")
    done = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--text", line, "--branch", "codex/replayed")
    assert done.returncode == 0, done.stdout + done.stderr
    mapped = _record(run)["rebinds"][0]["start"]
    assert mapped["mapped"] == shape["rewritten"] and mapped["anchor_tip"] == shape["rewritten"]
    assert mapped["mapped"] != forged


def test_m2_work_before_the_signed_start_is_never_credited(run, monkeypatch):
    """Q1 touches src/a.txt on the new line after the mapped commit but before the signed start."""
    work = run.work
    start = _git(work, "rev-parse", "HEAD~1")
    tree = _git(work, "rev-parse", f"{start}^{{tree}}")
    root = _git(work, "commit-tree", tree, "-m", "rewritten base")
    _git(work, "checkout", "-q", "-b", "codex/replayed", root)
    run.write("src/a.txt", "a\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "pre-start work on a.txt")
    q1 = _git(work, "rev-parse", "HEAD")
    signed_start = _git(work, "commit-tree", tree, "-p", q1, "-m", "the real start, a child of Q1")
    run.write("src/b.txt", "b\n")
    run.write(PLAN_REL, PLAN.format(a="x", b="x"))
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "work")
    _git(work, "push", "-q", str(run.remote), f"{root}:refs/heads/develop")
    run.state["refs"] = {"develop": root}
    run.save_state()
    record = _record(run)
    record["start_head"] = signed_start
    _resign(run, record, monkeypatch)
    assert _rebind(run, NEW, "--branch", "codex/replayed").returncode == 0
    preds = {}
    result = run.run("check", PLAN_REL, "--session", NEW, "--json")
    preds = json.loads(next(row for row in result.stdout.splitlines() if row.startswith("{")))["predicates"]
    assert preds["task.T002"] == "met"
    assert preds["task.T001"] == "unmet"  # only Q1 touched it, and Q1 is reachable from the signed start


def test_m2_parallel_baseline_matches_without_a_common_descendant_are_refused(run):
    work = run.work
    start = _git(work, "rev-parse", "HEAD~1")
    tree = _git(work, "rev-parse", f"{start}^{{tree}}")
    p1 = _git(work, "commit-tree", tree, "-m", "baseline one")
    p2 = _git(work, "commit-tree", tree, "-m", "baseline two")
    other = _git(work, "rev-parse", "HEAD^{tree}")
    join = _git(work, "commit-tree", other, "-p", p1, "-p", p2, "-m", "join")
    _git(work, "push", "-q", str(run.remote), f"{join}:refs/heads/develop")
    run.state["refs"] = {"develop": join}
    run.save_state()
    _git(work, "checkout", "-q", "-b", "codex/replayed", join)
    assert _reason(_render(run, "--branch", "codex/replayed")) == "rebind-start-ambiguous"


def test_m2_a_common_descendant_with_the_baseline_tree_is_chosen(run):
    work = run.work
    start = _git(work, "rev-parse", "HEAD~1")
    tree = _git(work, "rev-parse", f"{start}^{{tree}}")
    p1 = _git(work, "commit-tree", tree, "-m", "baseline one")
    p2 = _git(work, "commit-tree", tree, "-m", "baseline two")
    join = _git(work, "commit-tree", tree, "-p", p1, "-p", p2, "-m", "join keeps the baseline tree")
    _git(work, "push", "-q", str(run.remote), f"{join}:refs/heads/develop")
    run.state["refs"] = {"develop": join}
    run.save_state()
    _git(work, "checkout", "-q", "-b", "codex/replayed", join)
    run.write("src/a.txt", "a\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "work")
    assert _rebind(run, NEW, "--branch", "codex/replayed").returncode == 0
    assert _record(run)["rebinds"][0]["start"]["mapped"] == join


# --------------------------------------------------------------------------- M3


@pytest.mark.parametrize(
    "name,reason",
    [
        ("refs/heads/main", "rebind-branch-invalid"),
        ("--output=x", "rebind-branch-invalid"),
        ("heads/develop", "rebind-branch-protected"),
        ("Develop", "rebind-branch-protected"),
        ("MAIN", "rebind-branch-protected"),
        ("feat/..x", "rebind-branch-invalid"),
        ("feat/x.lock", "rebind-branch-invalid"),
    ],
)
def test_m3_unsafe_or_protected_branch_names_are_refused(run, name, reason):
    _replayed(run)
    assert _reason(_render(run, f"--branch={name}")) == reason


def test_m3_the_page_refuses_a_branch_the_validator_rejects():
    import approval_page

    page = {"source": {"kind": "live", "file": "a.json"}, "from_session": "s", "repo": "a/b", "classes": ["x"],
            "record_sha256": "0" * 64, "plan_state": {"matches_current": True}, "replay": None, "start": None,
            "displaces": None, "branch": {"from": "feat/a", "to": "refs/heads/main", "target": "develop"},
            "moved": {"repo_root": {"from": "a", "to": "b"}, "plan": {"from": "a", "to": "b"}}}
    data = {"action": "rebind", "scope": "v0.2.0", "page": page}
    paste = approval_page.PasteSet(("x",), ("x",), "plain")
    with pytest.raises(approval_page.PageError):
        approval_page._rebind_page(data, paste)


def test_m3_gh_branch_arguments_follow_an_option_terminator(run, monkeypatch):
    ck = _module(monkeypatch)
    seen: list[list[str]] = []

    def fake(argv, budget, cwd=None):
        seen.append(list(argv))
        return 0, "{}", ""

    monkeypatch.setattr(ck, "_run_with_stderr", fake)
    ctx = type("Ctx", (), {"gh": "gh", "root": Path("."), "budget": ck.Budget(5)})()
    assert ck._gh_json(ctx, "acme/demo", "pr", "view", "feat/x", "--json", "state") == {}
    argv = seen[-1]
    assert argv[-2:] == ["--", "feat/x"] and argv.index("--json") < argv.index("--") and "--repo" in argv[: argv.index("--")]
    seen.clear()
    assert ck._gh_json(ctx, "acme/demo", "pr", "checks", "-bad", "--json", "name") is None
    assert seen == []  # a branch that looks like an option never reaches gh


# --------------------------------------------------------------------------- M4


def test_m4_an_older_retired_snapshot_is_refused_once_a_longer_copy_exists(run):
    original = _retired_original(run)
    assert _rebind(run, NEW, "--source", original.name).returncode == 0
    assert run.run("record", "retire", PLAN_REL, "--session", NEW).returncode == 0
    snapshots = sorted((run.runs / "retired").glob("*.json"))
    assert len(snapshots) == 2
    assert _reason(_render(run, "--source", original.name)) == "rebind-source-superseded"
    newer = next(path for path in snapshots if path != original)
    assert _render(run, "--source", newer.name).returncode == 0


def test_m4_a_completed_occupant_is_not_displaced(run, monkeypatch):
    retired = _retire_and_recreate(run)
    replacement = _record(run)
    replacement["completed"] = {"at": "2026-12-01T00:00:00+00:00", "head": "0" * 40}
    _resign(run, replacement, monkeypatch)
    assert _reason(_render(run, "--source", retired.name)) == "rebind-target-occupied"


def test_m4_the_page_shows_pause_blockers_and_newer_records(run):
    retired = _retire_and_recreate(run)
    page = _render(run, "--source", retired.name, "--page").stdout
    for text in ("The source is not paused and has 0 open blockers", "A newer record for this plan exists"):
        assert text in page, text


# --------------------------------------------------------------------------- L1 and L2


def test_l1_a_source_changed_after_the_decision_is_refused(run, monkeypatch, capsys):
    retired = _retired_original(run)
    line = run.paste(NEW, "--action", "rebind", "--source", retired.name)
    ck = _in_process(run, monkeypatch)
    real = ck._consume

    def tamper(*args, **kwargs):
        result = real(*args, **kwargs)
        retired.write_bytes(retired.read_bytes() + b" ")
        return result

    monkeypatch.setattr(ck, "_consume", tamper)
    rc = ck.main(["record", "rebind", PLAN_REL, "--session", NEW, "--source", retired.name, "--text", line])
    assert rc != 0 and "reason: rebind-source-changed" in capsys.readouterr().out
    assert not list(run.runs.glob("*.json"))


def test_l2_a_failed_verification_leaves_every_record_where_it_was(run, monkeypatch, capsys):
    retired = _retire_and_recreate(run)
    live_before = run.record_path().read_bytes()
    line = run.paste(NEW, "--action", "rebind", "--source", retired.name)
    ck = _in_process(run, monkeypatch)
    monkeypatch.setattr(ck._minor_module(), "_rb_verify_written", lambda *_a, **_k: False)
    rc = ck.main(["record", "rebind", PLAN_REL, "--session", NEW, "--source", retired.name, "--text", line])
    assert rc != 0
    assert run.record_path().read_bytes() == live_before
    assert len(list((run.runs / "retired").glob("*.json"))) == 1
    assert not [p for p in run.runs.iterdir() if p.suffix not in {".json", ""} and p.is_file()]


# --------------------------------------------------------------------------- L3 and L4


def test_l3_candidates_are_selected_by_the_signed_plan_not_the_unsigned_field(run):
    record = _record(run)
    record["plan"] = "docs/elsewhere/plans/other.md"  # unsigned field
    run.record_path().write_text(json.dumps(record), encoding="utf-8")
    result = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--dry-run")
    assert result.returncode == 0 and "rebind-preview" in result.stdout


@pytest.mark.parametrize("field", ["release_version", "tag"])
def test_l3_a_scope_that_disagrees_with_the_plan_version_is_refused(run, monkeypatch, field):
    record = _record(run)
    record["approvals"][field] = "v9.9.9"
    _resign(run, record, monkeypatch)
    assert _reason(_render(run)) == "rebind-scope-mismatch"


def test_l4_an_unreadable_tag_check_refuses_instead_of_passing(run, monkeypatch, capsys):
    _replayed(run)
    ck = _in_process(run, monkeypatch)
    cm = ck._minor_module()
    real = cm._rb_git

    def flaky(ctx, *args):
        if args[:1] == ("show-ref",):
            return 2, ""
        return real(ctx, *args)

    monkeypatch.setattr(cm, "_rb_git", flaky)
    rc = ck.main(["record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--branch", "codex/replayed"])
    assert rc != 0 and "reason: rebind-proof-unavailable" in capsys.readouterr().out
