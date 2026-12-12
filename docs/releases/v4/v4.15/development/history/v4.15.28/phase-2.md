# v4.15.28 Phase 2 - Git Guard Approve-Once

**Plan**: [v4.15.28 plan](../../../plans/v4.15.28-approval-friction-and-machine-hygiene.md), tasks T008 to T011

**Date**: 2026-12-11

## Queue re-assessment

No drift. Phase 2's prerequisite (T002's reply rules) is committed in Phase 1 (`approval_binding.reply_of`). The queued v4.17.0 push-size guard still edits git-guardrails and must rebase onto this phase, as the plan states.

## What changed

- `scripts/git_guard_grant.py` (new): the approve-once rules. `guard` consumes a matching one-time grant or records a sealed pending entry; `observe_prompt` turns the user's reply into a grant, a decline or a reminder. Entries live under `runs/git-grants/`, sealed with the run secret. Claude Code only (`approval_binding.detect_host`).
- `catalog/hooks/git-guardrails.{sh,ps1}`: read `session_id` (with `jq`, without it through the same grep fallback as the command, and through `ConvertFrom-Json`), call the helper on an eligible pattern block, allow once on a consumed grant, and add the approve-once line to the block message when a pending entry was recorded. The core.* entries, the persistent indirection block, the bypass-flag mode and the protected-branch block are not eligible. The PowerShell sibling starts Python with `CreateNoWindow`.
- `scripts/completion_gate.py`: `_observe_git_grant` runs the helper on each captured prompt when a pending entry exists, and replies with a systemMessage (to the user) and `additionalContext` (to the agent).
- `catalog/hooks/approval-mode-guard.{sh,ps1}`: `runs/git-grants` joins the protected list, for shell commands and for write tools.
- Installers: both copy `scripts/git_guard_grant.py` to `~/.nexus-hub/scripts/`.
- Decision record: `docs/decisions/implemented/tooling/2026-12-11-git-guard-approve-once.md`.

## Tests

- `catalog/hooks/tests/test_git_guard_approve_once.py` (new): 21 passed. Both siblings: approve once and blocked again, a different command refused, another session refused, a non-approving reply shows the command and the next reply approves, decline, indirection never approvable, nothing outside Claude Code or without a session. In process: expired grant, expired pending entry, forged grant, non-set replies, one digest for both shells.
- `catalog/hooks/tests/test_approval_mode_guard.py`: 179 passed, including the new grant-store cases (shell writes blocked for both siblings, Write and Edit blocked, `ls` allowed).
- The bash sibling ran without `jq` on this machine, so the session fallback is exercised; CI's Linux legs have `jq`.
- Not yet run at commit time: `test_hook_sibling_parity.py`, `test_installer_smoke.py` and the `test_git_guardrails.py` regression. The console-window guard blocked every test command in this worktree (its 90-second scan did not finish while directory listing ran at about 20 files per second). They are carried to the final local gate. The edits after the last green run were line endings, one format string and two comments, all lint-clean.

## Functional check

The shell tests run the real guard in bash and Windows PowerShell 5.1 and the real `completion_gate.py capture` hook core, end to end: block, reply `Approve`, allow once, blocked again.

## CI impact

One new hook test file; it falls into the catch-all hook shard (`HOOK_HEAVY_FILES` lists only the heavy files). The installers copy one new script. Follow-ups for Phase 5: the distribution handbook evidence (installer digests) and the guide's installer line citations (`data-src`) must be refreshed after these installer edits.

## Plan delta

**Disposition**: Wrong (non-blocking).

**Evidence**: T008 placed the command display in the user-prompt hook's systemMessage, before approval. That needs two user prompts for every approval, because the hook runs only when the user submits a prompt. Claude Code already shows a hook's block message in the transcript, which the agent cannot rewrite, so the block message now carries the exact command and the approve line. The systemMessage confirms the grant and shows the command again when the first reply is not an approving word. Approve-once is limited to Claude Code, the only host verified to show that block message.

**Consequence for remaining phases**: none for Phases 3 and 4. Phase 5 refreshes the handbook evidence and guide citations for the installer edits.
