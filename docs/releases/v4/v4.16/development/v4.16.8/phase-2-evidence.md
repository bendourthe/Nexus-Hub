# Phase 2 Evidence

Summary: results of v4.16.8 Phase 2 (signed grants, guard coverage, Fast and effort display, channel security review), run 2026-12-18 in worktree `2026-12-18-v4168-live-relay`. Read it for what was built, what each check observed, and the CI impact.

## What Was Built

- T005: `channel-design.md` chooses signed Ed25519 grants (option B) and records the open decisions: the relay re-reads the public key at every verification, a grant lives 15 minutes, a revoke names its kind, and the bypass paths with their protection and residual risks.
- T006: `src/grants.ts` (`GrantAuthority` in the extension host, `GrantReader` in the relay), `LiveControl` in `src/liveEffort.ts`, the grant issuing in `src/controller.ts` (the host modal is the only signer), and the verification in `src/liveEffortProxy.ts`. `WRAPPER_CONTRACT` lists every added request and field (`settingsUpdateFields`, `flagSettings`, `set_permission_mode`).
- T007: the approval guard (`.sh` and `.ps1`) blocks a tool call that writes the public key, the grants folder, the relay config and launcher folders, the installed runtime, the `live-effort` directory, the relay's approval-target file, the installed engine catalog, the installed relay script, and the editor launch settings. Scope and limits are in `docs/policy/approval-modes.md`.
- T008: Fast through the relay for both providers. Fast off needs no grant; Fast on needs a verified one; a hand-chosen speed is left alone; the launch-time Claude Code Fast value follows the same rule. Read-back: Claude Code `get_settings` `effective.fastMode`; Codex `thread/settings/updated` `serviceTier`.
- T009: per-session requested, acknowledged and in-effect effort and the fixed vendor-label line; see `effort-observation.md`.
- T010: `security-review-channel.md` records the independent review (one high finding, fixed and held by tests).

## Admission Outcomes Used

- BLK-claude-readback: Fast has a real read-back; the permission mode is read from `initialize`, `system` `init` and `system` `status`; a missing read-back leaves the row at "acknowledged".
- BLK-codex-experimental: the relay does not negotiate the capability. It records whether the client's `initialize` enabled it and, when it did not, sends no `thread/settings/update` and shows "the Codex client did not enable the experimental API".
- BLK-service-tier: Fast on sends `priority` (the id the model catalog names), off sends `null`.

## Verification Expectation (observed)

`test/liveRelayEndToEnd.test.ts` runs the compiled relay between a client and stand-in Claude Code and Codex processes in a scratch hub and writes signed grants the way the host does:

- Without a grant: no `apply_flag_settings` with `fastMode` true, no `set_permission_mode`, no looser `thread/settings/update`; the rows read "waiting for confirmation".
- After the host signs: the vendor request is observed, then the vendor read-back, and the status record shows `effective` only afterwards.
- With the stand-in sending no read-back (`STAND_IN_NO_READBACK`): `effective` stays empty and the row stays at "acknowledged".
- A stricter value applies with no grant and makes the relay forget the held grant, so the same looser value needs a new one.
- A grant signed for another window is never applied.

## Tests And Checks

- `npm run compile`: clean. `npx vitest run`: 54 files, 1288 passed, 4 skipped. `npm run test:coverage` (the CI step): passes its thresholds (all files 89.5 percent lines). `npm run verify:package`: 52 files.
- New test files: `grants.test.ts` (16), `liveFields.test.ts` (21), `approvalRank.test.ts` (8), `liveRelayEndToEnd.test.ts` (8). Extended: `fastMode.test.ts`, `wrapperContract.test.ts`, `viewModel.test.ts`.
- Guard: `python -m pytest catalog/hooks/tests/test_approval_mode_guard.py`: 473 passed (every case runs the `.sh` and the `.ps1`). Sibling parity (`test_hook_sibling_parity.py -k approval`): 20 passed. The `.ps1` parses under Windows PowerShell 5.1.26100; `shellcheck` is clean on the `.sh`.
- Console windows: the extension starts no new child process; the tests start theirs with `windowsHide: true`.

## CI Impact

New vitest files under the extension's existing test folder (already run by the `settings extension tests` step, `test:coverage`); changed guard tests in an already listed file. No new command, dependency or pipeline file, and no `scripts/ci/profiles.py` listing is needed.
