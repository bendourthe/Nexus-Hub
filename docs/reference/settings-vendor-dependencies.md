# Settings Vendor Dependencies

This living reference lists every place the Nexus Hub Settings extension depends on a Claude Code, Codex or Cursor build, and what happens when that build changes. Read it before adding a vendor feature, when a vendor update breaks something, and before raising `versions.json` or `qualified-builds.json`. It covers the dependency audit table, the failure rule, the Claude Fast mechanism, and the vendor-version gate (`npm run test:real-clients:latest`).

Claude Code and Codex update often, sometimes more than once a day. The rule is: use a documented interface where one exists, read the result back from the vendor, and when a vendor change breaks a step, say so in one short plain line instead of claiming success.

## Failure Rule

- A change is "in effect" only after the vendor's own read-back says so (`get_settings`, `thread/settings/updated`, the permission mode in `system/status`).
- A request the vendor does not answer is reported as `not changed: the vendor did not answer` after 5 seconds (9 seconds for `/fast`).
- A cosmetic step (a chat label redraw) never decides success. When it does not draw, the setting still applies on the next request.
- No relay code compares a vendor version number. The one protocol check is the shape of the first `initialize` answer: a Codex app-server with an unknown major version, or an answer that is not a control response, passes through untouched and the relay reports "live switching is unavailable".

## Audit Table

| Dependency | Why it exists | Documented alternative | Decision |
|---|---|---|---|
| `claudeCode.claudeProcessWrapper` and `chatgpt.cliExecutable` settings | The relay sits between the editor and the vendor process | These are the vendors' own settings | Keep. Rewritten at each activation, so a vendor update cannot drop them |
| Claude `--settings` JSON at launch (`env.CLAUDE_CODE_EFFORT_LEVEL` blanked, `fastMode`) | New chats start with the panel's value | The documented `--settings` flag | Keep |
| Claude `initialize`, `get_settings`, `apply_flag_settings`, `set_permission_mode` control requests | Change effort and approval mode in a chat that is already open, and read the result back | The Agent SDK control protocol | Keep. Every request has a 5 second answer limit and a read-back |
| Claude Fast through `apply_flag_settings` `fastMode` | Was the Fast on/off request until v4.16.11 | The `/fast` command | Replaced in relay generation 4. The flag does not switch the model or run the account checks that `/fast` runs |
| Claude Fast through the `/fast on` and `/fast off` slash command | What the vendor's own "Toggle fast mode" sends | Documented in the Claude Code fast mode page | Added. Costs no model call. Waits while a turn runs. Read back with `get_settings` |
| Synthetic `result` line to draw the Fast mark | Made the Fast mark follow the flag request | `/fast` makes the process send its own `result` with `fast_mode_state` | Removed. The relay writes no result line any more |
| `system/session_metadata` line to the client to redraw the effort label | The chat reads its applied settings when it sees this line (observed 2.1.353) | None: no interface redraws a label from outside | Keep as cosmetic. Sent without a session id when the chat has no message yet. Before this fix (v4.16.10 and v4.16.11) the line was skipped in such a chat, so the label stayed on the old value |
| `system/init` session id | Only the status record key and the Fast mark used it | None needed | No longer required for any behavior |
| Initialize hold (6 second cap) | The first effort is applied before the vendor reads it | None | Keep. Capped, and released untouched on any doubt |
| `system/init` and `system/status` `permissionMode` | Read the approval mode in effect | `permissionMode` in `init` is documented, `status` is observed | Keep. Used for read-back only |
| Pinned effort (`CLAUDE_CODE_EFFORT_LEVEL`, `effortLevel` in settings files) | A pin wins over the control channel | The documented environment variable and settings keys | Keep. A later change is reported as "Claude Code keeps X in this chat" |
| Codex app-server `thread/settings/update`, `thread/start`, `thread/resume`, `turn/start` overlays | Effort, Fast tier and approvals in open and new threads | The app-server protocol (experimental API flag) | Keep. Fields are named in `WRAPPER_CONTRACT`; unknown versions pass through |
| Codex Fast tier id (`priority`) | The tier that means Fast | `serviceTiers` in `model/list` | Keep. The catalog id is used when the vendor offers one |
| Codex approval fields that the client states on `thread/start`, `thread/resume` and `turn/start` | The client sends what its permission chip shows | None: no interface changes the chip from outside | Since v4.16.14 the relay replaces a stated value only with an equal or stricter one. A looser value goes through `thread/settings/update` |
| Codex saved permission pick and config cache in the webview (26.1218.51550) | They decide the labels of a view with no message | None found. A restricted `configRequirements/read` answer does override the saved pick after a refetch, but Codex's menu then shows that mode as disabled, and the pick returns when the restriction is lifted | Not used. See DF-211 and DF-212 |
| `~/.codex/models_cache.json` | Per-model effort levels | `model/list` | Fallback only. The documented request is used first |
| Vendor file patches by exact hash (`qualified-builds.json`: Claude 2.1.318, 2.1.332, Codex 26.1021 to 26.1209, Cursor 3.29.9) | Older builds could not be reached through the relay alone | None | Frozen. Add no entry. A build that is not listed is never patched, and the relay path works for it. Restore stays so an old patch can always be undone. Plan: delete the recipes in a later minor |
| Rig-only: `CLAUDE_CODE_SKIP_FAST_MODE_ORG_CHECK`, `CLAUDE_CODE_SKIP_FAST_MODE_NETWORK_ERRORS` | The test machine has no Anthropic account | Documented in the fast mode page ("behind proxies and LLM gateways") | Keep in the rig only |

## Claude Fast

Turn Fast on or off in Claude Code with the `/fast` command, the "Toggle fast mode" command of the VS Code extension, or `"fastMode": true` in the user settings file. The Nexus toggle now asks the chat's process for `/fast on` or `/fast off`, the same text the extension sends. The process answers with its own line ("Fast mode ON" or "Fast mode OFF") and a `result` with `fast_mode_state`, then Nexus reads `get_settings` to confirm.

- The line shows in the chat as it does for a person typing `/fast`.
- A chat that already matches the panel is sent nothing.
- Account rules come from the vendor: a subscription needs usage credits turned on ("Fast mode requires usage credits"), Team and Enterprise need an owner to enable it, and it runs on Opus 5.5 or Fable 5.2 (Opus 5.6 runs at standard speed while `/fast` shows ON). When the vendor refuses, the panel row shows `not changed:` followed by the vendor's own sentence.

## Vendor Version Gate

`npm run test:real-clients:latest` runs `owner-nomsg`, `owner-clean` and `owner-card` against three sets of vendor builds in the rig's own VS Code:

- `owner`: the versions found by folder name in the machine's `~/.vscode/extensions` (read only).
- `latest`: the newest stable marketplace builds of `anthropic.claude-code` and `openai.chatgpt` for win32-x64.
- `pinned`: the builds in `test/real-clients/versions.json`.

Results land in `<cache>/results/variants/<label>/`, with a summary in `<cache>/results/variants/summary.json`. The pinned builds are put back at the end. A failure on `latest` that does not appear on `pinned` is a vendor change: read the check name, fix the step or make it degrade with a plain line, and only then raise `versions.json`.
