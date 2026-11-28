# Decision: Two reviewed repair routes for a one-plan run record

Status: proposed - `record amend-plan` re-binds a schema-1 record to an edited plan, and `record resolve-legacy-blocker` closes a saved technical blocker that has no recorded probe. Both need a genuine captured decision.
Date: 2026-11-28
Author: Ben Dourthe
Template: Nygard

## Problem

A real standalone run (plan v0.6.0 of a separate project, original session `01a203f7-0df5-76b3-8fcb-ad22b6313ff8`) cannot finish. Its completion check exits 3 with `BLOCKED: record-tampered`.

- The record is schema 1 and bound to the right session, but `plan_sha256` differs from the plan file. The owner edited the plan after approval: two sections were added, the Goal and one Definition of Done line were reworded, and four tasks (T023 to T026) were added already ticked. Task ticks and the header Status value are normalized out of the hash, so none of that is the cause; the added and reworded text is.
- A saved `platform-unavailable` blocker asks for identity and coverage evidence. It has an empty `request` object and no verification command. The installed `record resolve` requires the exact previously recorded command, and the legacy `Continue` resolver covers only `no-progress` blockers. Nothing can close it.

The contract has an archive-aware hash rule and a derived `supplement-scope` for minor runs, but nothing for an edited one-plan record. The only recovery today is `record retire` and a new run, which discards the approvals, the blocker history and the retry counters of work that is otherwise complete.

## Contract answers

The contract already says what a repair may and may not do. These properties are kept:

> Task checkbox ticks and the header Status value are excluded from the plan hash so the run can progress.

> These controls bind genuine user decisions, trusted host mode evidence and existing authority to a specific scope and condition. They reject ambiguous, stale, replayed, cross-session and agent-generated answers.

An amendment changes which plan text the approval is bound to. It must therefore be a user decision about a diff the tool derived, and it must not widen authority. A legacy blocker resolution has no probe to rerun, so the only honest evidence is the user's confirmation of named files, recorded as exactly that.

## Proposal

- `record plan-diff <plan> --session <id> [--repo R]` is read-only. It reads the record without verifying its signature or opening the secret, finds the approved text in git history by `plan_sha256`, and prints the derived sections, tasks, authority findings, verdict and full unified diff.
- `record render --action amend-plan` and `record amend-plan` open and consume the round on the `supplement-scope` rules: host capture, nonce, record bytes, session and matching helpers.
- The page binds the old and new hashes, the approved commit, the diff digest and the record state. It shows plan text changes, task changes and an authority check, and says what approval records and what it does not grant.
- A change to approval-class names, ask-first markers, spend amounts, an authority header field or an authority-named section is refused, not offered. Mentions that do not differ never count, so the real case (a Goal that still says "release") passes.
- The decision re-binds `plan_sha256` and appends a `plan_amendments` entry. The history is signed, append-only and verified on every load, including that each approved text is still in git history.
- `record render --action resolve-legacy-blocker` and `record resolve-legacy-blocker` close one `platform-unavailable` or `unreproducible-red-check` blocker whose request is empty and which has no recorded command. The page shows the blocker as saved and each evidence file's path, size and sha256. Files must be regular, non-sensitive and tracked or under `reports/`.
- The resolution keeps the digests and the capture receipt, in the blocker and in the signed `approvals.resolutions`. It claims no technical repair.

## Alternatives considered

- **Retire and re-create the run.** Rejected as the only path. It is the existing recovery and it works, but it discards a signed approval, the blocker history and the retry and spend counters for a run whose work is finished, and it asks the user to approve the whole plan again when only a bounded diff changed. The new route keeps the original authority and adds a reviewed step beside it. Retire stays available, and it is the stated recovery when the amended history can no longer be verified.
- **Edit the record or its signature by hand.** Rejected: the record is signed and a hand edit reads as tampering by design.
- **Hash the whole plan as a living document.** Rejected: any edit would then pass silently, including edits that change authority.
- **Let the agent supply or summarize the diff.** Rejected: the maintainer would approve text the author typed. Deriving it from git history and the file removes that input.
- **Accept an amendment that changes authority after showing it.** Rejected: plans have no add-class route, and a plan edit is a weak place to widen approvals. A new run approval is the right place.
- **Store the full approved and amended plan texts in the record.** Rejected: plans are large, and the record is capped near 1 MiB. History plus a digest is enough, with the cost that a later amendment needs the earlier amended text committed.
- **Resolve the legacy blocker by inventing a probe or by `Continue`.** Rejected: an invented probe would claim a check that never ran, and `Continue` covers only `no-progress`.
- **Treat the evidence files as a repair receipt.** Rejected: the existing receipt proves a rerun of a recorded command. Here nothing reran, so the record says the user confirmed the files.

## Acceptance criteria

- `record plan-diff` against the real record reports the approved commit, no authority finding, the sections and tasks that changed, and writes nothing.
- A genuinely captured decision turns `BLOCKED: record-tampered` into the blocker's own verdict, then a normal predicate listing after the legacy resolution.
- A changed approval class, ask-first marker, spend amount, version header or authority section is refused with the record unchanged.
- A self-approval, a replay, a stale page, another session, a completed record, a missing approved text, a second amendment whose chain is broken, a blocker with a recorded command and an unsafe evidence file are each refused.

## Risks

- A long diff can be approved without reading. The page groups changes first and shows counts, and the preview lets the maintainer read it beforehand.
- The authority check is a conservative text comparison. It can refuse a harmless edit that touches an authority-named section, and it cannot see authority expressed in free prose. The approvals file, not the plan text, remains the source of authority, which is why the amendment adds none.
- History rewriting can remove an approved text and make the record read as tampered. The recovery is retire and a new run.
- Closing a legacy blocker on confirmation weakens the "a probe passed" meaning. The record states what it is.

## Consequences

- The maintainer reviews one page per repair and types one captured reply for each.
- Matching helpers are required at every reader and writer boundary. An older helper cannot verify a record with an amendment history and reads it as tampered.
- The code lives in `completion_minor.py` beside the derived supplement rather than in a new script, so neither installer changes.
