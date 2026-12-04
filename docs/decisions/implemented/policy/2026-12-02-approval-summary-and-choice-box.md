# Decision: Approval rounds are a chat summary, a choice box, then a click or one word

Status: implemented - v4.15.22 renders every `/implement` approval round as a summary and a one-line box, and binds a typed word to the round the user was just shown

## Problem

An approval round printed a long page that ended with "Paste this line as your whole message" and a code-bearing sentence. Agents also copied the whole page into the question box, because the binder counted a box as reviewed only when the page text was embedded in it. Two weaknesses sat behind the one-word reply that already existed:

- A later render silently replaced the round the user had read, and the user's word then answered the replacement.
- A whole-message "Yes" or "Continue" sent for any reason approved whatever round was open.

## Decision

The maintainer decided the rules on 2026-12-02.

- **Summary, then box.** The agent prints the round's summary at the start of a normal chat message, then opens a host choice box with Approve, Decline and Other. The page keeps every detail in one collapsed block and shows no line to copy and no approval code. The box holds one line with a round id, never the page.
- **The owner's word sets.** These exact words approve: Approve, approve, Approved, approved, Continue, continue, Yes, Go ahead, go ahead, Go, go, Agreed, agreed. These refuse: Decline, decline, No, no. Other grants nothing and keeps the round open.
- **Shown-round rule.** A word counts only as the user's first message after the agent showed that exact round. The turn-end hook must have observed a delivered message that is the round's summary and nothing else (at most the fixed request sentence after it). No later turn may have ended on another message, nothing may have been rendered in the session since, and no other prompt may have come in between.
- **A decline cannot grant.** A decline word goes through its own path, which consumes the round, writes nothing to the run record and always refuses.
- **Click only under a three-part bar.** A click approves only on a platform with a vendor statement that the model cannot supply the answer, a receipt channel separate from prompts and same-account files, and a recorded negative test. No platform passes today ([`docs/policy/approval-click-capture.md`](../../../policy/approval-click-capture.md)). Changing a platform to verifiable needs its own maintainer decision.
- **Authority is never shortened.** The summary states every authority item in full. When that does not fit the word rule, the summary is still complete in content but the round accepts no one-word reply.

## Alternatives considered

- **A click always approves.** Rejected: on Claude Code the question tool input accepts an `answers` field and a hook can answer with no prompt, and on Codex the answer arrives as text inside an ordinary prompt. An agent could approve its own request.
- **One word only, with no box.** Rejected by the maintainer: the box makes the choices visible and gives Decline and Other a place, even where the click is not proof.
- **Keep the pasted lines.** Rejected: a long code-bearing line is hard to copy correctly and reads as a ritual. The lines stay accepted for compatibility and are printed only by `--code-line`.
- **Accept only the word Approve.** Rejected by the maintainer: people answer with Yes, Go ahead or Agreed, and refusing those reads as a tool fault.
- **Relax the shown-round rule on hosts whose turn-end hook does not deliver the final message.** Rejected by the maintainer on 2026-12-03: it would bring back the weakness the rule removes. Those hosts refuse a word, the legacy line stays accepted there, and a display observer per host is a recorded known gap.

## Consequences

- Yes and Continue still approve, but only as the first message right after the shown round. A word sent for another reason, after another prompt, or after a later render is refused with `short-reply-undisplayed`.
- A typed word needs a host whose turn-end hook delivers the final assistant message (documented for Claude Code and Codex). On other hosts the round stays pending.
- History signed before this change with Approve, Yes or Continue still verifies. An entry reading a decline word never verifies.
- A round sealed by an older helper has no summary. It keeps the rule it was sealed under until the next render replaces it (maintainer decision, 2026-12-03); no old round is refused.
- The same-account boundary (known gap DF-19) is unchanged: capture does not prove origin against a process running as the user's own account.
- Tests: `tests/validators/test_approval_page.py` (one case per action), `tests/validators/test_approval_reply_binding.py` (acceptance and each reviewed attack) and `tests/validators/test_approval_click_capture.py` (the verdict table and the reviewed constant agree).
