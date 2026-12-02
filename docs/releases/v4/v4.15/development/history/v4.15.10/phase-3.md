# Approval Modes Phase 3

**Version**: v4.15.10
**Phase**: 3, Checker Authority (partial)
**Base**: Phase 2 commit on `feat/v4.15.10-approval-modes`
**Worktree**: `~/.worktrees/nexus-hub-a564dd4d/v4.15.10`

## Subtasks

| Task | Outcome |
|---|---|
| T025 | Done. `approval_binding.authority(action, record, facts, category=, host=, env=, mode=)` returns a `Decision` (`ask`, `proceed` or `stop`, a fixed reason id, the governing mode). It takes the strictest of the action row, the blocker-category row, the mode stored in the record and the current mode; a condition that cannot be evaluated falls to the stricter result; an unprovable mode acts as `manual` (`mode-not-proven`); full access is not an input, so `manual` asks in a full-access host. Condition helpers: `no_user_pause`, `paths_within`, `named_in_plan` (reuses `validate_policy` planned actions and literal paths), `baseline_limits_only`. `stop_lines` builds the three-line stop message of plan call A8. 21 tests in `tests/validators/test_approval_authority.py`. |
| T026, T027 | Not done. `record create` does not yet copy the mode into the signed record, and the record commands (`create`, `answer`, `pause`, `resume`, `retire`, `add-class`, `supplement-scope`, `permit-manifest`, `permit-outputs`, `correct-ci-read`, `amend-minor`, `permit-member-execution-paths`) do not yet call `authority`, so no command takes a `proceed` or `stop` result from it. Each of those commands consumes a captured round and writes provenance through its own signed-state path in `check_plan_completion.py` and `completion_minor.py` (about 17,000 lines); a `mode-authorized` write that consumes no captured answer needs a new signed provenance form in each. That change was not made without the ability to run the full suite on this machine, because a wrong branch there approves work nobody reviewed. |
| T028 | Not done (`run_plan.py` does not print the mode). |
| T029 | Not done. The contract text would state that `authority` decides every action, which is not true until T026 and T027 land. |
| T030 | Not done (deferrable 3.5). |
| T031 | Not done: the per-mode end-to-end run depends on T026 and T027. The existing stub run passes (11 tests) with the short-reply default. |

Delivered beside T025: `check` and `check-minor` print one stderr line, `notice: approval mode <value> (<reason>); run record mode <value or not recorded>`, only once a mode file exists or a record carries a mode, so a machine that never set a mode sees unchanged output. The first output line, exit codes and predicate lines are unchanged.

## Plan delta

Disposition: phase not complete. Remaining work for a follow-up, in order: copy the effective mode into the signed record at `record create` (inside the signed `approvals` object); route `resume` and `pause` through `authority` first (the incident that motivated the plan), writing a `mode-authorized` provenance entry that never claims a captured answer; then the other commands; then `run_plan.py`, the contract text and the per-mode end-to-end counts.

## CI impact

One new test file in validators shard A (`tests/validators/test_approval_authority.py`); no new command, dependency or launch.
