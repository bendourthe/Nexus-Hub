# v4.15.28 Phase 1 - One Approving Reply Approves a Shown Round

**Plan**: [v4.15.28 plan](../../../plans/v4.15.28-approval-friction-and-machine-hygiene.md), tasks T001 to T007

**Date**: 2026-12-11

**Run**: full-auto, record nonce `ec49e4516dbf0ed7fade1e0d658feee8`, worktree `~/.worktrees/nexus-hub/2026-12-11-v41528-approval-friction`, branch `fix/v41528-approval-friction` from `origin/develop` 8dda9acea

## Run start

- Approval: `approval_mode.py show` printed `full-auto (sealed, write 23)`. The approvals file carried baseline classes only (`push-merge`, `repush`, `release`, `release-notes`, `refactor-moves`, `cleanup-merged`), so `record create` ran first and printed `RECORDED ... (full-auto mode)`. No round was rendered.
- Re-plan analysis (`replan_minor.py docs/releases/v4/v4.15/plans`): exit 0; no overlap involves v4.15.28; no proposals.
- Queue re-assessment: no drift. The queued v4.17.0 push-size guard also edits git-guardrails, as the plan states; it is not running.
- Model routing: the plan recommends frontier at high effort; the session runs Opus 5.5 at its current effort. The model map was not refreshed (no web step in this run); the run proceeded on the session model with the plan's tier recorded.

## What changed

- `scripts/approval_binding.py`:
    - `summary_shown` replaces `summary_first`: the summary must appear whole and nothing outside it may ask a question (`asks_question`); comments and `<details>` blocks never count.
    - `observe_shown_key` keeps the display on a later turn that asks nothing, by rewinding the sealed turn end to the display time, but only when no turn since the display closed the window.
    - Turn ends are sealed strictly after the previous one (`math.nextafter`), which fixes the lock-timeout test's equal timestamps.
    - `SHOWN_WINDOW_SECONDS` (30 minutes) bounds a shown round on the capture and Codex transcript paths.
    - `REPLY_VARIANTS`, `REPLY_BY_DIGEST`, `REPLY_BY_EXACT` and `reply_of` accept usual letter cases and trailing `.` or `!` for set words only; legacy rounds keep their exact words through `LEGACY_DIGESTS`.
- `scripts/run_plan.py`: `drop_fulfilled_native_requests` removes a fulfilled native request carried forward in an observation.
- Wording: the completion contract, runbook, `SKILL.md`, `/implement` and `approval_page.py` no longer require the summary to open the message.
- Decision record: `docs/decisions/implemented/policy/2026-12-11-loosen-approval-display-check.md`.
- Known gap: DF-176 (T003, Codex click capture, no owner decision).

## Tests

- `tests/validators/test_approval_reply_binding.py`: 188 passed after the rewrite. New: the 2026-12-11 replay, expiry, inside-window, reply before render, superseded round, failed observation not reopened, coarse clock, case and punctuation, decline in another case. Changed: the display and turn-end cases that are now accepted.
- `tests/validators/test_fulfilled_native_requests.py` (new, 4 tests) and `tests/validators/test_plan_closure_classes.py` (1 new): 42 passed.
- `tests/validators/test_approval_page.py`: 1 intermittent failure (`test_both_lines_pasted_as_one_message_approve[as-shown-probe-unverified-goal]`) in a combined run; it passed alone with and without this change.
- `python scripts/ci/run.py --profile fast`: 20 passed. `tests/ci/test_ci_engine.py`: 116 passed.
- Ruff: one new finding (an unneeded `noqa`), fixed; the other 21 findings exist on develop.

## Functional check

The replay test drives the real capture hook (`completion_gate.py capture`) and the real binder: text before the summary, a hook-continued turn, a turn with no text, then `approve`, which is recorded once; a second `approve` is refused as `code-used`. `test_a_turn_that_ends_on_the_shown_round_needs_no_further_report` drives the real `reconcile-stop` hook and the `record create` CLI.

## CI impact

One new test file, listed in the Windows validators shard in `scripts/ci/profiles.py`; the Linux shards select it by name. No new command, dependency, environment variable or artifact.

## Plan delta

**Disposition**: False assumption (non-blocking).

**Evidence**: T004 assumed the continuation request id was not derived from the round nonce. Native ids are already `native:<record key>:<round nonce>`, and a re-render of an unchanged round keeps its nonce (`render` returns the old round). The 2026-12-11 failure came from the observation carrying the already-resolved `...:decision` request forward. T005 found no defect: `record render --action add-class` already refuses a class the run holds (exit 2, "already"), so no round opens; the task became a confirming test, and a speculative change to `completion_minor.py` was reverted.

**Consequence for remaining phases**: none. T004's fix moved to `run_plan.drop_fulfilled_native_requests`, keeping the reconciler's reuse guard for every other id. Phase 2 reuses `reply_of` for the git guard's approving reply (T009).
