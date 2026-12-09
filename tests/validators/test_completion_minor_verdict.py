"""The minor verdict, the member gate, and the closing pull request (v4.13.6 Phase 5).

Covers T035-T044 in throwaway repositories with a local bare remote and the
committed `gh` stand-in:

- `check-minor` precedence (tampered, paused, blocked, predicates), a blocker in
  plan 2 of 3, a paused minor, a plan added after approval, a member that no
  longer resolves, and budget exhaustion;
- the member gate: `record member-start` refusing a stale fetch, an unfinished
  previous member, and a missing back-merge, and `check-minor` refusing a member
  whose recorded base predates the previous release;
- `minor.close-pr` with a red check, the local fix, and the back-merge; a minor
  record without the closing classes never completing (BG-3); and `cleanup.merged`
  keyed on the minor's last merge;
- a two-plan walk from the record to `MINOR COMPLETE v0.5` through both releases,
  the migration, the archive, the closing pull request, and the final cleanup pass;
- resuming in a new session with the resume paste;
- the runner and the turn-end gate on a schema-2 record, the gate parametrized
  over both hook implementations.

No case touches the network.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from .test_check_plan_completion import (  # noqa: F401  (autouse fixture re-exported)
    _git,
    _isolated_git_config,
)
from .test_completion_minor_record import (  # noqa: F401  (autouse fixture re-exported)
    SESSION,
    _no_transport_overrides,
)
from .test_gap_migration_and_archive import BG2, GAPS05, LINK_CHECKER, V05, WN3, Close, ledger, section
from .test_run_plan import Env, authenticated_minor

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "scripts"
HOOKS = REPO_ROOT / "catalog" / "hooks"
sys.path.insert(0, str(SCRIPTS))
import check_plan_completion as ck  # noqa: E402
import completion_minor as cm  # noqa: E402

EVIDENCE_SECTIONS = [s for s in ck.REQUIRED_SECTIONS if s != "Full-suite testing and stabilization"]
GREEN = [{"name": "ci", "bucket": "pass"}]
RED = [{"name": "ci", "bucket": "fail"}]


def test_minor_close_status_detail_preserves_blocker_and_record_bytes(walk) -> None:
    walk.forge_minor()
    blocked = walk.run("record", "block", "--minor", "v0.5", "--session", SESSION, "--category", "no-progress", "--evidence", "fixture status blocker")
    assert blocked.returncode == 3, blocked.stdout + blocked.stderr
    record_path = walk.record_path()
    before = record_path.read_bytes()
    for _ in range(2):
        result = walk.close("status", "--minor", "v0.5", "--detail")
        assert result.returncode == 3, result.stdout + result.stderr
        assert result.stdout.splitlines()[0] == "BLOCKED: no-progress"
        assert "detail scanned=" in result.stdout
        assert record_path.read_bytes() == before


class Walk(Close):
    """The two-plan v0.5 fixture (v0.5.2 alpha, v0.5.10 omega) driven through a minor run."""

    def forge_minor(self, *, bound: tuple[str, ...] = ("v0.5#WN-3",), archive: bool = True,
                    extra: tuple[str, ...] = ("cleanup-merged", "minor-close-pr"),
                    named: tuple[str, ...] = ()) -> dict:
        record = self.forge(bound=bound, archive=archive, named=named)
        record["approvals"]["classes"] += [{"class": name} for name in extra]
        self.write_record(record, resign=True)
        return record

    def verdict(self, session: str | None = None) -> cm.MinorVerdict:
        return cm.check_minor(ck, self.rctx(), "v0.5", session)

    def check(self, *args: str) -> subprocess.CompletedProcess:
        return self.run("check-minor", "v0.5", *args)

    def member_start(self, version: str, session: str = SESSION, head: str | None = None) -> subprocess.CompletedProcess:
        """The runbook's gate step: the new member branch is cut from the local `origin/develop`."""
        base = head or _git(self.work, "rev-parse", "origin/develop").strip()
        return self.run("record", "member-start", "--minor", "v0.5", "--member", version, "--session", session,
                        "--head", base)

    def both_released(self, *, start: bool = True) -> None:
        if start:
            assert _first(self.member_start("v0.5.2")).startswith("STARTED")
        self.release_member("v0.5.2", "alpha")
        if start:
            assert _first(self.member_start("v0.5.10")).startswith("STARTED")
        self.release_member("v0.5.10", "omega")

    def merge_close(self, *files: tuple[str, str], checks: list[dict] | None = None) -> str:
        """Cut `chore/close-v0.5` from origin/develop, commit `files`, merge it into develop, publish."""
        _git(self.work, "checkout", "-q", "-b", "chore/close-v0.5", "origin/develop")
        for rel, text in files:
            self.write(rel, text)
        self.commit("close v0.5")
        _git(self.work, "checkout", "-q", "develop")
        _git(self.work, "merge", "-q", "--ff-only", "chore/close-v0.5")
        self.publish("develop")
        merge = self.head()
        self.pr("chore/close-v0.5", "MERGED", GREEN if checks is None else checks, merge)
        _git(self.work, "branch", "-q", "-D", "chore/close-v0.5")
        return merge

    def gh(self, **updates: object) -> None:
        self.state.update(updates)
        self.save_state()

    def pr(self, branch: str, state: str, checks: list[dict], merge: str | None = None) -> None:
        entry: dict = {"state": state, "checks": checks}
        if merge:
            entry["merge_commit"] = merge
        self.state.setdefault("pr_by_branch", {})[branch] = entry
        self.save_state()

    def release_member(self, version: str, slug: str, *, back_merge: bool = True) -> None:
        """The member's work lands on main through its merged pull request, then the release."""
        rel = f"{V05}/plans/{version}-{slug}.md"
        self.write(rel, self.read(rel).replace("- [ ] T001", "- [x] T001"))
        self.write(f"src/{slug}.txt", f"{slug}\n")
        self.write(f"tests/test_{slug}.py", "def test_part():\n    assert True\n")
        body = "".join(f"## {name}\n\nDone.\n\n" for name in EVIDENCE_SECTIONS)
        body += f"## Full-suite testing and stabilization\n\n`pytest -q`: 3 passed, including tests/test_{slug}.py.\n"
        self.write(f"{V05}/development/{version}-last-phase-evidence.md", "# Evidence\n\n" + body)
        changelog = self.work / "CHANGELOG.md"
        old = changelog.read_text(encoding="utf-8") if changelog.exists() else "# Changelog\n"
        self.write("CHANGELOG.md", old + f"\n## [{version.lstrip('v')}] - 2026-09-29\n")
        self.commit(f"release {version}")
        head = self.head()
        _git(self.work, "tag", version)
        self.publish("main", version)
        self.state["releases"][version] = False
        self.pr(f"feat/{version}-{slug}", "MERGED", GREEN, head)
        if back_merge:
            self.integrate()

    def merge_member_untagged(self, version: str, slug: str, *, merged: bool = True, task_done: bool = True) -> str:
        """A finished member lands on develop through its merged pull request; no tag, release or changelog."""
        rel = f"{V05}/plans/{version}-{slug}.md"
        if task_done:
            self.write(rel, self.read(rel).replace("- [ ] T001", "- [x] T001"))
        self.write(f"src/{slug}.txt", f"{slug}\n")
        self.write(f"tests/test_{slug}.py", "def test_part():\n    assert True\n")
        body = "".join(f"## {name}\n\nDone.\n\n" for name in EVIDENCE_SECTIONS)
        body += f"## Full-suite testing and stabilization\n\n`pytest -q`: 3 passed, including tests/test_{slug}.py.\n"
        self.write(f"{V05}/development/{version}-last-phase-evidence.md", "# Evidence\n\n" + body)
        self.commit(f"merge {version}")
        head = self.head()
        _git(self.work, "branch", "-f", "develop", head)
        self.publish("develop")
        if merged:
            self.pr(f"feat/{version}-{slug}", "MERGED", GREEN, head)
        return head

    def gaps_ledger(self) -> None:
        self.write(GAPS05, ledger("v0.5", section("v0.5.2", 1, WN3), status="finalized"))
        self.commit("ledgers")
        self.integrate()


@pytest.fixture()
def walk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, minor_git_seed: Path) -> Walk:
    return Walk(tmp_path, monkeypatch, minor_git_seed)


def _first(result: subprocess.CompletedProcess) -> str:
    return result.stdout.splitlines()[0] if result.stdout else ""


# --------------------------------------------------------------------------- precedence


def test_tampered_wins_over_pause_and_blockers(walk: Walk) -> None:
    record = walk.forge_minor()
    record["pause"] = {"at": ck._now()}
    record["blockers"] = [{"category": "no-progress", "open": True, "version": "v0.5.2"}]
    walk.write_record(record, resign=True)
    rel = f"{V05}/plans/v0.5.10-omega.md"
    walk.write(rel, walk.read(rel) + "\nAn instruction appended after approval.\n")
    verdict = walk.verdict()
    assert (verdict.line, verdict.code) == ("BLOCKED: record-tampered", ck.EXIT_BLOCKED)
    assert verdict.members == [] and verdict.minor == []


def test_paused_minor_wins_over_blockers_and_prints_no_lines(walk: Walk) -> None:
    record = walk.forge_minor()
    record["pause"] = {"at": ck._now()}
    record["blockers"] = [{"category": "no-progress", "open": True, "version": "v0.5.2"}]
    walk.write_record(record, resign=False)  # pause and blockers are unsigned (WN-8)
    result = walk.check()
    assert result.returncode == ck.EXIT_PAUSED
    assert result.stdout.splitlines() == ["PAUSED"]


def test_a_member_that_no_longer_resolves_is_tampered(walk: Walk) -> None:
    walk.forge_minor()
    (walk.work / f"{V05}/plans/v0.5.10-omega.md").unlink()
    assert walk.verdict().line == "BLOCKED: record-tampered"


def test_blocker_in_plan_2_of_3_stops_the_whole_run(walk: Walk) -> None:
    walk.plan("v0.5.1", "first")
    walk.commit("third plan")
    walk.integrate()
    walk.forge_minor()
    blocked = walk.run("record", "block", "--minor", "v0.5", "--member", "v0.5.2",
                       "--category", "unreproducible-red-check", "--evidence", "ci red, not reproducible")
    assert (blocked.returncode, _first(blocked)) == (3, "BLOCKED: unreproducible-red-check (v0.5.2)")
    result = walk.check()
    assert result.returncode == 3
    assert result.stdout.splitlines() == ["BLOCKED: unreproducible-red-check (v0.5.2)"]
    # No further phase: the next member cannot pass its gate while the blocker is open.
    later = walk.member_start("v0.5.10")
    assert (later.returncode, _first(later)) == (3, "BLOCKED: unreproducible-red-check (v0.5.2)")
    assert "start_head" not in next(m for m in walk.record()["members"] if m["version"] == "v0.5.10")


def test_a_blocker_the_approvals_already_answer_is_rejected(walk: Walk) -> None:
    walk.forge_minor()
    result = walk.run("record", "block", "--minor", "v0.5", "--member", "v0.5.2", "--category",
                      "approval-not-covered", "--evidence", "x", "--approval-class", "push-merge")
    assert result.returncode == ck.EXIT_MALFORMED
    assert walk.record()["blockers"] == []


def test_a_plan_added_after_approval_is_never_absorbed(walk: Walk) -> None:
    walk.forge_minor()
    walk.plan("v0.5.11", "late")
    walk.commit("a plan added after the approval")
    verdict = walk.verdict()
    assert (verdict.line, verdict.code) == ("BLOCKED: new-member-not-approved (v0.5.11)", ck.EXIT_BLOCKED)
    assert [m["version"] for m in walk.record()["members"]] == ["v0.5.2", "v0.5.10"]
    # A Status edit is not a release: the late plan still blocks (review finding 3).
    walk.plan("v0.5.11", "late", status="complete")
    walk.commit("late plan marked complete")
    assert walk.verdict().line == "BLOCKED: new-member-not-approved (v0.5.11)"
    walk.ship("v0.5.11")  # tag local and remote, Release published
    assert not walk.verdict().line.startswith("BLOCKED")


def test_an_unsigned_excluded_edit_is_tampered(walk: Walk) -> None:
    """Review finding 3: `excluded` is signed, so it cannot hide a late plan."""
    walk.forge_minor()
    walk.plan("v0.5.11", "late")
    walk.commit("late plan")
    record = walk.record()
    record.setdefault("excluded", []).append({"version": "v0.5.11", "reason": "status-complete"})
    walk.write_record(record, resign=False)
    assert walk.verdict().line == "BLOCKED: record-tampered"


def test_a_forged_completed_is_tampered_and_a_signed_one_still_takes_blockers(walk: Walk) -> None:
    """Review finding 4: `completed` is signed; a completed record still accepts a blocker."""
    record = walk.forge_minor()
    record["completed"] = {"at": ck._now(), "head": "x"}
    walk.write_record(record, resign=False)
    assert walk.verdict().line == "BLOCKED: record-tampered"
    blocked = walk.run("record", "block", "--minor", "v0.5", "--session", SESSION, "--category", "no-progress",
                       "--evidence", "e")
    assert (blocked.returncode, _first(blocked)) == (3, "BLOCKED: record-tampered")
    assert walk.record()["blockers"] == []  # nothing was written to a tampered record
    walk.write_record(record, resign=True)  # as check-minor writes it at MINOR COMPLETE
    blocked = walk.run("record", "block", "--minor", "v0.5", "--session", SESSION, "--category", "no-progress",
                       "--evidence", "e")
    assert (blocked.returncode, _first(blocked)) == (3, "BLOCKED: no-progress")
    assert walk.verdict().line == "BLOCKED: no-progress"


def test_budget_exhaustion_reads_cannot_verify_never_met(walk: Walk) -> None:
    walk.forge_minor()
    walk.gh(sleep=6)
    started = time.monotonic()
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "check_plan_completion.py"), "check-minor", "v0.5"],
        cwd=walk.work, env={**walk.env, "NEXUS_CHECK_MINOR_BUDGET_SECONDS": "3"},
        capture_output=True, text=True, check=False, timeout=120,
    )
    first = _first(result)
    assert result.returncode == ck.EXIT_INCOMPLETE, result.stdout + result.stderr
    assert first.startswith("INCOMPLETE:")
    assert "cannot-verify" in result.stdout  # Discovery can exhaust before any member is reached.
    assert "budget exhausted" in result.stderr
    assert time.monotonic() - started < 60


def _slow_lookups(monkeypatch: pytest.MonkeyPatch, latency: float) -> list[float]:
    """Make every `gh` and `git ls-remote` call take `latency` seconds on a controlled clock.

    A call that starts with no budget left, or is still running when the share ends, does not
    run: the same `-1` the real runner returns on a timeout. Nothing sleeps and nothing
    touches the network; the stand-in `gh` and the local bare remote still answer a call that
    finishes inside its share.
    """
    clock = [1000.0]
    real = ck._run_with_stderr
    monkeypatch.setattr(ck.time, "monotonic", lambda: clock[0])

    def slow(argv, budget, cwd=None):
        if Path(argv[0]).stem.lower() == "gh" or "ls-remote" in argv:
            clock[0] += latency
            if budget.remaining() <= 0:
                return -1, "", ""
        return real(argv, budget, cwd)

    monkeypatch.setattr(ck, "_run_with_stderr", slow)
    return clock


def _member_start_in_process(walk: Walk, monkeypatch: pytest.MonkeyPatch, version: str) -> tuple[int, str]:
    base = _git(walk.work, "rev-parse", "origin/develop").strip()
    monkeypatch.chdir(walk.work)
    code = ck.main(["record", "member-start", "--minor", "v0.5", "--member", version, "--session", SESSION,
                    "--head", base])
    return code, base


def test_slow_lookups_make_a_released_predecessor_unverified_and_retryable(
    walk: Walk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """WN-28: a share spent on slow hosting lookups is a retryable refusal, not an incomplete member."""
    walk.gaps_ledger()
    walk.forge_minor()
    assert _first(walk.member_start("v0.5.2")).startswith("STARTED v0.5.2")
    walk.release_member("v0.5.2", "alpha")

    _slow_lookups(monkeypatch, latency=21.0)  # a hosting lookup exceeds the predecessor's 20-second share
    code, _base = _member_start_in_process(walk, monkeypatch, "v0.5.10")
    captured = capsys.readouterr()
    assert code == ck.EXIT_BLOCKED  # still refused: an unverified predecessor never opens the gate
    assert captured.out.splitlines() == ["BLOCKED: member-gate (v0.5.10)", "reason: previous-member-unverified (v0.5.2)"]
    assert "repeat `record member-start`" in captured.err
    assert not next(m for m in walk.record()["members"] if m["version"] == "v0.5.10").get("start_head")

    monkeypatch.undo()  # the same repository state, ordinary latency: the retry passes
    monkeypatch.setenv("NEXUS_HUB_RUNS_DIR", str(walk.runs))
    monkeypatch.setenv("PATH", str(walk.env["PATH"]))
    assert _first(walk.member_start("v0.5.10")).startswith("STARTED v0.5.10")


def test_an_exhausted_share_never_turns_a_cannot_verify_into_met(walk: Walk, monkeypatch: pytest.MonkeyPatch) -> None:
    walk.gaps_ledger()
    walk.forge_minor()
    assert _first(walk.member_start("v0.5.2")).startswith("STARTED v0.5.2")
    walk.release_member("v0.5.2", "alpha")
    record = walk.record()
    member = next(m for m in record["members"] if m["version"] == "v0.5.2")
    plan = {p.version: p for p in cm.scan_plans(walk.work, 0, 5)}["v0.5.2"]
    rctx = walk.rctx()

    fast = cm.evaluate_member(ck, rctx, record, member, plan, [])
    assert fast.status == "met" and not fast.share_exhausted

    _slow_lookups(monkeypatch, latency=8.0)
    notices: list[str] = []
    slow = cm.evaluate_member(ck, walk.rctx(), record, member, plan, notices)
    assert slow.share_exhausted and not slow.exhausted
    assert slow.status == "cannot-verify"
    hosting = [status for predicate, status in slow.lines if predicate.startswith(("release.", "approval.", "integration."))]
    assert "cannot-verify" in hosting
    verified = {predicate for predicate, status in fast.lines if status in cm._MET}
    assert {predicate for predicate, status in slow.lines if status in cm._MET} <= verified  # never more met
    assert any("member budget exhausted" in n and "repeat the check" in n for n in notices)


def test_an_exhausted_share_does_not_hide_a_predecessor_that_is_really_incomplete(
    walk: Walk, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """Local predicates read first: an unchecked task stays `unmet`, so slow lookups cannot relabel it."""
    walk.gaps_ledger()
    walk.forge_minor()
    assert _first(walk.member_start("v0.5.2")).startswith("STARTED v0.5.2")  # v0.5.2 is never released

    _slow_lookups(monkeypatch, latency=8.0)
    code, _base = _member_start_in_process(walk, monkeypatch, "v0.5.10")
    captured = capsys.readouterr()
    assert code == ck.EXIT_BLOCKED
    assert captured.out.splitlines() == ["BLOCKED: member-gate (v0.5.10)", "reason: previous-member-incomplete (v0.5.2)"]


@pytest.mark.parametrize(("value", "expected"), [("500", 360.0), ("abc", 360.0), ("0", 1.0), ("nan", 360.0), ("30", 30.0)])
def test_the_budget_can_only_be_lowered(monkeypatch: pytest.MonkeyPatch, value: str, expected: float) -> None:
    monkeypatch.setenv("NEXUS_CHECK_MINOR_BUDGET_SECONDS", value)
    assert cm.check_minor_seconds() == expected


# --------------------------------------------------------------------------- member gate


def test_member_start_refuses_a_stale_fetch(walk: Walk) -> None:
    walk.forge_minor()
    walk.write("notes.txt", "moved\n")
    walk.commit("develop moved")
    _git(walk.work, "push", "-q", str(walk.remote), "HEAD:refs/heads/develop")  # no fetch
    result = walk.member_start("v0.5.2")
    assert result.stdout.splitlines() == ["BLOCKED: member-gate (v0.5.2)", "reason: fetch-stale"]
    _git(walk.work, "fetch", "-q", "origin")
    assert _first(walk.member_start("v0.5.2")).startswith("STARTED v0.5.2 start_head=")


def test_member_start_is_signed_and_a_hand_edit_is_tampered(walk: Walk) -> None:
    walk.forge_minor()
    started = walk.member_start("v0.5.2")
    assert started.returncode == 0, started.stdout + started.stderr
    tip = _git(walk.work, "rev-parse", "origin/develop").strip()
    member = next(m for m in walk.record()["members"] if m["version"] == "v0.5.2")
    assert member["start_head"] == tip and member["started"]
    assert walk.verdict().line != "BLOCKED: record-tampered"
    assert walk.member_start("v0.5.2").returncode == 0  # idempotent for the same tip
    record = walk.record()
    record["members"][0]["start_head"] = "0" * 40
    walk.write_record(record, resign=False)
    assert walk.verdict().line == "BLOCKED: record-tampered"


def test_skipping_member_start_never_reaches_minor_complete(walk: Walk) -> None:
    """Review finding 2: the gate is not opt-in; a member after the first needs a recorded start."""
    walk.forge_minor(bound=(), archive=False, extra=())
    walk.both_released(start=False)
    verdict = walk.verdict()
    assert not verdict.line.startswith("MINOR COMPLETE")
    # The record carries no closing classes, which BG-3 also reads as unmet.
    assert verdict.ids() == ["v0.5.10:member.gate", "minor.close-pr", "cleanup.merged", "archive.minor"]
    assert {m.version: m.gate for m in verdict.members} == {"v0.5.2": "n/a", "v0.5.10": "unmet"}


def test_member_start_requires_head(walk: Walk) -> None:
    walk.forge_minor()
    result = walk.run("record", "member-start", "--minor", "v0.5", "--member", "v0.5.2", "--session", SESSION)
    assert result.returncode == 2 and "--head" in result.stderr


def test_a_start_head_that_is_not_under_the_merged_branch_is_blocked(walk: Walk) -> None:
    """Review finding 2: the recorded base must be an ancestor of the member's merge commit."""
    walk.forge_minor(bound=(), archive=False, extra=())
    walk.both_released()
    before = walk.verdict()
    # Without closing classes the minor stays INCOMPLETE (BG-3), but both member gates pass.
    assert {m.version: m.gate for m in before.members} == {"v0.5.2": "met", "v0.5.10": "met"}
    assert before.line == "INCOMPLETE: minor.close-pr cleanup.merged archive.minor"
    _git(walk.work, "checkout", "-q", "--orphan", "elsewhere")
    walk.commit("an unrelated history")
    unrelated = walk.head()
    _git(walk.work, "checkout", "-q", "-f", "main")
    record = walk.record()
    record["completed"] = None
    walk.write_record(record, resign=True)
    walk.pr("feat/v0.5.10-omega", "MERGED", GREEN, unrelated)
    assert walk.verdict().line == "BLOCKED: member-gate (v0.5.10)"


def test_member_gate_blocks_a_member_recorded_on_a_stale_base(walk: Walk) -> None:
    record = walk.forge_minor()
    stale = record["start_head"]
    walk.release_member("v0.5.2", "alpha")
    record = walk.record()
    omega = next(m for m in record["members"] if m["version"] == "v0.5.10")
    omega["start_head"] = stale  # predates the v0.5.2 release tag
    walk.write_record(record, resign=True)
    verdict = walk.verdict()
    assert (verdict.line, verdict.code) == ("BLOCKED: member-gate (v0.5.10)", ck.EXIT_BLOCKED)
    omega["start_head"] = walk.head()
    walk.write_record(record, resign=True)
    assert not walk.verdict().line.startswith("BLOCKED")


def _train_gate(walk: Walk, start: str, *, merged_at: str | None = None) -> str:
    """`member_gate` for v0.5.10 given `start`, with v0.5.2 merged at `merged_at` (never tagged)."""
    record = walk.forge_minor()
    if merged_at:
        walk.pr("feat/v0.5.2-alpha", "MERGED", GREEN, merged_at)
    first, second = cm.ordered_members(record)
    second = dict(second, start_head=start)
    return cm.member_gate(ck, walk.rctx(), "acme/demo", first, second, record)


def _untagged_merge(walk: Walk) -> tuple[str, str]:
    """(base, merge): develop's recorded base and a later commit standing in for v0.5.2's merge."""
    base = walk.head()
    walk.write("src/alpha.txt", "alpha\n")
    walk.commit("alpha merged")
    return base, walk.head()


def test_member_gate_accepts_a_start_that_contains_the_previous_merge_without_a_tag(walk: Walk) -> None:
    base, merge = _untagged_merge(walk)
    assert _train_gate(walk, merge, merged_at=merge) == "met"


def test_member_gate_blocks_a_start_with_neither_the_previous_tag_nor_merge(walk: Walk) -> None:
    base, merge = _untagged_merge(walk)
    assert _train_gate(walk, base, merged_at=merge) == cm.GATE_VIOLATED
    assert _train_gate(walk, base) == cm.GATE_VIOLATED  # previous pull request not merged


def test_member_gate_still_accepts_a_start_that_contains_the_previous_tag(walk: Walk) -> None:
    walk.forge_minor()
    walk.release_member("v0.5.2", "alpha")
    assert _train_gate(walk, walk.head()) == "met"


def test_member_gate_cannot_verify_when_the_previous_merge_is_unreadable(
    walk: Walk, monkeypatch: pytest.MonkeyPatch
) -> None:
    _untagged_merge(walk)
    real = cm._merge_commit
    monkeypatch.setattr(cm, "_merge_commit", lambda c, r, repo, branch: (
        ("cannot-verify", None) if branch.endswith("alpha") else real(c, r, repo, branch)))
    assert _train_gate(walk, walk.head()) == "cannot-verify"


def _train_refusal(walk: Walk, **kwargs: bool) -> list[str]:
    walk.forge_minor()
    assert _first(walk.member_start("v0.5.2")).startswith("STARTED")
    walk.merge_member_untagged("v0.5.2", "alpha", **kwargs)
    return walk.member_start("v0.5.10").stdout.splitlines()


def test_member_start_admits_a_previous_member_that_is_merged_but_untagged(walk: Walk) -> None:
    lines = _train_refusal(walk)
    assert lines and lines[0].startswith("STARTED v0.5.10"), lines


def test_member_start_refuses_a_previous_member_that_is_not_merged(walk: Walk) -> None:
    assert _train_refusal(walk, merged=False) == [
        "BLOCKED: member-gate (v0.5.10)", "reason: previous-member-incomplete (v0.5.2)"]


def test_member_start_still_requires_a_previous_non_release_predicate(walk: Walk) -> None:
    assert _train_refusal(walk, task_done=False) == [
        "BLOCKED: member-gate (v0.5.10)", "reason: previous-member-incomplete (v0.5.2)"]


def test_train_deferred_predicates_are_exactly_the_release_ones() -> None:
    assert cm.TRAIN_DEFERRED_PREDICATES == {
        "release.tag", "release.github", "release.main", "release.changelog", "release.version-sync"}


# --------------------------------------------------------------------------- closing pull request


def _close_status(walk: Walk, notices: list[str]) -> str:
    rctx = walk.rctx()
    record = walk.record()
    loaded = cm.load_ledgers_at(rctx, "refs/remotes/origin/develop")
    assert loaded is not None
    return cm.close_pr_status(ck, rctx, record, "v0.5", "acme/demo", loaded[0], notices)


ARCHIVE_FILE = ("docs/archives/v0/v0.5/moved.md", "archived\n")


def test_close_pr_red_check_local_fix_and_back_merge(walk: Walk) -> None:
    walk.forge_minor(bound=())  # only the archive remains: the close carries only the archive
    walk.both_released()
    notices: list[str] = []
    assert _close_status(walk, notices) == "unmet"  # no closing pull request yet
    walk.pr("chore/close-v0.5", "OPEN", RED)
    assert _close_status(walk, notices) == "unmet"  # a red required check, not merged
    walk.merge_close(ARCHIVE_FILE, checks=RED)
    assert _close_status(walk, notices) == "unmet"  # merged over a red check still is not green
    _git(walk.work, "checkout", "-q", "main")
    walk.write("fix.txt", "narrow fix\n")
    walk.commit("fix the reproduced failure")  # the local fix, re-pushed within the bound
    walk.publish("main")
    _git(walk.work, "checkout", "-q", "develop")
    _git(walk.work, "merge", "-q", "--no-ff", "-m", "merge the fix", "main")
    walk.publish("develop")
    walk.pr("chore/close-v0.5", "MERGED", GREEN, walk.state["pr_by_branch"]["chore/close-v0.5"]["merge_commit"])
    assert _close_status(walk, notices) == "met"
    _git(walk.work, "checkout", "-q", "main")
    walk.write("release-note.txt", "on main only\n")
    walk.commit("a commit develop lacks")
    walk.publish("main")
    assert _close_status(walk, notices) == "unmet"  # main not back-merged
    _git(walk.work, "checkout", "-q", "develop")
    _git(walk.work, "merge", "-q", "--no-ff", "-m", "back-merge main", "main")
    walk.publish("develop")
    assert _close_status(walk, notices) == "met"
    record = walk.record()
    record["approvals"]["classes"] = [c for c in record["approvals"]["classes"] if c["class"] != "minor-close-pr"]
    walk.write_record(record, resign=True)
    assert _close_status(walk, notices) == "unmet"
    assert "minor.close-pr needs the minor-close-pr approval" in notices


def test_a_close_pr_matched_by_name_alone_is_not_met(walk: Walk) -> None:
    """Review finding 1: a merged close branch that carries neither the migration nor the archive."""
    walk.gaps_ledger()
    walk.forge_minor()
    walk.both_released()
    walk.merge_close(("trivial.txt", "x\n"))
    notices: list[str] = []
    assert _close_status(walk, notices) == "unmet"
    assert any("does not carry" in n for n in notices)


def test_a_close_merge_not_on_the_target_branch_is_not_met(walk: Walk) -> None:
    walk.forge_minor(bound=())
    walk.both_released()
    _git(walk.work, "checkout", "-q", "-b", "chore/close-v0.5", "origin/develop")
    walk.write(*ARCHIVE_FILE)
    walk.commit("close, never merged into develop")
    walk.pr("chore/close-v0.5", "MERGED", GREEN, walk.head())
    notices: list[str] = []
    assert _close_status(walk, notices) == "unmet"
    assert any("not on the target branch" in n for n in notices)


def _rewrite_close(walk: Walk, merge: str, suffix: bytes) -> str:
    """Replace the published close merge with a copy whose message gained `suffix`, as a rewrite does."""
    fields = _git(walk.work, "show", "-s", "--date=raw",
                  "--format=%an%x00%ae%x00%ad%x00%cn%x00%ce%x00%cd", merge).split("\0")
    body = subprocess.run(["git", "cat-file", "commit", merge], cwd=walk.work, capture_output=True,
                          check=True).stdout.split(b"\n\n", 1)[1]
    env = {**os.environ,
           "GIT_AUTHOR_NAME": fields[0], "GIT_AUTHOR_EMAIL": fields[1], "GIT_AUTHOR_DATE": fields[2],
           "GIT_COMMITTER_NAME": fields[3], "GIT_COMMITTER_EMAIL": fields[4], "GIT_COMMITTER_DATE": fields[5]}
    twin = subprocess.run(["git", "commit-tree", merge + "^{tree}", "-p", merge + "^"], cwd=walk.work,
                          input=body + suffix, env=env, capture_output=True, check=True).stdout.decode().strip()
    _git(walk.work, "reset", "-q", "--hard", twin)
    walk.publish("+develop")
    assert twin != merge
    off = subprocess.run(["git", "merge-base", "--is-ancestor", merge, "origin/develop"], cwd=walk.work)
    assert off.returncode == 1
    return twin


def test_a_rewritten_close_merge_is_found_through_its_faithful_twin(walk: Walk) -> None:
    """BG-18: a rewrite that only added a trailing newline keeps the close merge on the target branch."""
    walk.forge_minor(bound=())
    walk.both_released()
    merge = walk.merge_close(ARCHIVE_FILE)
    expected = _close_status(walk, [])
    _rewrite_close(walk, merge, b"\n")
    notices: list[str] = []
    assert _close_status(walk, notices) == expected
    assert not any("not on the target branch" in n for n in notices)


def test_a_rewritten_close_merge_with_an_edited_message_is_not_met(walk: Walk) -> None:
    walk.forge_minor(bound=())
    walk.both_released()
    merge = walk.merge_close(ARCHIVE_FILE)
    _rewrite_close(walk, merge, b"(edited)\n")
    notices: list[str] = []
    assert _close_status(walk, notices) == "unmet"
    assert any("not on the target branch" in n for n in notices)


def test_an_uncommitted_migration_never_completes_the_minor(walk: Walk) -> None:
    """Review finding 1: gaps.minor reads the integration branch, not the working tree."""
    walk.gaps_ledger()
    walk.forge_minor(archive=False, extra=("minor-close-pr",))
    walk.both_released()
    walk.merge_close(("trivial.txt", "x\n"))
    migrated = walk.migrate()  # in the working tree only, never committed
    assert migrated.returncode == 0, migrated.stdout + migrated.stderr
    verdict = walk.verdict()
    assert not verdict.line.startswith("MINOR COMPLETE")
    lines = dict(verdict.minor)
    assert lines["gaps.minor"] == "unmet" and lines["minor.close-pr"] == "unmet"


def test_a_minor_record_without_the_closing_classes_never_completes(walk: Walk) -> None:
    """BG-3 (ADV-6): Definition of Done 2 needs the final cleanup, the merged closing
    pull request, and the archive, so none of them can read `n/a` for a minor."""
    record = walk.forge_minor(bound=(), archive=False)
    record["approvals"]["classes"] = [
        c for c in record["approvals"]["classes"] if c["class"] not in cm.REQUIRED_MINOR_CLASSES
    ]
    rctx = walk.rctx()
    notices: list[str] = []
    assert cm.close_pr_status(ck, rctx, record, "v0.5", "acme/demo", [], notices) == "unmet"
    assert "minor.close-pr needs the minor-close-pr approval" in notices
    assert cm.last_merge_branch(record, "v0.5", "unmet") == "chore/close-v0.5"
    path = cm.record_file(ck, rctx, "v0.5")
    assert cm.cleanup_minor_status(ck, rctx, record, path, "v0.5", "acme/demo", "unmet") == "unmet"
    assert cm.archive_minor_status(ck, rctx, "v0.5", record) == "unmet"


@pytest.mark.parametrize("missing", ["cleanup-merged", "archive-minor", "minor-close-pr"])
def test_a_minor_spec_without_a_closing_class_is_refused(walk: Walk, missing: str) -> None:
    spec = json.loads(walk.approvals().read_text(encoding="utf-8"))
    spec["classes"] = [c for c in spec["classes"] if c["class"] != missing]
    path = walk.tmp / "partial-approvals.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    with pytest.raises(ck.Malformed, match=missing):
        cm.minor_spec(ck, str(path))


def test_a_frozen_id_fixed_instead_of_migrated_still_needs_the_close(walk: Walk) -> None:
    """The close always carries the archive, so fixing every frozen id does not remove it."""
    walk.gaps_ledger()
    record = walk.forge_minor(archive=False)
    rctx = walk.rctx()
    walk.write(GAPS05, walk.read(GAPS05).replace("#### WN-3: The probe flakes on a cold cache",
                                                 "#### WN-3: The probe flakes on a cold cache - RESOLVED"))
    walk.commit("fix WN-3")
    walk.integrate()
    ledgers = cm.load_ledgers_at(rctx, "refs/remotes/origin/develop")[0]
    assert cm.close_required(record, ledgers)
    assert cm.close_pr_status(ck, rctx, record, "v0.5", "acme/demo", ledgers, []) != "n/a"


def test_a_sensitive_gap_not_named_is_never_deferred(walk: Walk) -> None:
    """Review finding 7: a security or high-severity gap blocks the member unless named."""
    walk.write(GAPS05, ledger("v0.5", section("v0.5.2", 0, BG2, bg_open=1), status="finalized"))
    walk.commit("security gap")
    walk.integrate()

    def gaps_version() -> str:
        record = walk.record()
        ctx = ck.Context(str(walk.work / f"{V05}/plans/v0.5.2-alpha.md"), ck.Budget(60))
        return dict(ck.evaluate(ctx, ck.project(record, "v0.5.2"))[0])["gaps.version"]

    walk.forge_minor(bound=("v0.5#BG-2",))
    assert gaps_version() == "unmet"
    walk.forge_minor(bound=("v0.5#BG-2",), named=("v0.5#BG-2",))
    assert gaps_version() == "deferred"


# --------------------------------------------------------------------------- the two-plan walk


def test_two_plan_minor_walks_to_minor_complete(walk: Walk) -> None:
    walk.gaps_ledger()
    walk.forge_minor()
    first = walk.verdict()
    assert first.code == ck.EXIT_INCOMPLETE and "v0.5.2:task.T001" in first.ids()

    assert _first(walk.member_start("v0.5.2")).startswith("STARTED v0.5.2")
    early = walk.member_start("v0.5.10")
    assert early.stdout.splitlines() == ["BLOCKED: member-gate (v0.5.10)", "reason: previous-member-incomplete (v0.5.2)"]

    walk.release_member("v0.5.2", "alpha", back_merge=False)
    alpha = next(m for m in walk.verdict().members if m.version == "v0.5.2")
    assert alpha.status == "met", alpha.lines
    assert dict(alpha.lines)["gaps.version"] == "deferred"  # WN-3 waits for the minor close
    stale = walk.member_start("v0.5.10")
    assert stale.stdout.splitlines() == ["BLOCKED: member-gate (v0.5.10)", "reason: back-merge-missing"]

    walk.integrate()
    assert _first(walk.member_start("v0.5.10")).startswith("STARTED v0.5.10")
    walk.release_member("v0.5.10", "omega")
    before_close = walk.verdict()
    assert set(before_close.ids()) == {"gaps.minor", "minor.close-pr", "cleanup.merged", "archive.minor"}

    # The minor close: one branch from the post-release develop, migration, archive.
    _git(walk.work, "checkout", "-q", "-b", "chore/close-v0.5", "origin/develop")
    migrated = walk.migrate()
    assert migrated.returncode == 0, migrated.stdout + migrated.stderr
    walk.commit("migrate v0.5#WN-3")
    archived = walk.close("archive", "--minor", "v0.5", "--apply", "--link-checker", str(LINK_CHECKER))
    assert archived.returncode == 0, archived.stdout + archived.stderr
    walk.pr("chore/close-v0.5", "OPEN", RED)
    assert "minor.close-pr" in walk.verdict().ids()
    walk.write("fix.txt", "narrow fix\n")
    walk.commit("fix the reproduced failure")
    _git(walk.work, "checkout", "-q", "develop")
    _git(walk.work, "merge", "-q", "--ff-only", "chore/close-v0.5")
    walk.publish("develop")
    walk.pr("chore/close-v0.5", "MERGED", GREEN, walk.head())
    _git(walk.work, "branch", "-q", "-D", "chore/close-v0.5")  # fixture reset, not the executor

    cleanup = subprocess.run(
        [sys.executable, str(SCRIPTS / "cleanup_merged.py"), "--apply", "--receipt", "--minor", "v0.5",
         "--session", SESSION, "--repo", str(walk.work)],
        cwd=walk.work, env=walk.env, capture_output=True, text=True, check=False, timeout=300,
    )
    assert cleanup.returncode in (0, 1), cleanup.stdout + cleanup.stderr
    assert "BLOCKED" not in cleanup.stdout

    done = walk.check()
    assert done.returncode == 0, done.stdout + done.stderr
    nonce = walk.record()["nonce"]
    assert _first(done) == f"MINOR COMPLETE v0.5 {walk.head()} {nonce}"
    assert walk.record()["completed"]
    again = walk.check()
    assert (again.returncode, _first(again)) == (0, _first(done))
    assert cm.covering_minor(ck, walk.rctx(), "v0.5.2") is None  # the record's authority has ended


# --------------------------------------------------------------------------- resume


def test_resume_in_a_new_session_needs_the_resume_paste(walk: Walk) -> None:
    walk.forge_minor()
    other = walk.verdict("session-two")
    assert other.line == "INCOMPLETE: record.minor"
    assert any("paste its resume line" in n for n in other.notices)
    line = walk.paste("session-two", "--action", "resume")
    resumed = walk.run("record", "resume", "--minor", "v0.5", "--session", "session-two")
    assert (resumed.returncode, _first(resumed)) == (0, "RESUMED minor v0.5 session bound"), line
    assert walk.record()["session_id"] == "session-two"
    assert walk.verdict("session-two").line != "INCOMPLETE: record.minor"


# --------------------------------------------------------------------------- runner


STUB_MINOR_CHECKER = r'''
import json, os, sys
state = json.load(open(os.environ["STUB_STATE"], encoding="utf-8"))
counter_file = os.environ["STUB_COUNTER"]
count = int(open(counter_file).read()) if os.path.exists(counter_file) else 0
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as h:
    h.write(json.dumps(["checker", *sys.argv[1:]]) + "\n")
args = sys.argv[1:]
if args[:3] == ["record", "path", "--minor"]:
    print(state.get("record") or "/nonexistent")
    sys.exit(0 if state.get("record") else 1)
if args[:2] == ["record", "block"]:
    if state.get("block_fails"):
        print("BLOCKED: record-tampered"); sys.exit(3)
    print("BLOCKED: " + args[args.index("--category") + 1]); sys.exit(3)
if args[0] == "check-minor":
    if state.get("terminal"):
        print(state["terminal"][0]); sys.exit(state["terminal"][1])
    if count >= state.get("complete_at", 99):
        print("MINOR COMPLETE v0.5 head nonce"); sys.exit(0)
    print("INCOMPLETE: v0.5.2:task.T001 gaps.minor"); sys.exit(1)
if args[0] == "score-minor":
    print(f"{count if state.get('progress', True) else 0} head -"); sys.exit(0)
print("unexpected " + " ".join(args)); sys.exit(2)
'''


@pytest.fixture
def runner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, minor_git_seed: Path) -> Env:
    env = Env(tmp_path)
    authority = authenticated_minor(tmp_path / "minor-authority", monkeypatch, minor_git_seed)
    env.repo = authority.work
    env.record = authority.record_path()
    env.state["record"] = str(env.record)
    env.checker.write_text(STUB_MINOR_CHECKER, encoding="utf-8")
    return env


def test_runner_drives_a_minor_through_check_minor(runner: Env) -> None:
    result = runner.run("v0.5", "--platform", "codex")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "MINOR COMPLETE v0.5 head nonce"
    checks = runner.calls("checker")
    assert ["record", "path", "--minor", "v0.5", "--repo", str(runner.repo)] in checks
    assert ["check-minor", "v0.5", "--repo", str(runner.repo)] in checks
    assert ["score-minor", "v0.5", "--repo", str(runner.repo)] in checks
    assert not any(c[0] in ("check", "score") for c in checks)
    assert runner.calls("cli")[1][4] == "Continue /implement v0.5. The completion checker still reports it incomplete."


def test_runner_no_progress_applies_to_the_minor_score(runner: Env) -> None:
    runner.state.update(progress=False, complete_at=99)
    result = runner.run("v0.5", "--platform", "codex")
    assert result.returncode == 3 and "BLOCKED: no-progress" in result.stdout
    blocks = [c for c in runner.calls("checker") if c[:2] == ["record", "block"]]
    assert blocks and blocks[0][2:4] == ["--minor", "v0.5"] and "no-progress" in blocks[0]


def test_runner_goal_names_the_minor_verdict(runner: Env) -> None:
    runner.run("v0.5", "--platform", "claude")
    prompt = runner.calls("cli")[0][2]
    # v4.13.6 Phase 6: the approval page's goal line, naming the checker's tool result, no nonce.
    assert "first output line starts with MINOR COMPLETE v0.5" in prompt and "n0nce" not in prompt


def test_runner_terminal_minor_verdict_launches_nothing(runner: Env) -> None:
    runner.state["terminal"] = ["BLOCKED: member-gate (v0.5.10)", 3]
    result = runner.run("v0.5", "--platform", "codex")
    assert (result.returncode, result.stdout.strip()) == (3, "BLOCKED: member-gate (v0.5.10)")
    assert runner.calls("cli") == []


def test_runner_never_reports_a_blocker_it_could_not_write(runner: Env) -> None:
    """Review finding 4: a refused `record block` is not reported as the runner's blocker."""
    runner.state.update(progress=False, complete_at=99, block_fails=True)
    result = runner.run("v0.5", "--platform", "codex")
    assert result.returncode == 3
    assert result.stdout.strip().splitlines()[-1] == "BLOCKED: record-tampered"
    assert "BLOCKED: no-progress" not in result.stdout
    assert "blocker was not recorded" in result.stderr


@pytest.mark.parametrize("token", ["v0.5.x", "v0", "v00.5"])
def test_runner_refuses_a_malformed_scope(runner: Env, token: str) -> None:
    assert runner.run(token, "--platform", "codex").returncode == 2


# --------------------------------------------------------------------------- turn-end gate, both hooks


def _hook_resolvers() -> tuple[str | None, str | None]:
    spec = importlib.util.spec_from_file_location("hook_conftest", HOOKS / "tests" / "conftest.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module._resolve_bash(), module._resolve_powershell()


GATE_STUB = r'''
import importlib.util
import sys
from pathlib import Path

if __name__ != "__main__":
    trusted = Path(__file__).parent / "controller" / "check_plan_completion.py"
    sys.path.insert(0, str(trusted.parent))
    spec = importlib.util.spec_from_file_location("_fixture_gate_controller_checker", trusted)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    resolve_minor_controller = module.resolve_minor_controller
    Malformed = module.Malformed
    _minor_module = module._minor_module
else:
    import json, os, sys
    with open(os.environ["GATE_STUB_LOG"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(sys.argv[1:]) + "\n")
        handle.write(json.dumps(["budget", os.environ.get("NEXUS_CHECK_MINOR_BUDGET_SECONDS", "")]) + "\n")
    if sys.argv[1] == "check-minor":
        import time
        time.sleep(float(os.environ.get("GATE_STUB_SLEEP", "0")))
        print(os.environ.get("GATE_STUB_LINE", "INCOMPLETE: v0.5.2:task.T001 gaps.minor"))
        met, head = os.environ.get("GATE_STUB_SCORE", "3 abc -").split()[:2]
        if "--json" in sys.argv and not os.environ.get("GATE_STUB_NO_JSON"):
            print(json.dumps({"verdict": "x", "met": int(met), "head": head}))
        sys.exit(int(os.environ.get("GATE_STUB_RC", "1")))
    if sys.argv[1] == "score-minor":
        print("unexpected second evaluation"); sys.exit(2)
    if sys.argv[1] in ("check", "score"):
        print("unexpected per-plan call"); sys.exit(2)
    sys.exit(3)
'''


class GateHome:
    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch, minor_git_seed: Path) -> None:
        self.root = tmp / "home"
        scripts = self.root / ".nexus-hub" / "scripts"
        trusted = scripts / "controller"
        self.authority = authenticated_minor(tmp / "minor-authority", monkeypatch, minor_git_seed)
        self.runs = self.authority.runs
        self.repo = self.authority.work
        self.log = tmp / "gate.log"
        trusted.mkdir(parents=True)
        # Real sibling closure authenticates; only verdict evaluation stays stubbed.
        for script in SCRIPTS.glob("*.py"):
            shutil.copyfile(script, trusted / script.name)
        shutil.copy(SCRIPTS / "completion_gate.py", scripts / "completion_gate.py")
        shutil.copy(SCRIPTS / "hook_continuation.py", scripts / "hook_continuation.py")
        shutil.copy(SCRIPTS / "nexus_process.py", scripts / "nexus_process.py")
        (scripts / "check_plan_completion.py").write_text(GATE_STUB, encoding="utf-8")

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("NEXUS_", "GATE_STUB"))}
        env.update(HOME=str(self.root), USERPROFILE=str(self.root),
                   NEXUS_HUB_RUNS_DIR=str(self.runs), GATE_STUB_LOG=str(self.log))
        env.update(extra)
        return env

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]


@pytest.fixture(params=["sh", "ps1"])
def gate(request, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, minor_git_seed: Path):
    bash, powershell = _hook_resolvers()
    home = GateHome(tmp_path, monkeypatch, minor_git_seed)
    if request.param == "sh" and bash is None:
        pytest.skip("no bash able to execute a hook script")
    if request.param == "ps1" and powershell is None:
        pytest.skip("no PowerShell interpreter")

    def _run(**env: str) -> subprocess.CompletedProcess:
        if request.param == "sh":
            argv = [bash, str(HOOKS / "completion-gate.sh")]
        else:
            argv = [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HOOKS / "completion-gate.ps1")]
        payload = json.dumps({"hook_event_name": "Stop", "session_id": SESSION, "stop_hook_active": False})
        return subprocess.run(argv, input=payload, text=True, capture_output=True, cwd=str(home.repo),
                              env=home.env(**env), timeout=120, check=False)

    return home, _run


def test_gate_refuses_the_stop_of_an_incomplete_minor(gate) -> None:
    home, run = gate
    result = run()
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["decision"] == "block" and "v0.5.2:task.T001 gaps.minor" in out["reason"]
    calls = [c for c in home.calls() if c[0] != "budget"]
    # One evaluation: the verdict and the score come from the same --json run (review finding 5).
    assert calls == [["check-minor", "v0.5", "--repo", str(home.repo), "--session", SESSION, "--json"]]
    budgets = {c[1] for c in home.calls() if c[0] == "budget"}
    assert budgets and all(b and float(b) <= 25 for b in budgets)  # inside the gate's budget, less the reserve


@pytest.mark.parametrize(("line", "rc"), [("MINOR COMPLETE v0.5 h n", "0"), ("BLOCKED: member-gate (v0.5.10)", "3"), ("PAUSED", "4")])
def test_gate_allows_the_stop_on_a_terminal_minor_verdict(gate, line: str, rc: str) -> None:
    home, run = gate
    result = run(GATE_STUB_LINE=line, GATE_STUB_RC=rc)
    assert (result.returncode, result.stdout.strip()) == (0, "")


def test_gate_no_progress_blocks_the_minor_record(gate) -> None:
    home, run = gate
    decisions = [run().stdout.strip() for _ in range(4)]  # the first call is progress against no state
    assert decisions[-1] == ""  # the fourth stop is allowed once the blocker is written
    blocks = [c for c in home.calls() if c[:2] == ["record", "block"]]
    assert blocks and blocks[0][2:4] == ["--minor", "v0.5"] and "no-progress" in blocks[0]


def test_gate_never_counts_a_refusal_without_a_score(gate) -> None:
    """Review finding 5: an unreadable score is not evidence of no progress."""
    home, run = gate
    for _ in range(4):
        assert json.loads(run(GATE_STUB_NO_JSON="1").stdout)["decision"] == "block"
    assert [c for c in home.calls() if c[:2] == ["record", "block"]] == []


def test_gate_slow_evaluation_with_progress_writes_no_blocker(gate) -> None:
    """Review finding 5 (ported probe): a slow check whose score rises is progress, not a stall."""
    home, run = gate
    for i in range(3):
        result = run(GATE_STUB_SLEEP="4", GATE_STUB_SCORE=f"{10 + i} head{i} -")
        assert json.loads(result.stdout)["decision"] == "block"
    assert [c for c in home.calls() if c[:2] == ["record", "block"]] == []
    state = json.loads(next(home.runs.glob("*.gate.json")).read_text(encoding="utf-8"))
    assert state["refusals"] == 0 and state["met"] == 12



# --------------------------------------------------------------------------- unavailable observations


@pytest.mark.parametrize(("local", "expected"), [
    ((-1, ""), "cannot-verify"),
    ((128, ""), "cannot-verify"),
    ((0, ""), "unmet"),
    ((0, "v0.5.2\n"), "met"),
])
def test_local_tag_observation_preserves_unknown(monkeypatch, tmp_path, local, expected):
    calls = []

    def run(argv, budget):
        calls.append(argv)
        return local if len(calls) == 1 else (0, "abc refs/tags/v0.5.2\n")

    monkeypatch.setattr(ck, "_run", run)
    ctx = SimpleNamespace(root=tmp_path, git="git", budget=ck.Budget(20))
    assert ck._tag_status(ctx, "v0.5.2") == expected
    assert len(calls) == (2 if expected == "met" else 1)


@pytest.mark.parametrize("probe", ["worktree", "tracked"])
def test_unavailable_record_provenance_never_parses_as_valid_or_tampered(monkeypatch, tmp_path, probe):
    record = tmp_path / "record.json"
    record.write_text('{"schema": 1}', encoding="utf-8")
    answers = iter([(-1, "")] if probe == "worktree" else [(0, "true\n"), (-1, "")])
    monkeypatch.setattr(ck, "_run", lambda *args: next(answers))
    ctx = SimpleNamespace(git="git", budget=ck.Budget(20))
    with pytest.raises(Exception, match="record.provenance") as caught:
        ck.read_record(ctx, record)
    assert caught.type.__name__ == "ObservationUnavailable"


def test_unavailable_controller_discovery_is_incomplete(monkeypatch, tmp_path):
    ctx = SimpleNamespace(root=tmp_path, git="git", budget=ck.Budget(0), notices=[],
                          scoped_record_path=lambda scope: tmp_path / "record.json",
                          run=lambda argv: (-1, ""))
    verdict = cm.check_minor(ck, ctx, "v0.5", None)
    assert verdict.code == ck.EXIT_INCOMPLETE
    assert verdict.line == "INCOMPLETE: controller.ownership"
    assert verdict.minor == [("controller.ownership", "cannot-verify")]


@pytest.mark.parametrize("probe", ["common", "worktree", "tracked"])
def test_cli_unavailable_authority_observation_is_incomplete(walk, tmp_path, probe):
    walk.forge_minor()
    before = {p.name: p.read_bytes() for p in walk.runs.glob("*.json")}
    # Invoke the real parser and command against private fixture authority. Only
    # the specified Git observation is unavailable; no live store is consulted.
    launcher = tmp_path / "unavailable-check.py"
    launcher.write_text(
        "import os, sys\n"
        + "sys.path.insert(0, " + repr(str(SCRIPTS)) + ")\n"
        + "import check_plan_completion as ck\n"
        + "original = ck._run\n"
        + "probe = os.environ['CHECKER_TEST_PROBE']\n"
        + "def unavailable(argv, budget, cwd=None):\n"
        + "    if probe == 'common' and '--git-common-dir' in argv: return -1, ''\n"
        + "    if '--is-inside-work-tree' in argv:\n"
        + "        if probe == 'worktree': return -1, ''\n"
        + "        if probe == 'tracked': return 0, 'true\\n'\n"
        + "    if probe == 'tracked' and 'ls-files' in argv: return -1, ''\n"
        + "    return original(argv, budget, cwd)\n"
        + "ck._run = unavailable\n"
        + "raise SystemExit(ck.main(sys.argv[1:]))\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-B", str(launcher), "check-minor", "v0.5", "--json"],
        cwd=walk.work, env={**walk.env, "CHECKER_TEST_PROBE": probe, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True, text=True, check=False, timeout=60, **ck.NO_WINDOW)
    assert result.returncode == ck.EXIT_INCOMPLETE, result.stdout + result.stderr
    output = result.stdout.splitlines()
    assert output[0].startswith("INCOMPLETE:") and "BLOCKED" not in result.stdout
    predicate = "controller.ownership" if probe == "common" else "record.provenance"
    assert json.loads(output[1])["minor"][predicate] == "cannot-verify"
    assert before == {p.name: p.read_bytes() for p in walk.runs.glob("*.json")}


@pytest.mark.parametrize("limit", [None, "30"], ids=["whole-minor", "caller-lowered"])
def test_seven_member_budget_includes_shared_observations(monkeypatch, tmp_path, limit):
    if limit is None:
        monkeypatch.delenv("NEXUS_CHECK_MINOR_BUDGET_SECONDS", raising=False)
    else:
        monkeypatch.setenv("NEXUS_CHECK_MINOR_BUDGET_SECONDS", limit)
    clock = [0.0]
    monkeypatch.setattr(ck.time, "monotonic", lambda: clock[0])
    ctx = SimpleNamespace(root=tmp_path, budget=ck.Budget(cm.check_minor_seconds()), notices=[],
                          _git_out=lambda *args: "abc")
    versions = [f"v0.5.{i}" for i in range(7)]
    record = type("FixtureSnapshot", (dict,), {})(
        members=[{"version": v} for v in versions], repo="acme/demo", completed={"head": "abc"},
        approvals={"classes": [{"class": "cleanup-merged"}, {"class": "archive-minor"}]})
    record.record_path = tmp_path / "fixture-record.json"

    def load(*args, **kwargs):
        clock[0] += 10  # record/controller discovery and pre-member observations
        return cm.MinorState(record=record)

    def member(ck, rctx, record, value, plan, notices):
        available = rctx.budget.remaining() >= cm.MEMBER_BUDGET_SECONDS
        clock[0] += min(cm.MEMBER_BUDGET_SECONDS, rctx.budget.remaining())
        return cm.MemberResult(value["version"], status="met" if available else "cannot-verify",
                               exhausted=not available)

    def final(*args):
        available = ctx.budget.remaining() >= 1
        clock[0] += min(1, ctx.budget.remaining())
        return "met" if available else "cannot-verify"

    monkeypatch.setattr(cm, "load_minor", load)
    monkeypatch.setattr(cm, "scan_plans", lambda *args: [SimpleNamespace(version=v) for v in versions])
    monkeypatch.setattr(cm, "member_gate", lambda *args: "met")
    monkeypatch.setattr(cm, "new_members", lambda *args: ("met", None))
    monkeypatch.setattr(cm, "evaluate_member", member)
    monkeypatch.setattr(cm, "_integration_ref", lambda *args: "develop")
    monkeypatch.setattr(cm, "load_ledgers_at", lambda *args: ([], []))
    monkeypatch.setattr(cm, "gaps_minor_status", lambda *args: (final(), []))
    monkeypatch.setattr(cm, "close_pr_status", final)
    monkeypatch.setattr(cm, "cleanup_minor_status", final)
    monkeypatch.setattr(cm, "archive_minor_status", final)
    verdict = cm.check_minor(ck, ctx, "v0.5", None)
    if limit is None:
        assert len(verdict.members) == 7 and not any(m.exhausted for m in verdict.members)
        assert all(status == "met" for _, status in verdict.minor)
    else:
        assert ctx.budget.deadline == 30
        assert verdict.code == ck.EXIT_INCOMPLETE
        assert any(m.exhausted for m in verdict.members)
        assert all(status == "cannot-verify" for _, status in verdict.minor if _ != "members.approved")
