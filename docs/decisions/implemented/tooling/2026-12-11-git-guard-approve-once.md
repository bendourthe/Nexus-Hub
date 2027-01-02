# Decision: The git guard offers approve-once in chat

Status: implemented - in v4.15.28, adds an approve-once path to `catalog/hooks/git-guardrails.{sh,ps1}`; the default blocks and the global "Git safety" switch are unchanged

Changed later: the time limit, the block message, and replies that add a request follow [the 2026-12-24 decision](2026-12-24-git-guard-approval-window.md). Since v4.17.4 no approval has a time limit; see [the 2026-12-31 decision](../policy/2026-12-31-approvals-without-time-limits.md).

## Problem

On 2026-12-10 the git guard blocked an owner-approved `git push --force-with-lease` of a tag. The only way through was the global "Git safety" switch, which turns every git block off until it is turned on again. The owner's rule the same day: a guard needs an in-chat approve-once path, with no loops and no repeat asks.

## Decision

- **The block message names the exact command and how to approve it.** Under Claude Code, an eligible block records a sealed pending entry (session id and command digest) and adds one line: the user types Approve as the next message, then the agent runs the same command again. Claude Code shows a hook's block message in the transcript, so the user sees the real command, not the agent's description of it.
- **Only the user-prompt hook grants.** `completion_gate.py capture` runs on a prompt the user typed. When the prompt is an approving word (`approval_binding.reply_of`, the same set and spellings as approval rounds) and it is the first prompt since the command was shown, it writes a sealed grant for that session and command, valid 15 minutes. Its systemMessage repeats the exact command to the user. Any other prompt shows the command again, so the next prompt may approve it; a decline word drops it.
- **One use.** The guard consumes a grant on the next eligible block in that session. A matching command is allowed once; a different command spends the grant and stays blocked.
- **Not everything is eligible.** Execution indirection (`core.hooksPath`, `core.fsmonitor`, inline or persisted), the opt-in bypass-flag mode and the protected-branch block never offer approve-once.
- **The store is protected.** Entries live under `runs/git-grants/`, sealed with the run secret. `approval-mode-guard.{sh,ps1}` blocks an agent tool call that writes there, as it does for `runs/.secret`.
- **Claude Code only.** Other hosts were not verified to show a hook's block message to the user, so the guard there blocks exactly as before and records nothing.
- **One helper for both shells.** `scripts/git_guard_grant.py` holds the rules; both siblings call it with the command base64-encoded, so non-ASCII text reaches it unchanged from PowerShell 5.1.

## Alternatives considered

- **Keep the global switch as the only exit.** Rejected by the owner: it trades one blocked command for no git protection at all.
- **Let the agent pass an override flag or environment variable.** Rejected: the agent could set it for itself, which is what the guard exists to prevent.
- **Show the command only in the user-prompt hook's systemMessage, before any approval.** Rejected as the only path: it needs two user prompts for every approval. It is kept as the fallback when the user's first reply is not an approving word.
- **Approve-once for every block.** Rejected: an execution-indirection setting runs code on later git operations, so approving it once is not a one-time effect.

## Consequences

- A same-user process outside a guarded tool call can still forge a grant (known gap DF-19, the boundary approval rounds share).
- An approving word typed while an approval round is also open answers both. Both require the word to be the first prompt after their own display.
- The v4.17.0 push-size guard plan also edits git-guardrails and must rebase onto this change.
