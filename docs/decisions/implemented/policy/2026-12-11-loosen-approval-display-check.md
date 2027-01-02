# Decision: One approving reply approves a shown round, with a looser display check

Status: implemented - in v4.15.28, amends the v4.15.22 display rule (a one-word reply counted only when the delivered message was exactly the round's summary)

Changed later: the 30-minute window and the next-message rule on Claude Code are replaced by [the 2026-12-31 decision](2026-12-31-approvals-without-time-limits.md). The Codex transcript path still needs the first message after the round.

## Problem

On 2026-12-11 a MileStone `/implement` run looped. The owner typed `approve`, the checker refused it with `short-reply-undisplayed`, the agent opened a new round, and the turn-end hook then failed with "a fulfilled request id cannot be reused for a new request".

Two rules caused the refusal:

- `summary_first` in `scripts/approval_binding.py` recorded a display only when the turn's last message equaled the sealed summary, optionally followed by the fixed request line. Any text before the summary refused every reply.
- Any later turn end closed the window. A Stop hook that continued the turn, or a turn that ended once more with a status line, therefore removed the display before the owner could answer.

The display marker still does real work. It keeps a "yes" meant for another question from approving a round. It also bounds how long a round stays answerable, because `consume` has no expiry.

## Decision

- **The summary must be shown whole, and nothing else may be asked.** A turn-end message is a display when it contains the sealed summary unchanged and, outside every copy of it, asks nothing: no question mark and no request word (reply, type, answer, respond, say, confirm). The fixed request line counts only as a line of its own.
- **Hidden text is no display.** A message with an HTML comment or a `<details>` block never counts, because the summary may not have been seen.
- **Only a question closes the window.** A later turn end that asks something removes the display. A later turn that asks nothing keeps it. A turn whose observation failed still closes it, because the sealed turn-end time is written first and is only rewound when no turn since the display closed the window.
- **A shown round expires 30 minutes after its display** (`SHOWN_WINDOW_SECONDS`), on the capture and Codex transcript paths.
- **Turn ends are strictly ordered.** A coarse clock can repeat a reading, so each turn end is sealed strictly after the previous one. This also fixes the lock-timeout test that compared two equal timestamps.
- **Letter case and trailing punctuation are tolerated, and nothing else.** `REPLY_VARIANTS` holds each set word in its usual cases with optional trailing full stops or exclamation marks. No new word counts, inner spacing must stay exact, and the set word is what is signed.
- **A carried fulfilled native request is dropped.** A native request id already carries its round nonce, and re-rendering an unchanged round keeps that nonce. `run_plan.drop_fulfilled_native_requests` removes a fulfilled native request from an observation before the reconciler's reuse guard, which still refuses any other reused id.

## Cases

Accepted: text before or after the summary, a code fence around it, the summary twice, a hook-continued turn, a status-only turn, `APPROVE`, `approve.`, `Go Ahead!`.

Refused: a reply after a turn that asked a different question; a reply more than 30 minutes after the display; a reply to a superseded round; a reply typed before the render; a second use of the round; "go on, but first ..."; `Approve?`; a summary inside a comment or a `<details>` block; a summary beside another request.

## Alternatives considered

- **Drop the display marker.** Rejected: any "yes" typed for another reason would approve the open round, and a round would stay answerable forever.
- **A render-only proof** (count every reply after `record render`). Rejected: a render happens before the user sees anything, so it proves nothing about what was shown.
- **Accept any word that means yes.** Rejected by the owner's 2026-12-02 decision: the word set stays exact. Only case and trailing punctuation are tolerated.
- **Store the reply text at capture time.** Rejected: the capture store keeps digests only, and the fixed spelling table keeps that property on both capture paths.

## Consequences

- An agent may put a short status line around the summary, so the owner is no longer refused for an agent's wording.
- A preamble that happens to contain a request word ("say", "type") fails safe: the round is not shown, and it is shown again.
- Codex click capture is unchanged. It still needs an owner decision (v4.15.28 T003, recorded as a known gap).
