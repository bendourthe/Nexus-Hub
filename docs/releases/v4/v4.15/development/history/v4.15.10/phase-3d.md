# Approval Modes Phase 3, Third Continuation

**Version**: v4.15.10
**Phase**: 3, Checker Authority (continuation of `phase-3c.md`), and the documentation part of Phase 5
**Base**: commit `ddebd8b6d` on `feat/v4.15.10-approval-modes`, then a merge of `origin/develop` (v4.15.8, merge `78edfce19`)
**Worktree**: `~/.worktrees/nexus-hub-a564dd4d/v4.15.10`

## What was routed

| Command | auto | full-auto | Signed variant | Tests |
|---|---|---|---|---|
| `permit-manifest` | proceeds | proceeds | yes | `test_approval_mode_manifest.py` (25) |
| `correct-ci-read` | proceeds | proceeds | yes | `test_approval_mode_ci_read.py` (18) |
| `correct-read` | proceeds | proceeds | yes | `test_approval_mode_correct_read.py` (15) |
| `withdraw-implementation` | proceeds | proceeds | yes | `test_approval_mode_withdraw.py` (15) |
| `answer`, `supplement-scope`, `permit-outputs`, `amend-minor` | asks (the blocker categories `user-edit-guard`, `destructive-outside-approval` and `record-tampered` stop) | stops | no | `test_approval_mode_stop_routes.py` (43) |
| `permit-member-paths`, `permit-member-execution-paths`, `reconcile-member-checkpoint`, `defer-t027-unmeasured`, `supplement-v415-authority`, `amend-plan`, `resolve-legacy-blocker` | asks | stops | no | `test_approval_mode_repair_stops.py` (26) |
| minor `create` | asks | stops (a minor always carries `archive-minor` and `minor-close-pr`, above the baseline) | no | `test_approval_mode_minor_create.py` (6) |

## The signed variant

A mode-authorized member-history entry holds `at`, `page_sha256`, `origin`, `mode`, `reason`, `counter`, `sealed_at`, `runner_launched` and `mode_mac`, and no captured prompt. `mode_mac` is an HMAC over a domain string, the action, the page digest and every other field. The entry validator and the native append guard accept it only when the record signature verifies, the entry seal verifies, the table row proceeds for the entry mode and the record's stored mode, and the run's start was genuine. The append guard still needs its exact append grant.

## Why no variant for the other eleven

Their `proceed` rows depend on a condition the checker cannot prove (the evidence behind a blocker answer, the approved write paths, the approved plan's literal actions), or their own row is ask in `auto`. Each fact is left unevaluated, the table falls to its `otherwise` row, and none of them proceeds without a captured answer. A variant would have no writer.

## Authority change

A manual current mode never stops: it asks. Before this, a record created in `full-auto` stopped a user who had switched to `manual`, and the stop line told them to switch to manual.

## Phase 5 documentation

T036 (guide), T037 (reference) and T038 (decision record moved to implemented) are done. T035 (fresh-session proof) needs the maintainer's real Claude Code and Cursor sessions on a quiet machine and is not done.

## Plan delta

T026, T027 and T031 ticked. T030 (DF-101), T034, T035 and T039 stay open.

## CI impact

None. No workflow file changed and nothing was pushed.
