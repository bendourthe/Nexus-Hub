# v4.16.6 Phase 4: independent recipes

Recorded 2026-12-17 in worktree `2026-12-17-v4166-control-hub`.

## Done

- T016: `scripts/vendor_qualify.py` derives each recipe on its own; a menu-only candidate parses, applies and lists the manifest hash; every failed recipe is named. On the installed Codex 26.1212 the generator now proposes `codex-tab-menu` and names `codex.webview.asset`.
- T017: capability matrix (Tabs, per-recipe qualification, source of the value in effect), decision record `2026-12-17-documented-levers-under-live-functions.md`, README pointer to `qualified-builds.json`.
- T018: evidence in `development/v4.16.6/phase-4-evidence.md`.

## Verification

Generator tests 183 passed; menu-only install tests pass without a change to the install code.

## CI impact

Fixtures only; no pipeline file changed.
