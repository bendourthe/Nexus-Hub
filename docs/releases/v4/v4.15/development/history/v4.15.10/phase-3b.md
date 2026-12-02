# Approval Modes Phase 3, Continuation

**Version**: v4.15.10
**Phase**: 3, Checker Authority (continuation of `phase-3.md`)
**Base**: commit `c6effbea1` on `feat/v4.15.10-approval-modes`
**Worktree**: `~/.worktrees/nexus-hub-a564dd4d/v4.15.10`

## Subtasks

| Task | Outcome |
|---|---|
| T026, T027 | Partly done: `record pause` and `record resume` for plan and minor records follow the mode table. The other record commands still run their captured-answer flow (DF-94), and `record create` always asks (DF-95), so both tasks stay unticked. |
| T028 | Done. `run_plan.mode_line` prints `run-plan: approval mode <value> (<reason>); run record mode <value or not recorded>` to stderr at the start of a run. |
| T029 | Done, scoped to what exists: `completion-contract.md` gains the mode rule, the unflagged short-reply render, the `mode-authorized` provenance and the guard and seal limits, and says plainly that only pause and resume are routed. |
| T030 | Deferred (DF-101). |
| T031 | Delivered as a checker-level scenario, not the end-to-end stub: `tests/validators/test_approval_mode_prompt_counts.py` drives one real run through create, pause and a resume in a new session in each mode. Prompts: manual 3, auto 1, full-auto 1; a user-recorded pause costs one more in `auto` and stops `full-auto`. The plan's expected `auto` and `full-auto` counts need the rest of DF-94 and DF-95, so T031 stays unticked. |

## How pause and resume follow the mode

`approval_binding.route_by_mode` is the one entry both modules call. It returns `skip` (the captured-answer flow runs unchanged), `stop` or `proceed`. It returns `skip` for a runner-launched session (`NEXUS_RUNNER_LAUNCH=1`), user text (`--text`), `--session auto`, a round already rendered for the record (the user may have answered it), and any exception. It then asks `authority` through `mode_decision`, which turns any error into `ask`.

- `proceed` for a pause needs the record's own session; for a resume it needs a genuine captured user prompt in the target session, so a headless session cannot take a run.
- The mode is copied into the signed `approvals.approval_mode` at `record create` (plan and minor) through the existing native writer; `authority` takes the stricter of it and the current mode. A record created before this change has none and follows the current mode.
- A proceed appends a signed entry to `approvals.mode_authorizations` (the whole `approvals` object is signed) and re-signs through `_sign`; the unsigned `pause` field counts as mode-authorized only when a matching entry exists, so a forged origin does not turn a user's pause into an agent's.
- A resume changes the signed `session_id`, so the continuation chain accepts a signed rebind between two continuations (`rebind_owner`). An older checker does not know it and refuses the record.
- `stop` prints three lines (`STOPPED: action (resume)`, why, the command that continues) and exits 3 with nothing written.

## Which suites cover each branch

| Branch | Suite |
|---|---|
| ask: manual, no or damaged mode file (delete, edit a byte, truncate, replay an older file), mode weakened or strengthened after the run started, runner-launched, `--text`, non-owner session, rendered round pending, `--session auto`, no prompt in the target session, user pause under auto | `tests/validators/test_approval_mode_routing.py` (plan and minor) |
| proceed: pause and resume in auto and full-auto, full-auto without the guard host as auto, signed entry, record still verifies, chain survives a second rebind | same file |
| stop: resume over a user pause in full-auto | same file, `test_approval_mode_prompt_counts.py` |
| authority error and an older `approval_binding.py` beside the new checker | `test_approval_mode_routing.py` (two bundle tests) |
| helper units: snapshot, wrapper, signed entry, pause origin, `rebind_owner`, runner line | `tests/validators/test_approval_mode_binding.py` |
| every authority outcome per mode and action class | `tests/validators/test_approval_authority.py` and `test_approval_modes_matrix.py` |
| forged, replayed and deleted mode files, concurrent writes | `tests/validators/test_approval_mode.py` |
| prompt counts per mode | `tests/validators/test_approval_mode_prompt_counts.py` |
| unchanged flows | the focused regression suites listed in the report for each changed module |

## Plan delta

Disposition: T026 and T027 remain open. Next in order: `add-class`, `permit-manifest` and `correct-ci-read` (proceed in `auto`), then `retire` (stop in `full-auto`), then `create` behind `baseline-limits-only`.

## CI impact

Two new validator test files in shard A and one prompt-count file that runs three checker subprocess scenarios per mode; no new command, dependency or installer entry. `run_plan.py` already ships in both installers.
