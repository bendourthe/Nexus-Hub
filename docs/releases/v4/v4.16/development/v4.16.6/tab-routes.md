# v4.16.6 Codex Tab Route Decision

Summary: observation of two routes that open a Codex conversation in an editor tab without changing Codex, on the installed build, and the route order chosen from it (sub-task 2.1). Read it before changing `src/tabButtons.ts`.

## Setup

- Date: 2026-12-17. Host: VS Code (stable, user install) started with a scratch `--user-data-dir`, a scratch `--extensions-dir`, scratch `HOME` and `USERPROFILE`, and the repository extension plus the installed Codex 26.1212.42035 (win32-x64) and Antigravity 1.14.0 folders passed as `--extensionDevelopmentPath`. No extension was installed into the real profile.
- Instrument: a throwaway extension-host test runner (kept in a scratch folder, deleted afterwards) that calls each route and reads `vscode.window.tabGroups` after 3.5 seconds.
- A hash of every file under the Codex, Antigravity and Claude Code extension folders (18261 files) was identical before and after the run: `a673267b7d4c5a49b49162ef8fb38d3d094b3308a094e3785b05ecff52758d22`.

## Observation

| Step | Route | Codex conversation tabs before | after | Editor groups used |
|---|---|---|---|---|
| A1 | `chatgpt.newCodexPanel` | 0 | 1 | 1 |
| A2 | `chatgpt.newCodexPanel` again | 1 | 1 | 1 |
| B1 | `vscode.openWith` on `chatgpt.conversationEditor`, route `openai-codex://route/extension/panel/new` | 1 | 1 | 1 |
| B2 | same, again | 1 | 1 | 1 |
| B3 | same route with a unique query (`?nexus=<time>`) | 1 | 2 | 1, 2 |
| B4 | same route with another unique query | 2 | 3 | 1, 2, 3 |

- The documented command opens a conversation editor, and a second call returns to the existing one instead of opening a second tab.
- The declared custom editor with the plain route behaves the same way.
- A unique query changes the result: every call opens one new tab, placed beside the current editor (`ViewColumn.Beside`), so each click adds an editor group.

## Decision

Options: (A) documented command first, declared editor second; (B) declared editor with a unique query first, documented command second.

The rule in the plan says to prefer the documented command when it opens one new tab per call. It does not (A2), so option (B) is chosen: `CODEX_ROUTE_ORDER = ["editor", "command"]` in `src/tabButtons.ts`. The command remains the second route, so a build that declares no conversation editor still opens one tab.

Consequence: the runtime id `nexusHubSettings.openCodex` (contributed by the Codex manifest edit on listed builds) now also opens a new tab per click, where it used to return to the first one. This is the plan's condition 1 behavior ("opens a Codex conversation in an editor tab") and is listed for the owner's live check.

## Result Of The Final Handler

With the packaged handler `nexusHubSettings.openCodexTab` in the same scratch window: click 1 took the count from 3 to 4, click 2 from 4 to 5 (3.8 and 4.1 seconds including the confirmation wait). An earlier run, made while the command route was first, spent 13.4 and 11.5 seconds and added no tab, because both routes reused the first tab and fell through to the side bar. That run is why the order changed.

## Antigravity (sub-task 2.4)

`antigravity.moveBetweenEditorAndSidebar` was registered by Antigravity 1.14.0 in the scratch window. Run once: the Antigravity webview tab count (view type ending `jetski-web.editor`) went 0 to 1; run again: 1 to 0. The command opens the chat in a tab and returns it, so condition 2 is met on this build. The vendor does not document the command, so it stays behind a run-time probe.
