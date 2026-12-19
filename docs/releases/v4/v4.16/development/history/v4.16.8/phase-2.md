# v4.16.8 Phase 2: Signed grants, guard coverage, Fast and effort display

Recorded 2026-12-18 in worktree `2026-12-18-v4168-live-relay`.

## Done

- T005: `development/v4.16.8/channel-design.md` (signed Ed25519 grants; decisions; bypass table; residual risks).
- T006: grants (`grants.ts`), the relay's verification, the host-side signer and the controller's confirmation flow.
- T007: guard coverage of the key, grant, relay-config, launcher, runtime, installed-script and launch-setting paths in both siblings, with tests.
- T008: Fast through the relay for Claude Code and Codex.
- T009: effort per session with the fixed vendor-label line; observation in `effort-observation.md`.
- T010: independent review of the channel; its one high finding (a stale observed mode let a plain file send a looser value) was fixed, with the medium and low findings, before this commit. See `security-review-channel.md`.
- T011: tests and checks in `phase-2-evidence.md`.

## Not done

- Nothing in this phase is open. The approval overlay on the Codex client's own requests belongs to Phase 3.

## CI impact

New vitest files in an existing root, changed guard tests. No pipeline file changed.
