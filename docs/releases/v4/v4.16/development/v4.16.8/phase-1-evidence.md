# Phase 1 Evidence

Summary: results of v4.16.8 Phase 1 (Codex tab icon, short approval lines), run 2026-12-18 in worktree `2026-12-18-v4168-live-relay`.

## What Changed

- T002: two icon files, the command `icon` in `package.json`, a README sentence, the package test and `verify-package-contents.js`. See [icon-check.md](icon-check.md).
- T003: `approvalRows` in `extensions/nexus-hub-settings/src/viewModel.ts` returns `{ host, label, line, timing, observed }`; `line` is at most 100 characters (`APPROVAL_LINE_MAX`). A host with nothing left for the user has no row (the new optional `applied` argument is how Phase 3 hides a tool the relay applies). `media/panel.js` draws one `li` per line and no list when there are no rows. `docs/policy/settings-control-contract.md` states the new rule.

## Tests

- Updated, not deleted: `test/approvals.test.ts`, `test/approvalApply.test.ts` (one short line per host, length bound, absent when no step, Codex line names "Custom (config.toml)", no row for an applied host), `test/package.test.ts` (icon paths, theme fills, packaged files).
- `npm run compile`: clean. `npx vitest run`: 50 files, 1228 passed, 4 skipped. `npm run verify:package`: 51 files, 51 required.

## Verification Expectation

- Icon render: see [icon-check.md](icon-check.md).
- Isolated profile (`scripts/live-check.js`, scratch user-data and extensions folders, scratch home): the packaged 0.9.0 build installed, the host ran in a trusted and an untrusted window and returned its view model. The scratch profile has no Claude Code or Codex extension, so it reports no approval rows at all; the approvals section's text is therefore exercised by the view-model and panel tests (real `panel.js` in a DOM), not by this run. This is stated here so it is not read as an observed row.

## CI Impact

Changed extension tests only. No new command, dependency, pipeline file or `scripts/ci/profiles.py` listing.
