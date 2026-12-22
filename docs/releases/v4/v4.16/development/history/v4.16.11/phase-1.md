# v4.16.11 Phase 1: Owner acceptance fixes and gate

Recorded 2026-12-21 in worktree `2026-12-20-settings-owner-acceptance-fixes`.

## Done

- Panel: the card opens at the click before the engine is asked, no "Applying" before approval, rated card with colored dots, spinner at the click, Cancel restores at once, no second Fast card (`d4bada4b4`, `53e4741fc`, `6d50f74dc`).
- Activation and relay: the earlier launch folder is re-pointed at this build's relay first, so one reload is enough after an upgrade; Codex Auto asks for "Approve for me" and Claude Code shows Fast in an open chat (relay generation 3); one confirmation applies in every open window (`d4bada4b4`, `53e4741fc`, `989631fc1`, `c711a8045`).
- Owner acceptance gate: `owner-clean`, `owner-upgrade`, `owner-multiwindow`, `owner-card`, `owner-pin` and the Cursor and Antigravity host scenarios (`699953be4`, `3ed8b822a`, `989631fc1`, `6d50f74dc`, `5ebf8ebf4`, `b8a9ce2ec`).
- Settings extension 0.10.3.

## Not done

- Automatic refresh of the chat views: built, measured and removed, because a Codex editor tab loses its conversation and unsent draft on a webview reload.
- New-chat labels in an already-open Claude "New Session" or Codex side-bar view, a person's saved Codex mode, Cursor's own agent on 3.33.23 and the Antigravity agent, and multi-window outside VS Code (DF-211 to DF-214).

## Host table

| Editor | `owner-clean` passed | failed |
|---|---|---|
| VS Code 1.151.1 | 94 | 13 |
| Cursor 3.33.23 | 94 | 13 |
| Antigravity IDE 1.107.0 | 94 | 13 |

Multi-window (VS Code): 50 passed, 0 failed.

## CI impact

Changed extension source and tests, plus the unpackaged `test/real-clients/` folder. No pipeline file changed and the gate is not wired into CI.
