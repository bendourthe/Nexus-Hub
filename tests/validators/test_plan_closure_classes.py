"""Adding the closing approval classes to an existing one-plan (schema 1) run record.

`record render --action add-class --class ...` and `record add-class` extend a live
schema-1 record with exactly `carry-gaps`, `archive-minor` and `minor-close-pr`, after one
genuine captured owner answer. Disposable repositories, a throwaway runs directory and
synthetic prompt captures prove local behavior only; they are not production authority.
"""

from __future__ import annotations

import copy
import json

import pytest

from .test_check_plan_completion import (  # noqa: F401  (autouse fixture)
    PLAN_REL,
    SESSION,
    Fixture,
    _build,
    _git,
    _resign,
)
from .test_plan_amendment import _amend, _edit, _reason, _two_amendments
from .test_plan_carry_and_archive import GAPS, _close, _read
from .test_plan_carry_and_archive import _build as _build_gaps

CLOSURE = ("carry-gaps", "archive-minor", "minor-close-pr")


@pytest.fixture
def run(tmp_path):
    return _build(tmp_path)


def _record(fx: Fixture) -> dict:
    return json.loads(fx.record_path().read_text(encoding="utf-8"))


def _classes(fx: Fixture) -> list[str]:
    return [c["class"] for c in _record(fx)["approvals"]["classes"]]


def _flags(names=CLOSURE) -> list[str]:
    return [part for name in names for part in ("--class", name)]


def _render(fx: Fixture, names=CLOSURE, *extra: str, session: str = SESSION):
    return fx.run("record", "render", PLAN_REL, "--session", session,
                  "--action", "add-class", *_flags(names), *extra)


def _add(fx: Fixture, names=CLOSURE, *extra: str, text: str | None = None):
    args = ["record", "add-class", PLAN_REL, "--session", SESSION, *_flags(names), *extra]
    if text is not None:
        args += ["--text", text]
    return fx.run(*args)


def _paste_and_add(fx: Fixture, names=CLOSURE):
    line = fx.paste(SESSION, "--action", "add-class", *_flags(names))
    return line, _add(fx, names, text=line)


def test_render_page_names_each_class_and_what_it_does_not_allow(run):
    page = _render(run, CLOSURE, "--page")
    assert page.returncode == 0, page.stdout + page.stderr
    for text in (
        "Carry open gaps forward",
        "Archive the minor",
        "Open the closing pull request",
        "What approving does not grant",
        "Security and high-severity gaps still move only when you name them",
        "accepted plan amendments",
        "Approve the displayed closing approvals for /implement v0.2.0 (approval ",
    ):
        assert text in page.stdout, text
    assert _classes(run) == ["push-merge", "release"], "render never writes the record"


def test_round_trip_appends_exactly_the_named_classes_and_nothing_else(run):
    before = _record(run)
    line, added = _paste_and_add(run)
    assert added.returncode == 0, added.stdout + added.stderr
    assert added.stdout.splitlines() == ["ADDED carry-gaps, archive-minor, minor-close-pr plan v0.2.0"]
    after = _record(run)
    assert _classes(run) == ["push-merge", "release", *CLOSURE]
    assert after["approvals"]["classes"][:2] == before["approvals"]["classes"]
    for entry in after["approvals"]["classes"][2:]:
        assert entry["added"]["authorization_context"]["origin"] and entry["text"] == line
    kept = lambda r: {k: v for k, v in r.items() if k not in {"approvals", "approvals_hmac"}}  # noqa: E731
    assert kept(after) == kept(before)
    rest = lambda r: {k: v for k, v in r["approvals"].items() if k != "classes"}  # noqa: E731
    assert rest(after) == rest(before)
    assert after["approvals_hmac"] != before["approvals_hmac"]
    assert not run.check().stdout.startswith("BLOCKED: record-tampered")


def test_a_subset_adds_only_that_subset(run):
    line = run.paste(SESSION, "--action", "add-class", *_flags(("carry-gaps",)))
    done = _add(run, ("carry-gaps",), text=line)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _classes(run) == ["push-merge", "release", "carry-gaps"]


def test_nothing_is_added_without_a_genuine_capture(run):
    run.capture(SESSION, f"/implement {PLAN_REL}", at=0.0)
    line = run.render(SESSION, "--action", "add-class", *_flags())
    before = run.record_path().read_bytes()
    uncaptured = _add(run, text=line)  # the agent pastes the line itself: never captured
    assert uncaptured.returncode == 3 and _reason(uncaptured) == "approval-not-captured"
    assert run.record_path().read_bytes() == before
    no_text = _add(run)
    assert no_text.returncode == 3 and run.record_path().read_bytes() == before


def test_a_line_from_another_action_or_class_set_does_not_add(run):
    other = run.paste(SESSION, "--action", "pause")
    before = run.record_path().read_bytes()
    wrong = _add(run, text=other)
    assert wrong.returncode == 3 and run.record_path().read_bytes() == before
    assert _classes(run) == ["push-merge", "release"]
    line = run.paste(SESSION, "--action", "add-class", *_flags(("carry-gaps",)))
    wider = _add(run, CLOSURE, text=line)  # approved one class, asked for three
    assert wider.returncode == 3 and _reason(wider) == "page-changed"
    assert _classes(run) == ["push-merge", "release"]


@pytest.mark.parametrize(
    "bad", ["push-merge", "release", "spend", "defer-gaps", "unattended-with-bypass",
            "gap-migration", "archive-member", "cleanup-merged", "answer", "ask-first:ci", "nope"],
)
def test_only_the_three_closure_classes_are_addable(run, bad):
    refused = _render(run, ("carry-gaps", bad))
    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert "carry-gaps, archive-minor, minor-close-pr" in refused.stderr
    assert _add(run, (bad,)).returncode == 2
    assert _classes(run) == ["push-merge", "release"]


def test_a_class_needs_to_be_named_and_not_repeated(run):
    none = run.run("record", "render", PLAN_REL, "--session", SESSION, "--action", "add-class")
    assert none.returncode == 2 and "--class" in none.stderr
    twice = _render(run, ("carry-gaps", "carry-gaps"))
    assert twice.returncode == 2 and "once" in twice.stderr


def test_the_close_pull_request_needs_the_archive_approval(run):
    alone = _render(run, ("minor-close-pr",))
    assert alone.returncode == 2 and "archive-minor" in alone.stderr
    line = run.paste(SESSION, "--action", "add-class", *_flags(("archive-minor",)))
    assert _add(run, ("archive-minor",), text=line).returncode == 0
    line = run.paste(SESSION, "--action", "add-class", *_flags(("minor-close-pr",)))
    assert _add(run, ("minor-close-pr",), text=line).returncode == 0
    assert _classes(run)[-2:] == ["archive-minor", "minor-close-pr"]


def test_classes_already_present_are_refused_and_a_finished_add_is_idempotent(run):
    line, first = _paste_and_add(run)
    assert first.returncode == 0
    exact = _record(run)
    again = _add(run, text=line)
    assert again.returncode == 0 and again.stdout.splitlines() == [
        "ALREADY ADDED carry-gaps, archive-minor, minor-close-pr plan v0.2.0"]
    assert _record(run) == exact
    partial = _render(run, ("carry-gaps",))
    assert partial.returncode == 2 and "already" in partial.stderr
    assert _record(run) == exact


def test_a_used_line_cannot_be_replayed_on_a_second_record_state(run):
    line, first = _paste_and_add(run, ("carry-gaps",))
    assert first.returncode == 0
    replay = _add(run, ("archive-minor",), text=line)
    assert replay.returncode == 3 and _reason(replay) in {"code-used", "not-rendered", "page-changed"}
    assert _classes(run) == ["push-merge", "release", "carry-gaps"]


def test_a_changed_record_makes_the_page_stale(run):
    line = run.paste(SESSION, "--action", "add-class", *_flags())
    run.edit_record(blockers=[{"category": "no-progress", "evidence": "x", "open": False}])
    stale = _add(run, text=line)
    assert stale.returncode == 3 and _reason(stale) == "page-changed"
    assert _classes(run) == ["push-merge", "release"]


def test_wrong_session_completed_tampered_and_unamended_plans_refuse(run, monkeypatch):
    other = _render(run, session="someone-else")
    assert other.returncode == 3 and _reason(other) == "session-mismatch"
    _edit(run)  # an edited plan the record does not bind yet: amend it first
    unamended = _render(run)
    assert unamended.returncode == 3 and _reason(unamended) == "plan-differs-from-record"
    assert _amend(run).returncode == 0
    assert _render(run).returncode == 0
    record = _record(run)
    record["approvals"]["classes"][0]["text"] = "Yes, do everything."
    run.record_path().write_text(json.dumps(record), encoding="utf-8")
    assert _render(run).stdout.splitlines()[0] == "BLOCKED: record-tampered"


def test_a_completed_record_cannot_gain_classes(tmp_path):
    fx = _build(tmp_path)
    assert fx.check().stdout.startswith("PLAN COMPLETE")
    done = _render(fx)
    assert done.returncode == 3 and _reason(done) == "plan-repair-plan-completed"


def test_prior_amendments_and_all_history_survive_byte_for_byte(tmp_path):
    fx = _build(tmp_path)
    before = _two_amendments(fx)
    assert len(before["plan_amendments"]) == 2
    _git(fx.work, "add", "-A")
    _git(fx.work, "commit", "-q", "-m", "amended plan")
    _line, added = _paste_and_add(fx)
    assert added.returncode == 0, added.stdout + added.stderr
    after = _record(fx)
    assert json.dumps(after["plan_amendments"], sort_keys=True) == json.dumps(before["plan_amendments"], sort_keys=True)
    assert after["plan_sha256"] == before["plan_sha256"]
    assert after["approvals"]["classes"][:2] == before["approvals"]["classes"]
    assert not fx.check().stdout.startswith("BLOCKED: record-tampered")
    # A third plan edit can still be amended: the chain and its index are intact.
    _edit(fx, "\n## Third Contract\n\nA third wording change.\n")
    assert _amend(fx).returncode == 0
    assert len(_record(fx)["plan_amendments"]) == 3


def test_a_tampered_amendment_chain_is_not_extended_with_classes(tmp_path, monkeypatch):
    fx = _build(tmp_path)
    record = _two_amendments(fx)
    broken = copy.deepcopy(record)
    broken["plan_amendments"][0]["old_sha256"] = "0" * 64
    _resign(fx, broken, monkeypatch)
    refused = _render(fx)
    assert refused.stdout.splitlines()[0] == "BLOCKED: record-tampered"


def test_a_minor_run_still_adds_only_archive_member(run):
    minor = run.run("record", "render", "--minor", "v0.2", "--session", SESSION,
                    "--action", "add-class", "--class", "carry-gaps")
    assert minor.returncode == 2 and _classes(run) == ["push-merge", "release"]
    many = run.run("record", "render", "--minor", "v0.2", "--session", SESSION,
                   "--action", "add-class", "--class", "archive-member", "--class", "carry-gaps")
    assert many.returncode == 2 and "one class" in many.stderr


def test_carry_is_refused_before_and_allowed_after_the_added_class(tmp_path):
    fx = _build_gaps(tmp_path)
    refused = _close(fx, "carry", "--plan", PLAN_REL, "--session", SESSION)
    assert refused.returncode == 3
    assert refused.stdout.splitlines()[0].startswith("REFUSED: approval-not-covered")
    _line, added = _paste_and_add(fx)
    assert added.returncode == 0, added.stdout + added.stderr
    carried = _close(fx, "carry", "--plan", PLAN_REL, "--session", SESSION, "--date", "2026-10-02")
    assert carried.returncode == 0, carried.stdout + carried.stderr
    assert carried.stdout.startswith("CARRIED v0.2.0#WN-3 -> v0.2.1#WN-4")
    assert "WN-4" in _read(fx, GAPS)


def test_milestone_shaped_run_follows_the_handoff_commands(tmp_path):
    """The synthetic twin of the maintainer's run: six classes, two accepted amendments."""
    fx = _build(tmp_path, {"class": "refactor-moves", "text": "ok"},
                {"class": "release-notes", "text": "ok"}, {"class": "repush", "text": "ok"})
    before = _two_amendments(fx)
    _git(fx.work, "add", "-A")
    _git(fx.work, "commit", "-q", "-m", "amended plan")
    assert _classes(fx) == ["push-merge", "release", "refactor-moves", "release-notes", "repush"]
    plan_diff = fx.run("record", "plan-diff", PLAN_REL, "--session", SESSION)
    assert "matches-current yes" in plan_diff.stdout and "amendments-recorded 2" in plan_diff.stdout
    page = fx.run("record", "render", PLAN_REL, "--session", SESSION, "--action", "add-class",
                  "--class", "carry-gaps", "--class", "archive-minor", "--class", "minor-close-pr", "--page")
    assert page.returncode == 0
    fx.capture(SESSION, f"/implement {PLAN_REL}", at=0.0)
    line = fx.render(SESSION, "--action", "add-class", *_flags())
    fx.capture(SESSION, line)
    added = fx.run("record", "add-class", PLAN_REL, "--session", SESSION,
                   "--class", "carry-gaps", "--class", "archive-minor", "--class", "minor-close-pr")
    assert added.returncode == 0, added.stdout + added.stderr
    assert added.stdout.splitlines() == ["ADDED carry-gaps, archive-minor, minor-close-pr plan v0.2.0"]
    after = _record(fx)
    assert [c["class"] for c in after["approvals"]["classes"]] == [
        "push-merge", "release", "refactor-moves", "release-notes", "repush", *CLOSURE]
    assert after["plan_amendments"] == before["plan_amendments"]
    assert fx.run("record", "add-class", PLAN_REL, "--session", SESSION, *_flags()).stdout.startswith("ALREADY ADDED")
