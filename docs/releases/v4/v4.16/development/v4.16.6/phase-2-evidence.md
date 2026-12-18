# v4.16.6 Phase 2 Evidence

Summary: commands and observed output for Phase 2 (Nexus-owned tab buttons), recorded 2026-12-17 in worktree `2026-12-17-v4166-control-hub`.

## Verification Expectation

An isolated VS Code (scratch user data, extensions folder and home) loaded the repository extension and the installed Codex 26.1212.42035 as development extensions. Through the extension API:

- `nexusHubSettings.openCodexTab` invoked twice: Codex conversation tabs 3 to 4, then 4 to 5, route `editor` (declared custom editor with a unique query).
- The feature state for `tab` read `codex: live (documented)` and `antigravity: live (undocumented)`; `tabNotes` carried both sentences.
- The Antigravity command, run twice through the same probe: tab count 0 to 1, then 1 to 0.
- The extension folders of Codex, Antigravity and Claude Code (18261 files) hashed identically before and after: `a673267b7d4c5a49b49162ef8fb38d3d094b3308a094e3785b05ecff52758d22`.

Details and the route table: `tab-routes.md`.

An earlier run in the same setup, with the command route first, showed that the view model carried no feature states when the Nexus engine could not run (the scratch home has no engine). That was fixed: the controller now computes the feature states and button keys on the failure path too, so the buttons do not depend on the engine.

## Commands

| Command | Result |
|---|---|
| `npm run compile` (extension) | passes |
| `npx vitest run` (extension) | 50 files, 1155 passed, 4 skipped |
| `npx vitest run test/tabButtons.test.ts test/package.test.ts test/extension.test.ts test/vendorUi.test.ts test/viewModel.test.ts` | passes |
| `npm run package`, `npm run verify:package` | recorded in Phase 5 with the final VSIX; Phase 1 values unchanged |

## Deviations

- Sub-task 2.4 asks for two entries of one command, each with its own tooltip. A menu entry takes its tooltip from the command title, so two ids share one handler: `nexusHubSettings.antigravityTab` ("Open Antigravity in a Tab (Nexus Hub)") and `nexusHubSettings.antigravityTabReturn` ("Return Antigravity to the Side Bar (Nexus Hub)").
- Route order is (B), chosen from the observation. `nexusHubSettings.openCodex` therefore opens a new tab per click too.
- The wording about hiding the vendor's button says "where it offers Hide": the VS Code page fetched on 2026-12-17 documents hiding for view and panel tool bars only (see `admission.md`).
- Visual rendering of the codicon icons `multiple-windows`, `layout-sidebar-right-off` and `layout-sidebar-right` was not observed (no screenshot tool in this run); it is a manual check.

## CI IMPACT

- New test file `test/tabButtons.test.ts` runs through the extension's existing coverage command. No new command, dependency or profile entry.
- No pipeline file changed; no remote CI.
