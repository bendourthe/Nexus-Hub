"""The `merge-twin` start proof of `record rebind`.

The shape is the Nexus-AI one: the saved start came from a release-source line, the old branch merged
an old develop (D) in the middle, and develop was rewritten so that D has an exact-tree twin (D') but
no commit has the start's tree. Disposable repositories and synthetic captures prove local behavior only.
"""

from __future__ import annotations

import json

import pytest

from .test_check_plan_completion import PLAN_REL, Fixture, _build, _git, _resign
from .test_plan_rebind import NEW, _preds, _publish_develop, _reason, _record


@pytest.fixture
def run(tmp_path):
    return _build(tmp_path)


def _tree(fx: Fixture, commit: str) -> str:
    return _git(fx.work, "rev-parse", f"{commit}^{{tree}}")


def _commit(fx: Fixture, tree: str, message: str, *parents: str) -> str:
    args = ["commit-tree", tree, "-m", message]
    for parent in parents:
        args += ["-p", parent]
    return _git(fx.work, *args)


def _old_side(fx: Fixture) -> dict:
    """S <- P1 (the fixture's work) <- M (merges D) <- P2 <- P3 (old tip); D is an old develop off S."""
    work = fx.work
    start, p1 = _git(work, "rev-parse", "HEAD~1"), _git(work, "rev-parse", "HEAD")
    _git(work, "checkout", "-q", "-b", "old-develop", start)
    fx.write("dev.txt", "old develop\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "old develop work")
    d = _git(work, "rev-parse", "HEAD")
    _git(work, "checkout", "-q", "-b", "old-branch", p1)
    _git(work, "merge", "-q", "--no-ff", "-m", "merge old develop", d)
    m = _git(work, "rev-parse", "HEAD")
    tips = []
    for name in ("p2.txt", "p3.txt"):
        fx.write(name, name + "\n")
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", f"phase {name}")
        tips.append(_git(work, "rev-parse", "HEAD"))
    return {"start": start, "p1": p1, "d": d, "m": m, "p2": tips[0], "p3": tips[1]}


def _new_side(fx: Fixture, old: dict, *, extra_work: bool = True, twin_tree: str | None = None) -> dict:
    """Rewritten develop D' (tree(D)), then one commit per old first-parent step after D', then new work."""
    work = fx.work
    twin = _commit(fx, twin_tree or _tree(fx, old["d"]), "develop (rewritten)")
    _publish_develop(fx, twin)
    n1 = _commit(fx, _tree(fx, old["m"]), "phases 1-8 as one exact-tree commit", twin)
    n2 = _commit(fx, _tree(fx, old["p2"]), "phase 9", n1)
    n3 = _commit(fx, _tree(fx, old["p3"]), "phase 10", n2)
    _git(work, "checkout", "-q", "-b", "codex/twin", n3)
    if extra_work:
        fx.write("later.txt", "later fix\n")
        _git(work, "add", "-A")
        _git(work, "commit", "-q", "-m", "later fix")
    return {"twin": twin, "n1": n1, "n2": n2, "n3": n3, "head": _git(work, "rev-parse", "HEAD")}


def _render(fx: Fixture, old: dict, *extra: str):
    return fx.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--branch", "codex/twin",
                  "--replay-of", old["p3"], *extra)


def test_dry_run_prints_the_twin_proof_and_the_replay_pairs(run):
    old = _old_side(run)
    new = _new_side(run, old)
    result = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--branch", "codex/twin",
                     "--replay-of", old["p3"], "--dry-run")
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"start {old['start'][:12]} -> {new['twin'][:12]} proof merge-twin candidates 1" in result.stdout
    assert f"merge-twin merge {old['m'][:12]} second-parent {old['d'][:12]} twin {new['twin'][:12]}" in result.stdout
    for key_old, key_new in (("m", "n1"), ("p2", "n2"), ("p3", "n3")):
        assert f"merge-twin pair {old[key_old][:12]} -> {new[key_new][:12]} tree {_tree(run, old[key_old])[:12]}" in result.stdout
    assert "replay 3 commits identical, final trees equal" in result.stdout


def test_the_twin_start_is_signed_with_its_evidence_and_the_work_counts(run):
    old = _old_side(run)
    new = _new_side(run, old)
    line = run.paste(NEW, "--action", "rebind", "--branch", "codex/twin", "--replay-of", old["p3"])
    result = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--text", line, "--branch", "codex/twin",
                     "--replay-of", old["p3"])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "kind branch+start" in result.stdout
    record = _record(run)
    (entry,) = record["rebinds"]
    start = entry["start"]
    assert record["start_head"] == old["start"]
    assert start["proof"] == "merge-twin" and start["mapped"] == new["twin"] and start["original"] == old["start"]
    assert start["start_tree"] == _tree(run, old["d"]) and start["anchor_tip"] == new["twin"] and start["candidates"] == 1
    assert start["twin"]["merge"] == old["m"] and start["twin"]["second_parent"] == old["d"]
    assert [p["new"] for p in start["twin"]["pairs"]] == [new["n1"], new["n2"], new["n3"]]
    assert entry["replay"] == {"old_tip": old["p3"], "commits": 3, "final_tree_equal": True}
    assert "twin" in entry["start"] and "anchor_tip" not in record["continuations"][entry["continuation_index"]]["page"]["start"]
    assert _preds(run, NEW)["task.T001"] == "met"  # the signed record loads and verifies on the new session


def test_the_approval_page_shows_the_merge_twin_evidence(run):
    old = _old_side(run)
    new = _new_side(run, old)
    page = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--branch", "codex/twin",
                   "--replay-of", old["p3"], "--page").stdout
    for text in ("Merge-twin evidence", old["m"], old["d"], new["twin"], new["n1"][:12], new["n3"][:12],
                 "new work and are not part of this proof"):
        assert text in page, text


def test_equal_tree_stays_first_when_it_finds_a_match(run):
    old = _old_side(run)
    new = _new_side(run, old)
    equal = _commit(run, _tree(run, old["start"]), "start twin", new["twin"])
    _publish_develop(run, equal)
    _git(run.work, "checkout", "-q", "-B", "codex/twin", _commit(run, _tree(run, old["p3"]), "tip", equal))
    plain = run.run("record", "rebind", PLAN_REL, "--session", NEW, "--branch", "codex/twin", "--map-start", "--dry-run")
    assert f"start {old['start'][:12]} -> {equal[:12]} proof equal-tree" in plain.stdout
    # A matching commit decides the proof kind: the replay is then checked the old way and the merge is refused,
    # never retried as merge-twin.
    assert _reason(_render(run, old)) == "rebind-replay-nonlinear"


def test_without_replay_of_the_start_stays_unproven(run):
    old = _old_side(run)
    _new_side(run, old)
    result = run.run("record", "render", PLAN_REL, "--session", NEW, "--action", "rebind", "--branch", "codex/twin")
    assert _reason(result) == "rebind-start-unproven"


def test_a_tree_that_differs_is_refused(run):
    old = _old_side(run)
    twin_head = _new_side(run, old, extra_work=False)
    _git(run.work, "checkout", "-q", "-B", "codex/twin", twin_head["n1"])
    run.write("sneaky.txt", "not in the old branch\n")
    _git(run.work, "add", "-A")
    _git(run.work, "commit", "-q", "-m", "phase 9 (different)")
    assert _reason(_render(run, old)) == "rebind-twin-tree-mismatch"


def test_a_first_commit_that_is_not_the_merge_tree_is_refused(run):
    old = _old_side(run)
    twin = _commit(run, _tree(run, old["d"]), "develop (rewritten)")
    _publish_develop(run, twin)
    wrong = _commit(run, _tree(run, old["p1"]), "not the merge tree", twin)
    _git(run.work, "checkout", "-q", "-b", "codex/twin", wrong)
    assert _reason(_render(run, old)) == "rebind-twin-tree-mismatch"


def test_a_first_commit_with_another_parent_is_refused(run):
    old = _old_side(run)
    twin = _commit(run, _tree(run, old["d"]), "develop (rewritten)")
    _publish_develop(run, twin)
    other = _commit(run, _tree(run, old["p1"]), "other base", twin)
    joined = _commit(run, _tree(run, old["m"]), "merge-shaped", twin, other)
    n2 = _commit(run, _tree(run, old["p2"]), "phase 9", joined)
    n3 = _commit(run, _tree(run, old["p3"]), "phase 10", n2)
    _git(run.work, "checkout", "-q", "-b", "codex/twin", n3)
    # The extra-parent commit is the first thing after the twin and is not M's tree, so the proof refuses.
    assert _reason(_render(run, old)) in ("rebind-twin-tree-mismatch", "rebind-replay-nonlinear")


def test_an_ambiguous_twin_is_refused_not_guessed(run):
    old = _old_side(run)
    twin = _commit(run, _tree(run, old["d"]), "develop (rewritten)")
    again = _commit(run, _tree(run, old["d"]), "develop (rewritten again)", twin)
    _publish_develop(run, again)
    n1 = _commit(run, _tree(run, old["m"]), "phases 1-8", again)
    n2 = _commit(run, _tree(run, old["p2"]), "phase 9", n1)
    n3 = _commit(run, _tree(run, old["p3"]), "phase 10", n2)
    _git(run.work, "checkout", "-q", "-b", "codex/twin", n3)
    assert _reason(_render(run, old)) == "rebind-twin-ambiguous"


def test_a_twin_that_is_not_on_develop_is_refused(run):
    old = _old_side(run)
    base = _commit(run, _tree(run, old["p1"]), "common base")
    twin = _commit(run, _tree(run, old["d"]), "twin only on the branch", base)
    develop = _commit(run, _tree(run, old["p3"]), "develop without the twin", base)
    _publish_develop(run, develop)
    n1 = _commit(run, _tree(run, old["m"]), "phases 1-8", twin)
    n2 = _commit(run, _tree(run, old["p2"]), "phase 9", n1)
    n3 = _commit(run, _tree(run, old["p3"]), "phase 10", n2)
    _git(run.work, "checkout", "-q", "-b", "codex/twin", n3)
    assert _reason(_render(run, old)) == "rebind-twin-not-on-develop"


def test_an_old_branch_without_a_merge_is_not_a_twin_case(run):
    shape_start, p1 = _git(run.work, "rev-parse", "HEAD~1"), _git(run.work, "rev-parse", "HEAD")
    base = _commit(run, _tree(run, p1), "rewritten base")
    _publish_develop(run, base)
    _git(run.work, "checkout", "-q", "-b", "codex/twin", base)
    old = {"p3": p1, "start": shape_start}
    assert _reason(_render(run, old)) == "rebind-start-unproven"


def test_two_merges_on_the_old_branch_are_refused(run):
    old = _old_side(run)
    _new_side(run, old)
    work = run.work
    _git(work, "checkout", "-q", "-b", "second-develop", old["start"])
    run.write("dev2.txt", "second\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "second develop work")
    second = _git(work, "rev-parse", "HEAD")
    _git(work, "checkout", "-q", "old-branch")
    _git(work, "merge", "-q", "--no-ff", "-m", "second merge", second)
    tip = _git(work, "rev-parse", "HEAD")
    _git(work, "checkout", "-q", "codex/twin")
    old["p3"] = tip
    assert _reason(_render(run, old)) == "rebind-twin-merge-ambiguous"


def _twin_rebound(run) -> dict:
    old = _old_side(run)
    _new_side(run, old)
    line = run.paste(NEW, "--action", "rebind", "--branch", "codex/twin", "--replay-of", old["p3"])
    assert run.run("record", "rebind", PLAN_REL, "--session", NEW, "--text", line, "--branch", "codex/twin",
                   "--replay-of", old["p3"]).returncode == 0
    return old


def test_the_signed_twin_evidence_cannot_be_edited(run):
    _twin_rebound(run)
    record = _record(run)
    record["rebinds"][0]["start"]["twin"]["pairs"][0]["tree"] = "0" * 40
    run.record_path().write_text(json.dumps(record), encoding="utf-8")
    assert run.check(NEW).stdout.splitlines()[0] == "BLOCKED: record-tampered"


@pytest.mark.parametrize("change", ["drop-twin", "short-pairs", "other-merge", "bad-pair", "no-replay"])
def test_a_re_signed_twin_history_that_does_not_link_is_still_tampering(run, monkeypatch, change):
    _twin_rebound(run)
    record = _record(run)
    entry = record["rebinds"][0]
    if change == "drop-twin":
        del entry["start"]["twin"]
    elif change == "short-pairs":
        entry["start"]["twin"]["pairs"].pop()
    elif change == "other-merge":
        entry["start"]["twin"]["merge"] = "4" * 40
    elif change == "bad-pair":
        entry["start"]["twin"]["pairs"][0]["new"] = "not-a-commit"
    else:
        entry["replay"] = None
    _resign(run, record, monkeypatch)
    assert run.check(NEW).stdout.splitlines()[0] == "BLOCKED: record-tampered"
