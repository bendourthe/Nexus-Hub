# Decision: A Claude Code choice-box Approve records the approval

Status: implemented - in v4.15.26, amends the 2026-12-03 click-capture verdict for Claude Code from `not-verifiable` to `accepted-risk`; every other platform keeps the typed word

## Problem

Since v4.15.22 an approval round is shown as a summary followed by a choice box, but a click in the box was recorded only as a description: the decision needed one approving word typed as the next message. Claude Code's `AskUserQuestion` box does not meet the three-part evidence bar in `docs/policy/approval-click-capture.md`, because a hook can answer the question without a prompt and hooks live in settings files the same account can write.

On 2026-12-08 the owner clicked Approve in a Claude Code choice box during another project's whole-minor round. Nothing was recorded, and the agent then looped at the turn end until Claude Code's 9-block cap. The loop itself is fixed separately in v4.15.26; this record covers the click.

## Decision

- **A Claude Code Approve click records the decision.** `CLICK_RECEIPTS` in `scripts/approval_binding.py` holds one row, `claude: ("AskUserQuestion", "post-tool-result-answers")`. The owner decided this on 2026-12-08 ("Let the click count").
- **It counts only on the exact sealed round.** `consume` accepts the click when no typed word matched, and only when:
    - the answer was recorded from the host's `AskUserQuestion` tool result and sealed into this session's question marker for this round's key and nonce;
    - the round's platform is `claude`;
    - the round allows a one-word reply and its summary was complete.
- **Every other check stays.** The page and nonce checks, the session binding and the "session existed before the round" check all still apply.
- **Refusals stay.** A question input that already carries an answer is refused before any answer is recorded. A Decline or an "Other" answer records nothing. The typed word still works.
- **The record names the click.** The consumed round stores `capture.source = "host-question-click"` with the tool call and response digest, so a click is never mistaken for a typed reply.
- **The verdict says what it is.** The policy table marks Claude Code `accepted-risk`, a new verdict that is not evidence. `test_approval_click_capture.py` requires such a row to link this record.

## Alternatives considered

- **Keep the typed word only.** Rejected by the owner: it leaves the choice box looking like it works when it does not, and it was the trigger for the 2026-12-08 loop.
- **Let a click count on every platform.** Rejected: Codex delivers the answer as ordinary prompt text, and the other platforms were not assessed for this decision. The owner scoped the change to Claude Code.
- **Mark Claude Code `verifiable`.** Rejected: the evidence bar is not met, and recording it as met would misstate the risk.

## Consequences

- The accepted risk: a hook or the agent could fabricate a Claude Code question result for a sealed round. The round still has to be one this session rendered, so a fabricated click can approve only what the owner was already shown.
- Reverting is one constant row: remove it from `CLICK_RECEIPTS` and set the policy row and the `click_capture` field back to `not-verifiable`; the validator keeps the three in step.
