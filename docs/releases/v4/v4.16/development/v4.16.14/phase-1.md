# v4.16.14 Phase 1 - Approval Window and Combined Replies

**Summary:** What Phase 1 changed in the git guard, how it was checked, and where it is stricter than the plan. Key topics: shown-command evidence, 24-hour window, expiry messages, combined replies, replay results.

**Date:** 2026-12-24
**Baseline:** [baseline.md](baseline.md)
**Decision:** [2026-12-24-git-guard-approval-window.md](../../../../../decisions/implemented/tooling/2026-12-24-git-guard-approval-window.md)

## Done

- **Shown-command evidence:** the turn end records when the closing message ends on a code block with exactly the waiting command.
- **Late approval:** a shown deletion of named branches can be approved for 24 hours. The guard compares every branch with the commit it had at the block.
- **No silent expiry:** a late approval, another message, or a newer blocked command always produces a message.
- **Combined replies:** a plain yes can add one separate request, in clear cases only.
- **Notifications:** a background-task notification changes nothing.
- **Block message:** both guards print the same text, and it matches the code.

## Replay of 2026-12-24

The real guard scripts, the real hook core, and a throwaway home and repository. The deletion itself ran after the guard allowed it.

| Reply | Age | Bash guard | PowerShell guard | Second attempt |
|---|---|---|---|---|
| `Approve` | 10 hours | `ALLOWED ONCE`, 5 branches deleted | `ALLOWED ONCE`, 5 branches deleted | `BLOCKED` |
| `Approve, and plan the guard fix` | 23 minutes 38 seconds | `ALLOWED ONCE`, 5 branches deleted | `ALLOWED ONCE`, 5 branches deleted | `BLOCKED` |

## Checks

| Scope | Result |
|---|---|
| `test_git_guard_approve_once.py` | 145 passed (47 of the first 143 failed before the change) |
| `test_git_guardrails.py` | 595 passed, 9 skipped |
| `test_hook_sibling_parity.py` | 418 passed; 3 of them on a second run |
| `test_approval_reply_classifier.py` | 238 passed |
| `test_implementation_state_hook.py` | 41 passed |
| Fast profile | 20 passed, 0 failed |

The computer went to sleep during the first run of the two slow files. The tests in progress at that moment ended with a time limit error (for example "timed out after -4599 seconds"): 11 in the guard file and 3 in the parity file. All passed when they ran again.

## Deviations

- **New helper argument:** the guards now pass the working directory that Claude Code reports (`--cwd`). The plan did not mention it. Without it, a deletion with no `cd` could not name its repository and would keep the 15-minute limit.
- **Stricter combined replies:** the added request must be one clause in plain ASCII text with at least one word after the verb. The refused words include more time, amount, and limit words than the plan lists.
- **Stricter opening:** only a plain yes may come before the request. `Approve the plan and write tests` and `OK, continue and fix the tests` speak about something else, although the general reply rule reads their first part as a yes.

Every deviation refuses more or finds the repository more often. None allows a command that the plan refuses.

Two independent reviews in Phase 2 changed several of these rules again. The [Phase 2 record](phase-2.md) describes the final behavior.

## Plan delta

**No delta.** Both defects were reproduced as the plan describes them, and Phase 2 is unchanged.

## Model routing

The plan recommends the frontier tier with high effort. This phase ran on the session's strong-tier model, because a session cannot change its own model. The checks were not reduced.

## CI impact

No new command, dependency, environment variable, test file, or artifact. The new cases are in a file that the pipeline already runs.

## Deferred final validation

No Phase 1 task is deferred. The full local gate with coverage belongs to T017, and the check in a real Claude Code session to T014.
