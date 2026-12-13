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
from .test_gap_migration_and_archive import BG2, WN3
from .test_plan_carry_and_archive import CARRY, GAPS, _close, _read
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
        "Choose Approve or Decline in the box.",
    ):
        assert text in page.stdout, text
    assert "(approval " not in page.stdout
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


# --------------------------------------------------------------------------- name sensitive gaps
#
# `carry-gaps` is added with no `named` list, so a security or high-severity gap moves
# only when the owner names it. `record render --action name-gaps` / `record name-gaps`
# is that naming round for a one-plan run (v4.15.19).

P1_ITEM = (
    "#### WN-5 - 1.P1.A -- Desktop smoke not executed on this host (WN, P1)\n\n"
    "- **Source phase**: Phase 3\n- **Reason**: no display\n- **Suggested next step**: run it on a desktop\n\n"
)
SENSITIVE = ("v0.2#BG-2", "v0.2#WN-5")


def _gaps_run(tmp_path, *classes):
    return _build_gaps(tmp_path, *classes, items=BG2 + WN3 + P1_ITEM, wn=2, bg=1)


def _name_flags(ids) -> list[str]:
    return [part for pid in ids for part in ("--name-gap", pid)]


def _render_names(fx: Fixture, ids=SENSITIVE, *extra: str, session: str = SESSION):
    return fx.run("record", "render", PLAN_REL, "--session", session, "--action", "name-gaps", *_name_flags(ids), *extra)


def _name(fx: Fixture, ids=SENSITIVE, text: str | None = None):
    args = ["record", "name-gaps", PLAN_REL, "--session", SESSION, *_name_flags(ids)]
    return fx.run(*args, *(["--text", text] if text is not None else []))


def _paste_and_name(fx: Fixture, ids=SENSITIVE):
    line = fx.paste(SESSION, "--action", "name-gaps", *_name_flags(ids))
    return line, _name(fx, ids, text=line)


def _carry_entry(fx: Fixture) -> dict:
    return next(c for c in _record(fx)["approvals"]["classes"] if c["class"] == "carry-gaps")


def test_naming_lets_carry_move_exactly_the_named_sensitive_gaps(tmp_path):
    fx = _gaps_run(tmp_path, CARRY)
    refused = _close(fx, "carry", "--plan", PLAN_REL, "--session", SESSION, "--dry-run")
    assert refused.stdout.splitlines()[0] == "REFUSED: security-not-named (v0.2#BG-2, v0.2#WN-5)"
    page = _render_names(fx, SENSITIVE, "--page")
    assert page.returncode == 0, page.stdout + page.stderr
    for text in ("Gaps to name (2)", "Security token is logged at debug level", "its title names security",
                 "Desktop smoke not executed", "legacy priority P0 or P1 in its title",
                 "What approving does not grant",
                 "Choose Approve or Decline in the box."):
        assert text in page.stdout, text
    assert "(approval " not in page.stdout
    before = _record(fx)
    line, named = _paste_and_name(fx)
    assert named.returncode == 0, named.stdout + named.stderr
    assert named.stdout.splitlines() == ["NAMED v0.2#BG-2, v0.2#WN-5 plan v0.2.0"]
    after = _record(fx)
    entry = _carry_entry(fx)
    assert entry["named"] == list(SENSITIVE)
    assert entry["named_rounds"][0]["ids"] == list(SENSITIVE) and entry["named_rounds"][0]["text"] == line
    assert entry["named_rounds"][0]["authorization_context"]["origin"]
    # Nothing else in the record changes.
    assert [c["class"] for c in after["approvals"]["classes"]] == [c["class"] for c in before["approvals"]["classes"]]
    kept = lambda r: {k: v for k, v in r.items() if k not in {"approvals", "approvals_hmac"}}  # noqa: E731
    assert kept(after) == kept(before)
    assert not fx.check().stdout.startswith("BLOCKED: record-tampered")
    dry = _close(fx, "carry", "--plan", PLAN_REL, "--session", SESSION, "--dry-run")
    assert dry.returncode == 0, dry.stdout + dry.stderr
    assert any(text.startswith("WOULD ") and "v0.2.0#BG-2" in text for text in dry.stdout.splitlines())
    assert any(text.startswith("WOULD ") and "v0.2.0#WN-5" in text for text in dry.stdout.splitlines())
    again = _name(fx, text=line)
    assert again.returncode == 0 and again.stdout.splitlines() == ["ALREADY NAMED v0.2#BG-2, v0.2#WN-5 plan v0.2.0"]


def test_naming_needs_the_carry_gaps_approval_first(tmp_path):
    fx = _gaps_run(tmp_path)
    refused = _render_names(fx)
    assert refused.returncode == 2 and "carry-gaps" in refused.stderr
    assert "carry-gaps" not in [c["class"] for c in _record(fx)["approvals"]["classes"]]


@pytest.mark.parametrize("bad,why", [
    (("v0.2#WN-3",), "needs no naming"),       # open, but not sensitive
    (("v0.2#BG-9",), "not an open gap"),       # no such open item
    (("v0.3#BG-2",), "not an open gap"),       # another minor's id
    (("WN-5",), "not a gap id"),               # no minor token
])
def test_naming_refuses_ids_that_carry_would_not_need_or_cannot_find(tmp_path, bad, why):
    fx = _gaps_run(tmp_path, CARRY)
    refused = _render_names(fx, bad)
    assert refused.returncode == 2 and why in refused.stderr, refused.stderr
    assert "named" not in _carry_entry(fx)


def test_naming_refuses_repeats_and_flag_misuse(tmp_path):
    fx = _gaps_run(tmp_path, CARRY)
    twice = _render_names(fx, ("v0.2#BG-2", "v0.2#BG-2"))
    assert twice.returncode == 2 and "once" in twice.stderr
    bare = fx.run("record", "render", PLAN_REL, "--session", SESSION, "--action", "name-gaps")
    assert bare.returncode == 2 and "--name-gap" in bare.stderr
    stray = fx.run("record", "render", PLAN_REL, "--session", SESSION, "--action", "pause", "--name-gap", "v0.2#BG-2")
    assert stray.returncode == 2 and "--action name-gaps" in stray.stderr
    minor = fx.run("record", "render", "--minor", "v0.2", "--session", SESSION, "--action", "name-gaps",
                   "--name-gap", "v0.2#BG-2")
    assert minor.returncode == 2


def test_naming_needs_a_genuine_capture_and_the_exact_approved_set(tmp_path):
    fx = _gaps_run(tmp_path, CARRY)
    fx.capture(SESSION, f"/implement {PLAN_REL}", at=0.0)
    line = fx.render(SESSION, "--action", "name-gaps", *_name_flags(SENSITIVE))
    before = fx.record_path().read_bytes()
    uncaptured = _name(fx, text=line)  # the agent pastes the line itself: never captured
    assert uncaptured.returncode == 3 and _reason(uncaptured) == "approval-not-captured"
    assert fx.record_path().read_bytes() == before
    one = fx.paste(SESSION, "--action", "name-gaps", *_name_flags(("v0.2#BG-2",)))
    wider = _name(fx, SENSITIVE, text=one)  # approved one id, asked for two
    assert wider.returncode == 3 and _reason(wider) == "page-changed"
    assert "named" not in _carry_entry(fx)


def test_a_used_naming_line_cannot_be_replayed(tmp_path):
    fx = _gaps_run(tmp_path, CARRY)
    line, first = _paste_and_name(fx, ("v0.2#BG-2",))
    assert first.returncode == 0, first.stdout + first.stderr
    replay = _name(fx, ("v0.2#WN-5",), text=line)
    assert replay.returncode == 3 and _reason(replay) in {"code-used", "not-rendered", "page-changed"}
    assert _carry_entry(fx)["named"] == ["v0.2#BG-2"]
    _line, second = _paste_and_name(fx, ("v0.2#WN-5",))
    assert second.returncode == 0, second.stdout + second.stderr
    entry = _carry_entry(fx)
    assert entry["named"] == list(SENSITIVE) and len(entry["named_rounds"]) == 2


def test_a_granted_class_opens_no_new_round_and_an_ungranted_one_does(run):
    """v4.15.28 T005: an approved run is never asked again for a class it already holds."""
    _line, first = _paste_and_add(run, ("carry-gaps",))
    assert first.returncode == 0 and "carry-gaps" in _classes(run)
    pending = run.runs / "pending"
    before = sorted(path.name for path in pending.glob("*.json") if not path.name.endswith(".used.json"))
    granted = _render(run, ("carry-gaps",))
    assert granted.returncode == 2 and "already" in granted.stderr
    assert sorted(path.name for path in pending.glob("*.json") if not path.name.endswith(".used.json")) == before
    ungranted = _render(run, ("archive-minor",))
    assert ungranted.returncode == 0, ungranted.stdout + ungranted.stderr
    assert sorted(path.name for path in pending.glob("*.json") if not path.name.endswith(".used.json")) != before
