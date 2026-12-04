"""Standalone plan amendment (`amend-plan`, `plan-diff`) for schema-1 run records.

Disposable repositories, a throwaway runs directory and synthetic prompt captures prove
local behavior only. They are not genuine production authority. The captures below stand
in for the host prompt-submit hook the way the other one-plan fixtures do: a round only
approves after its exact line arrives as a whole prompt rendered later than the page.
"""

from __future__ import annotations

import copy
import hashlib
import json

import pytest

from .test_check_plan_completion import (  # noqa: F401
    PLAN_REL,
    SESSION,
    Fixture,
    _build,
    _git,
    _isolated_git_config,
    _resign,
)

# Fixture imports initialize the repository script path before runtime modules.
# isort: split
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import approval_page  # noqa: E402

SECTION = "\n## Owner Display Contract\n\nThe owner corrected the display wording.\n"
NEW_TASK = "- [x] T003 Record the owner display decision\n"


@pytest.fixture
def run(tmp_path):
    return _build(tmp_path)


def _plan(fx: Fixture) -> str:
    return (fx.work / PLAN_REL).read_text(encoding="utf-8")


def _edit(fx: Fixture, extra: str = SECTION + "\n" + NEW_TASK) -> None:
    fx.write(PLAN_REL, _plan(fx).rstrip("\n") + "\n" + extra)


def _record(fx: Fixture) -> dict:
    return json.loads(fx.record_path().read_text(encoding="utf-8"))


def _render(fx: Fixture, session: str = SESSION):
    return fx.run(
        "record", "render", "--code-line", PLAN_REL, "--session", session, "--action", "amend-plan"
    )


def _amend(fx: Fixture):
    line = fx.paste(SESSION, "--action", "amend-plan")
    return fx.run(
        "record", "amend-plan", PLAN_REL, "--session", SESSION, "--text", line
    )


def _reason(result) -> str:
    return next(
        (
            line.split(": ", 1)[1]
            for line in result.stdout.splitlines()
            if line.startswith("reason: ")
        ),
        "",
    )


def test_plan_diff_previews_history_sections_and_tasks_without_the_secret(run):
    _edit(run)
    secret = run.runs / ".secret"
    secret.unlink()
    before = run.record_path().read_bytes()
    result = run.run("record", "plan-diff", PLAN_REL, "--session", SESSION)
    assert result.returncode == 0, result.stdout + result.stderr
    out = result.stdout
    assert "matches-current no" in out and "amendments-recorded 0" in out
    assert "approved-text commit " in out and "authority-findings (0)" in out
    assert "added +4 -0 Owner Display Contract" in out
    assert "added T003 checked Record the owner display decision" in out
    assert "verdict amendable" in out and "+## Owner Display Contract" in out
    assert not secret.exists() and run.record_path().read_bytes() == before


def test_amend_page_shows_the_derived_diff_and_what_approval_means(run):
    _edit(run)
    rendered = run.run(
        "record",
        "render",
        PLAN_REL,
        "--session",
        SESSION,
        "--action",
        "amend-plan",
        "--page",
    )
    assert rendered.returncode == 0, rendered.stdout + rendered.stderr
    page = rendered.stdout
    for text in (
        "What approving records",
        "What approving does not grant",
        "Full difference",
        "+## Owner Display Contract",
        'Added task "T003" (already ticked)',
        "adds no approval class, release or publication scope, spend cap, exclusion or permission",
    ):
        assert text in page, text
    assert page.startswith("## Summary\n\n**Plan amendment for /implement v0.2.0**")
    assert "(approval " not in page and "paste" not in page.lower()
    assert page.index("## Details (optional)") < page.index("Full difference") < page.rindex("</details>")


def test_amend_round_trip_rebinds_the_hash_and_keeps_everything_else(run):
    original = _record(run)
    _edit(run)
    assert run.check().stdout.splitlines()[0] == "BLOCKED: record-tampered"
    amended = _amend(run)
    assert amended.returncode == 0, amended.stdout + amended.stderr
    assert amended.stdout.startswith("AMENDED plan v0.2.0 ")
    record = _record(run)
    (entry,) = record["plan_amendments"]
    assert (
        entry["old_sha256"] == original["plan_sha256"]
        and record["plan_sha256"] == entry["new_sha256"]
    )
    assert (
        entry["page"]["amendment_index"] == 0
        and entry["accepted"]["authorization_context"]["origin"]
    )
    assert entry["diff_sha256"] == entry["page"]["diff_sha256"]
    for field in (
        "approvals",
        "nonce",
        "created",
        "start_head",
        "session_id",
        "blockers",
        "pause",
    ):
        assert record[field] == original[field], field
    assert not run.check().stdout.startswith("BLOCKED: record-tampered")


def test_a_mention_of_release_in_a_changed_goal_is_not_an_authority_change(run):
    _edit(
        run,
        "\n## Notes\n\nVerify, integrate, release and close. The page grants no publication authority.\n",
    )
    assert (
        "verdict amendable"
        in run.run("record", "plan-diff", PLAN_REL, "--session", SESSION).stdout
    )


@pytest.mark.parametrize(
    "extra",
    [
        "\n## Spending\n\nThe cap is USD 50 per vendor.\n",
        "\n## Exclusions\n\n- Nothing is excluded.\n",
        "\nAsk first: workflow files.\n",
        "\nAdd the push-merge class.\n",
    ],
)
def test_amend_refuses_authority_changes(run, extra):
    _edit(run, extra)
    preview = run.run("record", "plan-diff", PLAN_REL, "--session", SESSION)
    assert (
        preview.returncode == 1 and "plan-amendment-changes-authority" in preview.stdout
    )
    rendered = _render(run)
    assert (
        rendered.returncode == 3
        and _reason(rendered) == "plan-amendment-changes-authority"
    )
    assert "plan_amendments" not in _record(run)


def test_amend_refuses_a_changed_version_header(run):
    run.write(
        PLAN_REL,
        _plan(run).replace(
            "**Version**: v0.2.0", "**Version**: v0.2.0\n**Target**: develop"
        ),
    )
    rendered = _render(run)
    assert (
        rendered.returncode == 3
        and _reason(rendered) == "plan-amendment-changes-authority"
    )


def test_self_approval_and_agent_text_do_not_amend(run):
    _edit(run)
    run.capture(SESSION, f"/implement {PLAN_REL}", at=0.0)
    line = run.render(SESSION, "--action", "amend-plan")
    uncaptured = run.run(
        "record", "amend-plan", PLAN_REL, "--session", SESSION, "--text", line
    )
    assert uncaptured.returncode == 3 and _reason(uncaptured) == "approval-not-captured"
    assert "plan_amendments" not in _record(run)


def test_replay_and_nothing_to_amend_are_refused(run):
    _edit(run)
    line = run.paste(SESSION, "--action", "amend-plan")
    assert (
        run.run(
            "record", "amend-plan", PLAN_REL, "--session", SESSION, "--text", line
        ).returncode
        == 0
    )
    again = run.run(
        "record", "amend-plan", PLAN_REL, "--session", SESSION, "--text", line
    )
    assert again.returncode == 3 and _reason(again) == "plan-amendment-nothing-to-amend"
    _git(run.work, "add", "-A")
    _git(run.work, "commit", "-q", "-m", "amended plan")
    _edit(run, "\n## Another\n\nMore wording.\n")
    replay = run.run(
        "record", "amend-plan", PLAN_REL, "--session", SESSION, "--text", line
    )
    assert replay.returncode == 3 and _reason(replay) in {
        "code-used",
        "not-rendered",
        "page-changed",
    }
    assert len(_record(run)["plan_amendments"]) == 1


def test_a_page_rendered_before_a_further_edit_is_stale(run):
    _edit(run)
    line = run.paste(SESSION, "--action", "amend-plan")
    _edit(run, "\n## Later\n\nA later edit.\n")
    stale = run.run(
        "record", "amend-plan", PLAN_REL, "--session", SESSION, "--text", line
    )
    assert stale.returncode == 3 and _reason(stale) == "page-changed"


def test_a_changed_record_makes_the_page_stale(run):
    _edit(run)
    line = run.paste(SESSION, "--action", "amend-plan")
    # `blockers` is unsigned state, so the record still verifies but its bytes are no longer the ones shown.
    run.edit_record(blockers=[{"category": "no-progress", "evidence": "x", "open": False}])
    stale = run.run("record", "amend-plan", PLAN_REL, "--session", SESSION, "--text", line)
    assert stale.returncode == 3 and _reason(stale) == "page-changed"
    assert "plan_amendments" not in _record(run)


def test_other_integrity_failures_stay_tampered_and_other_sessions_refuse(
    run, monkeypatch
):
    _edit(run)
    other = _render(run, "someone-else")
    assert other.returncode == 3 and _reason(other) == "session-mismatch"
    record = _record(run)
    record["approvals"]["classes"][0]["text"] = "Yes, do everything."
    run.record_path().write_text(json.dumps(record), encoding="utf-8")
    assert _render(run).stdout.splitlines()[0] == "BLOCKED: record-tampered"


def test_unknown_approved_text_and_completed_runs_are_refused(run, monkeypatch):
    _edit(run)
    record = _record(run)
    record["plan_sha256"] = "0" * 64
    _resign(run, record, monkeypatch)
    missing = _render(run)
    assert (
        missing.returncode == 3
        and _reason(missing) == "plan-amendment-approved-text-not-found"
    )


def test_a_completed_record_cannot_be_amended(run):
    assert run.check().stdout.startswith("PLAN COMPLETE")
    _edit(run)
    done = _render(run)
    assert done.returncode == 3 and _reason(done) == "plan-repair-plan-completed"


def _two_amendments(fx: Fixture) -> dict:
    _edit(fx)
    assert _amend(fx).returncode == 0
    _git(fx.work, "add", "-A")
    _git(fx.work, "commit", "-q", "-m", "amended plan")
    _edit(fx, "\n## Second Contract\n\nA second wording change.\n")
    second = _amend(fx)
    assert second.returncode == 0, second.stdout + second.stderr
    return _record(fx)


def test_the_chain_is_checked_again_after_a_second_amendment(run, monkeypatch):
    record = _two_amendments(run)
    first, second = record["plan_amendments"]
    assert (
        first["new_sha256"] == second["old_sha256"]
        and second["page"]["amendment_index"] == 1
    )
    assert record["plan_sha256"] == second["new_sha256"]
    assert not run.check().stdout.startswith("BLOCKED: record-tampered")

    def tampered(change) -> str:
        copied = copy.deepcopy(record)
        change(copied)
        _resign(run, copied, monkeypatch)
        return run.check().stdout.splitlines()[0]

    def drop_first(value):
        value["plan_amendments"].pop(0)

    def break_link(value):
        value["plan_amendments"][1]["old_sha256"] = "1" * 64
        value["plan_amendments"][1]["page"]["old_sha256"] = "1" * 64
        value["plan_amendments"][1]["accepted"]["page_sha256"] = hashlib.sha256(
            json.dumps(
                value["plan_amendments"][1]["page"],
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()

    def unfound_text(value):
        entry = value["plan_amendments"][0]
        entry["old_sha256"] = entry["page"]["old_sha256"] = "2" * 64
        entry["accepted"]["page_sha256"] = hashlib.sha256(
            json.dumps(entry["page"], sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    for change in (drop_first, break_link, unfound_text):
        assert tampered(change) == "BLOCKED: record-tampered", change.__name__


def test_an_unsigned_amendment_history_edit_is_tampering(run):
    _edit(run)
    assert _amend(run).returncode == 0
    record = _record(run)
    record["plan_amendments"][0]["at"] = "2020-01-01T00:00:00+00:00"
    run.record_path().write_text(json.dumps(record), encoding="utf-8")
    assert run.check().stdout.splitlines()[0] == "BLOCKED: record-tampered"


def test_the_history_can_only_grow_by_one_signed_entry(run, monkeypatch):
    import check_plan_completion as ck

    monkeypatch.setenv("NEXUS_HUB_RUNS_DIR", str(run.runs))
    _edit(run)
    assert _amend(run).returncode == 0
    record = _record(run)
    removed = copy.deepcopy(record)
    removed.pop("plan_amendments")
    with pytest.raises(ck.MinorConflict, match="plan-amendment-history-removed"):
        ck._write_record(run.record_path(), removed)


def test_amend_page_requires_the_exact_digest_the_diff_names():
    paste = approval_page.paste_set("amend-plan", "v0.2.0", "ABCDEFGH")
    diff = "--- a\n+++ b\n+new\n"
    digest = hashlib.sha256(diff.encode()).hexdigest()
    page = {
        "old_sha256": "a" * 64,
        "new_sha256": "b" * 64,
        "diff_sha256": digest,
        "approved_commit": "c" * 40,
        "approved_path": "docs/x/plans/p.md",
        "plan_changes": [],
        "task_changes": {
            "added": [],
            "removed": [],
            "reworded": [],
            "ticked": 0,
            "unticked": 0,
        },
    }
    data = {
        "action": "amend-plan",
        "scope": "v0.2.0",
        "code": "ABCDEFGH",
        "blocker": None,
        "paste": list(paste.lines),
        "page": page,
        "display": {"plan_diff": diff},
    }
    assert "Full difference" in approval_page.render_page(data)
    data["display"] = {"plan_diff": diff + "+extra\n"}
    with pytest.raises(approval_page.PageError):
        approval_page.render_page(data)
    data["display"] = {"plan_diff": "```\n" + diff + "```\n"}
    data["page"] = {
        **page,
        "diff_sha256": hashlib.sha256(
            data["display"]["plan_diff"].encode()
        ).hexdigest(),
    }
    assert "````text" in approval_page.render_page(data)


def test_the_question_form_describes_each_repair_without_a_host_callback(run):
    _edit(run)
    asked = run.run("record", "render", PLAN_REL, "--session", SESSION, "--action", "amend-plan", "--question")
    assert asked.returncode == 0, asked.stdout + asked.stderr
    question = json.loads(asked.stdout)
    assert question["question"].startswith("Re-bind the saved run approval to the displayed plan changes")
    assert question["action_scope"]["action"] == "amend-plan"
    assert question["capture"]["direct_question_callback_supported"] is False
    assert "review_page" not in question and "\n" not in question["question"]
    assert question["chat_summary"].startswith("## Summary\n\n**Plan amendment for /implement v0.2.0**")
    assert "Full difference" not in question["chat_summary"], "the difference stays in the collapsed details"


def test_the_matching_helper_protocol_is_declared_by_every_participant():
    import approval_binding
    import check_plan_completion as ck
    import completion_minor

    assert {m.PLAN_AMENDMENT_PROTOCOL for m in (ck, approval_binding, approval_page, completion_minor)} == {1}
    assert set(ck.PLAN_REPAIR_ACTIONS) <= set(approval_page.ACTIONS)
