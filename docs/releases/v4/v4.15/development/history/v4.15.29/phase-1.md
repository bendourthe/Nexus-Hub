# v4.15.29 Phase 1 - Git Guard Blocks Global-Option and Subcommand-Position Forms

**Plan**: [v4.15.29 plan](../../../plans/v4.15.29-guard-options-and-plan-proof.md), tasks T001 to T006

**Date**: 2026-12-13

**Run**: full-auto, record nonce `58c21df3932bbdf335f4e6075ee24568`, worktree `~/.worktrees/nexus-hub/2026-12-13-v41529-guard-options-and-plan-proof`, branch `fix/v41529-guard-options-and-plan-proof` from `origin/develop` da3b4adb3

## Run start

- Approval: `approval_mode.py show` printed `full-auto (sealed, write 23)`. The approvals file carried baseline classes only (`push-merge`, `repush`, `release`, `release-notes`, `refactor-moves`, `cleanup-merged`), so `record create` ran first and printed `RECORDED ... (full-auto mode)`. No round was rendered.
- Re-plan analysis (`catalog/skills/workflow/plan-queue-assessment/scripts/replan_minor.py docs/releases/v4/v4.15/plans`): exit 0. The only overlap involving v4.15.29 is the shipped v4.15.7, through its directory claim on `docs/decisions/implemented/tooling/`, as the plan states. Single-plan run: advisory, no proposals.
- Queue re-assessment: no drift. v4.17.0 (push-size guard) and v4.22.21 (guard command reading) still have to rebase onto this phase, as the plan states; neither is running.
- Model routing: the plan recommends frontier at high effort; the session runs Opus 5.5. The model map was not refreshed (no web step in this run); the run proceeded on the session model with the plan's tier recorded.

## What changed

- `catalog/hooks/git-guardrails.sh` and `.ps1`:
    - `GIT_VAL`, `GIT_GOPT`, `GIT_PRE` (`$gitVal`, `$gitGopt`, `$gitPre`) are defined once near the top; the bypass-flag reader now uses them instead of its own copy. A bare value may not start with a quote.
    - Each destructive rule matches `(prefix | net)` plus an optional quote around the subcommand. The net is `git`, any text up to `;`, `&`, `|` or a line end, then the subcommand.
    - Subcommand-position forms: `clean` with `-f` among its flags or `--force`; `reset ... --hard`; `branch` with `-D` after other flags or `--delete --force` in either order; `push` with a `+<ref>`; `rm` with `r` and `f` in either order.
    - The two indirection rules use the exact prefix (not the net), so they see through `-C <path>` and other global options.
    - Every check records a hit; the decision comes last. A grant is checked (and used) only when every hit is approvable; otherwise the first non-approvable hit's message is shown and the grant stays.
    - PowerShell: every match goes through `Test-NexusMatch` with a 2-second timeout; a timeout counts as a hit with a "could not be checked in time" message and keeps the rule's approvability.
- Decision record: `docs/decisions/implemented/tooling/2026-12-13-git-guard-global-options.md`.
- Known gap: DF-179 (a git name in a variable, git or shell aliases, scripts).

## Tests

- Smoke table, both siblings (scratch script, 34 cases incl. 40 quoted options, `command git`, `env git`): all exit codes as expected and equal across siblings.
- `catalog/hooks/tests/test_git_guardrails.py`: new parametrized cases (11 destructive rules x 6 option forms, 9 subcommand-position forms, 11 allowed commands, the indirection rules through global options, 40 quoted options within the time limit).
- `catalog/hooks/tests/test_git_guard_approve_once.py`: new cases for a grant that must not release an indirection in the same command (grant unconsumed), the owner's `git -C <path> clean -fdX` approved once then blocked again, and the accepted false block cleared by one grant.
- Results: `pytest test_git_guardrails.py test_git_guard_approve_once.py test_hook_sibling_parity.py` split by sibling: bash 369 passed, 9 skipped (17 min 38 s); PowerShell and shared 661 passed (10 min 38 s).
- `shellcheck catalog/hooks/git-guardrails.sh`: clean. PowerShell 5.1 `Parser.ParseFile`: no errors. Ruff on the two edited test files: no findings.

## Functional check

The smoke table and the test cases pipe real PreToolUse payloads into both hook siblings and read their exit codes; the approve-once cases drive the real user-prompt hook (`completion_gate.py capture`) for the Approve step.

## CI impact

No new test file, command, dependency, environment variable or artifact. The edited tests are already in their shards. The new parametrized guard cases add about 160 hook launches per sibling to the hooks shard.

## Deviations

- The net already covers every prefix form, but both are kept: the prefix catches a quoted value that holds a separator (`git -C "a;b" clean -f`), which the net cannot see past.
- An optional quote around the subcommand was added after the smoke table showed `git "clean" -f` (a real evasion) and the plan's own false-block example passing.
- The grant cases went into `test_git_guard_approve_once.py`, which already has the real capture-hook fixtures, instead of `test_git_guardrails.py`.

## Plan delta

**Disposition**: Incomplete (non-blocking).

**Evidence**: The plan named the accepted false block `git log --grep "reset --hard"` but its net, as written, required whitespace before the subcommand, so that command passed and so did the quoted-subcommand evasion `git "clean" -f`. Adding an optional quote around the subcommand closes both. The plan also assumed `command git` and `env git` escape the guard; the net already blocks them (checked in both siblings), so DF-179 names only the forms that really escape.

**Consequence for remaining phases**: none for Phases 2 and 3. Phase 4 records DF-179 with the corrected scope.
