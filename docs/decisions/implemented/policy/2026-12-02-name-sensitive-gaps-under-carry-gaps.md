# Decision: Name sensitive gaps under an existing carry-gaps approval

Status: implemented - v4.15.19 adds the one-plan `name-gaps` round, and legacy P0/P1 title tags keep counting as high severity

## Problem

A one-plan run gains `carry-gaps` through `record add-class` with no `named` list, and the completion contract says a security or high-severity gap still moves only when separately named. No route could name one: `record add-class` refuses a class the record already holds, and a plan amendment refuses authority changes. On the owner's Nexus-AI v2.17.0 run, `minor_close.py carry` moved 380 items and refused 43 with `REFUSED: security-not-named`, so `gaps.version` and `gaps.carried` stayed unmet and the release could not finish. 42 of the 43 were legacy-titled P1 items; the checker counted P0/P1 tags as high severity, but the contract did not say so.

## Decision

- **A dedicated naming round.** `record render --action name-gaps` and `record name-gaps` use the same capture, nonce, session and record-digest binding as `add-class`. The page lists each id with its title and the reason it reads as sensitive. Consuming it adds exactly the approved ids to the existing `carry-gaps` entry's `named` list and appends the round to `named_rounds`; nothing else changes.
- **Only ids that need naming.** Each id must be an open item `minor_close.py carry` would move for this plan and must read as sensitive. Other ids are refused before any round opens.
- **Always asks.** The approval mode asks in `manual` and `auto` and stops in `full-auto`, because each name is authority granted item by item.
- **P0/P1 stays high severity (owner decision).** The contract now states the rule the checker already applied, so high-priority deferred work never rolls forward without the owner seeing it.

## Alternatives considered

- **Let `add-class` re-add `carry-gaps` with a `named` list.** Rejected: it would weaken the "a class the record already carries is refused" rule that keeps every class added once, and a second entry would not be read by `minor_close.py carry`, which reads the first.
- **Stop counting legacy P0/P1 tags as high severity.** Rejected by the owner: 42 high-priority items would carry without being seen.
- **Fold the route into the approval-flow redesign plan.** Rejected: it would leave the Nexus-AI release blocked for days.

## Consequences

- A run blocked by `REFUSED: security-not-named` renders one naming page listing every refused id, the owner approves once, and `minor_close.py carry` then moves them.
- Tests: `tests/validators/test_plan_closure_classes.py` covers the full round, the carry dry run, refusals, exact-set binding, capture and replay.
