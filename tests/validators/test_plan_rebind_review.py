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
    _publish_develop,
    _install_anchor,
    APPROVED_URL,
    _preds,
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
    forged = _git(run.work, "commit-tree", _git(run.work, "rev-parse", f"{shape['start']}^{{tree}}"), "-m", "forged baseline")
    evil = run.tmp / "evil.git"
    _git(run.tmp, "init", "--bare", "-q", str(evil))
    _git(run.work, "push", "-q", str(evil), f"{forged}:refs/heads/develop")
    _git(run.work, "remote", "set-url", "origin", str(evil))  # the fetch URL points at an attacker repository
    log = _install_anchor(run)
    line = run.paste(NEW, "--action", "rebind", "--branch", "codex/replayed")
    done = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--text", line, "--branch", "codex/replayed")
    assert done.returncode == 0, done.stdout + done.stderr
    mapped = _record(run)["rebinds"][0]["start"]
    assert mapped["mapped"] == shape["rewritten"] and mapped["mapped"] != forged
    asked = {json.loads(row)["url"] for row in log.read_text(encoding="utf-8").splitlines()}
    assert asked == {APPROVED_URL}  # only the signed push URL was queried


def test_n1_an_anchor_repository_without_the_target_branch_is_refused(run):
    _replayed(run)
    empty = run.tmp / "empty.git"
    _git(run.tmp, "init", "--bare", "-q", str(empty))
    _install_anchor(run, empty)
    assert _reason(_render(run, "--branch", "codex/replayed")) == "rebind-anchor-unavailable"


def test_n1_the_anchor_does_not_depend_on_gh(run):
    _replayed(run)
    run.state["fail"] = True  # every gh call fails, as for a missing or redirected gh
    run.save_state()
    result = _render(run, "--branch", "codex/replayed")
    assert result.returncode == 0, result.stdout + result.stderr


def test_n1_no_insteadof_or_injected_config_can_change_the_anchor(run, monkeypatch):
    real, evil = run.remote, run.tmp / "evil2.git"
    _replayed(run)
    forged = _git(run.work, "commit-tree", _git(run.work, "rev-parse", "HEAD^{tree}"), "-m", "forged tip")
    _git(run.tmp, "init", "--bare", "-q", str(evil))
    _git(run.work, "push", "-q", str(evil), f"{forged}:refs/heads/develop")
    rule = f"url.{evil}.insteadOf"
    _git(run.work, "config", rule, str(real))  # repository config
    global_config = run.tmp / "evil-global.cfg"
    def escaped(path: Path) -> str:  # config-file string escapes
        return str(path).replace("\\", "\\\\")

    global_config.write_text(f'[url "{escaped(evil)}"]\n\tinsteadOf = {escaped(real)}\n', encoding="utf-8")
    ck = _in_process(run, monkeypatch)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(global_config))  # an agent-chosen global config
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", rule)
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", str(real))
    ctx = ck.Context(str(run.work / PLAN_REL), ck.Budget(20))
    realtip = _git(real, "rev-parse", "refs/heads/develop")  # read inside the real bare repository, no rewrite involved
    rc, out = ck._minor_module()._rb_ls_remote(ck, ctx, str(real), "develop")
    assert rc == 0 and out.split()[0] == realtip and out.split()[0] != forged
    # Control: git inside the repository with that configuration does follow the rewrite.
    plain = subprocess_ls_remote(run.work, real)
    assert plain.split()[0] == forged


def subprocess_ls_remote(cwd: Path, url: Path) -> str:
    import subprocess

    return subprocess.run(["git", "ls-remote", str(url), "refs/heads/develop"], cwd=cwd, capture_output=True,
                          text=True, check=True).stdout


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
    _publish_develop(run, root)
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
    _publish_develop(run, join)
    _git(work, "checkout", "-q", "-b", "codex/replayed", join)
    assert _reason(_render(run, "--branch", "codex/replayed")) == "rebind-start-ambiguous"


def test_m2_a_common_descendant_with_the_baseline_tree_is_chosen(run):
    work = run.work
    start = _git(work, "rev-parse", "HEAD~1")
    tree = _git(work, "rev-parse", f"{start}^{{tree}}")
    p1 = _git(work, "commit-tree", tree, "-m", "baseline one")
    p2 = _git(work, "commit-tree", tree, "-m", "baseline two")
    join = _git(work, "commit-tree", tree, "-p", p1, "-p", p2, "-m", "join keeps the baseline tree")
    _publish_develop(run, join)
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
    replacement["created"] = "2020-01-01T00:00:00+00:00"  # older than the source, so only the occupancy rule applies
    _resign(run, replacement, monkeypatch)
    assert _reason(_render(run, "--source", retired.name)) == "rebind-target-occupied"


def test_m4_the_page_shows_pause_blockers_and_newer_records(run, monkeypatch):
    retired = _retire_and_recreate(run)
    newer = _record(run)
    newer["created"] = "2999-01-01T00:00:00+00:00"  # strictly newer, whatever the runner's speed
    _resign(run, newer, monkeypatch)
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


# --------------------------------------------------------------------------- N2, N3 and leftovers


def test_n2_a_missing_signed_start_makes_ticked_tasks_unverifiable(run):
    import subprocess

    _rebound(run)
    assert _preds(run, NEW)["task.T001"] == "met"
    work, start = run.work, _record(run)["start_head"]
    _git(work, "update-ref", "-d", "refs/heads/main")
    _git(work, "tag", "-d", "v0.2.0")
    _git(work, "reflog", "expire", "--expire=now", "--all")
    _git(work, "gc", "-q", "--prune=now")
    gone = subprocess.run(["git", "cat-file", "-e", start + "^{commit}"], cwd=work, capture_output=True)
    assert gone.returncode != 0, "the synthetic repository still holds the signed start"
    preds = _preds(run, NEW)
    assert preds["task.T001"] == "cannot-verify" and preds["task.T002"] == "cannot-verify"
    assert "no longer part of this branch or has changed" in run.check(NEW).stderr


def _complete_and_retire_the_replacement(run, monkeypatch, created: str | None = None) -> Path:
    """Retire the original, then create, complete and retire a replacement.

    `created` pins the replacement's creation time (default: the far future), so no test depends on
    how quickly the runner executes; pass the original's value to force a one-second tie.
    """
    original = _retired_original(run)
    if created == "same":
        created = json.loads(original.read_text(encoding="utf-8"))["created"]
    approvals = run.approvals()
    run.paste(NEW, "--approvals", str(approvals))
    assert run.run("record", "create", PLAN_REL, "--session", NEW, "--approvals", str(approvals)).returncode == 0
    finished = _record(run)
    finished["completed"] = {"at": "2026-12-01T00:00:00+00:00", "head": "0" * 40}
    finished["created"] = created or "2999-01-01T00:00:00+00:00"
    _resign(run, finished, monkeypatch)
    assert run.run("record", "retire", PLAN_REL, "--session", NEW).returncode == 0  # a completed record moves at once
    assert not list(run.runs.glob("*.json"))
    return original


def test_n3_a_completed_plan_is_not_reopened_by_retiring_it_and_rebinding_an_older_run(run, monkeypatch):
    original = _complete_and_retire_the_replacement(run, monkeypatch)
    assert _reason(_render(run, "--source", original.name)) == "rebind-plan-completed"
    dry = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--source", original.name, "--dry-run")
    assert _reason(dry) == "rebind-plan-completed"


def test_n3_equal_creation_times_fail_closed(run, monkeypatch):
    """`created` has one-second resolution: a completed sibling with the same value counts as newer."""
    original = _complete_and_retire_the_replacement(run, monkeypatch, created="same")
    stamps = {json.loads(p.read_text(encoding="utf-8"))["created"] for p in (run.runs / "retired").glob("*.json")}
    assert len(stamps) == 1, "the two records must carry the identical creation time"
    assert _reason(_render(run, "--source", original.name)) == "rebind-plan-completed"


def test_n3_the_page_shows_the_newer_records_state(run, monkeypatch):
    retired = _retire_and_recreate(run)
    newer = _record(run)
    newer["created"] = "2999-01-01T00:00:00+00:00"  # strictly newer, whatever the runner's speed
    _resign(run, newer, monkeypatch)
    newer = _record(run)
    newer["pause"] = {"at": "2026-12-01T00:00:00+00:00", "text_sha256": "0" * 64}
    newer["blockers"] = [{"open": True, "category": "x"}]
    run.record_path().write_text(json.dumps(newer), encoding="utf-8")
    page = _render(run, "--source", retired.name, "--page").stdout
    assert "The newer record is not completed, is paused and has 1 open blocker." in page


def test_leftover_the_page_reports_the_signed_plan_as_the_move_source(run):
    record = _record(run)
    record["plan"] = "docs/elsewhere/plans/other.md"  # unsigned field
    run.record_path().write_text(json.dumps(record), encoding="utf-8")
    page = json.loads(_render(run, "--json").stdout)["page"]
    assert page["moved"]["plan"]["from"] == PLAN_REL


def test_leftover_a_failed_replace_keeps_the_staged_record(run, monkeypatch, capsys):
    retired = _retire_and_recreate(run)
    line = run.paste(NEW, "--action", "rebind", "--source", retired.name)
    ck = _in_process(run, monkeypatch)

    real_replace = ck._replace_record

    def broken(tmp, path):
        if str(path).endswith(".rebind.new"):
            return real_replace(tmp, path)  # the staged write itself succeeds
        raise OSError("disk full")

    monkeypatch.setattr(ck, "_replace_record", broken)
    rc = ck.main(["record", "rebind", PLAN_REL, "--session", NEW, "--source", retired.name, "--text", line])
    out = capsys.readouterr()
    assert rc != 0 and "reason: rebind-write-failed" in out.out and ".rebind.new" in out.err
    staged = list(run.runs.glob("*.rebind.new"))
    assert len(staged) == 1 and json.loads(staged[0].read_text(encoding="utf-8"))["rebinds"]
    assert len(list((run.runs / "retired").glob("*.json"))) == 2  # the original and the displaced record are both kept
