# v4.16.6 Phase 1: feature state model and probes

Recorded 2026-12-17 in worktree `2026-12-17-v4166-control-hub` on develop `73e029dd9`.

## Done

- T001: `development/v4.16.6/admission.md` records the integration SHA, installed builds, owner decisions, the six known-gap texts and four vendor levers re-fetched that day. The Antigravity tab command and the VS Code editor-title hide action are not documented on the fetched pages.
- T002: `hosts.json` and `src/featureState.ts` (pure, no `vscode` import) list every path per control and host with a derived headline.
- T003: `src/featureProbe.ts` gathers the editor inputs, keeps the last good result marked stale, serializes overlapping refreshes, re-probes on extension changes and every ten minutes; `ViewModel.features` is filled on every reload.
- T004: `scripts/hub-probe.js` is a read-only probe that takes ids, commands and keys from `hosts.json` and never prints message text.
- T005: evidence in `development/v4.16.6/phase-1-evidence.md`.

## Verification

Extension suite 1134 passed, 4 skipped; package and `verify:package` pass. See the evidence file.

## CI impact

No listing change and no pipeline file changed; the new tests run through the extension's existing coverage command.
