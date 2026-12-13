"""`nexus-hub worktree project --rename` (v4.15.28 T017).

The owner's 2026-12-11 cleanup needed a hand edit of `identities.json` because a recorded
project folder could not be renamed. These tests drive the real CLI on real worktrees in a
throwaway root: a dry run first, the move with repair, the marker and identity update, and
each refusal (another repository's folder, a non-empty target, a locked worktree, a live
run record).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import nexus_worktrees as nw

from . import test_worktree_dated_layout as layout

call, create, git, make_repo = layout.call, layout.create, layout.git, layout.make_repo
world = layout.world  # the shared fixtures, registered for this file
clean_faults = layout.clean_faults


def _rename(world: dict[str, Path], name: str, *extra: str) -> tuple[int, dict]:
    return call("project", "--repo", str(world["repo"]), "--rename", name, "--json", *extra)


def _identities(world: dict[str, Path]) -> dict:
    return json.loads((world["state"] / "identities.json").read_text(encoding="utf-8"))["repos"]


def test_a_dry_run_lists_the_moves_and_changes_nothing(world) -> None:
    rc, made = create(world, "feature", "feat/x")
    assert rc == 0, made
    before = sorted(p.name for p in world["central"].iterdir())
    rc, plan = _rename(world, "renamed-app")
    assert rc == 0 and plan["status"] == "dry-run"
    assert [Path(m["to"]).parent.name for m in plan["moves"]] == ["renamed-app"]
    assert sorted(p.name for p in world["central"].iterdir()) == before


def test_apply_moves_the_worktrees_and_records_the_new_folder(world) -> None:
    rc, made = create(world, "feature", "feat/x")
    assert rc == 0, made
    old = Path(made["path"])
    rc, done = _rename(world, "renamed-app", "--apply")
    assert rc == 0 and done["status"] == "renamed", done
    new = world["central"] / "renamed-app" / old.name
    assert new.is_dir() and not old.exists()
    listed = git("worktree", "list", "--porcelain", cwd=world["repo"])
    assert str(new).replace("\\", "/").lower() in listed.replace("\\", "/").lower()
    assert git("status", "--short", cwd=new) == ""
    assert [entry["project"] for entry in _identities(world).values()] == ["renamed-app"]
    marker = json.loads((world["central"] / "renamed-app" / nw.PROJECT_MARKER).read_text(encoding="utf-8"))
    assert marker["project"] == "renamed-app"
    assert not (world["central"] / old.parent.name).exists()
    rc, shown = call("project", "--repo", str(world["repo"]), "--json")
    assert rc == 0 and shown["project"] == "renamed-app"


def test_a_folder_owned_by_another_repository_is_refused(world) -> None:
    other = make_repo(world["ws"] / "other")
    rc, _ = create(world, "x", "feat/o", repo=other)
    assert rc == 0
    rc, _ = create(world, "feature", "feat/x")
    assert rc == 0
    rc, refused = _rename(world, "other", "--apply")
    assert rc == nw.EXIT_REFUSED and refused.get("code") == "project-name-conflict", refused


def test_a_non_empty_target_folder_is_refused(world) -> None:
    rc, _ = create(world, "feature", "feat/x")
    assert rc == 0
    target = world["central"] / "taken"
    target.mkdir(parents=True)
    (target / "notes.txt").write_text("mine", encoding="utf-8")
    rc, refused = _rename(world, "taken", "--apply")
    assert rc == nw.EXIT_REFUSED and refused.get("code") == "rename-target-exists", refused
    assert (target / "notes.txt").read_text(encoding="utf-8") == "mine"


def test_a_locked_worktree_is_refused(world) -> None:
    rc, made = create(world, "feature", "feat/x")
    assert rc == 0
    git("worktree", "lock", made["path"], cwd=world["repo"])
    rc, refused = _rename(world, "renamed-app", "--apply")
    assert rc == nw.EXIT_REFUSED and refused.get("code") == "worktree-locked", refused
    assert Path(made["path"]).is_dir()


def test_a_worktree_named_by_a_live_run_record_is_refused(world) -> None:
    rc, made = create(world, "feature", "feat/x")
    assert rc == 0
    runs = world["tmp"] / "runs"
    runs.mkdir(exist_ok=True)
    (runs / "record.json").write_text(json.dumps({"worktree": made["path"]}), encoding="utf-8")
    rc, refused = _rename(world, "renamed-app", "--apply")
    assert rc == nw.EXIT_REFUSED and refused.get("code") == "run-record-active", refused
    assert Path(made["path"]).is_dir()


@pytest.mark.parametrize("extra", [("--alias", "x")])
def test_rename_and_alias_are_not_combined(world, extra) -> None:
    rc, refused = call("project", "--repo", str(world["repo"]), "--rename", "y", *extra, "--json")
    assert rc == nw.EXIT_REFUSED and refused.get("code") == "rename-with-alias", refused
