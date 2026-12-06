# Decision: Retire an unanswered usage question once a fresh reading shows the allowance is back

Status: implemented - amends the review rule that an unanswered usage question is reused even after a reset; an answered episode keeps its existing clear and reset rules

## Problem

The usage guard asks one question (credits, wait or handoff) when a window crosses the threshold. Until now an unanswered question stayed pending forever, "even after a reset", so a reset could never create a duplicate question. On 2026-12-05 the owner hit the cost of that rule. Codex usage reached 99% and the question was asked. The owner then used a ChatGPT usage reset, the provider snapshot reported weekly usage of 1% with a new reset time, and the owner wrote "Reset done. Continue". The guard read 1%, found no crossing window and returned without touching the pending record. `nexus-hub usage status` and the plan runner kept reading the 99% question as a live hold, so included-allowance work could not resume without a credit or wait answer that no longer applied.

## Decision

- **A verified reset retires the question.** When a fresh, usable reading (status `ok`, or `stale` within 30 minutes) shows every window the unanswered question asked about below the hysteresis clear line, and no window is crossing, the guard retires it.
- **The reading must postdate the question.** A reading fetched before the question was created never retires it, so an older cached reading cannot retire a newer question. `usage status` binds each reading to the exact question ID it was taken for.
- **Every copy is removed.** Retiring removes the canonical record and any legacy or alias copy holding the same ID, so a retired question cannot reappear from an older location. The history record is written to a temporary file and published exclusively, so a failed write leaves no partial file.
- **Retiring is not an answer.** The original question facts and the fresh reading are written once to `decisions/history/<id>.retired.json` before the current record is removed. No `credits`, `wait` or `handoff` answer is recorded and no credit approval is created. An answer that was already submitted but not yet consumed outranks retirement; one that arrives while retiring restores the question so that answer is consumed.
- **The agent is told once.** On a tool or prompt event the guard emits one notice naming the readings and the retired question ID. A stop event retires quietly and never blocks.
- **`usage status` uses the same rule.** It takes a fresh reading before the shared lock, retires obsolete questions, and lists them under a new `retired` key.
- **Uncertain readings keep the question.** A stale (over 30 minutes), unavailable, partial (a questioned window is absent), in-band (between the clear line and the threshold) or conflicting (another window crossing) reading changes nothing.

## Alternatives considered

- **Keep reusing the question after a reset.** Rejected: it is the defect the owner reported. The duplicate it prevented is not a duplicate once usage is genuinely back below the clear line; a later crossing is a new episode, which is how answered episodes already behave.
- **Retire only when the reset time changes.** Rejected: a provider can keep the same reset time after a manual reset, and some providers report no reset time at all. A reading below the clear line is the direct evidence; the reset time is only indirect evidence. The independent review raised this together with a cache that can go backwards; requiring the reading to postdate the question closes that path without depending on the reset time.
- **Treat "continue" as an answer.** Rejected: answers stay exact-match (`credits`, `wait`, `handoff`) so that ordinary prose can never authorize pay-per-use credits. The fix retires the question from usage evidence instead of reading intent from the reply.
- **Retire on any reading below the threshold.** Rejected: a reading that wavers between the clear line and the threshold would retire and re-ask repeatedly. The existing hysteresis band is kept.

## Consequences

- A rolling window that falls below the clear line without a reset also retires an unanswered question, and a later crossing asks a new one. This matches the existing behavior for answered episodes.
- The plan runner still reads the stored record; it sees the retirement after the next hook event or `usage status` run takes a fresh reading.
- Retired questions stay auditable in the history directory with the reading that justified them.
