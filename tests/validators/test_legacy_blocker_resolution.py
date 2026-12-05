"""Legacy technical blocker resolution and the end-to-end MileStone-shaped repair.

Disposable repositories, a throwaway runs directory and synthetic prompt captures prove
local behavior only. They are not genuine production authority. The route closes a saved
technical blocker that has no recorded probe, on the user's captured confirmation of
named evidence files; the end-to-end case chains it after a plan amendment.
"""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from .test_check_plan_completion import (  # noqa: F401
    PLAN_REL,
    SESSION,
    Fixture,
    _build,
    _git,
    _isolated_git_config,
)

EVIDENCE = "reports/evidence/identity-coverage.json"
SAVED = "Capture identity and coverage evidence is needed before the run can continue."
SECTION = "\n## Owner Display Contract\n\nThe owner corrected the display wording.\n"
NEW_TASK = "- [x] T003 Record the owner display decision\n"
# Assembled at run time so this file never contains a literal key header.
KEY_HEADER = ("-----BEGIN " + "RSA PRIVATE KEY" + "-----\nabc\n").encode()


@pytest.fixture
def run(tmp_path):
    fx = _build(tmp_path)
    fx.write(EVIDENCE, '{"identity": "verified", "coverage": "complete"}\n')
    return fx


def _record(fx: Fixture) -> dict:
    return json.loads(fx.record_path().read_text(encoding="utf-8"))


def _block(fx: Fixture, category: str = "platform-unavailable", *extra: str) -> None:
    blocked = fx.run(
        "record",
        "block",
        PLAN_REL,
        "--session",
        SESSION,
        "--category",
        category,
        "--evidence",
        SAVED,
        *extra,
    )
    assert blocked.returncode == 3, blocked.stdout + blocked.stderr


def _evidence_args(*paths: str) -> list[str]:
    return [item for path in paths for item in ("--evidence", path)]


def _render(fx: Fixture, blocker: int = 0, *paths: str):
    return fx.run(
        "record",
        "render", "--code-line",
        PLAN_REL,
        "--session",
        SESSION,
        "--action",
        "resolve-legacy-blocker",
        "--blocker",
        str(blocker),
        *_evidence_args(*(paths or (EVIDENCE,))),
    )


def _resolve(fx: Fixture, blocker: int = 0, *paths: str):
    names = paths or (EVIDENCE,)
    line = fx.paste(
        SESSION,
        "--action",
        "resolve-legacy-blocker",
        "--blocker",
        str(blocker),
        *_evidence_args(*names),
    )
    return fx.run(
        "record",
        "resolve-legacy-blocker",
        PLAN_REL,
        "--session",
        SESSION,
        "--blocker",
        str(blocker),
        *_evidence_args(*names),
        "--text",
        line,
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


def test_page_shows_the_blocker_as_saved_and_each_evidence_digest(run):
    _block(run)
    page = run.run(
        "record",
        "render",
        PLAN_REL,
        "--session",
        SESSION,
        "--action",
        "resolve-legacy-blocker",
        "--blocker",
        "0",
        *_evidence_args(EVIDENCE),
        "--page",
    )
    assert page.returncode == 0, page.stdout + page.stderr
    data = (run.work / EVIDENCE).read_bytes()
    for text in (
        "Blocker as saved",
        SAVED,
        "platform-unavailable",
        EVIDENCE,
        f"{len(data)} bytes",
        hashlib.sha256(data).hexdigest(),
        "What approving does not grant",
        "Choose Approve or Decline in the box.",
    ):
        assert text in page.stdout, text
    assert "closes no other blocker" in page.stdout
    assert "(approval " not in page.stdout


def test_confirmed_evidence_closes_only_that_blocker_and_stores_digests(run):
    _block(run)
    before = _record(run)
    resolved = _resolve(run)
    assert resolved.returncode == 0, resolved.stdout + resolved.stderr
    assert (
        resolved.stdout.strip() == "RESOLVED blocker 0 (user-confirmed-legacy-evidence)"
    )
    record = _record(run)
    blocker = record["blockers"][0]
    data = (run.work / EVIDENCE).read_bytes()
    assert (
        blocker["open"] is False
        and blocker["resolution"]["origin"] == "user-confirmed-legacy-evidence"
    )
    assert blocker["resolution"]["evidence"] == [
        {
            "path": EVIDENCE,
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    ]
    assert blocker["resolution"]["technical_repair_claimed"] is False
    (entry,) = record["approvals"]["resolutions"]
    assert (
        entry["capture"]["origin"]
        and entry["blocker"] == 0
        and entry["evidence"] == blocker["resolution"]["evidence"]
    )
    assert (
        record["plan_sha256"] == before["plan_sha256"]
        and record["nonce"] == before["nonce"]
    )
    assert record["approvals"]["classes"] == before["approvals"]["classes"]
    assert not run.check().stdout.startswith("BLOCKED")


def test_self_approval_does_not_resolve(run):
    _block(run)
    run.capture(SESSION, f"/implement {PLAN_REL}", at=0.0)
    line = run.render(
        SESSION,
        "--action",
        "resolve-legacy-blocker",
        "--blocker",
        "0",
        *_evidence_args(EVIDENCE),
    )
    result = run.run(
        "record",
        "resolve-legacy-blocker",
        PLAN_REL,
        "--session",
        SESSION,
        "--blocker",
        "0",
        *_evidence_args(EVIDENCE),
        "--text",
        line,
    )
    assert result.returncode == 3 and _reason(result) == "approval-not-captured"
    assert _record(run)["blockers"][0]["open"] is True


def test_replay_is_refused_once_the_blocker_is_closed(run):
    _block(run)
    names = _evidence_args(EVIDENCE)
    line = run.paste(
        SESSION, "--action", "resolve-legacy-blocker", "--blocker", "0", *names
    )
    first = run.run(
        "record",
        "resolve-legacy-blocker",
        PLAN_REL,
        "--session",
        SESSION,
        "--blocker",
        "0",
        *names,
        "--text",
        line,
    )
    assert first.returncode == 0
    again = run.run(
        "record",
        "resolve-legacy-blocker",
        PLAN_REL,
        "--session",
        SESSION,
        "--blocker",
        "0",
        *names,
        "--text",
        line,
    )
    assert again.returncode == 3 and _reason(again) == "legacy-blocker-closed"
    assert _reason(_render(run)) == "legacy-blocker-closed"


def test_a_changed_evidence_file_makes_the_page_stale(run):
    _block(run)
    names = _evidence_args(EVIDENCE)
    line = run.paste(
        SESSION, "--action", "resolve-legacy-blocker", "--blocker", "0", *names
    )
    run.write(EVIDENCE, '{"identity": "changed"}\n')
    stale = run.run(
        "record",
        "resolve-legacy-blocker",
        PLAN_REL,
        "--session",
        SESSION,
        "--blocker",
        "0",
        *names,
        "--text",
        line,
    )
    assert stale.returncode == 3 and _reason(stale) == "page-changed"
    assert _record(run)["blockers"][0]["open"] is True


@pytest.mark.parametrize(
    "category",
    [
        "ci-security-change",
        "destructive-outside-approval",
        "user-edit-guard",
        "no-progress",
        "record-tampered",
    ],
)
def test_other_blocker_classes_keep_their_existing_path(run, category):
    _block(run, category)
    refused = _render(run)
    assert (
        refused.returncode == 3
        and _reason(refused) == "legacy-blocker-category-not-technical"
    )


def test_a_recorded_command_keeps_the_normal_resolver(run):
    _block(
        run,
        "platform-unavailable",
        "--request",
        json.dumps({"verification": {"command": ["python", "-c", "pass"]}}),
    )
    refused = _render(run)
    assert (
        refused.returncode == 3
        and _reason(refused) == "legacy-blocker-has-recorded-command"
    )


def test_a_non_empty_request_is_not_a_legacy_blocker(run):
    _block(
        run,
        "unreproducible-red-check",
        "--request",
        json.dumps({"paths": ["src/a.txt"]}),
    )
    refused = _render(run)
    assert (
        refused.returncode == 3
        and _reason(refused) == "legacy-blocker-request-not-empty"
    )


def test_unreproducible_red_check_without_a_command_is_resolvable(run):
    _block(run, "unreproducible-red-check")
    assert _resolve(run).returncode == 0


def _write_bytes(fx: Fixture, rel: str, data: bytes) -> None:
    path = fx.work / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


@pytest.mark.parametrize(
    ("rel", "data", "reason"),
    [
        ("notes/untracked.txt", b"evidence\n", "legacy-evidence-untracked"),
        ("reports/empty.json", b"", "legacy-evidence-size"),
        ("reports/.env", b"A=1\n", "legacy-evidence-sensitive"),
        ("reports/credentials.json", b"{}\n", "legacy-evidence-sensitive"),
        ("reports/api-token.txt", b"x\n", "legacy-evidence-sensitive"),
        ("reports/dump.txt", KEY_HEADER, "legacy-evidence-sensitive"),
        ("reports/missing.json", None, "legacy-evidence-unreadable"),
    ],
)
def test_evidence_files_are_checked_before_a_page_is_rendered(run, rel, data, reason):
    _block(run)
    if data is not None:
        _write_bytes(run, rel, data)
    refused = _render(run, 0, rel)
    assert refused.returncode == 3 and _reason(refused) == reason


def test_evidence_must_stay_inside_the_repository_and_be_a_regular_file(run, tmp_path):
    _block(run)
    outside = tmp_path / "outside.json"
    outside.write_text("{}\n", encoding="utf-8")
    assert (
        _reason(_render(run, 0, str(outside))) == "legacy-evidence-outside-repository"
    )
    assert (
        _reason(_render(run, 0, "reports/../CHANGELOG.md"))
        == "legacy-evidence-outside-repository"
    )
    assert (
        _reason(_render(run, 0, ".git/config")) == "legacy-evidence-outside-repository"
    )
    (run.work / "reports" / "folder").mkdir(parents=True, exist_ok=True)
    assert _reason(_render(run, 0, "reports/folder")) == "legacy-evidence-not-regular"
    link = run.work / "reports" / "link.json"
    try:
        os.symlink(run.work / EVIDENCE, link)
    except (OSError, NotImplementedError):
        pytest.skip("symbolic links are unavailable here")
    assert (
        _reason(_render(run, 0, "reports/link.json")) == "legacy-evidence-not-regular"
    )


def test_a_tracked_file_outside_the_reports_tree_is_accepted(run):
    _block(run)
    run.write("docs/evidence-note.md", "Identity and coverage evidence.\n")
    _git(run.work, "add", "docs/evidence-note.md")
    assert _render(run, 0, "docs/evidence-note.md").returncode == 0
    assert _render(run, 0, EVIDENCE, "docs/evidence-note.md").returncode == 0


def test_evidence_is_required_and_bounded(run):
    _block(run)
    missing = run.run(
        "record",
        "render", "--code-line",
        PLAN_REL,
        "--session",
        SESSION,
        "--action",
        "resolve-legacy-blocker",
        "--blocker",
        "0",
    )
    assert missing.returncode == 2
    many = [f"reports/many-{index}.json" for index in range(11)]
    for rel in many:
        run.write(rel, "{}\n")
    assert _reason(_render(run, 0, *many)) == "legacy-evidence-too-many-files"


def test_the_two_routes_take_a_milestone_shaped_record_from_tampered_to_a_normal_check(
    run,
):
    """A saved empty-request blocker plus a plan that gained sections and ticked tasks."""
    _block(run)
    text = (run.work / PLAN_REL).read_text(encoding="utf-8")
    run.write(PLAN_REL, text.rstrip("\n") + "\n" + SECTION + "\n" + NEW_TASK)
    assert run.check().stdout.splitlines()[0] == "BLOCKED: record-tampered"
    preview = run.run("record", "plan-diff", PLAN_REL, "--session", SESSION)
    assert preview.returncode == 0 and "verdict amendable" in preview.stdout
    # The blocker cannot be resolved while the record does not verify.
    assert _render(run).stdout.splitlines()[0] == "BLOCKED: record-tampered"

    line = run.paste(SESSION, "--action", "amend-plan")
    amended = run.run(
        "record", "amend-plan", PLAN_REL, "--session", SESSION, "--text", line
    )
    assert amended.returncode == 0, amended.stdout + amended.stderr
    assert run.check().stdout.splitlines()[0] == "BLOCKED: platform-unavailable"

    resolved = _resolve(run)
    assert resolved.returncode == 0, resolved.stdout + resolved.stderr
    final = run.check()
    first = final.stdout.splitlines()[0]
    assert not first.startswith("BLOCKED") and not first.startswith(
        "PAUSED"
    ), final.stdout
    assert "task.T003" in final.stdout or first.startswith(
        "PLAN COMPLETE"
    ), final.stdout
    record = _record(run)
    assert (
        len(record["plan_amendments"]) == 1 and record["blockers"][0]["open"] is False
    )
