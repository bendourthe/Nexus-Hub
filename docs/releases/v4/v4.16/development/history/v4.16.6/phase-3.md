# v4.16.6 Phase 3: truthful status and effective values

Recorded 2026-12-17 in worktree `2026-12-17-v4166-control-hub`.

## Done

- T011: the relay tracks requested, acknowledged and effective per session (`src/liveEffortProxy.ts`): host `apply_flag_settings` picks, read-only `get_settings` checks after a turn result and at most once a minute while idle, Codex `turn/start` effort and `thread/settings/updated`, a map of at most 64 entries, stale marks; observations in `development/v4.16.6/relay-observations.md`.
- T012: `summary()` returns one row per session; the timing sentences separate acknowledgment from effect; `hub-probe.js` prints the new fields.
- T013: the panel draws, per control and host, the headline, each path with source and reason, the three effort values, and the tab notes; Restart is disabled with its reason; `editorCapabilities.ts` is removed.
- T014: success lines for approvals and effort name the hosts written and not written; Fast mode is disabled and refused without a working path.
- T015: evidence in `development/v4.16.6/phase-3-evidence.md`.

## Verification

Relay, controller, panel, status bar and attention suites pass; replayed sessions read through the probe show the three columns.

## CI impact

Two removed files; no pipeline file changed.
