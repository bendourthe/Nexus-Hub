# Phase 3 Evidence

**Version**: v4.15.8
**Phase**: 3, Codex Conversations
**Tasks**: T011 to T016

## T011 Feasibility

Recorded in `codex-feasibility.md`: no adapter needed for History or tab opening; the reviewed Refresh recipe does not match the installed Codex build; 0 of 2 correction attempts used.

## T012 History and Refresh

- `src/codexHistory.ts`: labels are escaped and stripped by `displayText` (codicon `$(name)` stays literal; control, invisible format and line-separator characters removed); descriptions must be a `YYYY-MM-DD` date or are empty; the index is read through `readRegularFileSync` with link refusal and an 8 MB cap; `codexProfile` accepts only the default profile or an absolute `CODEX_HOME`. Ids still must match the vendor uuid pattern, and titles are never used in the target URI.
- `src/extension.ts`: `activeCodexEditor` requires the focused group's selected tab to be a `chatgpt.conversationEditor` custom editor. Otherwise Refresh shows "No editor was changed." and never calls the provider. Without `nexusRefreshTab`, Refresh reports the unavailable build and no longer restarts Codex and refreshes all panels.
- `package.json`: Refresh is hidden from the command palette unless a Codex conversation editor is active (History stays available).
- `README.md`: History and Refresh behavior updated.

## T013 Tabs

`openCodexPanel` and `openCodexHistory` already open with `preview: false` and no replacement column. New tests prove two chosen ids produce two `vscode.openWith` calls with distinct URIs and no `viewColumn`, so the second never replaces the first. Reuse for a repeated id is VS Code's own same-URI behavior (native proof is Phase 5).

## T014 Adapter safety

`src/vendorUiInstall.ts`: install and restore now run under a per-receipt-directory exclusive lock (stale after 60 seconds, bounded wait of 10 seconds with no change on give-up), re-read the validated package manifest immediately before every write or restore, and accept an optional `beforeWrite` test seam. Existing file-hash rechecks, backup verification, idempotence and "restore only the exact recorded output" were already present and are unchanged.

## T015 Tests

- `codexHistory.test.ts` (11 tests): hostile labels, invisible and control characters, hostile ids and paths, profile isolation through real files (own versus another profile), relative `CODEX_HOME` refused, linked index refused, independent tabs.
- `vendorUiInstall.test.ts` (13 tests): update between validation and patching, between patching and recovery, between recovery validation and the restore write, four concurrent installs yielding one edit, a held lock giving up without change, a stale lock removed.
- `extension.test.ts` (27 tests): Refresh with no tab, a non-Codex tab, a Claude tab, an inactive group, an unadapted build, and the adapter call.
- `package.test.ts` (12 tests): History and Refresh title entries and palette gating.
- Not coverable here: qualified-build file modification tests (the recipe's original bytes are not in the repository), draft preservation, and interactive composers. Those need the native proof in Phase 5.

## T016 Checks

- `npm run compile --silent`: exit 0.
- `npx vitest run`: `Test Files  31 passed (31)`, `Tests  544 passed | 3 skipped (547)`.

## Open items

- D1 account boundary, D2 qualifying the installed Codex build and D3 unsent-draft preservation: see `codex-feasibility.md`.

## CI impact

None. No workflow, shard, script or dependency changed; edited tests are existing members of the extension suite.
