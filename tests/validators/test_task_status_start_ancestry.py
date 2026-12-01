"""A task is `met` only when its start commit is an ancestor of HEAD.

`_task_status` asks `git log <start>..HEAD -- <path>`. When the start is not an ancestor
of HEAD (history rewritten or replaced), that range covers almost the whole history, so
any task whose path was ever touched read `met`. The status is now `cannot-verify`, with a
plain notice. Disposable repositories and a throwaway runs directory prove local behavior.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from .test_check_plan_completion import (  # noqa: F401
    CHECKER,
    PLAN_REL,
    SESSION,
    Fixture,
    _build,
    _git,
    _isolated_git_config,
    _resign,
)


@pytest.fixture
def complete(tmp_path: Path) -> Fixture:
    return _build(tmp_path)


def _restart_at(fx: Fixture, start: str, monkeypatch: pytest.MonkeyPatch) -> None:
    record = json.loads(fx.record_path().read_text(encoding="utf-8"))
    record["start_head"] = start
    _resign(fx, record, monkeypatch)


def _unrelated_commit(fx: Fixture) -> str:
    """A real commit object that is not an ancestor of HEAD (a root commit of its own)."""
    tree = _git(fx.work, "rev-parse", "HEAD^{tree}")
    return _git(fx.work, "commit-tree", tree, "-m", "replaced history")


def _predicates(result) -> dict:
    return next(
        json.loads(line)
        for line in result.stdout.splitlines()
        if line.startswith("{")
    )["predicates"]


def _module(monkeypatch: pytest.MonkeyPatch):
    spec = importlib.util.spec_from_file_location("cpc_start_ancestry", CHECKER)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_an_ancestor_start_counts_tasks_as_before(complete: Fixture) -> None:
    result = complete.check()
    assert result.stdout.startswith("PLAN COMPLETE"), result.stdout + result.stderr
    assert "not an ancestor" not in result.stderr


def test_a_start_that_is_not_an_ancestor_is_cannot_verify(
    complete: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    _restart_at(complete, _unrelated_commit(complete), monkeypatch)
    result = complete.run(
        "check", PLAN_REL, "--session", SESSION, "--json"
    )
    predicates = _predicates(result)
    assert predicates["task.T001"] == "cannot-verify"
    assert predicates["task.T002"] == "cannot-verify"
    assert not result.stdout.startswith("PLAN COMPLETE")
    assert "is not an ancestor of HEAD" in result.stderr


def test_a_missing_start_object_is_cannot_verify(
    complete: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    _restart_at(complete, "1" * 40, monkeypatch)
    predicates = _predicates(
        complete.run("check", PLAN_REL, "--session", SESSION, "--json")
    )
    assert predicates["task.T001"] == "cannot-verify"


def test_an_unticked_task_stays_unmet_whatever_the_start(
    complete: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx_module = _module(monkeypatch)
    ctx = ctx_module.Context(str(complete.work / PLAN_REL), ctx_module.Budget(30))
    start = _unrelated_commit(complete)
    assert ctx_module._task_status(ctx, False, "src/a.txt", start) == "unmet"
    assert ctx_module._task_status(ctx, True, "src/a.txt", None) == "met"


@pytest.mark.parametrize(
    "path", ["src/a.txt", "docs/decisions/proposed/YYYY-MM-DD-note.md"]
)
def test_every_task_path_kind_shares_the_ancestry_gate(
    complete: Fixture, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    """Plain and dated task paths (and so plan and minor-member evaluation) use one function."""
    module = _module(monkeypatch)
    ctx = module.Context(str(complete.work / PLAN_REL), module.Budget(30))
    assert module._task_status(ctx, True, path, _unrelated_commit(complete)) == "cannot-verify"
    assert module._task_status(ctx, True, path, "2" * 40) == "cannot-verify"



def test_a_real_ancestor_start_still_credits_touched_paths(
    complete: Fixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = _module(monkeypatch)
    ctx = module.Context(str(complete.work / PLAN_REL), module.Budget(30))
    start = _git(complete.work, "rev-parse", "HEAD~1")
    assert module._task_status(ctx, True, "src/a.txt", start) == "met"
    assert module._task_status(ctx, True, "src/never-touched.txt", start) == "unmet"
