"""A typed word answers only the round the user was shown (v4.15.22 phase 3).

The owner's rule (2026-12-02): after the agent shows a round's summary, one approving word
approves it and a decline word refuses it; anything else is an ordinary prompt. Since v4.17.4
(2026-12-31) there is no time limit: the shown round stays answerable until it is used,
declined, replaced by a render with another summary, or a later turn asks something else.
These tests drive the real capture hook and the real binder. Each attack the plan reviewed is a case here, with the refusal reason it must
produce. Nothing launches an agent, and every key is a public fixture key.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from .test_approval_page import ROUNDS, _declared_page_members, _probe_rows  # noqa: F401  (autouse fixtures)
from .test_check_plan_completion import _isolated_git_config  # noqa: F401  (autouse)

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "scripts"
CORE = SCRIPTS / "completion_gate.py"
sys.path.insert(0, str(SCRIPTS))
import approval_binding as binding
import approval_page
import check_plan_completion as ck

SESSION = "reply-session"
SECRET = bytes(range(32))  # Public deterministic fixture key, never a production secret.
APPROVE = ("Approve", "approve", "Approved", "approved", "Continue", "continue", "Yes",
           "Go ahead", "go ahead", "Go", "go", "Agreed", "agreed")
DECLINE = ("Decline", "decline", "No", "no")
HIDDEN = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def show_round(runs: Path, session: str, summary: str, *, secret: bytes | None = None) -> bool:
    """Deliver a turn-end message that opens with a round's summary, as the Stop observer sees it.

    Shared by the approval tests: a one-word reply counts only after this observation.
    """
    key = (runs / ".secret").read_bytes() if secret is None else secret
    return binding.observe_shown_round(runs, key, session, summary + "\n\n" + approval_page.WORD_REQUEST)


def show_rendered_round(runs: Path, rendered: str, *, at: float | None = None) -> None:
    """Show the round a default `record render` just printed, as the turn-end hook would observe it.

    `rendered` is that render's JSON output. `at` is the time a fixture is about to stamp on
    the reply it writes itself: the display is recorded one millisecond earlier, because a
    transcript timestamp keeps microseconds only. It must not be earlier than the render.
    """
    question = json.loads(rendered)
    rounds = [json.loads(path.read_text(encoding="utf-8")) for path in (runs / "pending").glob("*.json")
              if not path.name.endswith(".used.json")]
    (session,) = [round_["session"] for round_ in rounds if round_.get("nonce") == question["challenge"]]
    clock = binding._clock
    if at is not None:
        binding._clock = lambda: at - 0.001
    try:
        assert binding.observe_shown_round(runs, (runs / ".secret").read_bytes(), session, question["chat_summary"]) is True
    finally:
        binding._clock = clock


@pytest.fixture
def flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / ".secret").write_bytes(SECRET)
    monkeypatch.setenv("NEXUS_HUB_RUNS_DIR", str(runs))
    monkeypatch.delenv("NEXUS_RUNNER_LAUNCH", raising=False)
    env = {k: v for k, v in os.environ.items() if k != "NEXUS_RUNNER_LAUNCH"}
    env["NEXUS_HUB_RUNS_DIR"] = str(runs)

    def say(text: str, session: str = SESSION) -> str:
        """Submit one prompt through the real capture hook core; return what the hook printed."""
        done = subprocess.run([sys.executable, "-B", str(CORE), "capture"],
                              input=json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": session, "prompt": text}),
                              text=True, capture_output=True, env=env, check=False, timeout=60, **HIDDEN)
        assert done.returncode == 0, done.stderr
        return done.stdout

    def render(action: str = "pause", *, key: str = "round", short: bool = True, data: dict | None = None,
               complete: bool | None = None, session: str = SESSION) -> tuple[dict, dict]:
        data = data or ROUNDS[action][0]()

        def describe(round_: dict) -> tuple[str, bool]:
            text, ok = approval_page.summary_block(approval_page.render_data(
                round_, scope=data["scope"], blocker=data.get("blocker"), display=data.get("display")))
            return text, ok if complete is None else complete

        pending = binding.render(runs, key, SECRET, action=data["action"], scope=data["scope"], page=data["page"],
                                 session=session, blocker=data.get("blocker"), platform=data.get("platform"),
                                 allow_short_reply=short, describe=describe)
        return pending, data

    def consume(pending: dict, data: dict, *, key: str = "round", session: str = SESSION) -> tuple[dict, str]:
        return binding.consume(runs, key, SECRET, action=data["action"], live_page=data["page"], session=session)

    def refused(pending: dict, data: dict, reason: str, **kwargs) -> None:
        with pytest.raises(binding.Refusal) as caught:
            consume(pending, data, **kwargs)
        assert caught.value.reason == reason, caught.value.reason

    say("/implement the plan")  # the session's own earlier prompt, from before any round
    return SimpleNamespace(runs=runs, env=env, say=say, render=render, consume=consume, refused=refused,
                           show=lambda pending, session=SESSION: show_round(runs, session, pending["chat_summary"], secret=SECRET))


# --------------------------------------------------------------------------- the word sets


def test_the_word_sets_are_exactly_the_owners() -> None:
    assert binding.APPROVE_REPLIES == APPROVE and binding.DECLINE_REPLIES == DECLINE
    assert binding.LEGACY_SIGNED_REPLIES == ("Approve", "Yes", "Continue")
    assert set(binding.LEGACY_SIGNED_REPLIES) <= set(APPROVE) and not set(APPROVE) & set(DECLINE)
    assert all(binding.REPLY_VARIANTS[word] == word for word in (*APPROVE, *DECLINE)), "a set word signs as itself"
    assert set(binding.REPLY_VARIANTS.values()) == set(APPROVE) | set(DECLINE), "a spelling never adds a word"
    for text, word in binding.REPLY_VARIANTS.items():  # a spelling never crosses from approve to decline
        assert (word in APPROVE) == (text.rstrip(".!").lower() in {w.lower() for w in APPROVE}), text
    assert binding.signed_reply_texts() == frozenset(APPROVE)
    assert not binding.signed_reply_texts() & set(DECLINE), "a decline word is never an accepted text"


def test_no_script_keeps_its_own_copy_of_the_word_sets() -> None:
    literal = re.compile(r"""['"]Approve['"]\s*,\s*['"]Yes['"]\s*,\s*['"]Continue['"]""")
    for path in sorted(SCRIPTS.glob("*.py")):
        found = literal.findall(path.read_text(encoding="utf-8"))
        assert len(found) == (1 if path.name == "approval_binding.py" else 0), path.name  # the frozen legacy tuple


def test_every_cli_round_is_sealed_with_its_summary() -> None:
    """The shown-round rule needs the sealed summary, so no script may render without `describe`."""
    for name in ("check_plan_completion.py", "completion_minor.py"):
        source = (SCRIPTS / name).read_text(encoding="utf-8")
        calls = source.count("approval_binding.render(")
        assert calls >= 1 and len(re.findall(r"approval_binding\.render\((?:.(?!approval_binding\.render\())*?describe=", source, flags=re.DOTALL)) == calls, name


def test_the_reasons_are_fixed_ids() -> None:
    for reason in ("short-reply-undisplayed", "short-reply-summary-incomplete", "declined"):
        assert reason in binding.REASONS


# --------------------------------------------------------------------------- acceptance


@pytest.mark.parametrize(("action", "word"), [(action, APPROVE[n % len(APPROVE)]) for n, action in enumerate(approval_page.ACTIONS)])
def test_an_approving_word_right_after_the_shown_round_approves_once(flow, action: str, word: str) -> None:
    pending, data = flow.render(action)
    assert pending["allow_short_reply"] is True and pending["summary_complete"] is True
    assert flow.show(pending) is True
    flow.say(word)
    accepted, session = flow.consume(pending, data)
    assert session == SESSION and accepted["pasted"] == word and accepted["nonce"] == pending["nonce"]
    assert accepted["capture"]["origin"] == "host-hook-capture" and accepted["capture"]["prompt_sha256"] == binding.digest(word)
    flow.refused(pending, data, "code-used")  # the same word never approves a second time
    again, _ = flow.render(action)
    flow.show(again)
    flow.refused(again, data, "approval-not-captured")  # nor a newer round: the reply is already spent


@pytest.mark.parametrize("word", APPROVE)
def test_every_owner_word_approves(flow, word: str) -> None:
    pending, data = flow.render("resume")
    flow.show(pending)
    flow.say(word)
    assert flow.consume(pending, data)[0]["pasted"] == word


@pytest.mark.parametrize(("typed", "word"), [
    ("yes", "Yes"), ("YES", "Yes"), ("Approve.", "Approve"), ("APPROVE", "Approve"), ("Go Ahead", "Go ahead"),
    ("GO AHEAD!", "Go ahead"), ("approve!!", "approve"), ("Continue...", "Continue"), ("agreed.", "agreed"),
])
def test_letter_case_and_trailing_full_stops_or_exclamation_marks_are_the_word(flow, typed: str, word: str) -> None:
    """v4.15.28 T002: only case and trailing punctuation are tolerated, and the set word is what is signed."""
    pending, data = flow.render()
    flow.show(pending)
    flow.say(typed)
    assert flow.consume(pending, data)[0]["pasted"] == word


@pytest.mark.parametrize("typed", ["NO", "no.", "Decline!"])
def test_a_decline_in_another_case_still_declines(flow, typed: str) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say(typed)
    flow.refused(pending, data, "declined")
    assert not binding.pending_path(flow.runs, "round").exists()


@pytest.mark.parametrize("text", ["y", "Approve?", "go on, but first fix the tests", "approve but skip v4.16.3",
                                  "what does phase 2 do", "not yet", "Approve /implement v4.16"])
def test_any_other_text_is_an_ordinary_prompt_and_leaves_the_round_answerable(flow, text: str) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say(text)
    flow.refused(pending, data, "approval-not-captured")
    flow.say("Approve")  # not the first prompt after the shown round, and it still counts
    assert flow.consume(pending, data)[0]["pasted"] == "Approve"


# --------------------------------------------------------------------------- the shown-round rule


def test_a_word_for_a_round_that_was_never_shown_is_refused(flow) -> None:
    pending, data = flow.render()
    flow.say("Approve")
    flow.refused(pending, data, "short-reply-undisplayed")
    assert binding.pending_path(flow.runs, "round").is_file(), "the round stays open"


@pytest.mark.parametrize("later", ["changed-page", "other-key"])
def test_a_render_that_replaces_the_round_closes_the_display(flow, later: str) -> None:
    """A changed summary for this record, or a round for another one, is a newer request."""
    pending, data = flow.render()
    flow.show(pending)
    if later == "changed-page":
        changed = ROUNDS["pause"][0]()
        changed["page"]["record_nonce"] = "another-record"
        again, data = flow.render(data=changed)
        assert again["nonce"] != pending["nonce"]
    else:
        flow.render("resume", key="another-round")
        again = pending
    flow.say("Approve")
    flow.refused(again, data, "short-reply-undisplayed")
    assert not binding.used_path(flow.runs, "round").exists()


def test_an_unchanged_re_render_keeps_the_display(flow) -> None:
    pending, data = flow.render()
    flow.show(pending)
    again, _ = flow.render()
    assert again["nonce"] == pending["nonce"] and "shown" in binding._question_marker(flow.runs, SECRET, SESSION)
    flow.say("Yes")  # no new display in between
    assert flow.consume(again, data)[0]["pasted"] == "Yes"


def test_an_unrelated_prompt_before_the_word_keeps_the_round_answerable(flow) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say("What does this change?")
    flow.say("Yes")
    assert flow.consume(pending, data)[0]["pasted"] == "Yes"


# Binding, not timing: another round's summary is never this round's display.
def test_the_summary_of_a_replaced_round_is_no_display_of_the_new_round(flow) -> None:
    first, _ = flow.render("add-plan-class")
    changed = ROUNDS["add-plan-class"][0]()
    changed["page"]["classes"] = ["carry-gaps"]
    second, data = flow.render(data=changed)
    assert second["nonce"] != first["nonce"] and second["chat_summary"] != first["chat_summary"]
    assert show_round(flow.runs, SESSION, first["chat_summary"], secret=SECRET) is False
    flow.say("Approve")
    flow.refused(second, data, "short-reply-undisplayed")


@pytest.mark.parametrize("wrap", ["text-first", "text-after", "code-fence", "twice", "zero-width", "request-line"])
def test_a_summary_with_other_text_that_asks_nothing_is_a_display(flow, wrap: str) -> None:
    """v4.15.28 T001: the agent may wrap the summary in plain text that asks nothing else."""
    pending, data = flow.render()
    summary = pending["chat_summary"]
    message = {
        "text-first": "Phase 0 is done. Here is the decision.\n\n" + summary,
        "text-after": summary + "\n\nNothing runs until you decide.",
        "code-fence": "```text\n" + summary + "\n```",
        "twice": summary + "\n\n" + summary,
        "zero-width": summary + "\u200b",
        "request-line": "Decision below.\n\n" + summary + "\n\n" + approval_page.WORD_REQUEST,
    }[wrap]
    assert binding.observe_shown_round(flow.runs, SECRET, SESSION, message) is True
    flow.say("Approve")
    assert flow.consume(pending, data)[0]["pasted"] == "Approve"


@pytest.mark.parametrize("wrap", ["comment", "collapsed", "altered", "empty", "second-question", "other-request",
                                  "inner-space", "asks-in-preamble", "answer-word"])
def test_a_summary_that_is_hidden_changed_or_beside_another_question_is_no_display(flow, wrap: str) -> None:
    pending, data = flow.render()
    summary = pending["chat_summary"]
    message = {
        "comment": "<!--\n" + summary + "\n-->",
        "collapsed": "<details>\n" + summary + "\n</details>",
        "altered": summary.replace("No approval is added or removed.", "Every approval is added."),
        "empty": "",
        "second-question": summary + "\n\nAlso delete the temp cache? Reply Yes.",
        "other-request": summary + "\n\n" + approval_page.WORD_REQUEST + " Yes also pushes to main.",
        "inner-space": summary.replace("No approval", "No  approval"),
        "asks-in-preamble": "Shall I also push the tag?\n\n" + summary,
        "answer-word": summary + "\n\nAnswer Yes to also delete the cache.",
    }[wrap]
    assert binding.observe_shown_round(flow.runs, SECRET, SESSION, message) is False
    assert "shown" not in binding._question_marker(flow.runs, SECRET, SESSION)
    flow.say("Approve")
    flow.refused(pending, data, "short-reply-undisplayed")


def test_a_display_seen_by_another_session_or_a_runner_does_not_count(flow, monkeypatch: pytest.MonkeyPatch) -> None:
    pending, data = flow.render()
    assert binding.observe_shown_round(flow.runs, SECRET, "another-session", pending["chat_summary"]) is False
    monkeypatch.setenv("NEXUS_RUNNER_LAUNCH", "1")
    assert binding.observe_shown_round(flow.runs, SECRET, SESSION, pending["chat_summary"]) is False
    monkeypatch.delenv("NEXUS_RUNNER_LAUNCH")
    flow.say("Approve")
    flow.refused(pending, data, "short-reply-undisplayed")


def test_a_round_without_short_replies_ignores_a_word(flow) -> None:
    """`--json`, `--page` and `--code-line` renders never enable a one-word reply."""
    pending, data = flow.render(short=False)
    assert flow.show(pending) is False
    flow.say("Approve")
    flow.refused(pending, data, "approval-not-captured")
    flow.say(pending["paste_lines"][0])  # the legacy line still records it
    assert flow.consume(pending, data)[0]["pasted"] == pending["paste_lines"][0]


def test_an_incomplete_summary_enables_no_word(flow) -> None:
    pending, data = flow.render(complete=False)
    assert pending["allow_short_reply"] is False and pending["summary_complete"] is False
    assert flow.show(pending) is False
    flow.say("Approve")
    flow.refused(pending, data, "short-reply-summary-incomplete")


# --------------------------------------------------------------------------- decline and Other


@pytest.mark.parametrize(("action", "word"), [(action, DECLINE[n % len(DECLINE)]) for n, action in enumerate(approval_page.ACTIONS)])
def test_a_decline_closes_the_round_and_grants_nothing(flow, action: str, word: str) -> None:
    pending, data = flow.render(action)
    flow.show(pending)
    flow.say(word)
    flow.refused(pending, data, "declined")
    assert not binding.pending_path(flow.runs, "round").exists(), "a declined round cannot be answered again"
    assert not binding.used_path(flow.runs, "round").exists(), "nothing is retained for a record to read"
    flow.say("Approve")
    flow.refused(pending, data, "not-rendered")


def test_a_decline_that_was_not_shown_leaves_the_round_open(flow) -> None:
    pending, data = flow.render()
    flow.say("No")
    flow.refused(pending, data, "short-reply-undisplayed")
    assert binding.pending_path(flow.runs, "round").is_file()


def test_decline_round_always_raises_and_checks_the_round_itself(flow) -> None:
    pending, _data = flow.render()
    flow.show(pending)
    flow.say("Decline")
    event = binding.capture_events(flow.runs, SESSION)[-1]
    with pytest.raises(binding.Refusal, match="session-mismatch"):
        binding.decline_round(flow.runs, "round", SECRET, pending, "another-session", event)
    with pytest.raises(binding.Refusal, match="session-mismatch"):
        binding.decline_round(flow.runs, "round", SECRET, {**pending, "nonce": "0" * 32}, SESSION, event)
    approve = dict(event, prompt=binding.digest("Approve"))
    with pytest.raises(binding.Refusal, match="approval-not-captured"):
        binding.decline_round(flow.runs, "round", SECRET, pending, SESSION, approve)
    assert binding.pending_path(flow.runs, "round").is_file()
    with pytest.raises(binding.Refusal, match="declined"):
        binding.decline_round(flow.runs, "round", SECRET, pending, SESSION, event)
    with pytest.raises(binding.Refusal):
        binding.decline_round(flow.runs, "round", SECRET, pending, SESSION, event)


def _box(pending: dict, data: dict, *, answer: str | None = None, event: str = "PreToolUse", call: str = "box-call",
         labels: tuple[str, ...] = ("Approve", "Decline", "Other"), extra: dict | None = None) -> dict:
    question = approval_page.question_data({**approval_page.render_data(
        pending, scope=data["scope"], blocker=data.get("blocker"), display=data.get("display"))})
    asked = {"question": question["question"], "header": "Approval", "options": [{"label": label} for label in labels]}
    payload = {"hook_event_name": event, "session_id": SESSION, "tool_name": "AskUserQuestion", "tool_use_id": call,
               "tool_input": {"questions": [asked], **(extra or {})}}
    if answer is not None:
        payload["tool_response"] = {"answers": {asked["question"]: answer}}
    return payload


def _record(pending: dict) -> dict:
    return {"session_id": SESSION, "nonce": pending["page"].get("record_nonce")}


@pytest.fixture
def no_owner_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    """These box cases never hold a run record, so no saved request needs its owner resolved."""
    monkeypatch.setattr(binding, "_unresolved_issued", lambda runs, secret, rows: rows)


def test_a_one_line_box_with_the_round_id_is_recognized_without_any_page_text(flow, no_owner_lookup) -> None:
    pending, data = flow.render()
    record = _record(pending)
    assert binding.observe_question_attempt(flow.runs, "round", SECRET, record, _box(pending, data)) is True
    assert binding.observe_question_attempt(flow.runs, "round", SECRET, record, _box(pending, data, labels=("Approve", "Decline"), call="two")) is True
    for labels in (("Approve",), ("Approve", "Decline", "Maybe"), ("Approve", "Approve", "Decline")):
        assert binding.observe_question_attempt(flow.runs, "round", SECRET, record, _box(pending, data, labels=labels, call="bad")) is False
    other, other_data = flow.render("resume", key="another-round")
    wrong = _box(other, other_data, call="wrong-round")
    assert binding.observe_question_attempt(flow.runs, "round", SECRET, record, wrong) is False, "another round's id"


def test_an_other_answer_grants_nothing_and_keeps_the_round_open(flow, no_owner_lookup) -> None:
    pending, data = flow.render()
    record = _record(pending)
    for answer in ("Other", "Maybe later, tell me more", ""):
        assert binding.observe_question_result(flow.runs, "round", SECRET, record,
                                               _box(pending, data, answer=answer, event="PostToolUse")) is False
    assert "issued_rounds" not in binding._question_marker(flow.runs, SECRET, SESSION)
    assert binding.pending_path(flow.runs, "round").is_file()
    flow.refused(pending, data, "approval-not-captured")


# --------------------------------------------------------------------------- clicks stay descriptive


def test_only_a_platform_in_the_reviewed_constant_shows_a_click(flow, no_owner_lookup) -> None:
    """A spoofed `--platform` never turns the box into a click; only the reviewed constant does."""
    for platform in ("codex", "cursor", "no-such-platform", None):
        data = ROUNDS["pause"][0]()
        data["platform"] = platform
        assert approval_page.question_data(data)["capture"]["reply"] == "word", platform
    data = ROUNDS["pause"][0]()
    data["platform"] = "claude"
    assert approval_page.question_data(data)["capture"]["reply"] == "click"


def _click(flow, pending: dict, data: dict, answer: str) -> None:
    record = _record(pending)
    assert binding.observe_question_attempt(flow.runs, "round", SECRET, record, _box(pending, data)) is True
    assert binding.observe_question_result(flow.runs, "round", SECRET, record,
                                           _box(pending, data, answer=answer, event="PostToolUse")) is True


def test_a_claude_code_approve_click_records_the_decision(flow, no_owner_lookup) -> None:
    """Owner decision 2026-12-08: on Claude Code the choice-box Approve records the approval."""
    data = ROUNDS["pause"][0]()
    data["platform"] = "claude"
    pending, data = flow.render(data=data)
    _click(flow, pending, data, "Approve")
    consumed, session = flow.consume(pending, data)
    assert session == SESSION and consumed["pasted"] == "Approve"
    assert consumed["capture"]["source"] == "host-question-click" and consumed["capture"]["call_id"] == "box-call"
    assert not binding.pending_path(flow.runs, "round").is_file()


def test_a_click_on_another_platform_still_needs_the_typed_word(flow, no_owner_lookup) -> None:
    for platform in ("codex", None):
        data = ROUNDS["pause"][0]()
        data["platform"] = platform
        pending, data = flow.render(data=data)
        _click(flow, pending, data, "Approve")
        flow.refused(pending, data, "approval-not-captured")  # the described click is not a captured answer
        assert binding.pending_path(flow.runs, "round").is_file()


def test_a_claude_code_decline_click_approves_nothing(flow, no_owner_lookup) -> None:
    data = ROUNDS["pause"][0]()
    data["platform"] = "claude"
    pending, data = flow.render(data=data)
    _click(flow, pending, data, "Decline")
    flow.refused(pending, data, "approval-not-captured")


def test_a_result_for_a_question_never_seen_asked_records_nothing(flow, no_owner_lookup) -> None:
    data = ROUNDS["pause"][0]()
    data["platform"] = "claude"
    pending, data = flow.render(data=data)
    answered = _box(pending, data, answer="Approve", event="PostToolUse")
    assert binding.observe_question_result(flow.runs, "round", SECRET, _record(pending), answered) is False
    flow.refused(pending, data, "approval-not-captured")


def test_a_prefilled_claude_code_question_never_approves(flow, no_owner_lookup) -> None:
    data = ROUNDS["pause"][0]()
    data["platform"] = "claude"
    pending, data = flow.render(data=data)
    record = _record(pending)
    asked = _box(pending, data)["tool_input"]["questions"][0]["question"]
    prefilled = {"answers": {asked: "Approve"}}
    assert binding.observe_question_attempt(flow.runs, "round", SECRET, record, _box(pending, data, extra=prefilled)) is False
    assert binding.observe_question_result(flow.runs, "round", SECRET, record,
                                           _box(pending, data, answer="Approve", event="PostToolUse", extra=prefilled)) is False
    flow.refused(pending, data, "approval-not-captured")


def test_a_prefilled_answer_is_never_an_asked_question(flow, no_owner_lookup) -> None:
    pending, data = flow.render()
    record = _record(pending)
    asked = _box(pending, data)["tool_input"]["questions"][0]["question"]
    for extra in ({"answers": {asked: "Approve"}}, {"answer": "Approve"}, {"response": "Approve"}):
        assert binding.observe_question_attempt(flow.runs, "round", SECRET, record, _box(pending, data, extra=extra)) is False
    inner = _box(pending, data)
    inner["tool_input"]["questions"][0]["answer"] = "Approve"
    assert binding.observe_question_attempt(flow.runs, "round", SECRET, record, inner) is False
    assert "question_attempts" not in binding._question_marker(flow.runs, SECRET, SESSION)


def test_a_replayed_click_cannot_change_the_recorded_choice(flow, no_owner_lookup) -> None:
    pending, data = flow.render()
    record = _record(pending)
    assert binding.observe_question_attempt(flow.runs, "round", SECRET, record, _box(pending, data)) is True
    first = _box(pending, data, answer="Decline", event="PostToolUse")
    assert binding.observe_question_result(flow.runs, "round", SECRET, record, first) is True
    assert binding.observe_question_result(flow.runs, "round", SECRET, record, first) is True  # the same click, seen again
    replay = _box(pending, data, answer="Approve", event="PostToolUse")
    assert binding.observe_question_result(flow.runs, "round", SECRET, record, replay) is False
    (issued,) = binding._question_marker(flow.runs, SECRET, SESSION)["issued_rounds"]
    assert issued["decision_answer"]["choice"] == "Decline"


# --------------------------------------------------------------------------- signed history


def _accepted(word: str) -> tuple[dict, dict]:
    import completion_minor as cm

    from .test_minor_amendment_page import amendment_data

    page = amendment_data()["page"]
    nonce = "ab" * 16
    context = {"origin": "host-hook-capture", "session_id": page["owner_session"], "permission_mode": None,
               "prompt_sha256": binding.digest(word), "event_id": "e" * 32, "at": 20.0}
    return page, {"at": "2026-12-03T00:00:00Z", "page_sha256": cm._amendment_digest(page), "round_nonce": nonce,
                  "code": binding.compute_code(SECRET, page, nonce), "rendered_at": 10.0, "text": word,
                  "allow_short_reply": True, "authorization_context": context}


@pytest.mark.parametrize("word", ["Yes", "Continue", "Approve", "Agreed", "go ahead"])
def test_signed_history_with_an_approving_word_still_verifies(flow, word: str) -> None:
    import completion_minor as cm

    page, accepted = _accepted(word)
    assert cm._amendment_accepted_valid(ck, page, accepted) is True


@pytest.mark.parametrize("word", [*DECLINE, "Other", "yes", "Sure"])
def test_a_history_entry_reading_a_decline_or_any_other_word_fails_verification(flow, word: str) -> None:
    import completion_minor as cm

    page, accepted = _accepted(word)
    assert cm._amendment_accepted_valid(ck, page, accepted) is False


def test_an_entry_signed_without_short_replies_accepts_no_word(flow) -> None:
    import completion_minor as cm

    page, accepted = _accepted("Approve")
    accepted["allow_short_reply"] = False
    assert cm._amendment_accepted_valid(ck, page, accepted) is False


# --------------------------------------------------------------------------- end to end


@pytest.mark.parametrize("flag", ["--json", "--page", "--code-line", None])
def test_real_cli_round_trip_through_the_turn_end_hook(tmp_path: Path, flag: str | None) -> None:
    """Render, show through the real Stop hook core, type one word, record: only the default render records."""
    from .test_approval_binding import _fixture, _hook
    from .test_check_plan_completion import PLAN_REL

    fx = _fixture(tmp_path)
    session = "cli-session"
    _hook(fx, session, f"/implement {PLAN_REL}")
    approvals = str(fx.approvals())
    render = ("record", "render", PLAN_REL, "--session", session, "--approvals", approvals)
    asked = fx.run(*render)
    assert asked.returncode == 0, asked.stdout + asked.stderr
    question = json.loads(asked.stdout)
    assert question["capture"]["reply"] == "word" and question["summary_complete"] is True

    def stop(message: str) -> None:
        env = {k: v for k, v in fx.env.items() if k != "NEXUS_RUNNER_LAUNCH"}
        done = subprocess.run([sys.executable, "-B", str(CORE), "reconcile-stop"],
                              input=json.dumps({"hook_event_name": "Stop", "session_id": session, "last_assistant_message": message}),
                              text=True, capture_output=True, env=env, cwd=fx.work, check=False, timeout=120, **HIDDEN)
        assert done.returncode == 0, done.stderr

    def records() -> list[Path]:
        return [p for p in fx.runs.glob("*.json") if not p.name.endswith((".continuation.json", ".gate.json"))]

    assert question["capture"]["fallback"] == approval_page.WORD_REQUEST
    stop(question["chat_summary"] + "\n\n" + question["capture"]["fallback"])
    marker = json.loads(binding.question_path(fx.runs, session).read_text(encoding="utf-8"))
    assert marker["shown"]["nonce"] == question["challenge"]
    if flag is not None:
        assert fx.run(*render, flag).returncode == 0  # a later render replaces the round the user read
    _hook(fx, session, "Approve")
    created = fx.run("record", "create", PLAN_REL, "--session", session, "--approvals", approvals)
    if flag is None:
        assert created.stdout.startswith("RECORDED "), created.stdout + created.stderr
        (path,) = records()
        record = json.loads(path.read_text(encoding="utf-8"))
        assert {entry["text"] for entry in record["approvals"]["classes"]} == {"Approve"}
    else:
        assert created.stdout.splitlines()[:2] == ["BLOCKED: approval-not-covered", "reason: approval-not-captured"]
        assert not records(), "no record was written"


def test_real_cli_decline_leaves_the_record_bytes_unchanged_and_the_blocker_open(tmp_path: Path) -> None:
    from .test_approval_binding import _fixture, _hook
    from .test_check_plan_completion import PLAN_REL, SESSION as OWNER

    fx = _fixture(tmp_path)
    fx.paste(OWNER, "--approvals", str(fx.approvals()))
    created = fx.run("record", "create", PLAN_REL, "--session", OWNER, "--approvals", str(fx.approvals()))
    assert created.stdout.startswith("RECORDED "), created.stdout + created.stderr
    blocked = fx.run("record", "block", PLAN_REL, "--session", OWNER, "--category", "no-progress", "--evidence", "stalled",
                     "--purpose", "Continue the build", "--why", "It stalled")
    assert blocked.returncode == 3, blocked.stdout + blocked.stderr
    asked = fx.run("record", "render", PLAN_REL, "--session", OWNER, "--action", "answer", "--blocker", "0")
    assert asked.returncode == 0, asked.stdout + asked.stderr
    question = json.loads(asked.stdout)
    assert "Closes blocker 0 only" in question["chat_summary"]
    before = fx.record_path().read_bytes()
    assert show_round(fx.runs, OWNER, question["chat_summary"]) is True
    _hook(fx, OWNER, "Decline")
    answer = ("record", "answer", PLAN_REL, "--session", OWNER, "--blocker", "0")
    declined = fx.run(*answer)
    assert declined.stdout.splitlines()[:2] == ["BLOCKED: approval-not-covered", "reason: declined"]
    assert fx.record_path().read_bytes() == before
    assert json.loads(before)["blockers"][0]["open"] is True
    _hook(fx, OWNER, "Approve")
    assert fx.run(*answer).stdout.splitlines()[1] == "reason: not-rendered"
    assert fx.record_path().read_bytes() == before


# --------------------------------------------------------------------------- review fixes (2026-12-03)


@pytest.mark.parametrize("message", [
    "", "  \n", None, "Waiting for your decision on the round above.", "Phase 1 is still running in the background.",
], ids=["empty", "blank", "no-message", "a-status-line", "hook-continued"])
def test_a_later_turn_end_that_asks_nothing_keeps_the_display(flow, message) -> None:
    """v4.15.28 T001: a hook-continued turn or a status line does not close the display."""
    pending, data = flow.render()
    assert flow.show(pending) is True
    assert binding.observe_shown_round(flow.runs, SECRET, SESSION, message) is False
    assert "shown" in binding._question_marker(flow.runs, SECRET, SESSION)
    flow.say("Yes")
    assert flow.consume(pending, data)[0]["pasted"] == "Yes"


@pytest.mark.parametrize("message", [
    "Should I also delete the temp cache? Reply Yes.", "Waiting for you: answer the decision.", "Type Yes to delete the cache.",
], ids=["another-question", "a-report-asking", "an-imperative-request"])
def test_a_later_turn_end_on_anything_else_forgets_the_display(flow, message) -> None:
    """P1-a: a turn that asked something else takes the user's next answer, at any time."""
    pending, data = flow.render()
    assert flow.show(pending) is True
    assert binding.observe_shown_round(flow.runs, SECRET, SESSION, message) is False
    assert "shown" not in binding._question_marker(flow.runs, SECRET, SESSION)
    flow.say("Yes")  # the user answers the other question
    flow.refused(pending, data, "short-reply-undisplayed")
    assert binding.pending_path(flow.runs, "round").is_file() and not binding.used_path(flow.runs, "round").exists()
    assert flow.show(pending) is True  # only showing the round again makes it answerable
    flow.say("Yes")
    assert flow.consume(pending, data)[0]["pasted"] == "Yes"


@pytest.mark.parametrize("key", ["round", "other"])
@pytest.mark.parametrize("action", ["pause", "resume"])
def test_a_render_without_short_replies_also_forgets_the_display(flow, key: str, action: str) -> None:
    """P1-b: a paste-only round, for this record or another, shown after round A must not let a word approve A."""
    pending, data = flow.render()
    flow.show(pending)
    if key == "round" and action == "pause":
        other = ROUNDS["pause"][0]()
        other["page"]["record_nonce"] = "another-record"
        flow.render(data=other, key="other-record", short=False)
    else:
        flow.render(action, key=key, short=False)
    assert "shown" not in binding._question_marker(flow.runs, SECRET, SESSION)
    flow.say("Approve")
    with pytest.raises(binding.Refusal) as caught:
        flow.consume(pending, data)
    assert caught.value.reason in ("short-reply-undisplayed", "approval-not-captured", "not-rendered")
    assert not binding.used_path(flow.runs, "round").exists()


def test_the_reviewers_two_reproductions_are_refused(flow) -> None:
    pending, data = flow.render("pause")
    flow.show(pending)
    binding.observe_shown_round(flow.runs, SECRET, SESSION, "Should I also delete the temp cache? Reply Yes.")
    flow.say("Yes")
    flow.refused(pending, data, "short-reply-undisplayed")
    flow.show(pending)
    flow.render("pause", key="other", short=False)
    flow.say("Approve")
    flow.refused(pending, data, "short-reply-undisplayed")


def test_the_delivered_message_holds_the_whole_summary_and_asks_nothing_else(flow) -> None:
    """P2-b, P2-c, v4.15.28: the whole summary after trimming, the fixed request only as its own line."""
    pending, _data = flow.render()
    summary = pending["chat_summary"]
    for message in (summary, "\n  " + summary + "  \n", summary.replace("\n", "\r\n"),
                    summary + "\n\n" + approval_page.WORD_REQUEST, summary + "\n\n" + approval_page.WORD_REQUEST + "\n",
                    summary + "\n" + approval_page.WORD_REQUEST, summary + "\u00a0",
                    summary + "\n\n" + approval_page.WORD_REQUEST + "\n\n" + summary, "Context first.\n\n" + summary,
                    "> " + summary):  # a quoted summary is still visible text
        assert binding.summary_shown(message, summary) is True, message[-60:]
    for message in (summary + " " + approval_page.WORD_REQUEST, summary + "\n\n" + approval_page.WORD_REQUEST.lower(),
                    summary.replace("Approve", "\u0410pprove"), summary[:-1], None, 7,
                    "<!-- " + summary + " -->", "<DETAILS>" + summary + "</DETAILS>", summary + "\n\nOK?"):
        assert binding.summary_shown(message, summary) is False, str(message)[-60:]


@pytest.mark.parametrize(("typed", "word"), [("Approve", "Approve"), ("  Approve \n", "Approve"), ("\tgo ahead\r\n", "go ahead")])
def test_a_word_padded_with_ascii_whitespace_is_the_word(flow, typed: str, word: str) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say(typed)
    assert flow.consume(pending, data)[0]["pasted"] == word


@pytest.mark.parametrize("typed", [
    "Approve\u200b", "\u200bApprove", "App\u200brove", "Approve\ufeff",
    "\u0410pprove", "Appr\u043eve", "Y\u0435s", "Go\nahead",
], ids=["zwsp-end", "zwsp-start", "zwsp-inside", "bom-end", "cyrillic-a", "cyrillic-o", "cyrillic-e", "newline-inside"])
def test_a_lookalike_of_a_word_never_approves(flow, typed: str) -> None:
    """P2-d: invisible characters, other-script homoglyphs and a line break never approve (v4.15.30 keeps this)."""
    pending, data = flow.render()
    flow.show(pending)
    flow.say(typed)
    with pytest.raises(binding.Refusal) as caught:
        flow.consume(pending, data)
    assert caught.value.reason in ("short-reply-undisplayed", "approval-not-captured")
    assert binding.pending_path(flow.runs, "round").is_file() and not binding.used_path(flow.runs, "round").exists()


@pytest.mark.parametrize("typed", ["Go\u00a0ahead", "\u00a0Approve", "Go  ahead", "Go\tahead", "\uff21pprove", "Approve\u2028"],
                         ids=["nbsp-inside", "nbsp-start", "double-space", "tab-inside", "fullwidth-a", "line-separator"])
def test_a_real_yes_in_unusual_spacing_or_width_now_approves_as_its_meaning(flow, typed: str) -> None:
    """v4.15.30: judged by meaning, a yes typed with odd spacing or full-width letters is a yes, signed as Approve."""
    pending, data = flow.render()
    flow.show(pending)
    flow.say(typed)
    assert flow.consume(pending, data)[0]["pasted"] == "Approve"


# --------------------------------------------------------------------------- replies judged by meaning (v4.15.30)


@pytest.mark.parametrize("typed", ["I approve", "yes, go ahead", "ok", "sounds good, proceed", "oui, vas-y", "\U0001f44d"])
def test_a_natural_approval_records_and_is_signed_as_the_canonical_word(flow, typed: str) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say(typed)
    accepted, _session = flow.consume(pending, data)
    assert accepted["pasted"] == "Approve" and "Approve" in binding.signed_reply_texts()
    assert accepted["capture"]["prompt_sha256"] == binding.digest("Approve")


@pytest.mark.parametrize("typed", ["I approve?", "approve but skip v4.16.3", "not yet", "yes, then delete main"])
def test_a_reply_that_is_not_a_plain_yes_leaves_the_round_open(flow, typed: str) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say(typed)
    flow.refused(pending, data, "approval-not-captured")
    assert binding.pending_path(flow.runs, "round").is_file()


@pytest.mark.parametrize("typed", ["no thanks", "I do not approve", "pas d'accord"])
def test_a_natural_decline_declines(flow, typed: str) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say(typed)
    flow.refused(pending, data, "declined")
    assert not binding.pending_path(flow.runs, "round").exists()


def test_a_judged_row_keeps_its_audit_digests_and_a_valid_seal(flow) -> None:
    pending, _data = flow.render()
    flow.show(pending)
    flow.say("I approve")
    path = flow.runs / "prompts" / (binding.hashlib.sha256(SESSION.encode()).hexdigest() + ".jsonl")
    row = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()][-1]
    assert row["verdict"] == "Approve" and row["prompt"] == binding.digest("Approve")
    assert row["original_prompt"] == binding.digest("I approve") and "I approve" not in json.dumps(row)
    assert binding.judged_reply_sealed(row, SECRET) is True
    forged = dict(row, verdict="Decline")
    assert binding.judged_reply_sealed(forged, SECRET) is False


def test_a_set_word_is_stored_exactly_as_before(flow) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say("Yes")
    assert flow.consume(pending, data)[0]["pasted"] == "Yes"


def test_the_2026_12_14_reply_records(flow) -> None:
    """The owner's refused reply: "I approve" to a shown round now records once."""
    pending, data = flow.render("create") if "create" in ROUNDS else flow.render()
    flow.show(pending)
    flow.say("I approve")
    assert flow.consume(pending, data)[0]["pasted"] == "Approve"
    flow.refused(pending, data, "code-used")


def test_a_capture_without_the_exact_text_digest_is_no_word(flow) -> None:
    """A row written by an older capture hook carries no exact digest and cannot answer a summary round."""
    pending, data = flow.render()
    flow.show(pending)
    flow.say("Approve")
    path = flow.runs / "prompts" / (binding.hashlib.sha256(SESSION.encode()).hexdigest() + ".jsonl")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["trimmed"] == binding.exact_digest("Approve")
    del rows[-1]["trimmed"]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    flow.refused(pending, data, "short-reply-undisplayed")


def test_the_waiting_report_never_asks_for_the_legacy_line() -> None:
    import run_plan

    for name in ("run_plan.py", "completion_gate.py", "hook_continuation.py", "approval_page.py"):
        source = (SCRIPTS / name).read_text(encoding="utf-8").lower()
        assert "exact line as your complete message" not in source and "send this exact line" not in source, name
    report = (REPO / "catalog/skills/workflow/implement-phase/scripts/status_report.py").read_text(encoding="utf-8")
    assert "Answer in the choice box." in report
    assert callable(run_plan.project_owner_rounds)


def test_a_turn_that_ends_on_the_shown_round_needs_no_further_report(tmp_path: Path) -> None:
    """The summary is the whole waiting report: a forced second message would end the display."""
    from .test_approval_binding import _fixture, _hook
    from .test_check_plan_completion import PLAN_REL

    fx = _fixture(tmp_path)
    session = "cli-session"
    _hook(fx, session, f"/implement {PLAN_REL}")
    asked = fx.run("record", "render", PLAN_REL, "--session", session, "--approvals", str(fx.approvals()))
    assert asked.returncode == 0, asked.stdout + asked.stderr
    question = json.loads(asked.stdout)
    env = {k: v for k, v in fx.env.items() if k != "NEXUS_RUNNER_LAUNCH"}

    def stop(message: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-B", str(CORE), "reconcile-stop"],
                              input=json.dumps({"hook_event_name": "Stop", "session_id": session, "last_assistant_message": message}),
                              text=True, capture_output=True, env=env, cwd=fx.work, check=False, timeout=120, **HIDDEN)

    shown = stop(question["chat_summary"] + "\n\n" + question["capture"]["fallback"])
    assert shown.returncode == 0 and shown.stdout.strip() == "", shown.stdout + shown.stderr
    marker = json.loads(binding.question_path(fx.runs, session).read_text(encoding="utf-8"))
    assert marker["shown"]["nonce"] == question["challenge"]
    quiet = stop("Here is something else entirely.")  # asks nothing: the display stays (v4.15.28)
    assert quiet.stdout.strip() == "", "a forced report would ask again and end the display: " + quiet.stdout
    marker = json.loads(binding.question_path(fx.runs, session).read_text(encoding="utf-8"))
    assert marker["shown"]["nonce"] == question["challenge"]
    stop("Should I also delete the cache?")
    marker = json.loads(binding.question_path(fx.runs, session).read_text(encoding="utf-8"))
    assert "shown" not in marker
    _hook(fx, session, "Approve")
    created = fx.run("record", "create", PLAN_REL, "--session", session, "--approvals", str(fx.approvals()))
    assert created.stdout.splitlines()[:2] == ["BLOCKED: approval-not-covered", "reason: short-reply-undisplayed"]


# --------------------------------------------------------------------------- review fixes, second pass (2026-12-03)


@pytest.mark.parametrize("failure", ["lock-timeout", "unreadable-round", "hook-swallows"])
def test_a_turn_end_whose_observation_fails_still_closes_the_window(flow, monkeypatch: pytest.MonkeyPatch, failure: str) -> None:
    """P2-2: the turn-end time is sealed before anything can fail, so an old display never survives an error."""
    from contextlib import contextmanager

    import completion_gate

    pending, data = flow.render()
    assert flow.show(pending) is True

    @contextmanager
    def busy(runs, session):
        raise binding.Refusal("pending-unreadable")  # what a marker lock that times out raises
        yield

    def unreadable(path, secret):
        raise binding.Refusal("pending-unreadable")

    other = "Should I also delete the temp cache? Reply Yes."
    with monkeypatch.context() as patched:
        if failure == "unreadable-round":
            patched.setattr(binding, "_read_pending", unreadable)
        else:
            patched.setattr(binding, "_question_mutation", busy)
        if failure == "hook-swallows":
            assert completion_gate._observe_shown_round({"last_assistant_message": other}, SESSION) is None
        else:
            with pytest.raises(binding.Refusal):
                binding.observe_shown_round(flow.runs, SECRET, SESSION, other)
    marker = binding._question_marker(flow.runs, SECRET, SESSION)
    assert "shown" in marker, "the failed observation could not clear the display"
    assert binding.last_turn_end(flow.runs, SECRET, SESSION) > marker["shown"]["at"]
    flow.say("Yes")
    flow.refused(pending, data, "short-reply-undisplayed")
    assert binding.pending_path(flow.runs, "round").is_file()
    assert flow.show(pending) is True  # a later good display makes it answerable again
    flow.say("Yes")
    assert flow.consume(pending, data)[0]["pasted"] == "Yes"


# Binding, not timing: a turn-end record that cannot be trusted can only close a display.
@pytest.mark.parametrize("damage", ["missing", "altered-time", "not-json", "other-session"])
def test_a_missing_or_damaged_turn_end_record_closes_the_window(flow, damage: str) -> None:
    pending, data = flow.render()
    flow.show(pending)
    path = binding.turn_end_path(flow.runs, SESSION)
    value = json.loads(path.read_text(encoding="utf-8"))
    assert set(value) == {"session", "at", "mac"} and value["at"] == binding._question_marker(flow.runs, SECRET, SESSION)["shown"]["at"]
    if damage == "missing":
        path.unlink()
    elif damage == "altered-time":
        path.write_text(json.dumps({**value, "at": 0.0}), encoding="utf-8")  # an attempt to backdate the turn end
    elif damage == "not-json":
        path.write_text("{", encoding="utf-8")
    else:
        path.write_text(json.dumps({**value, "session": "another-session"}), encoding="utf-8")
    flow.say("Approve")
    flow.refused(pending, data, "short-reply-undisplayed")


def test_the_report_is_skipped_only_for_this_records_one_pending_round(monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-1: a round shown for another record, or a record that waits on more, still owes its full report."""
    import completion_gate

    record = Path("runs") / "this-record.json"
    mine = {"kind": "decision", "native_round": {"key": "this-record", "nonce": "a" * 32, "action": "pause"}}
    action = {"kind": "action", "native_round": {"key": "this-record", "nonce": "a" * 32, "action": "pause"}}
    older = {"kind": "decision", "native_round": {"key": "this-record", "nonce": "b" * 32, "action": "resume"}}
    question = {"kind": "question", "title": "Which branch?"}
    internal = {"kind": "action", "native_reconciliation": {"reason": "controller work"}}

    def skipped(shown, requests) -> bool:
        monkeypatch.setattr(completion_gate, "_ROUND_SHOWN", shown)
        return completion_gate._summary_is_the_report({"requests": requests}, record)

    assert skipped(("this-record", "a" * 32), [mine]) is True
    assert skipped(("this-record", "a" * 32), [mine, action, internal]) is True
    assert skipped(("another-record", "a" * 32), [mine]) is False, "the shown round belongs to another record"
    assert skipped(("this-record", "c" * 32), [mine]) is False, "the shown round is not the pending one"
    assert skipped(("this-record", "a" * 32), [mine, older]) is False, "a second decision is pending"
    assert skipped(("this-record", "a" * 32), [mine, question]) is False, "a source question is pending"
    assert skipped(("this-record", "a" * 32), []) is False
    assert skipped(None, [mine]) is False


def test_a_round_shown_for_another_record_still_gets_the_full_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-1 end to end: the session's active round is for another record, so this plan's stop is corrected."""
    from .test_approval_binding import _fixture, _hook
    from .test_check_plan_completion import PLAN_REL

    fx = _fixture(tmp_path)
    session = "cli-session"
    _hook(fx, session, f"/implement {PLAN_REL}")
    asked = fx.run("record", "render", PLAN_REL, "--session", session, "--approvals", str(fx.approvals()))
    assert asked.returncode == 0, asked.stdout + asked.stderr
    question = json.loads(asked.stdout)
    secret = (fx.runs / ".secret").read_bytes()
    data = ROUNDS["pause"][0]()
    monkeypatch.setenv("NEXUS_HUB_RUNS_DIR", str(fx.runs))  # the in-process render below uses the fixture's runs folder
    monkeypatch.delenv("NEXUS_RUNNER_LAUNCH", raising=False)
    env = {k: v for k, v in fx.env.items() if k != "NEXUS_RUNNER_LAUNCH"}

    def stop(message: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-B", str(CORE), "reconcile-stop"],
                              input=json.dumps({"hook_event_name": "Stop", "session_id": session, "last_assistant_message": message}),
                              text=True, capture_output=True, env=env, cwd=fx.work, check=False, timeout=120, **HIDDEN)

    # This plan's own round, shown: its summary is the whole report.
    own = stop(question["chat_summary"])
    assert own.returncode == 0 and own.stdout.strip() == "", own.stdout + own.stderr
    # Now the session's active short round is for another record. Its summary ends the turn.
    other = binding.render(fx.runs, "another-record", secret, action=data["action"], scope=data["scope"], page=data["page"],
                           session=session, allow_short_reply=True,
                           describe=lambda round_: approval_page.summary_block(approval_page.render_data(
                               round_, scope=data["scope"], blocker=None, display=None)))
    foreign = stop(other["chat_summary"])
    marker = json.loads(binding.question_path(fx.runs, session).read_text(encoding="utf-8"))
    assert marker["shown"]["key"] == "another-record"
    assert foreign.stdout.strip() != "", "a round shown for another record must not stand in for this plan's report"
    assert "Waiting for you" in foreign.stdout or "Pre-create native context" in foreign.stdout, foreign.stdout


# --------------------------------------------------------------------------- v4.15.28: one reply approves a shown round


def test_the_2026_12_11_loop_is_approved_by_the_first_reply(flow) -> None:
    """T006 replay: text before the summary, then a hook-continued turn, then `approve`."""
    pending, data = flow.render("resume")
    summary = pending["chat_summary"]
    assert binding.observe_shown_round(flow.runs, SECRET, SESSION, "Here is the decision this run needs.\n\n" + summary) is True
    binding.observe_shown_round(flow.runs, SECRET, SESSION, "Waiting for your decision.")  # the Stop hook continued the turn
    binding.observe_shown_round(flow.runs, SECRET, SESSION, None)  # and ended once more with no text
    flow.say("approve")
    assert flow.consume(pending, data)[0]["pasted"] == "approve"
    flow.say("approve")
    flow.refused(pending, data, "code-used")  # a second use of the round is refused


def _stamp_last_reply(flow, at: float) -> None:
    """Give the newest captured prompt the time `at`, as if the user had typed it then."""
    path = flow.runs / "prompts" / (binding.hashlib.sha256(SESSION.encode()).hexdigest() + ".jsonl")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    rows[-1]["at"] = at
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def test_an_approval_two_hours_after_the_display_approves(flow) -> None:
    """DoD 9: unrelated prompts and turns that ask nothing come between; no time limit applies."""
    pending, data = flow.render()
    flow.show(pending)
    shown_at = binding._question_marker(flow.runs, SECRET, SESSION)["shown"]["at"]
    for prompt in ("What changed in phase one?", "Run the unit tests", "Summarize the result"):
        flow.say(prompt)
        assert binding.observe_shown_round(flow.runs, SECRET, SESSION, "Done. The tests pass.") is False
    flow.say("go ahead")
    _stamp_last_reply(flow, shown_at + 2 * 60 * 60)
    assert flow.consume(pending, data)[0]["pasted"] == "go ahead"


def test_an_open_round_keeps_its_prompt_log_past_the_retention_prune(flow) -> None:
    """DoD 9: a shown round outlives the 72-hour prompt-log prune; idle logs without one still go."""
    flow.say("Plan the next release")
    pending, data = flow.render()
    flow.show(pending)
    logs = flow.runs / "prompts"
    own = logs / (binding.hashlib.sha256(SESSION.encode()).hexdigest() + ".jsonl")
    idle = logs / (binding.hashlib.sha256(b"idle-session").hexdigest() + ".jsonl")
    idle.write_text("{}\n", encoding="utf-8")
    old = binding.time.time() - 73 * 60 * 60
    for path in (own, idle):
        os.utime(path, (old, old))
    flow.say("What is left to do?", session="another-session")  # any prompt prunes
    assert own.exists() and not idle.exists()
    flow.say("Approve")
    assert flow.consume(pending, data)[0]["pasted"] == "Approve"


def test_a_message_after_the_approval_is_a_second_thought_and_the_user_can_approve_again(flow) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say("Yes")
    flow.say("wait, hold on")
    flow.refused(pending, data, "approval-not-captured")
    flow.say("Yes")
    assert flow.consume(pending, data)[0]["pasted"] == "Yes"


def test_a_decline_ends_the_shown_round_whatever_is_typed_after_it(flow) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say("No")
    flow.say("Approve")
    flow.refused(pending, data, "declined")
    assert not binding.pending_path(flow.runs, "round").exists()
    assert not binding.used_path(flow.runs, "round").exists()


def _notice(output: str) -> str:
    return json.loads(output)["systemMessage"] if output.strip() else ""


def test_a_turn_that_asked_something_else_closes_the_round_and_the_reply_names_it(flow) -> None:
    flow.env["CLAUDECODE"] = "1"
    pending, data = flow.render()
    flow.show(pending)
    assert _notice(flow.say("What does this change?")) == ""
    assert binding.observe_shown_round(flow.runs, SECRET, SESSION, "Which branch should I use?") is False
    message = _notice(flow.say("yes"))
    assert f"did not approve the pause round for {data['scope']}, which is still waiting" in message, message
    flow.refused(pending, data, "short-reply-undisplayed")
    assert binding.pending_path(flow.runs, "round").is_file()
    assert flow.show(pending) is True
    assert _notice(flow.say("yes")) == "", "an answerable round needs no notice"
    assert flow.consume(pending, data)[0]["pasted"] == "Yes"


def test_a_reply_to_a_replaced_round_approves_nothing_and_names_the_newer_request(flow) -> None:
    flow.env["CLAUDECODE"] = "1"
    first, _ = flow.render("pause")
    flow.show(first)
    newer, data = flow.render("resume", key="another-round")
    message = _notice(flow.say("yes"))
    assert f"did not approve the resume round for {data['scope']}, which is still waiting" in message, message
    flow.refused(newer, data, "short-reply-undisplayed", key="another-round")
    assert not binding.used_path(flow.runs, "round").exists()


def test_a_reply_in_another_session_approves_nothing(flow) -> None:
    pending, data = flow.render()
    flow.show(pending)
    flow.say("yes", session="another-session")
    flow.refused(pending, data, "approval-not-captured")
    flow.refused(pending, data, "session-mismatch", session="another-session")
    assert binding.pending_path(flow.runs, "round").is_file()


@pytest.mark.parametrize("field", ["at", "summary_sha256", "nonce"])
def test_a_tampered_display_marker_approves_nothing(flow, field: str) -> None:
    pending, data = flow.render()
    flow.show(pending)
    path = binding.question_path(flow.runs, SESSION)
    marker = json.loads(path.read_text(encoding="utf-8"))
    marker["shown"][field] = {"at": marker["shown"]["at"] + 1, "summary_sha256": "0" * 64, "nonce": "0" * 32}[field]
    path.write_text(json.dumps(marker), encoding="utf-8")  # changed without the seal
    flow.say("yes")
    flow.refused(pending, data, "short-reply-undisplayed")
    assert binding.pending_path(flow.runs, "round").is_file()


@pytest.mark.parametrize("order", ["round-then-command", "command-then-round", "two-commands-after-the-round"])
def test_one_reply_never_approves_both_a_round_and_a_git_command(flow, tmp_path: Path, order: str) -> None:
    """The newest request takes the reply; a reply that answers a command never reaches a round."""
    import git_guard_grant

    flow.env["CLAUDECODE"] = "1"
    folder = str(tmp_path)

    def blocked(command: str, at: float) -> bool:
        return git_guard_grant.guard(flow.runs, SECRET, SESSION, command, cwd=folder, now=at) is False

    if order == "command-then-round":
        assert blocked("git clean -fdX", binding._clock() - 60)
    pending, data = flow.render()
    flow.show(pending)
    if order != "command-then-round":
        assert blocked("git clean -fdX", binding._clock() + 1)
    if order == "two-commands-after-the-round":
        assert blocked("git stash drop", binding._clock() + 2)
    message = _notice(flow.say("yes"))
    if order == "command-then-round":
        assert "goes to the round" in message, message
        assert flow.consume(pending, data)[0]["pasted"] == "Yes"
        assert blocked("git clean -fdX", binding._clock()), "the command was never approved"
        return
    expected = "approved this exact git command" if order == "round-then-command" else "2 blocked git commands are waiting"
    assert expected in message and "round for" not in message, message
    flow.refused(pending, data, "code-used")
    assert binding.pending_path(flow.runs, "round").is_file()
    assert blocked("git clean -fdX", binding._clock()) is (order != "round-then-command")


def test_a_decline_of_a_newer_git_command_does_not_decline_an_older_round(flow, tmp_path: Path) -> None:
    import git_guard_grant

    flow.env["CLAUDECODE"] = "1"
    pending, data = flow.render()
    flow.show(pending)
    assert git_guard_grant.guard(flow.runs, SECRET, SESSION, "git clean -fdX", cwd=str(tmp_path),
                                 now=binding._clock() + 1) is False
    assert "Declined" in _notice(flow.say("no"))
    flow.say("yes")
    assert flow.consume(pending, data)[0]["pasted"] == "Yes"


def test_a_reply_typed_before_the_round_was_rendered_is_refused(flow) -> None:
    flow.say("Approve")
    pending, data = flow.render()
    flow.show(pending)
    with pytest.raises(binding.Refusal) as caught:
        flow.consume(pending, data)
    assert caught.value.reason in ("approval-not-captured", "short-reply-undisplayed")


def test_a_reply_to_a_superseded_round_never_approves_the_new_one(flow) -> None:
    first, _ = flow.render("add-plan-class")
    flow.show(first)
    changed = ROUNDS["add-plan-class"][0]()
    changed["page"]["classes"] = ["carry-gaps"]
    second, data = flow.render(data=changed)
    assert second["nonce"] != first["nonce"]
    flow.say("Approve")
    flow.refused(second, data, "short-reply-undisplayed")


def test_a_failed_observation_is_never_reopened_by_a_later_quiet_turn(flow, monkeypatch: pytest.MonkeyPatch) -> None:
    """The quiet-turn rewind only applies when no turn since the display closed the window."""
    from contextlib import contextmanager

    pending, data = flow.render()
    assert flow.show(pending) is True

    @contextmanager
    def busy(runs, session):
        raise binding.Refusal("pending-unreadable")
        yield

    with monkeypatch.context() as patched:
        patched.setattr(binding, "_question_mutation", busy)
        with pytest.raises(binding.Refusal):
            binding.observe_shown_round(flow.runs, SECRET, SESSION, "Should I also delete the cache?")
    binding.observe_shown_round(flow.runs, SECRET, SESSION, "Still waiting.")
    flow.say("Yes")
    flow.refused(pending, data, "short-reply-undisplayed")


def test_turn_ends_are_sealed_strictly_after_each_other_on_a_coarse_clock(flow, monkeypatch: pytest.MonkeyPatch) -> None:
    pending, _data = flow.render()
    monkeypatch.setattr(binding, "_clock", lambda: 1_900_000_000.0)
    flow.show(pending)
    first = binding.last_turn_end(flow.runs, SECRET, SESSION)
    binding.observe_shown_round(flow.runs, SECRET, SESSION, "Should I also delete the cache?")
    assert binding.last_turn_end(flow.runs, SECRET, SESSION) > first


# --------------------------------------------------------------------------- the 2026-12-14 display trap (v4.15.30)


_MID_SENTENCE_WRAPS = {
    "reply-noun": "Nothing was recorded yet. The same round is still open, so your one-word reply applies to it.\n\n{summary}",
    "type-in-step": "{summary}\n\n## Action needed\n\n1. In this Claude Code chat, type exactly this one word as your next message.",
    "listed-words": "The check treats the words reply, type, answer, respond, say or confirm as requests.\n\n{summary}",
}


@pytest.mark.parametrize("wrap", sorted(_MID_SENTENCE_WRAPS))
def test_request_words_inside_a_sentence_do_not_hide_the_display(flow, wrap: str) -> None:
    """v4.15.30: text around a summary that only mentions these words still shows the round."""
    pending, data = flow.render()
    message = _MID_SENTENCE_WRAPS[wrap].replace("{summary}", pending["chat_summary"])
    assert binding.observe_shown_round(flow.runs, SECRET, SESSION, message) is True
    flow.say("Approve")
    assert flow.consume(pending, data)[0]["pasted"] == "Approve"


@pytest.mark.parametrize("text", ["Reply Yes to also push.", "Please confirm the release.", "- Type Yes to delete it.",
                                  "Waiting for you: answer the decision.", "Shall I push?", "2. Answer the question"])
def test_an_imperative_request_or_a_question_still_asks(text: str) -> None:
    assert binding.asks_question(text) is True


@pytest.mark.parametrize("text", ["any approving reply works", "the message type is plain text",
                                  "1. In this chat, type the word", "I will confirm once the checks pass."])
def test_a_request_word_inside_a_sentence_asks_nothing(text: str) -> None:
    assert binding.asks_question(text) is False
