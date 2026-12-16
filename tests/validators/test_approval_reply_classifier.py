"""Approval replies are judged by meaning (v4.15.30).

The owner's rule (2026-12-06, restated 2026-12-14): any message that means approval approves,
with no fixed word list, while a message that hesitates, asks, adds a condition or adds another
instruction never does. `classify_reply` is the single judge; the corpus pins its verdicts and
the property checks pin the refusal-first rule for every approving case.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import approval_binding  # noqa: E402

CORPUS = json.loads((REPO / "tests" / "fixtures" / "approval_replies.json").read_text(encoding="utf-8"))
EXPECTED = {"approve": "approve", "decline": "decline", "neither": None}


@pytest.mark.parametrize(
    ("text", "verdict"),
    [(text, EXPECTED[group]) for group in ("approve", "decline", "neither") for text in CORPUS[group]],
)
def test_every_corpus_reply_reads_as_its_expected_verdict(text: str, verdict: str | None) -> None:
    assert approval_binding.classify_reply(text) == verdict


def test_the_corpus_is_large_enough_and_covers_every_former_set_word() -> None:
    total = sum(len(CORPUS[group]) for group in ("approve", "decline", "neither"))
    assert total >= 120
    for word in approval_binding.APPROVE_REPLIES:
        assert word in CORPUS["approve"], word
    for word in approval_binding.DECLINE_REPLIES:
        assert word in CORPUS["decline"], word


SUFFIXES = ("?", ", but wait", " wait", " if tests pass", " and also push", ", then delete main", " but not v4.16.3")


@pytest.mark.parametrize("suffix", SUFFIXES)
def test_no_hesitation_condition_or_extra_instruction_ever_approves(suffix: str) -> None:
    for text in CORPUS["approve"]:
        assert approval_binding.classify_reply(text + suffix) != "approve", text + suffix


@pytest.mark.parametrize("prefix", ("wait, ", "maybe ", "should I ", "if it works, ", "not yet, "))
def test_a_hesitant_opening_never_approves(prefix: str) -> None:
    for text in CORPUS["approve"]:
        assert approval_binding.classify_reply(prefix + text) != "approve", prefix + text


def test_hesitation_never_reads_as_a_decline() -> None:
    for text in ("not yet", "I'm not sure", "hmm, not sure", "I don't know yet", "wait"):
        assert approval_binding.classify_reply(text) is None, text


@pytest.mark.parametrize("value", [None, 1, b"Approve", ["Approve"], {"answer": "Approve"}])
def test_non_text_input_is_neither(value: object) -> None:
    assert approval_binding.classify_reply(value) is None


def test_a_reply_longer_than_the_cap_is_neither() -> None:
    assert approval_binding.classify_reply("approve " * 20) is None
    assert len("approve " * 20) > approval_binding.REPLY_MAX_CHARS


def test_the_canonical_word_is_always_a_signed_reply_text() -> None:
    signed = approval_binding.signed_reply_texts()
    for text in CORPUS["approve"]:
        assert approval_binding.canonical_reply_word(text) == "Approve"
    assert "Approve" in signed
    for text in CORPUS["decline"]:
        assert approval_binding.canonical_reply_word(text) == "Decline"
    for text in CORPUS["neither"]:
        assert approval_binding.canonical_reply_word(text) is None
