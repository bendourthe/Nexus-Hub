# Vendor Capability Matrix

Summary: which mechanism Nexus-Hub uses for each feature it offers inside Codex, Claude Code and Cursor, per operating system, with the official source behind each verdict and the test that holds it. Read it before changing `extensions/nexus-hub-settings` (the wrapper, the adapters, the Refresh and Restart buttons) and before claiming a feature works on a platform. Key topics: three layers (official control, wrapper process, qualified code patch), effort, Fast mode, Fast mode keys, Tabs, Refresh, Restart, Approvals, Fast and approvals in open and new chats (the relay and its grants), Usage Monitoring, the source of the value in effect,  vendor binary locations, the Cursor uninstall hook, and what is not verified.

Verified on 2026-12-03 for plan v4.15.20. Re-verify the sources when a vendor changes its settings or protocol documentation. Why the design has three layers, and what it was chosen over: [decision record](../decisions/implemented/architecture/2026-12-02-three-layer-vendor-integration.md).

## Layers

- **Layer 1, official control:** a setting, flag or command the vendor documents. Nexus-Hub writes or runs it and says when it applies.
- **Layer 2, wrapper process:** the vendor's native process is started through the launch setting the vendor's extension documents (`claudeCode.claudeProcessWrapper`, `chatgpt.cliExecutable`). The wrapper edits no vendor file, finds the vendor binary at every start, and changes only what `WRAPPER_CONTRACT` in `liveEffortProxy.ts` lists.
- **Layer 3, qualified code patch:** a change to a vendor file, only on a build named in `qualified-builds.json`, always with a receipt and always undoable. On any other build the feature is `pending for <build>`.

A layer 1 or layer 2 verdict below rests on a fetched official document or the vendor's own published source. Where none was found the row is layer 3 or "not offered", and the reason is stated.

## Sources

| Id | Source | What it states |
|---|---|---|
| S1 | https://code.claude.com/docs/en/settings | `effortLevel` and `modelSettings` are read once at session start; `--settings` applies for one session above user, project and local files; `~/.claude/settings.json` is the user file (`%USERPROFILE%\.claude` on Windows, `CLAUDE_CONFIG_DIR` moves it) |
| S2 | https://code.claude.com/docs/en/settings-reference | `effortLevel` is `low`, `medium`, `high` or `xhigh`; `--effort` and `CLAUDE_CODE_EFFORT_LEVEL` override it for one session; `fastMode` is a Boolean key |
| S3 | https://code.claude.com/docs/en/vs-code | `claudeProcessWrapper`: "Executable used to launch the Claude process. The bundled binary path is passed as an argument when present."; reloads are done with `Developer: Reload Window` |
| S4 | https://code.claude.com/docs/en/agent-sdk/typescript | `applyFlagSettings(settings)`: "Merges settings into the session's flag settings layer at runtime (only available in streaming input mode)"; `effortLevel` is applied by the next turn and `fastMode` on the next turn; `reinitialize()` re-sends the `initialize` control request |
| S5 | https://code.claude.com/docs/en/fast-mode | `/fast`, the `fastMode` user setting, and `--settings '{"fastMode": true}'`; a change takes effect from the next turn |
| S6 | https://learn.chatgpt.com/docs/developer-settings?surface=ide (redirect from https://developers.openai.com/codex/ide/settings) | `chatgpt.cliExecutable`: "Development only: Set the path to the Codex CLI executable", with the warning that overriding the bundled executable "can prevent parts of the extension from working"; `--config model_reasoning_effort` |
| S7 | https://learn.chatgpt.com/docs/app-server (redirect from https://developers.openai.com/codex/app-server) | `codex app-server` speaks newline-delimited JSON on stdio; `initialize` takes `clientInfo` and returns a user agent string; `turn/start` accepts `effort`; `model/list` returns `supportedReasoningEfforts` and `defaultReasoningEffort`. No protocol version field |
| S8 | https://raw.githubusercontent.com/openai/codex/main/codex-rs/app-server/README.md | `thread/settings/update` "changes the selection for future turns without affecting the running turn"; `thread/settings/updated` "reports effective changes" |
| S9 | https://raw.githubusercontent.com/microsoft/vscode/main/src/vs/workbench/contrib/webviewPanel/browser/webviewCommands.ts and `nativeExtensionService.ts` under `src/vs/workbench/services/extensions/` (`electron-browser` on `main`, `electron-sandbox` on `release/1.85`) | `workbench.action.webview.reloadWebviewAction` reloads every webview; `workbench.action.restartExtensionHost` stops and starts the extension hosts. Both exist on `release/1.85` |
| S10 | https://code.visualstudio.com/api/references/extension-manifest | `vscode:uninstall` runs "when the extension is completely uninstalled from VS Code which is when VS Code is restarted (shutdown and start) after the extension is uninstalled"; Node scripts only |

All fetched on 2026-12-03, except S11 to S13, fetched on 2026-12-18 for plan v4.16.7.

| Id | Source | What it states |
|---|---|---|
| S11 | https://learn.chatgpt.com/docs/config-file/config-reference | `service_tier`: "Use `fast` or another tier advertised by the active model; `fast` maps to the request value `priority`." |
| S12 | https://learn.chatgpt.com/docs/permission-modes | The Codex permissions control lists Ask for approval, Approve for me, Full access and Custom (config.toml); Custom (config.toml) is described as "Uses permissions defined in config.toml". The page does not say whether the other modes ignore config.toml values |
| S13 | https://antigravity.google/docs/ide/extensions/vscode/ | The extension is `Google.google-antigravity`; it installs the local `agy` backend on first launch. The page documents no exports and no usage API |

## Limits of the Verdicts

- **Codex effort on an open thread:** S8 documents `thread/settings/update` and its `thread/settings/updated` notification; the `effort` parameter is documented for `turn/start` (S7) and was not found for `thread/settings/update` in the fetched text. The wrapper therefore treats the change as applied only when the vendor reports that value back, and otherwise shows that the session has not acknowledged it.
- **Claude Code wire names:** S4 documents the SDK method `applyFlagSettings`; the control request names the wrapper sends (`apply_flag_settings`, and `get_settings` for the read-back) are not on a documentation page. The wrapper claims a live change only after the read-back matches.
- **`chatgpt.cliExecutable`:** the vendor documents it as a development-only setting (S6). Nexus-Hub uses it as the documented way to start the Codex process through a wrapper and resets it with `Nexus-Hub: Undo vendor changes`.
- **Protocol versions:** neither vendor documents a protocol version. The wrapper checks the `initialize` response instead: Codex must return a `userAgent` whose app-server major version is in `KNOWN_CODEX_MAJORS` (0 today), and Claude Code must answer with a `control_response`. Anything else passes through unchanged and the panel says live switching is unavailable.
- **Cursor:** no official Cursor document for effort, Fast mode, Refresh, Restart or uninstall hooks was reachable on 2026-12-03. `https://cursor.com/docs/configuration/extensions` and `https://cursor.com/docs/models` redirected to pages on another host that do not cover these controls. Cursor rows are layer 3 or "not offered".

## Vendor Binary Locations

The wrapper finds the binary in the newest installed vendor folder for the running platform and architecture at every start (`resolveVendorBinary`). No vendor path is stored.

| Vendor | Platform | Path inside the extension folder | Status |
|---|---|---|---|
| Codex | Windows x64 | `bin/windows-x86_64/codex.exe` | Observed in `openai.chatgpt-26.1123.101703-win32-x64` |
| Codex | Windows arm64 | `bin/windows-aarch64/codex.exe` | Not observed |
| Codex | macOS arm64 | `bin/macos-aarch64/codex` | Observed in the Open VSX package `openai.chatgpt` 26.51123.101703 for `darwin-arm64` (member list read on 2026-12-03) |
| Codex | macOS x64 | `bin/macos-x86_64/codex` | Observed in the Open VSX package 26.51123.101703 for `darwin-x64` |
| Codex | Linux x64 | `bin/linux-x86_64/codex` | Observed in the Open VSX package 26.51123.101703 for `linux-x64` |
| Codex | Linux arm64 | `bin/linux-aarch64/codex` | Not observed |
| Claude Code | Windows x64 | `resources/native-binary/claude.exe` | Observed in `anthropic.claude-code-2.1.335-win32-x64` |
| Claude Code | macOS and Linux, x64 and arm64 | `resources/native-binary/claude` | Not observed |
| Cursor | every platform | none: the Agent runs inside the application | No wrapper is possible |

The Windows arm64 and Linux arm64 packages were not inspected. For a path that was not observed, the wrapper also accepts the only `bin/<folder>/codex` in the newest Codex folder, and otherwise fails with the expected path. Claude Code passes its bundled binary path to the wrapper as the first argument (S3), so the lookup is only a fallback there. Folder names follow the editor's platform targets, for example `-win32-x64`, `-darwin-arm64`, `-linux-x64`.

## Matrix

"Next session" means the text the panel shows: "Applies at the next session." A live change is stated only for sessions that confirmed it by read-back.

### Effort

| Vendor | OS | Layer | Mechanism | Source | Test |
|---|---|---|---|---|---|
| Claude Code | Windows | 1 and 2 | New sessions: `effortLevel` in the user settings file, written by the settings engine. Connected sessions: wrapper, `applyFlagSettings` with read-back; `--settings` at launch | S1, S2, S3, S4 | `liveEffort.test.ts`, `liveEffortProxy.test.ts`, `wrapperContract.test.ts` <!-- promise:vendor-claude-windows-effort --> |
| Claude Code | macOS | 1 and 2 | Same; the launcher is a shell script | S1, S2, S3, S4 | `liveEffort.test.ts` "the wrapper on macOS and Linux" <!-- promise:vendor-claude-macos-effort --> |
| Claude Code | Linux | 1 and 2 | Same; the launcher is a shell script | S1, S2, S3, S4 | `liveEffort.test.ts` "the wrapper on macOS and Linux" <!-- promise:vendor-claude-linux-effort --> |
| Codex | Windows | 1 and 2 | New sessions: `model_reasoning_effort` in `config.toml`, written by the settings engine. Connected sessions: wrapper on the app-server protocol (`thread/start` config, `thread/settings/update`), read-back from `thread/settings/updated` | S6, S7, S8 | `wrapperUpdate.test.ts`, `wrapperContract.test.ts` <!-- promise:vendor-codex-windows-effort --> |
| Codex | macOS | 1 and 2 | Same; the launcher is a shell script | S6, S7, S8 | `wrapperUpdate.test.ts`, `liveEffort.test.ts` <!-- promise:vendor-codex-macos-effort --> |
| Codex | Linux | 1 and 2 | Same; the launcher is a shell script | S6, S7, S8 | `wrapperUpdate.test.ts`, `liveEffort.test.ts` <!-- promise:vendor-codex-linux-effort --> |
| Cursor | Windows | 3 | Workbench adapter on Cursor 3.29.9 only | None found: no documented effort setter | `cursorEffort.test.ts`, `vendorUiInstall.test.ts` <!-- promise:vendor-cursor-windows-effort --> |
| Cursor | macOS | Not offered | Adapters are installed on Windows only | None found | `vendorUi.test.ts` "does not install adapters on darwin" <!-- promise:vendor-cursor-macos-effort --> |
| Cursor | Linux | Not offered | Adapters are installed on Windows only | None found | `vendorUi.test.ts` "does not install adapters on linux" <!-- promise:vendor-cursor-linux-effort --> |

**Value in effect (v4.16.6).** The panel shows requested, acknowledged and in effect as three separate values per session. The relay records them in a status record under `~/.nexus-hub/live-effort/sessions/`: Claude Code from a host `apply_flag_settings` request and the read-only `get_settings` answer (`applied.effort`); Codex from the `effort` its client sends on `turn/start` (documented) and `thread/settings/updated` (undocumented, read only when the field is present). A relay status record is a file any process running as the same user can write, so it is display data and no security claim is derived from it. An acknowledgment is never labeled as in effect, and the vendor's own label in an open chat may lag. Tests: `liveEffortProxy.test.ts` "effective value per session".

### Fast Mode

| Vendor | OS | Layer | Mechanism | Source | Test |
|---|---|---|---|---|---|
| Claude Code | Windows | 2 and 3 | New Claude processes: `fastMode` in the wrapper's launch `--settings` (next session). Open conversations: adapter on a qualified build | S2, S5 for the launch setting. S4 documents `applyFlagSettings({fastMode})`, but a wrapper has no documented read-back that does not re-send `initialize`, so the live change stays on the adapter | `liveEffortProxy.test.ts`, `vendorFastMode.test.ts` <!-- promise:vendor-claude-windows-fast-mode --> |
| Claude Code | macOS | 2 | Launch `--settings` only (next session) | S2, S5 | `liveEffortProxy.test.ts` "adds configured Claude startup speed" <!-- promise:vendor-claude-macos-fast-mode --> |
| Claude Code | Linux | 2 | Launch `--settings` only (next session) | S2, S5 | `liveEffortProxy.test.ts` "adds configured Claude startup speed" <!-- promise:vendor-claude-linux-fast-mode --> |
| Codex | Windows | 3 | Adapter on a qualified build | None found: no service tier control in S6 or S7 | `vendorFastMode.test.ts` <!-- promise:vendor-codex-windows-fast-mode --> |
| Codex | macOS | Not offered | Adapters are installed on Windows only | None found | `vendorUi.test.ts` <!-- promise:vendor-codex-macos-fast-mode --> |
| Codex | Linux | Not offered | Adapters are installed on Windows only | None found | `vendorUi.test.ts` <!-- promise:vendor-codex-linux-fast-mode --> |
| Cursor | Windows | 3 | Workbench adapter on Cursor 3.29.9 only | None found | `cursorEffort.test.ts` <!-- promise:vendor-cursor-windows-fast-mode --> |
| Cursor | macOS | Not offered | Adapters are installed on Windows only | None found | `vendorUi.test.ts` <!-- promise:vendor-cursor-macos-fast-mode --> |
| Cursor | Linux | Not offered | Adapters are installed on Windows only | None found | `vendorUi.test.ts` <!-- promise:vendor-cursor-linux-fast-mode --> |

### Tabs

| Vendor | Layer | Mechanism | Source | Test |
|---|---|---|---|---|
| Codex | 1 (documented) | The Nexus title-bar button `nexusHubSettings.openCodexTab` opens the `chatgpt.conversationEditor` custom editor the Codex manifest declares, with a unique query so each click opens one tab; the documented command `chatgpt.newCodexPanel` is the second route. Each result is confirmed through the editor tab API. No Codex file changes. | Codex IDE commands page (`chatgpt.newCodexPanel`, `chatgpt.openSidebar`), fetched 2026-12-17 | `tabButtons.test.ts` |
| Codex | 3 (qualified patch) | On a listed build the manifest edit (`codex-tab-menu`) routes Codex's own button to a tab; the Nexus button then hides. | `qualified-builds.json` | `vendorUiInstall.test.ts` |
| Antigravity | Undocumented | `antigravity.moveBetweenEditorAndSidebar`, run only when the extension registers it, confirmed through the tab API. The vendor does not document it; when it is absent the state is Manual. | None found: the Marketplace page documents no such command (2026-12-17); observed working on Antigravity 1.14.0 | `tabButtons.test.ts` |
| Claude Code | 1 | `claudeCode.preferredLocation` for new conversations; no Nexus button. | S1 | `featureState.test.ts` |
| Cursor | Not offered | None found. | None found | None |

Codex 26.1212 observation (2026-12-17): the documented command returns to the first tab on a second call; a unique query opens one tab per call. Route order and numbers: `docs/releases/v4/v4.16/development/v4.16.6/tab-routes.md`.

### Refresh

| Vendor | OS | Layer | Mechanism | Source | Test |
|---|---|---|---|---|---|
| Codex | Windows | 3, else 1 | Single-tab refresh through the adapter on a qualified build; otherwise `workbench.action.webview.reloadWebviewAction` behind a confirmation that says every webview reloads | S9 for the command. No vendor control for one tab | `extension.test.ts` "refreshes only the focused Codex tab" <!-- promise:vendor-codex-windows-refresh --> |
| Codex | macOS | 1 | The editor command behind the same confirmation | S9 | `extension.test.ts` <!-- promise:vendor-codex-macos-refresh --> |
| Codex | Linux | 1 | The editor command behind the same confirmation | S9 | `extension.test.ts` <!-- promise:vendor-codex-linux-refresh --> |
| Claude Code | Windows | Not offered | Nexus-Hub has no Refresh for Claude Code | None needed | None <!-- promise:vendor-claude-windows-refresh --> |
| Claude Code | macOS | Not offered | Same | None needed | None <!-- promise:vendor-claude-macos-refresh --> |
| Claude Code | Linux | Not offered | Same | None needed | None <!-- promise:vendor-claude-linux-refresh --> |
| Cursor | Windows | Not offered | Nexus-Hub has no Refresh for Cursor's Agent | None needed | None <!-- promise:vendor-cursor-windows-refresh --> |
| Cursor | macOS | Not offered | Same | None needed | None <!-- promise:vendor-cursor-macos-refresh --> |
| Cursor | Linux | Not offered | Same | None needed | None <!-- promise:vendor-cursor-linux-refresh --> |

### Restart

| Vendor | OS | Layer | Mechanism | Source | Test |
|---|---|---|---|---|---|
| Codex | Windows | 3, else 1 | Codex-only restart through the adapter or a qualified recovery recipe; otherwise `workbench.action.restartExtensionHost` behind a confirmation that says every extension restarts | S9 for the command. No vendor control for a provider-only restart | `extension.test.ts` "offers the whole-window restart" <!-- promise:vendor-codex-windows-restart --> |
| Codex | macOS | 1 | The editor command behind the same confirmation | S9 | `extension.test.ts` <!-- promise:vendor-codex-macos-restart --> |
| Codex | Linux | 1 | The editor command behind the same confirmation | S9 | `extension.test.ts` <!-- promise:vendor-codex-linux-restart --> |
| Claude Code | Windows | 3, else 1 | Claude-only restart through the adapter or a qualified recovery recipe; otherwise the editor command behind the confirmation | S9; S3 documents only `Developer: Reload Window` | `extension.test.ts` <!-- promise:vendor-claude-windows-restart --> |
| Claude Code | macOS | 1 | The editor command behind the same confirmation | S9 | `extension.test.ts` <!-- promise:vendor-claude-macos-restart --> |
| Claude Code | Linux | 1 | The editor command behind the same confirmation | S9 | `extension.test.ts` <!-- promise:vendor-claude-linux-restart --> |
| Cursor | Windows | Not offered | The panel has no Extensions section in Cursor | None needed | `editorCapabilities.test.ts` <!-- promise:vendor-cursor-windows-restart --> |
| Cursor | macOS | Not offered | Same | None needed | `editorCapabilities.test.ts` <!-- promise:vendor-cursor-macos-restart --> |
| Cursor | Linux | Not offered | Same | None needed | `editorCapabilities.test.ts` <!-- promise:vendor-cursor-linux-restart --> |

### Fast Mode Keys

Delivered by v4.16.7. The `fast` control of `nexus-hub settings` writes the documented keys for new sessions: `fastMode` (a boolean in `~/.claude/settings.json`, S2 and S5) and `service_tier` (`fast`, in `~/.codex/config.toml`, S11). The Nexus value lives in `~/.nexus-hub/preferences.json` (`default_fast`). Turning Fast on needs a person present (terminal or panel confirmation), and the approval-mode guard stops an agent tool call from running the command or writing the Nexus files on Claude Code. Both vendor rows are admitted on the documentation alone and read "Next session, documented, not yet observed". The vendor documents limits that the panel repeats: the model must support Fast, it draws on usage credits, on Fable 5.2 the setting alone has no effect until `/fast` is typed in the session (the panel reads Manual), and a managed `fastMode: false` or `fastModePerSessionOptIn: true` overrides it. Fast in open sessions through the relay is not offered (DF-145 stays open); the adapter rows above are unchanged.

### Approvals

Delivered by v4.16.7. The panel shows one approval row per installed host: what Nexus Hub wrote, when it applies and the step left to the user. Claude Code follows `claudeCode.initialPermissionMode` and `permissions.defaultMode` for new conversations (an open conversation keeps its mode there; since v4.16.8 the relay changes it, see the next section). Codex reads `approval_policy` and `sandbox_mode` from `config.toml` when the user selects Custom (config.toml) in its permissions control (S12), which Nexus Hub cannot select. Cursor and the Antigravity IDE take the mode from their own interface; only their command-line files are written where they exist. No hook answers a vendor permission request with allow; see [the decision record](../decisions/proposed/policy/2026-12-17-approval-rows-without-allow-hooks.md). A row reads "Observed" only for a host with a dated observation that a person recorded here; none is recorded yet.

### Fast and Approvals in Open and New Chats

Delivered by v4.16.8 (layer 2, the relay; verified 2026-12-18 on Claude Code 2.1.353 and the Codex app-server 0.179.0-alpha.5.1 in a scratch home, with no model request). The relay changes only the fields `WRAPPER_CONTRACT` lists: Claude Code `apply_flag_settings` with `fastMode` (read back by `get_settings` `effective.fastMode`) and `set_permission_mode` (read from the response, the `initialize` answer's `current_permission_mode`, and the `system` `init` and `status` messages); Codex `thread/settings/update` with `serviceTier` (`priority` for Fast, `null` for off), `approvalPolicy` and `sandboxPolicy` (read back from `thread/settings/updated`), and an overlay of `approvalPolicy`, `sandbox` and `sandboxPolicy` on the client's own `thread/start`, `thread/resume` and `turn/start`. Sources: https://code.claude.com/docs/en/agent-sdk/typescript (`setPermissionMode`, `applyFlagSettings`, `SDKSystemMessage` `permissionMode`) and the app-server schema in https://github.com/openai/codex (`ThreadSettingsUpdateParams`, `ThreadSettings`, `AskForApproval`, `TurnStartParams`; `thread/settings/update` is marked experimental, and a client that did not enable the experimental API at `initialize` is refused). A stricter value applies with no window; a looser value needs a grant signed in the extension host after a click ([decision record](../decisions/proposed/policy/2026-12-18-live-relay-for-fast-and-approvals.md), design in `docs/releases/v4/v4.16/development/v4.16.8/channel-design.md`). A change reaches a chat on its next turn; a chat the relay does not control is shown as "not controlled by Nexus" and keeps its value. Tests: `liveFields.test.ts`, `grants.test.ts`, `liveApprovals.test.ts`, `liveRelayEndToEnd.test.ts`, `wrapperContract.test.ts`. A billed-speed check stays a human check under a recorded spend decision (MT-36).

Limits, stated so the row is not read as more than it is: (a) a change to a Codex chat that is already open is sent only when the Codex client enabled the experimental API at `initialize`; the relay does not negotiate it, so otherwise that chat follows only through the overlay of its next `thread/start`, `thread/resume` or `turn/start` and the row names the reason (DF-206). (b) No live Codex `turn/start` was observed, because that needs a model request; the fields of each permissions preset come from the installed client's code and the stable schema, and the swap of the `:read-only`, `:workspace` and `:danger-full-access` profiles is unobserved (DF-207). (c) The approval guard matches text and runs on Claude Code only: a path built in pieces, a script that writes it, an agent inside Codex, and a link target the PowerShell sibling does not resolve are accepted residual risks (DF-208). (d) The vendor's own effort label is shown and owned by the vendor; Nexus shows requested, acknowledged and in effect per chat and does not claim to change the label.

### Usage Monitoring

Delivered by v4.16.7. The Gemini usage monitor installs into VS Code when that profile has `google.google-antigravity` (S13), and reads usage on the local machine through that extension's exports with the same loopback `GetUserStatus` check the Antigravity IDE path uses. The vendor page documents no exports, so the monitor shows an unavailable state with its reason whenever it cannot verify them. It starts no external program on that host and does not use the `agy` command-line program, because an agent can replace that program file. Process discovery stays limited to Antigravity hosts.

## Per-Recipe Qualification

`scripts/vendor_qualify.py` derives each recipe of a build on its own: the Codex menu recipe from the manifest alone, the exact adapter from its two files, and a failed anchor for one recipe no longer removes another from the proposed entry. A candidate lists the recipes that passed and, for each, the hash of the whole file it changes (the manifest for `codex-tab-menu`); `failed` names every recipe that did not pass and the anchor. A menu-only entry installs the menu edit and nothing else. No rule of the list is loosened.

## Uninstall Hook

| Editor | Verdict | Source |
|---|---|---|
| VS Code | Runs `scripts/uninstall-restore.js` when the editor restarts after the extension is fully uninstalled; plain Node, no editor API | S10 |
| Cursor | No official statement found. Treat the hook as best effort; `Nexus-Hub: Undo vendor changes` is the supported path before uninstalling in Cursor | None found on 2026-12-03 |

In both editors the launch settings cannot be reset by the hook. Their previous values are mirrored in `~/.nexus-hub/native-ui/wrapper-settings.json`, and the wrapper passes everything through unchanged once the extension is gone.

## Known Limits

- The connection check that names a vendor process started without the wrapper exists on Windows only; on macOS and Linux the panel counts only sessions that report through the wrapper.
- The four qualified Codex and Claude Code adapters keep the code that also writes the effort inside the vendor process (owner decision, 2026-12-03). That write is the adapter's own guard for the picker display: without it the picker could show an effort no session confirmed when the wrapper is not connected, for example behind a user's own launch wrapper. Removing it changes code injected into the vendor process, and that change cannot be verified against a running vendor build in this repository's tests.

## Qualification

- **Only source:** `extensions/nexus-hub-settings/qualified-builds.json`, shipped inside the extension. Each entry names the vendor, the version its manifest states, the registry or source, the platform target, the hash of every file a recipe may change, and the recipe ids. An installed build gets only the recipes of the entries whose file hashes match it. No list is downloaded at run time.
- **Codex and Claude Code:** `.github/workflows/vendor-canary.yml` runs daily. Its first job has no write permission and no secret; it reads the newest package of each registry (Marketplace, Open VSX) and platform target (`win32-x64`, `darwin-arm64`, `darwin-x64`, `linux-x64`) and runs `scripts/vendor_qualify.py`. Its second job never reads vendor code; it opens one pull request per vendor against `develop` from the validated candidates, and an issue naming each build and the anchor that failed. Both jobs work on `develop`. A merged pull request ships through a patch release.
- **Cursor:** the maintainer runs `extensions/nexus-hub-settings/scripts/qualify-vendor-build.js` on a computer with the new Cursor build; it opens the same kind of pull request only when qualification passes.
- **Stable and pre-release numbers:** Codex publishes each build twice, as a stable version and as a pre-release under another number. On 2026-12-03 both registries listed the pre-release 26.51123.101703 first, while a VS Code install on Windows had the stable 26.1123.101703 (checked through each registry's gallery query, which marks pre-releases). An installed build is matched by the version in its own manifest and the hashes of its files, so the generator reads the newest stable version and skips pre-releases. A user who opted in to Codex pre-releases stays pending.
- **State on 2026-12-03 (dry runs):** Codex 26.1123.101703 (stable; pre-release number 26.51123.101703) does not qualify (`codex.host.activation-end` not found); Claude Code 2.1.336 yields a candidate that passes every check on a patched copy. Neither is on the list: qualification goes through the reviewed pull request.
