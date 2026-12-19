# Phase 3 Evidence

Summary: results of v4.16.8 Phase 3 (the approval mode through the relay, the decision record, the confirmation and per-session rows, the final independent security review), run 2026-12-18 in worktree `2026-12-18-v4168-live-relay`. Read it for what each mode did in the scratch run, the decline path, and the checks that passed.

## What Was Built

- T012: the decision record `docs/decisions/proposed/policy/2026-12-18-live-relay-for-fast-and-approvals.md` (alternatives, acceptance criteria, residual risks, the result of both reviews), a "Superseded in part" note at the top of the 2026-12-17 record (its history unchanged), and the final channel scope in `docs/policy/approval-modes.md` ("Open chats" and the guard scope).
- T013: Claude Code approval in open chats. `set_permission_mode` with the value the engine's own mapping gives for the editor surface (the fallback the engine chose, for example Auto while the bypass toggle is off). A change is classified against the mode the relay observed (`initialize`, `system` `init` and `status`, a vendor-accepted request), unknown counts as looser, a stricter value needs no grant, a looser value needs a grant naming that exact mode. A pick made in the chat is left alone and ends the held grant.
- T014: the Codex overlay; evidence and precedence rule in `codex-approval-route.md`. New and open Codex chats follow Nexus through the overlay of the client's own `thread/start`, `thread/resume` and `turn/start` (no experimental capability needed) and, for open chats, `thread/settings/update` (needs the client to have enabled the experimental API).
- T015: one confirmation per looser change, a decline that changes nothing, per-session rows, version 0.10.0 (`package.json`, `package-lock.json`), a README section. A looser change shows the host's own window (never the panel page) naming the exact values and the number of open chats, signs after the write succeeded, and a stricter change is published and ends the held grants before the write. Rows: a host the relay applies shows no approval line; a held request shows a "Confirm for open chats" button; chats outside Nexus's control are named.
- T016: `security-review.md` (second independent review, no critical or high finding; every medium and low finding fixed and held by tests).
- T017: this file; `docs/policy/vendor-capability-matrix.md` (new section "Fast and Approvals in Open and New Chats", summary line in sync) and `docs/policy/settings-control-contract.md`.

## Verification Expectation (observed in the scratch run)

`test/liveRelayEndToEnd.test.ts` (compiled relay, stand-in vendors, a scratch hub, signed grants written as the host writes them) and `test/liveApprovals.test.ts` (the host side with the real catalog mapping):

- Manual to Full Auto, Claude Code: with no grant no `set_permission_mode` was sent and the row read "waiting for confirmation"; after the host signed `bypassPermissions` the request was observed, then the `system` `status` read-back, then `effective` was set. Back to Manual: sent at once with no grant, read back, and the held grant was forgotten (a later looser value waited again).
- Manual to Full Auto, Codex: with no grant the client's own `turn/start` reached the vendor untouched; after the host signed `never|danger-full-access` the next `turn/start` carried `approvalPolicy` `never` and `sandboxPolicy` `dangerFullAccess`, the next `thread/start` carried `approvalPolicy` `never` and `sandbox` `danger-full-access`, and with the experimental API a `thread/settings/update` with the same fields was read back from `thread/settings/updated`. Back to Manual: the stricter update went out with no grant and was read back.
- Decline: the host window answered no; the engine saw only dry runs, the editor setting kept its value, no grant was signed, no target was published and no revoke was written (`changes nothing when the person declines`).
- Per-session states: requested, acknowledged and in effect separately; "in effect" empty when the stand-in sent no read-back; "set in the chat" for a pick inside a chat; "waiting for confirmation" for a held looser value; chats outside Nexus's control named as such.
- Evidence limits: no live `turn/start` from the real Codex client was observed (it needs a model request); the profile swap uses the three profile ids the installed client itself sends and is recorded as unobserved in `codex-approval-route.md`.

## Tests And Checks

- `npm run compile`: clean. `npm run test:coverage` (the CI step): 55 files, 1317 passed, 4 skipped, thresholds met (all files 90.4 percent lines). `npm run verify:package`: 52 files.
- New or extended this phase: `liveApprovals.test.ts` (new, 11 tests: confirmation, decline, stricter, ordering, tampered catalog, apply for open chats, applied hosts), `liveFields.test.ts` (overlay, picks in the chat, contract fields), `liveRelayEndToEnd.test.ts`, `panel.test.ts`, `extension.test.ts`, `grants.test.ts`, `approvalRank.test.ts`.
- Guard: `python -m pytest catalog/hooks/tests/test_approval_mode_guard.py`: 569 passed (every case runs the `.sh` and the `.ps1`); sibling parity `-k approval`: 20 passed; the `.ps1` parses under Windows PowerShell 5.1.26100; `shellcheck --severity=warning` is clean on the `.sh`.
- `python scripts/ci/run.py --profile fast`: see the commit; the documentation link and spelling checks run inside it.
- No child process is started by the extension code added here; the tests start theirs with `windowsHide: true`.

## CI Impact

New vitest files under the extension's existing test folder (run by the existing `settings extension tests` step with coverage); changed guard tests in an already listed file. No new command, dependency or pipeline file. No `scripts/ci/profiles.py` listing is needed; the coordinator keeps the CHANGELOG, version, manifest and known-gap entries (DF-145, DF-205, DF-140, MT-36) for Phase 4.
