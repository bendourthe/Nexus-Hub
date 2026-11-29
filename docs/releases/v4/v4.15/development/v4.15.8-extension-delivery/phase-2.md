# Phase 2 Evidence

**Version**: v4.15.8
**Phase**: 2, Alerts and Defaults
**Tasks**: T006, T007, T008, T009, T010

## Changes

- `extensions/nexus-hub-settings/src/installationDefaults.ts`: rewritten around a clean-profile test. Seeding happens only when neither `preferences.json` nor `session-defaults.json` exists and the provider has no explicit Fast choice. Existing files, valid or malformed, are never written; malformed files and unreadable provider settings are returned in an `InitializationResult` for feedback. Fast follows the provider's own setting when the Hub value is absent. Provider preferences are only read (`vendorFastState`), never written.
- `extensions/nexus-hub-settings/src/extension.ts`: `initializationNotices` turns the result into plain-language warnings, shown at activation and on workspace trust.
- `test/installationDefaults.test.ts` and `test/panel.test.ts`: new cases listed below.

## T006 and T007 Alert matrix

The host matrix (`alertProvidersForEditor`), scoped writes (`writeUsageAlert` with a scope) and the panel master already existed at the base. This phase added the missing proof at the real file boundary: `panel.test.ts` renders the real `panel.js`, applies each posted message through `writeUsageAlert` to a real temporary `usage-alerts.json`, and re-renders.

- VS Code with Claude on, Codex off, Copilot on: `2 of 3 enabled`, master `mixed`; clicks give `3 of 3` (true), `0 of 3` (false), `3 of 3` (true).
- The off-host flags in the same file (Cursor off, Gemini on) are byte-equal before and after the sequence.
- Cursor and Antigravity render one master button, no provider rows and no `x of y` count; the other providers' flags are unchanged after toggling.
- Accessible names: each VS Code row keeps its `aria-labelledby` label; the single-provider masters have exactly one button in the section.

## T008 Defaults rules

| State | Result |
|---|---|
| Neither Hub file, provider Fast off or absent | Medium, Fast off with a revision, tabs on (exclusive creation per file) |
| Neither Hub file, provider Fast on | Medium and tabs on; no `fastMode` written, so the provider's Fast on is kept |
| Neither Hub file, provider settings unreadable | Nothing written; reported as unresolved; retried at next start |
| Either Hub file exists (upgrade, partial) | Nothing written; Fast follows the provider |
| Any existing file malformed, non-object, oversized or a link | Preserved byte for byte and reported |
| File created by another editor between the check and the write | The other file wins (`wx` exclusive create) |

Precedence observed from source: Hub preference files, then the provider's own setting when `fastMode` is `null`. Initialization history is inferred from file presence; a profile where the user deleted both files counts as clean.

Assumption to verify on a real host: Codex Fast is read from a top-level `service_tier` of `fast` or `priority` in `config.toml`, the same ids the existing composer adapter treats as Fast. No Codex documentation was available to this run; the reader fails safe (a table-scoped key is ignored, a malformed Claude file is unobservable).

## T009 Tests

- `npx vitest run test/installationDefaults.test.ts`: 20 passed.
- `npx vitest run test/panel.test.ts`: 47 passed.
- `npm run compile --silent`: exit 0.
- `npx vitest run` (whole extension): `Test Files  31 passed (31)`, `Tests  530 passed | 3 skipped (533)`.
- Boundary exercise: the compiled `out/installationDefaults.js` ran against five sandboxed temporary homes; the clean, clean-with-Fast-on, partial-upgrade-with-Fast-on, malformed and unobservable-provider cases produced the table above. The partial-upgrade case left `preferences.json` byte-equal and created no session file.

## CI impact

None. No workflow, shard, script or dependency changed. The edited test files are existing members of the extension's own `vitest` suite.
