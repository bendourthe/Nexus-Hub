# Nexus Hub

A compact panel for VS Code, Cursor and Antigravity with one shared effort selector and five Nexus-Hub guardrail switches. Changes save automatically through the `nexus-hub settings` engine and are read back before the panel reports the result. The original cyan Nexus logo identifies the extension, dashboard, sidebar and status-bar entry.

## What it controls

- **Default effort**: one preference for supported native defaults and connected Claude Code and Codex sessions.
- **Fast mode**: an independent shared speed preference for supported Claude Code, Codex and Cursor sessions. Until chosen, existing speeds are preserved. Fast mode may increase usage or cost and follows each provider's model and account restrictions.
- **Open Codex in a new tab**: an Editor switch that controls the existing Codex toolbar button. On opens Codex in a new tab beside the current file, with Nexus history access; off keeps Codex in the side bar (the native activity pane). The preference survives extension and Nexus installer updates. Menu routing validates Codex's `package.json` structure independently of the optional live effort composer adapter. Provider-only recovery registers native lifecycle owners separately. The Codex icon in the activity bar is drawn by VS Code itself and always opens the side pane.
- **Git safety**: dangerous Git commands and protected-branch checks.
- **Secret scanning**: credential checks before writes.
- **Protect my edits**: checks before overwriting user changes.
- **Large-file warnings**: advisory warnings for unusually large writes.
- **Block Git bypass flags**: checks for skipping hooks or commit signing.

Changing the Nexus default updates connected Claude Code, Codex, and qualified Cursor Agent sessions once. A later manual effort selection belongs to that session and is preserved until the Nexus default changes again or you click Apply to all. Newly connected sessions receive the Nexus default within the synchronization interval. The next request uses the selected effort. A response already running keeps its current effort. Claude Max maps to native `max`; Ultra enables Ultracode with `xhigh` effort. Codex and Cursor use each model's advertised effort values, mapping higher Nexus levels to the highest compatible native value while preserving the model and unrelated parameters. Guardrail switches are read on the next hook invocation, including in full-access mode. Copilot and native Antigravity effort require manual selection. Native model and approval controls remain available through the CLI.

## Status bar

Fast mode uses Claude's native session-scoped `fastMode` settings and confirmed state readback, Codex's advertised Fast service tier, and Cursor's advertised Fast model parameter. New Claude processes receive the shared speed in their launch settings. It does not lower effort or choose another model. Manual speed and effort choices are independent and last until the corresponding Nexus preference changes or Apply to all reapplies both. Claude's native model, organization and usage-credit checks remain active; see [Claude Code Fast mode](https://code.claude.com/docs/en/fast-mode). Speed changes apply to the next request, not a response already running. Existing Codex conversations use the native next-turn settings API; draft tabs use the draft setter. A rejected Codex update is attempted once per Nexus revision, with an explicit Apply to all or a changed default allowing another attempt.

The status bar shows a six-segment effort meter and the selected level, with an `Effort: ` prefix when `nexusHubSettings.compactStatusBar` is off. The hover has a cyan stepped bar with all six labels beneath their points. In a trusted, idle workspace, each point and label selects that effort through the same command as the panel; read-only and busy states disable these links. Guardrails use two aligned columns with full names and on/off states. A warning means an available setting failed to synchronize or a guardrail is unavailable. Unsupported optional composer adapters alone do not produce a warning. Click the status bar to open the Nexus panel.

## What the panel shows

The hover previews the chosen level immediately with a saving indicator, then restores the confirmed state when the operation completes. Open local Codex conversations use the native next-turn settings setter; drafts use the native draft setter without replacing the provider default independently. Claude updates existing channels through its native flag setter and verifies effort readback. A later manual session choice is preserved until the next global revision. Current native picker integration discovers unique method and property contracts independently of provider version numbers, validates syntax before installation, and keeps originals under `~/.nexus-hub/native-ui/effort/`. Missing or ambiguous contracts preserve the provider's files and report the issue.

If an effort write reports missing TOML support, Nexus prepares `tomlkit` in its private settings runtime and retries the write once with the same Python interpreter. Dry runs never install dependencies. Matching saved effort defaults remain readable when the standalone provider CLI is absent. A failed hover effort change opens the Nexus panel; Details and the hover identify the provider and reason.

One autosaving effort control, five switches and a short application status. Wide panels use a stepped bar; narrow panels use labeled choices in two columns, then one column at the smallest width. The effort control and enabled guardrails use the logo's cyan palette. Use arrow keys, Home or End to select effort, or click a labeled step. Keyboard focus survives a save, and changes are announced to screen readers.

## Live Connection

On Windows, macOS and Linux, the extension connects installed Claude Code and Codex extensions through the launch settings their extensions document (`claudeCode.claudeProcessWrapper`, `chatgpt.cliExecutable`). The setting points at a small launcher in `~/.nexus-hub/live-effort/` (a native executable on Windows, a shell script elsewhere) that starts the wrapper. A process that started before the first connection needs an editor reload. The panel identifies missing connections separately in each editor window on Windows; another window's native process cannot establish this window's connection. The bridge does not change permissions, sandbox settings or prompts. Existing custom wrappers and workspace launch overrides are preserved and reported when they prevent connection. Which mechanism each feature uses on each operating system, with its official source, is in the [vendor capability matrix](../../docs/policy/vendor-capability-matrix.md).

The wrapper never stores a vendor path. At every start it finds the native binary in the newest installed vendor folder for the running platform and architecture, so a vendor auto-update cannot leave it pointing at a removed folder; when the newest folder has no binary it fails with the expected path and never starts an older one. It edits no vendor file. It may change only what `WRAPPER_CONTRACT` in `src/liveEffortProxy.ts` lists: the effort field of `thread/start`, `thread/resume` and `thread/fork`, the effort fields of a `config/read` response, its own `thread/settings/update`, `apply_flag_settings` and `get_settings` requests, and the launch `--settings` for Claude Code. Every other line passes through byte-identical in both directions, with its own line ending. The wrapper checks the vendor's `initialize` response first: a Codex app-server whose major version it does not know, or a Claude Code response that is not a `control_response`, makes it pass all traffic through unchanged and report that live switching is unavailable. A change counts as applied only when the vendor reads it back; a refused change is shown as not acknowledged. The first Claude Code `initialize` response is held for at most six seconds in total and is then released untouched.

A saved effort is a default for new sessions: the panel's Details say "Applies at the next session." unless connected sessions confirmed the change by read-back, and name a vendor settings file that cannot be written.

Nexus Hub changes vendor files only on builds named in `qualified-builds.json`, a data file that ships inside the extension and is the only qualification source: Claude Code 2.1.318 and 2.1.332, Codex 26.1021.22027 and 26.1120.50957, and Cursor 3.29.9. Each entry lists the build's file hashes and the recipe ids allowed on it; a build that is not listed, or whose entry is empty, is never written. These vendors do not export an external effort-picker setter. On a qualified build the adapters expose the vendor's existing internal setters: Claude applies effort flags, verifies native readback for connected channels, and updates the picker through its native applied-effort signal owner; Codex updates each open composer's effort through its native model-settings callback while keeping its model and service tier. Revision-aware synchronization initializes new tabs while leaving later manual session choices intact. With the editor preference enabled, the existing Codex editor-title button opens a new native Codex session beside the current editor, splitting the window without closing the current tab. Turning the preference off opens the sidebar. The Codex icon is retained.

On a build that is not qualified, Nexus Hub writes nothing and reports `pending for <build>` with the parts that are not active there: the effort and Fast mode shown in open conversations, single-tab Refresh, the provider-only Restart, and the Open Codex tab button. The line appears once as a notice, in the `Nexus Hub` output channel, and in `uiEffort.pending` of the panel model. The shared effort preference still reaches new sessions through the live connection described above. A newer vendor build that is unpacked while the editor runs is never written before it runs; the periodic check only detects it, reports what is pending on it, and restores changes that are no longer allowed.

Every change to a vendor file has a receipt, written before the file, under `~/.nexus-hub/native-ui/receipts/`: vendor, the editor's extensions folder, relative path, the SHA-256 of the vendor's original and of the written bytes, the backup path, the recipe id, and the build. The restore reads only receipts, backups and the current file hashes. It looks up no recipe and checks no qualification, so it still works for a build that left the list. A file that matches neither recorded hash is left alone and listed, a missing backup is listed and never guessed, and both name the vendor extension to reinstall. `~/.nexus-hub/native-ui` is shared by VS Code and Cursor, so every restore is limited to the folders of the editor that runs it.

All native patching and every restore run as one pass at a time across every editor window (a lock in `~/.nexus-hub/native-ui/pass/`), so the layers of an install finish together and two windows never restore the same file twice. A window is told to reload only when a qualified vendor file it may already have loaded was written after its editor process started; a vendor that has not started yet, and a window started after the files were written, get no prompt. Because the editor caches parsed extension manifests until its extension index (`extensions.json`) changes, editing or restoring the Codex manifest in place is followed by one touch of that index file (content untouched, recorded in `native-ui/manifest-scan-cache.json`) so the reload reads the current manifest.

Earlier releases also registered lifecycle and effort hooks on unlisted builds by text anchors (`nativeRecovery.ts`, `nativeEffort.ts`) and edited the Codex menu there. Those recipes now have ids (`native-recovery-anchor`, `native-effort-anchor`, `codex-tab-menu`) and run only on a build whose list entry names them; no entry names the anchor recipes yet. The first start of this release gives every earlier change in the running editor a receipt and restores the ones made to unqualified builds: it finds files that carry the Nexus-Hub marker and selects the saved original whose re-patch equals the file's current bytes. A listed build that the anchor recipes already handled is upgraded in place to the exact adapter, and one receipt covers both layers. Registration syntax-checks the modified module; an ambiguous or missing anchor on a qualified build is refused with the build named. Native process readback, adapter availability and visible picker behavior are distinct checks; see the [repair evidence](../../docs/releases/v4/v4.15/development/settings-portability-repair.md).

### Qualifying a New Vendor Build

`qualified-builds.json` is the only qualification source and is read by `src/vendorQualification.ts`. Each entry names the vendor, the version in the build's own manifest, the registry or source (`marketplace`, `open-vsx`, `cursor-app`), the platform target, the SHA-256 of every file a recipe may change, and the recipe ids. A version on the list is trusted only with the listed files: when a file differs, nothing is changed and the panel reports the build and the file. A build that leaves the list in a newer release has its changes restored at the next start. When the vendor replaces a patched folder, nothing is left to restore for the old folder, and the new one is changed only when it is listed. A change that could not be restored blocks further changes to that vendor and is shown.

A build that is not listed shows `pending for <build>, usually within a day of the vendor release` for Codex and Claude Code, and `pending for <build>: run the Cursor qualification script` for Cursor.

- **Codex and Claude Code:** the daily workflow `.github/workflows/vendor-canary.yml` reads the newest package of each registry and platform target and runs `scripts/vendor_qualify.py`. The generator downloads only the files it reads, locates every recipe anchor, derives the build's minified names, applies the candidate to a copy with this extension's compiled patch code, syntax-checks it and runs the recipe checks. An anchor that does not resolve uniquely produces no candidate and a report that names it. A second job, which never reads vendor code, validates each candidate as data, opens one pull request per vendor against `develop`, and opens or updates an issue that names each build that failed.
- **Cursor:** run `node extensions/nexus-hub-settings/scripts/qualify-vendor-build.js` from the repository on a computer with the new Cursor build (add `--dry-run` to see the commands first). It reads Cursor's application folder, runs the same generator, and opens the pull request with `gh` only when qualification passes.
- **Shipping:** a merged qualification pull request ships through a patch release (`/update release` with a patch bump). Until that release is installed, the build stays pending. No list or code is ever fetched at run time.

To try the generator by hand: `python scripts/vendor_qualify.py --vendor codex --dry-run` prints the newest build found, the candidate profile and the test result, and writes nothing.

### Undo Vendor Changes

`Nexus-Hub: Undo vendor changes` (command palette) restores every Codex, Claude Code and Cursor file this editor's receipts name, including earlier changes that had no receipt, and resets `chatgpt.cliExecutable` and `claudeCode.claudeProcessWrapper` to the values recorded before Nexus Hub replaced them. Vendor changes then stay off for this editor, so a reload does not apply them again; running the command again offers to turn them back on. While they are off, the wrapper process passes everything through unchanged, also where a launch setting could not be reset (for example in another editor profile). Results are listed in the `Nexus Hub` output channel, and a file that could not be restored is shown in the panel's Details.

Uninstalling the extension runs `scripts/uninstall-restore.js` through the `vscode:uninstall` hook. VS Code runs that hook when it restarts after the extension is fully uninstalled, with plain Node and no editor API ([extension manifest reference](https://code.visualstudio.com/api/references/extension-manifest)). The script restores the receipts of that editor's extensions folder and logs to `~/.nexus-hub/native-ui/uninstall-restore.log`. It cannot reset the two launch settings, so their previous values are mirrored in `~/.nexus-hub/native-ui/wrapper-settings.json` and the wrapper they point to passes arguments and both streams through unchanged once the extension is gone. No official Cursor document states whether Cursor runs `vscode:uninstall`, so treat the hook as best effort there and run the undo command before uninstalling. When the hook cannot finish, installing Nexus Hub again and running the undo command does.

Cursor 3.29.9 requires an exact-build adapter in the IDE's own workbench because its public extension API has no effort setter. The adapter uses Cursor's native model catalog and per-session setter, preserving context size and Fast mode. Its minified names come from a per-build profile (`CursorNames`), like the Codex and Claude Code adapters. Installation backs up the workbench and product manifest, then updates only that workbench's checksum while retaining every other integrity entry; both files have receipts and the undo command restores them together. Fully exit and restart Cursor after the first installation. Auto and models without an advertised effort parameter keep their native behavior. A Cursor upgrade is pending until that build is qualified.

The shared effort preference is accessible to scripts with `nexus-hub settings set effort high --json`. Other extensions can inspect `(await vscode.extensions.getExtension("nexus-hub.nexus-hub-settings").activate()).getViewModel()` and call the returned API's `setFastMode(boolean)` or `setCodexTabs(boolean)`. Both actions require a trusted workspace. Shared speed and navigation values live in `~/.nexus-hub/session-defaults.json`; effort and guardrails retain their existing engine-owned preferences. `liveEffort` describes connected native processes, and `uiEffort` reports adapter installation or reload errors. Neither field by itself proves that every visible picker rendered the change.

The persistent bridge is stored in `~/.nexus-hub/live-effort/` so an extension update does not remove a running session's executable. To disconnect it, run `Nexus-Hub: Undo vendor changes`, which restores `claudeCode.claudeProcessWrapper` and `chatgpt.cliExecutable` to their previous values. The extension saves the original values in its global state, mirrors them to `~/.nexus-hub/native-ui/wrapper-settings.json`, and does not replace a later custom launch setting.

## History and Upgrades

The Codex editor toolbar includes a Codex History button. It reads local session titles from the Codex history index and opens the selected conversation in a native Codex editor tab. It does not read conversation content. The Codex sidebar remains available for full history and remote sessions, and through the Open Codex in tabs switch. The installer-delivered adapter retains the native sidebar button as a fallback when Nexus is disabled.

The Settings panel shows the installed Nexus-Hub version. Check for upgrades opens the existing interactive Nexus-Hub CLI upgrade flow in a terminal, where you can review the available update before accepting installation. The extension identifier and existing configuration keys stay unchanged during the Nexus Hub rename.

The Apply Default Effort to All Sessions, Codex History and Check for Upgrades actions are also available through the VS Code command palette as Nexus Hub commands.

## Requirements

- Updated Nexus-Hub settings-engine modules and hook consumers installed alongside the extension. Updating the VSIX alone cannot add the new runtime controls.
- Python 3 in a standard install location, or its full path in the `nexusHubSettings.pythonPath` user setting. The panel never searches PATH or the workspace for an interpreter.

## Safety

- Disabling a blocking guardrail opens a confirmation. Cancelling writes nothing. Large-file warnings are advisory.
- The command line refuses those changes when it runs inside an agent session, even after you confirm. The panel cannot be used by an agent to turn its own prompts off.
- In an untrusted workspace the panel is read-only.
- The webview runs one nonce-guarded script, loads only the extension's own files, and draws every value with `textContent`. Source links open only for https URLs on vendor documentation hosts.

## Undoing a change

Run `nexus-hub settings reset effort`, or substitute the guardrail control ID. Reset restores what was there before unless the key changed independently afterward. See the [shared preference reference](../../docs/reference/settings-preferences.md), [settings guide](../../guides/NEXUS_HUB_SETTINGS.md) and [settings control contract](../../docs/policy/settings-control-contract.md) for storage, reset, overrides and admission rules.

## Development

```bash
npm ci
npm run compile
npm run test:coverage
npm run package
npm run verify:package
```

The status-bar mark is a one-glyph icon font. After changing `icons/nexus-hub.svg`, run `npm run generate-icons` and commit the regenerated `fonts/nexus-hub-icons.woff2`.

## Installation Defaults and Restarts

A factory-clean installation, with neither `preferences.json` nor `session-defaults.json` and no explicit provider Fast choice, starts with Medium effort, Fast mode off, and Open Codex in a new tab on. If a provider already has Fast on, Nexus keeps it and writes no speed choice. Any existing file makes the profile an upgrade or partial profile: nothing is written, malformed files are reported and left unchanged, and Fast follows the provider setting. Provider settings are only read. The Extensions section groups settings by provider. On a qualified build, Restart Codex uses its native app-server lifecycle, waits for initialization, and keeps its tabs open; Restart Claude Code restarts idle Claude session processes and schedules busy sessions to restart after their current turn; and the Refresh Codex Tab button beside History (its tooltip says it keeps the conversation and may clear unsent text) refreshes only the focused Codex conversation tab. On a build without a qualified adapter these buttons never fail silently. Refresh offers the editor's own `Developer: Reload Webviews` command (`workbench.action.webview.reloadWebviewAction`) behind a confirmation that says it reloads every webview in the window, and Restart offers `Developer: Restart Extension Host` (`workbench.action.restartExtensionHost`) behind a confirmation that says it restarts every extension. Neither runs without that confirmation, and an editor that lacks the command shows the reason and the pending build instead. With no Codex tab in focus, Refresh changes nothing and says so. History lists conversations from the local Codex profile index (CODEX_HOME must be an absolute path when set), shows titles literally, and opens each chosen conversation in its own editor tab. Refreshing replaces the composer, so send or copy an unsent draft first. Codex restart may interrupt running Codex requests; saved conversations are retained.

## Usage Alerts

Usage warning panels dismiss automatically after 10 seconds. Nexus Hub Settings has a prominent All usage alerts switch scoped to the current editor. VS Code also shows separate Claude Code, Codex, and GitHub Copilot switches. Cursor and Antigravity each show only their single master switch. The master switches only that editor's providers together; a mixed state indicates that only some providers are enabled. Individual choices are shared across local editors in `~/.nexus-hub/usage-alerts.json` and default to enabled. Turning an alert off closes its current warning and suppresses future usage warnings, including fallback urgency notifications. Usage polling, taskbar colors, connection errors and explicit command results remain available.

## Editor Controls

Claude Code and Codex restart controls and the Codex tabs preference appear only in VS Code. Cursor and Antigravity omit the Extensions section. Fast mode is disabled with an availability note in Antigravity and in VS Code when neither Claude Code nor Codex is installed. Cursor retains Fast mode. A disabled control preserves the saved shared preference.

The split route can be qualified in an isolated VS Code extension host with `scripts/codex-split-live.js` as the extension test entry point. It requires the real Codex extension in the private extensions directory and explicit `NEXUS_SPLIT_SOURCE` and `NEXUS_SPLIT_WORK` fixture paths; it opens no conversation prompt and never replaces the live user profile.

## Tab Buttons

Nexus Hub adds its own title-bar buttons, so opening Codex or Antigravity in an editor tab does not depend on a change to a vendor file.

- **Open Codex in a Tab (Nexus Hub):** shows wherever the loaded Codex manifest declares `chatgpt.newCodexPanel` (or the `chatgpt.conversationEditor` editor), the "Open Codex in a new tab" preference is on, and Codex's own title-bar button is not already routed to a tab. The result is confirmed through the editor tab API; a route that shows no conversation editor within three seconds falls back to the next route, then to the Codex side bar with one notice. On a listed build the existing manifest edit stays and only one button shows.
- **Open Antigravity in a Tab (Nexus Hub) and Return Antigravity to the Side Bar (Nexus Hub):** show only when the Antigravity extension registers `antigravity.moveBetweenEditorAndSidebar`. The vendor does not document that command, so it is used only behind a run-time check. When it is absent the panel says Manual and tells you to move the view to the secondary side bar. The tab is not restored after a window reload.

Codex's own button still opens the side bar. The editor lets you hide it from the title bar's right-click menu where it offers Hide.

## Restore Agent Split

Off by default. Turn on `nexusHubSettings.restoreAgentSplit` ("Restore Agent Split" in VS Code Settings) if your Claude Code tab and Codex tab sit side by side and a restart brings them back in one editor group.

- **What it remembers:** while the setting is on and the workspace is trusted, Settings records, in this workspace's extension storage, whether the Claude Code and Codex tabs are in different editor groups and which one is on the right. It reads tabs through the public Tab Groups API (a Claude Code webview panel and the `chatgpt.conversationEditor` custom editor) and stores no tab content.
- **What it does on startup:** if both agents come back in a single group and the remembered layout was split, it waits until the tabs have stopped changing for three seconds, selects the right-hand agent's tab, and runs VS Code's own Move Editor into Right Group command, then returns focus to the original group. It runs once per window start, gives up after 60 seconds if one agent never appears, and does nothing if a tab cannot be selected.
- **What it never does:** close, reopen or edit a tab, patch Claude Code or Codex, touch another setting, or act in an untrusted workspace. A merge you make yourself during a session is recorded as your choice and is not undone at the next start.
- **Limits:** only one tab per agent moves, a tab in position 10 or later in its group cannot be selected by index and is skipped, and the layout is stored per workspace, not per window. If another extension moves tabs after Settings has acted, it is not corrected a second time.
- **Qualification:** `scripts/restore-split-live.js` runs ordinary VS Code windows in a private profile with the real Claude Code and Codex extensions and the packaged `.vsix`. It builds the split, forces the merge, reopens the window with the setting on and with it off, and checks the first restores the split while the second leaves the merge alone. It requires a new `--work` directory and never touches the live profile.
