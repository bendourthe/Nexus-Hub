# Approval Modes Phase 4

**Version**: v4.15.10
**Phase**: 4, Settings Panel
**Base**: Phase 3 commit on `feat/v4.15.10-approval-modes`
**Worktree**: `~/.worktrees/nexus-hub-a564dd4d/v4.15.10`

## Subtasks

| Task | Outcome |
|---|---|
| T032 | `src/types.ts` (`ApprovalsReport`, optional `ShowReport.approvals`), `src/viewModel.ts` (`approvalsView`, `approvalsConfirmText`, `ViewModel.approvals`), `src/messages.ts` (a `set` for control `approvals` is allowlisted from the show report's own `approvals` object: three values, no tool, refused when read-only or when the engine reports no approvals), `src/controller.ts` (approvals-specific confirmation text; the existing dry-run, token, real-write sequence in `doSet` is unchanged), `src/statusBar.ts` (an `Approvals` line in the tooltip). Fixtures `test/fixtures/approvals-auto.json` and `approvals-fallback.json` were captured from the real engine (`nexus_hub_cli.py settings show --json`). |
| T033 | `media/panel.js` and `media/panel.css`: an "Approval mode" section above the guardrail switches, built with DOM methods and `textContent`, a radio group reachable by keyboard (arrow keys move and select), a polite live status line, an "Apply to host tools" action while the host posture differs, a per-tool details list, and the "Acting as Manual: <reason>" state with no selected option. The content security policy in `settingsView.ts` is unchanged. |
| T034 | Partly done. Version bumped to 0.8.13 (`package.json`, `package-lock.json`); `npm run compile`, `npm run package` (VSIX 0.8.13, 43 files) and `npm run verify:package` pass. Installing the VSIX into Cursor and exercising the panel in a live window was not done: it changes the maintainer's editor profile and needs a person. |

Tests: `test/approvals.test.ts` (23 cases: view model, confirmation text, message validation, panel DOM and posts, controller confirm-then-write, decline, stricter-needs-nobody). Full run: 579 passed, 9 failed, 3 skipped. The 9 failures are all in `test/liveEffort.test.ts` (`prepareWindowsRuntime`) and fail identically on the untouched base (9 failed, 556 passed).

Rendered check: the real `panel.js` and `panel.css` were run in headless Edge with a model built by the compiled view model from the captured fixtures, with every other section hidden. At a 340 px layout width the three options and the status line wrap with no overflow; at 900 px they sit in the normal column. Captures: `panel-auto-narrow.png`, `panel-fallback-900.png` in the session scratchpad (not committed). A capture of the installed extension (T034) is still owed.

## Plan delta

Disposition: the section reads the engine's `approvals` object because Phase 2 handles `approvals` beside the vendor catalog, so there is no `explain-approvals.json` fixture (the plan named one). The per-tool lines are built from the posture rows already in `show`: a tool whose posture rows are all Not-Settable reads "cannot be set (<engine reason>)". The "guard missing" text is a fixed sentence on the Fully automated option, because the engine reports the guard for the guarded host only; the panel cannot name the current host.

## CI impact

New fixtures and one new test file in the existing extension test job; no new command, dependency or launch.
