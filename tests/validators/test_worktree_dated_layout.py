"""Dated worktree layout: `<root>/<project>/<YYYY-MM-DD>-<name>`, aliases, legacy folders, migration.

Real Git repositories and the real resolver and executor run in a temporary directory;
nothing touches the developer's repositories, worktrees, run records or home.
"""

from __future__ import annotations

import contextlib
import datetime
import hashlib
import io
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from scripts import nexus_worktrees as nw

TODAY = datetime.date.today().isoformat()


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", "-c", "protocol.file.allow=always", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout


def make_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    git("init", "-q", cwd=path)
    (path / "a.txt").write_text("one\n", encoding="utf-8")
    git("add", ".", cwd=path)
    git("commit", "-q", "-m", "init", cwd=path)
    return path


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    home = tmp_path / "home"
    home.mkdir()
    cfg = tmp_path / "gitconfig"
    cfg.write_text(
        "[user]\n\tname = F\n\temail = f@example.invalid\n[init]\n\tdefaultBranch = main\n",
        encoding="utf-8",
    )
    for key, value in {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "NEXUS_HUB_HOME": str(home / ".nexus-hub"),
        "NEXUS_WORKTREE_STATE": str(tmp_path / "state"),
        "NEXUS_WORKTREE_ROOT": str(tmp_path / "central"),
        "NEXUS_HUB_RUNS_DIR": str(tmp_path / "runs"),
        "GIT_CONFIG_GLOBAL": str(cfg),
        "GIT_CONFIG_NOSYSTEM": "1",
    }.items():
        monkeypatch.setenv(key, value)
    return {
        "repo": make_repo(tmp_path / "ws" / "app"),
        "tmp": tmp_path,
        "central": tmp_path / "central",
        "ws": tmp_path / "ws",
        "state": tmp_path / "state",
    }


@pytest.fixture(autouse=True)
def clean_faults():
    yield
    for name in nw.FAULTS:
        nw.FAULTS[name] = None


def call(*argv: str) -> tuple[int, dict]:
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        rc = nw.main(list(argv))
    text = buffer.getvalue().strip()
    return rc, json.loads(text) if text else {}


def create(world: dict[str, Path], name: str, branch: str, *extra: str, repo: Path | None = None):
    return call(
        "create",
        "--repo",
        str(repo or world["repo"]),
        "--branch",
        branch,
        "--base",
        "HEAD",
        "--name",
        name,
        "--json",
        *extra,
    )


def snapshot(top: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not top.exists():
        return out
    for current, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if d != ".git"]
        for f in files:
            full = Path(current) / f
            out[str(full.relative_to(top))] = hashlib.sha256(full.read_bytes()).hexdigest()
        for d in dirs:
            out[str((Path(current) / d).relative_to(top)) + "/"] = ""
    return out


def identities(world: dict[str, Path]) -> dict:
    return json.loads((world["state"] / "identities.json").read_text(encoding="utf-8"))["repos"]


# --------------------------------------------------------------------------- layout and identifier


def test_create_uses_project_and_dated_folder_and_hides_the_identifier(world: dict[str, Path]) -> None:
    rc, out = create(world, "merchant-offers", "feat/offers", "--date", "2026-11-22")
    assert rc == 0 and out["status"] == "created", out
    dest = Path(out["path"])
    assert dest == world["central"] / "app" / "2026-11-22-merchant-offers"
    assert not any(re.search(r"-[0-9a-f]{8}$", part) for part in dest.relative_to(world["central"]).parts)
    marker = json.loads((dest.parent / nw.PROJECT_MARKER).read_text(encoding="utf-8"))
    (identity_id, record), = identities(world).items()
    assert marker["repo_id"] == identity_id == out["identity"] and record["project"] == "app"
    rc, listing = call("list", "--repo", str(world["repo"]), "--json")
    row = next(w for w in listing["worktrees"] if not w["main"])
    assert rc == 0 and row["in_policy"] is True and listing["project"] == "app"


def test_name_and_date_stay_stable_on_a_later_create(world: dict[str, Path]) -> None:
    rc, first = create(world, "stable", "feat/stable", "--date", "2026-11-22")
    assert rc == 0
    rc, again = create(world, "stable", "feat/stable", "--date", "2026-12-05")
    assert rc == 0 and again["status"] == "exists" and again["path"] == first["path"]
    assert again["date"] == "2026-11-22"
    rc, other = create(world, "stable", "feat/different", "--date", "2026-12-05")
    assert rc == 2 and other["code"] == "destination-registered-other-branch"


def test_date_and_name_are_validated_before_anything_is_written(world: dict[str, Path]) -> None:
    for name, extra, code in (
        ("2026-12-01-merchant", [], "name-has-date-prefix"),
        ("ok", ["--date", "2026-13-40"], "invalid-date"),
        ("ok", ["--date", "tomorrow"], "invalid-date"),
    ):
        rc, out = create(world, name, "feat/x", *extra)
        assert rc == 2 and out["code"] == code, out
    assert not world["central"].exists() and "feat/x" not in git("branch", cwd=world["repo"])


def test_duplicate_name_under_another_date_is_refused_and_nothing_is_overwritten(
    world: dict[str, Path],
) -> None:
    rc, out = create(world, "alpha", "feat/alpha", "--date", "2026-11-22")
    assert rc == 0
    folder = Path(out["path"]).parent
    squatter = folder / "2026-11-23-beta"
    squatter.mkdir()
    (squatter / "keep.txt").write_text("precious\n", encoding="utf-8")
    before = snapshot(folder)
    rc, refused = create(world, "beta", "feat/beta", "--date", "2026-12-01")
    assert rc == 2 and refused["code"] == "name-duplicate", refused
    assert snapshot(folder) == before and "feat/beta" not in git("branch", cwd=world["repo"])


# --------------------------------------------------------------------------- aliases


def test_two_repositories_with_one_name_need_an_explicit_alias(world: dict[str, Path]) -> None:
    other = make_repo(world["tmp"] / "other" / "app")
    rc, first = create(world, "one", "feat/one", "--date", "2026-11-22")
    assert rc == 0
    before_state = (world["state"] / "identities.json").read_text(encoding="utf-8")
    before_tree = snapshot(world["central"])
    rc, refused = create(world, "two", "feat/two", repo=other)
    assert rc == 2 and refused["code"] == "project-name-conflict" and "--alias" in refused["message"]
    assert snapshot(world["central"]) == before_tree
    assert (world["state"] / "identities.json").read_text(encoding="utf-8") == before_state
    for bad in ("App Two", "CON", "2026-11-22-x", "../x"):
        rc, out = call("project", "--repo", str(other), "--alias", bad, "--json")
        assert rc == 2 and out["code"] == "alias-invalid", (bad, out)
    rc, recorded = call("project", "--repo", str(other), "--alias", "app-two", "--json")
    assert rc == 0 and recorded["status"] == "recorded" and recorded["project"] == "app-two"
    rc, made = create(world, "two", "feat/two", "--date", "2026-11-22", repo=other)
    assert rc == 0 and Path(made["path"]).parent.name == "app-two"
    assert Path(first["path"]).parent.name == "app" and made["identity"] != first["identity"]
    rc, again = call("path", "--repo", str(other), "--name", "three", "--json")
    assert rc == 0 and again["project"] == "app-two" and again["project_source"] == "alias"


def test_a_recorded_alias_or_an_existing_dated_worktree_blocks_renaming_the_folder(
    world: dict[str, Path],
) -> None:
    rc, _ = call("project", "--repo", str(world["repo"]), "--alias", "first-name", "--json")
    assert rc == 0
    rc, out = call("project", "--repo", str(world["repo"]), "--alias", "second-name", "--json")
    assert rc == 2 and out["code"] == "alias-change"
    rc, plain = call("path", "--repo", str(world["repo"]), "--name", "x", "--json")
    assert rc == 0 and plain["project"] == "first-name"
    other = make_repo(world["tmp"] / "elsewhere" / "tool")
    rc, _ = create(world, "x", "feat/x", repo=other)
    assert rc == 0
    rc, out = call("project", "--repo", str(other), "--alias", "renamed", "--json")
    assert rc == 2 and out["code"] == "alias-change"


# --------------------------------------------------------------------------- legacy and foreign project folders


def test_project_folder_with_foreign_entries_is_refused_and_left_untouched(world: dict[str, Path]) -> None:
    folder = world["central"] / "app"
    (folder / "someone-elses-checkout").mkdir(parents=True)
    (folder / "after.txt").write_text("loose file\n", encoding="utf-8")
    before = snapshot(world["central"])
    before_folder = snapshot(folder)
    rc, out = create(world, "new", "feat/new", "--date", "2026-11-22")
    assert rc == 2 and out["code"] == "project-folder-legacy" and "--alias" in out["message"], out
    rc, shown = call("project", "--repo", str(world["repo"]), "--json")
    assert rc == 2 and shown["code"] == "project-folder-legacy"
    assert snapshot(world["central"]) == before and "feat/new" not in git("branch", cwd=world["repo"])
    rc, recorded = call("project", "--repo", str(world["repo"]), "--alias", "app-main", "--json")
    assert rc == 0 and recorded["project_folder_state"] == "absent"
    rc, made = create(world, "new", "feat/new", "--date", "2026-11-22")
    assert rc == 0 and Path(made["path"]).parent.name == "app-main"
    assert snapshot(folder) == before_folder


def test_folder_holding_only_this_repositorys_own_legacy_worktrees_is_shared_safely(
    world: dict[str, Path],
) -> None:
    legacy = world["central"] / "app" / "old-style"
    legacy.parent.mkdir(parents=True)
    git("worktree", "add", "-q", "-b", "old", str(legacy), cwd=world["repo"])
    (legacy / "wip.txt").write_text("unsaved\n", encoding="utf-8")
    before = snapshot(legacy)
    rc, out = create(world, "fresh", "feat/fresh", "--date", "2026-11-22")
    assert rc == 0 and out["project_folder_state"] == "adoptable" and out["legacy_entries"] == ["old-style"]
    assert snapshot(legacy) == before and (legacy.parent / nw.PROJECT_MARKER).is_file()
    rc, listing = call("list", "--repo", str(world["repo"]), "--json")
    rows = {Path(w["path"]).name: w for w in listing["worktrees"] if not w["main"]}
    assert rows["2026-11-22-fresh"]["in_policy"] is True
    assert rows["old-style"]["in_policy"] is False
    assert rows["old-style"]["canonical_destination"].endswith(f"-old-style")
    rc, shown = call("project", "--repo", str(world["repo"]), "--json")
    assert rc == 0 and shown["legacy_entries"] == ["old-style"]


def test_another_repositorys_marker_is_never_adopted(world: dict[str, Path]) -> None:
    folder = world["central"] / "app"
    folder.mkdir(parents=True)
    (folder / nw.PROJECT_MARKER).write_text(
        json.dumps({"schema": nw.PROJECT_MARKER_SCHEMA, "project": "app", "repo_id": "app-deadbeef"}),
        encoding="utf-8",
    )
    rc, out = create(world, "x", "feat/x")
    assert rc == 2 and out["code"] == "project-name-conflict"
    (folder / nw.PROJECT_MARKER).write_text("not json", encoding="utf-8")
    rc, out = create(world, "x", "feat/x")
    assert rc == 2 and out["code"] == "project-marker-malformed"


def test_worktrees_under_the_retired_hashed_folder_are_reported_never_moved_by_create(
    world: dict[str, Path],
) -> None:
    old = world["central"] / "app-0123abcd" / "old"
    old.parent.mkdir(parents=True)
    git("worktree", "add", "-q", "-b", "old", str(old), cwd=world["repo"])
    before = snapshot(old)
    rc, made = create(world, "new", "feat/new", "--date", "2026-11-22")
    assert rc == 0 and snapshot(old) == before and old.is_dir()
    rc, listing = call("list", "--repo", str(world["repo"]), "--json")
    row = next(w for w in listing["worktrees"] if Path(w["path"]).name == "old")
    assert row["in_policy"] is False
    assert Path(row["canonical_destination"]).parent == Path(made["path"]).parent


def test_audit_flags_two_repositories_that_share_a_project_name(world: dict[str, Path]) -> None:
    make_repo(world["tmp"] / "other" / "app")
    out = world["tmp"] / "report.json"
    rc, _ = call("audit", "--root", str(world["tmp"]), "--output", str(out))
    report = json.loads(out.read_text(encoding="utf-8"))
    kinds = {f["kind"] for f in report["findings"]}
    assert "duplicate-project-name" in kinds and report["full_machine_claim_allowed"] is False


# --------------------------------------------------------------------------- reviewed migration (MileStone-style)


def propose(world: dict[str, Path], *extra: str, name: str = "m.json") -> tuple[Path, str, dict]:
    audit_out = world["tmp"] / f"audit-{name}"
    rc, _ = call("audit", "--root", str(world["ws"]), "--output", str(audit_out))
    assert rc == 0
    manifest = world["tmp"] / name
    rc, out = call(
        "migrate", "--dry-run", "--inventory", str(audit_out), "--manifest", str(manifest), "--include-dirty", *extra
    )
    assert rc == 0, out
    return manifest, out["sha256"], json.loads(manifest.read_text(encoding="utf-8"))


def authorize(world: dict[str, Path], manifest_path: Path, digest: str, item: dict) -> None:
    rc, out = call(
        "migrate", "--approve", "--manifest", str(manifest_path), "--expect-sha256", digest,
        "--item", item["id"], "--approver", "maintainer",
    )
    assert rc == 0, out
    notice = (world["state"] / "notices" / f"{manifest_path.stem}.txt").read_text(encoding="utf-8")
    token = re.search(rf"--item {item['id']} --token ([0-9a-f]{{32}})", notice).group(1)
    rc, out = call(
        "migrate", "--ack", "--manifest", str(manifest_path), "--expect-sha256", digest,
        "--item", item["id"], "--token", token, "--checkpoint-note", "saved",
    )
    assert rc == 0, out


def milestone_world(world: dict[str, Path]) -> dict[str, Path]:
    repo = make_repo(world["tmp"] / "ws" / "MileStone")
    offers = world["ws"] / "MileStone-v0.6.0-merchant-offers"
    nav = world["ws"] / "MileStone-fix-trackers-nav"
    live = world["ws"] / "MileStone-v0.5.0-chase-benefits"
    git("worktree", "add", "-q", "-b", "feat/v0.6.0-merchant-offers", str(offers), cwd=repo)
    git("worktree", "add", "-q", "-b", "fix/trackers-nav", str(nav), cwd=repo)
    git("worktree", "add", "-q", "-b", "feat/v0.5.0-chase", str(live), cwd=repo)
    (offers / "wip.txt").write_text("unsaved offers work\n", encoding="utf-8")
    (nav / "deep" / "dir").mkdir(parents=True)
    (nav / "deep" / "dir" / "n.bin").write_bytes(bytes(range(256)))
    runs = world["tmp"] / "runs"
    runs.mkdir()
    (runs / "run1.json").write_text(json.dumps({"worktree": str(live), "completed": None}), encoding="utf-8")
    return {"repo": repo, "offers": offers, "nav": nav, "live": live}


def test_milestone_style_migration_moves_to_dated_names_and_keeps_signed_runs_in_place(
    world: dict[str, Path],
) -> None:
    ms = milestone_world(world)
    # Hazard from the real machine: the project folder already holds legacy and foreign entries.
    folder = world["central"] / "milestone"
    (folder / "stale-checkout").mkdir(parents=True)
    path, digest, manifest = propose(world, name="blocked.json")
    mine = [i for i in manifest["items"] if i["repository"]["main_path"].endswith("MileStone")]
    assert mine and all(i["disposition"] != "move" for i in mine)
    assert any("project-folder-legacy" in (i["reason"] or "") for i in mine)
    assert snapshot(folder) == {"stale-checkout/": ""} and ms["offers"].is_dir()
    rc, _ = call("project", "--repo", str(ms["repo"]), "--alias", "milestone-app", "--json")
    assert rc == 0
    before = {k: snapshot(ms[k]) for k in ("offers", "nav", "live")}
    path, digest, manifest = propose(
        world,
        "--name", f"{ms['offers']}=merchant-offers",
        "--date", f"{ms['offers']}=2026-11-22",
        "--name", f"{ms['nav']}=fix-trackers-nav",
        "--date", f"{ms['nav']}=2026-10-03",
        name="m.json",
    )
    by = {nw.key_of(i["worktree"]["path"]): i for i in manifest["items"]}
    offers, nav, live = (by[nw.key_of(ms[k])] for k in ("offers", "nav", "live"))
    assert offers["destination"] == str(world["central"] / "milestone-app" / "2026-11-22-merchant-offers")
    assert nav["destination"] == str(world["central"] / "milestone-app" / "2026-10-03-fix-trackers-nav")
    assert live["disposition"] == "pending" and live["owner"] == "native-run-owner"
    for item in (offers, nav):
        assert item["disposition"] == "move"
        authorize(world, path, digest, item)
    rc, out = call("migrate", "--apply", "--manifest", str(path), "--expect-sha256", digest)
    results = {r["item"]: r for r in out["results"]}
    assert results[offers["id"]]["outcome"] == "moved" and results[nav["id"]]["outcome"] == "moved", out
    assert rc == 3  # the signed-run item is still pending, which is the intended partial result
    assert not ms["offers"].exists() and not ms["nav"].exists()
    assert snapshot(Path(offers["destination"])) == before["offers"]
    assert snapshot(Path(nav["destination"])) == before["nav"]
    assert ms["live"].is_dir() and snapshot(ms["live"]) == before["live"]
    assert snapshot(world["central"] / "milestone") == {"stale-checkout/": ""}
    rc, listing = call("list", "--repo", str(ms["repo"]), "--json")
    rows = {nw.key_of(w["path"]): w for w in listing["worktrees"] if not w["main"]}
    assert rows[nw.key_of(offers["destination"])]["in_policy"] is True
    assert rows[nw.key_of(ms["live"])]["in_policy"] is False
