# v4.16.6 Phase 2: Nexus-owned tab buttons

Recorded 2026-12-17 in worktree `2026-12-17-v4166-control-hub`.

## Done

- T006: route decision from a live observation: the documented command returns to the first tab on a second call, a unique query opens one tab per call, so the declared editor with a unique query goes first (`development/v4.16.6/tab-routes.md`).
- T007: `src/tabButtons.ts` with the Codex handler, tab-API confirmation, three-second route timeout, side-bar fallback with one notice, serialization, and the `codexTabs` preference; `nexusHubSettings.openCodexTab` declared in `package.json`.
- T008: context key `nexusHubSettings.codexTabButton` from the feature state, the preference and the loaded manifest; the pending line no longer lists the tab button as inactive when the Nexus button is available; `tabNotes` in the view model and a README section.
- T009: Antigravity buttons behind the run-time probe; observed working in the isolated window (0 to 1 to 0 tabs), so condition 2 is met on 1.14.0.
- T010: evidence in `development/v4.16.6/phase-2-evidence.md`.

## Verification

Extension suite 1155 passed, 4 skipped. Isolated-window observation recorded; vendor folders unchanged by hash.

## CI impact

No listing change; no pipeline file changed.
