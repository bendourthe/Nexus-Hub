# v4.16.6 Phase 3 Evidence

Summary: commands and observed output for Phase 3 (truthful status and effective values), recorded 2026-12-17 in worktree `2026-12-17-v4166-control-hub`.

## Verification Expectation

The relay contract and pass-through suites ran with the recorded Claude Code and Codex transcripts (`test/wrapperContract.test.ts`, `test/wrapperPassThrough.test.ts`, `test/wrapperUpdate.test.ts`, `test/liveEffortProxy.test.ts`): all pass, including the byte-identical pass-through cases. Then two replayed sessions (a Claude Code session whose user picked Low inside the session, and a Codex process with two threads, one of which picked Medium on its own `turn/start`) were written as relay status records into a scratch home and read with `node extensions/nexus-hub-settings/scripts/hub-probe.js --home <scratch home>`:

```text
Relay status records (found)
  claude | requested high | acknowledged true | effective not recorded | manual not recorded | stale not recorded | sessions 1 | started 2026-12-18T00:26:45.008Z
    claude-s | requested high | acknowledged true | effective low | manual true | stale false
  codex | requested high | acknowledged true | effective not recorded | manual not recorded | stale not recorded | sessions 1 | started 2026-12-18T00:26:45.011Z
    thread-a | requested high | acknowledged true | effective high | manual false | stale false
    thread-b | requested high | acknowledged true | effective medium | manual true | stale false
```

Requested, acknowledged and effective are three separate columns per session. The top-level "effective not recorded" is by design: the value in effect is reported per session. The Stability Gate (a user pick inside the session produces an effective value that differs from the requested one, and the panel test renders both) is covered by `test/liveEffortProxy.test.ts` ("marks a pick made inside the session as manual") and `test/panel.test.ts` ("draws the feature states ... and the three effort values").

## Commands

| Command | Result |
|---|---|
| `npm run compile` (extension) | passes |
| `npx vitest run` (extension) | all files pass; see Phase 5 for the final count |
| relay suites listed above | pass |

## Deviations

- `src/editorCapabilities.ts` and `test/editorCapabilities.test.ts` are removed. Its two booleans are now derived in `viewModel.ts` (`capabilitiesFor`) from the feature states; the Cursor and Antigravity "no Extensions section" rule stays by editor name, and Fast mode is enabled only when a host has a live or next-session path (a Cursor build that is not listed now shows Fast mode disabled with its reason instead of enabled).
- The Refresh Codex Tab title-bar command keeps its click-time explanation: a menu entry cannot be disabled with a reason without changing its `when`, and the package test fixes that `when`. Restart in the panel is disabled with its reason. WN-93 is therefore advanced, not closed (proposal in the final report).
- A pending build no longer raises a pop-up: `announceVendorState("pending")` returns after the output channel line the caller writes. The status bar hover lists pending builds and the panel shows them in Details.
- Antigravity feature path decides from the registered command; the panel shows the tab line outside the Extensions section through `tabNotes`.
- The feature states and button keys are computed on the failure path too (engine missing), found during the Phase 2 observation.

## CI IMPACT

- Two removed files (`src/editorCapabilities.ts`, `test/editorCapabilities.test.ts`), no new command, dependency or test path beyond the extension's own. No pipeline file changed; no remote CI.
