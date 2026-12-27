# Real-client gate

Summary: a repeatable local gate for the Nexus Hub Settings panel and relay. It drives a portable VS Code that has the real Claude Code and Codex extensions and the VSIX of this checkout, against a local fake model server, with real mouse clicks. Its release checks are the owner's own acceptance tests: each one reads what the vendor chat window SHOWS in a chat that is already open, within 5 seconds of a panel change and with no message sent, on a clean install and after an upgrade. It is the required check before any release that changes the panel, the relay or the launcher. It runs on Windows only, downloads vendor binaries, and is not part of CI.

## Why it exists

Unit tests drive the panel and the relay with stand-ins. Every defect of v4.16.9 passed them. The first version of this gate caught those defects and still reported 33 of 33 for v4.16.10, because it judged success by the model request the client sent on its next message. The owner judges by what the vendor chat window shows in a chat that is open now, and the gate only tested a clean install, never an upgrade. This version reads the vendor chat window (its own DOM text, plus a screenshot), and it upgrades from the previous release tag the way `nexus-hub upgrade` does.

## Run it

1. In `extensions/nexus-hub-settings`, once: `npm ci`.
2. Once per machine: `npm run test:real-clients:setup`. It downloads a portable VS Code at the commit in `versions.json`, the two vendor extensions at the versions in `versions.json`, and Playwright, all into the cache folder. Nothing is installed into your own VS Code, profile or Python. It warns when the Python on PATH has no `tomlkit` module (run `python -m pip install tomlkit`). The settings engine runs with the Python found on PATH (or `NEXUS_REAL_CLIENTS_PYTHON`).
3. Each time: `npm run test:real-clients` runs the release gate (`owner-clean`, `owner-nomsg`, `owner-card`, `owner-pin`, `owner-saved`, `owner-newtab`, `owner-kept`, `owner-clicks`, `owner-upgrade`, `owner-multiwindow`, `panel`, `pinned-relay`; two hours or more). `npm run test:real-clients -- owner` runs only the three owner scenarios, `-- owner-clean` one of them, and `-- legacy` runs the earlier request-based scenarios (`claude`, `codex`, `pinned-blanked`), which stay as secondary evidence. The exit code is non-zero when a check fails.

The cache folder is `%LOCALAPPDATA%\nexus-hub-real-clients` unless `NEXUS_REAL_CLIENTS_CACHE` names another one. It never lives in the repository. `NEXUS_REAL_CLIENTS_PREVIOUS_TAG` names the release the upgrade starts from (default: the release tag before the newest one reachable from `HEAD`), `NEXUS_REAL_CLIENTS_LOAD` and `NEXUS_REAL_CLIENTS_ATTEMPTS` tune the upgrade race described below.

## Owner acceptance

Setup: one editor window with an ongoing Claude Code chat and an ongoing Codex chat (each has exchanged a message) and the Nexus panel open. The rig starts from the owner's own configuration: Claude Code pinned to medium with bypass permissions allowed, Codex on `gpt-6.3-astra` with approval policy `never` and full access, new Claude chats starting in bypass mode.

1. Effort: the panel's global effort changes through medium, low, high, extra high and max. Both open chats must show it within 5 seconds, with no message sent. New chats must show it too: a new Claude session in the side-bar view, a brand-new Claude tab, and a new Codex chat. Codex has no Max; its row is recorded, not judged.
2. Fast: on, then off, in the panel (the confirmation is accepted). Both open chats must show Fast on, then off, within 5 seconds. New chats too. The Claude check is repeated after the next message, to show where the vendor does draw it.
3. Approval mode: auto, fully automated, manual, auto, manual. Both open chats and new chats must show the mode. Codex after Manual must no longer show "Full access". Behavior is checked too: under Manual a Bash command (Claude Code) and a command that asks to leave the sandbox (Codex) wait for a person; under Fully automated they run.
4. Approval card: after the click the short warning card appears first and nothing says "Applying" until the person approves. After approve "Applying" then the result. After cancel nothing changes. The card text and its word count are recorded.

`owner-pin` repeats the Codex approval check for a person who once picked a mode in the chat's own permission dropdown. `owner-upgrade` installs the previous release, uses it, installs this checkout's VSIX over it with the window open (uninstall, then install with --force), reloads the window twice, and runs a reduced version of the checks after each reload. Where the Codex app-server runs from after the first reload is a race: Codex reads `chatgpt.cliExecutable` once when its window starts, while Nexus writes the new launcher a few seconds later. The scenario adds load and repeats up to four times until it reaches the state where Codex runs the previous release's relay, because that is where a person stops. Its timeline lists the launcher every vendor process runs and what the panel says.

The model requests that the clients send next are recorded as secondary evidence (`*.secondary.*` and `*.setup.*` keys). They never decide a check.

## Vendor versions: owner's installed, latest, pinned

`npm run test:real-clients:latest` (`latest.mjs`) runs `owner-nomsg`, `owner-clean` and `owner-card` against three sets of vendor builds: the versions in the machine's own `~/.vscode/extensions` (folder names are only read), the newest stable marketplace builds, and the pinned ones. Each set is installed into the rig's portable VS Code, results are kept in `<cache>/results/variants/<label>/` with `summary.json`, and the pinned builds are put back at the end. `node test/real-clients/latest.mjs latest --scenarios owner-nomsg` runs one set and one scenario. See `docs/reference/settings-vendor-dependencies.md`.

## No-message chats, Fast through /fast, card placement

- `owner-nomsg`: a Claude Code tab that has no message yet and one that has. Effort (high, low, extra high, medium) and Fast (on, off, accepted card) must show in both within 5 seconds, and a message sent after Fast on must carry `speed: "fast"`. Claude Fast is asked as the vendor's own `/fast on` or `/fast off`; the rig sets the two documented `CLAUDE_CODE_SKIP_FAST_MODE_*` variables because it has no Anthropic account.
- `owner-card` also measures `cardGeometry`: the card top is 0 to 16 px below the control that was clicked (the Fast row, or the Manual, Auto or Fully automated option), the card is at most 150 px high, and every rating is one row (label, dots, sentence to the right).

## Other editors: Cursor and Antigravity

`npm run test:real-clients -- owner-cursor`, `-- owner-antigravity` and `-- owner-hosts` run the clean-install owner checks in the editor installed on the machine (`%LOCALAPPDATA%\Programs\cursor`, `%LOCALAPPDATA%\Programs\Antigravity IDE`). Each editor gets its own cache folder next to the main one (`rig-cursor`, `rig-antigravity`), with the same layout as the portable VS Code (`vscode/data/user-data`, `vscode/data/extensions`, a `vscode/bin/code.cmd` shim that runs the editor's own CLI with those two folders), the pinned Claude Code and Codex extensions downloaded unpatched from the marketplace, and this checkout's VSIX. The editor's own profile, extensions and running windows are never used; the environment is the same allow-list as for VS Code. `host-lib.mjs` has the host table and the launcher, `run-host.mjs` the runner (it needs `NEXUS_REAL_CLIENTS_CACHE`, so start it through `run.mjs`, or set the variable yourself). Slow starts: `NEXUS_REAL_CLIENTS_START_MS` (wait before the first read, default 12000) and `NEXUS_REAL_CLIENTS_WARM_MS` (the warm launch that lets Nexus write its launch settings, default 30000); the editors need about 45 and 90 seconds.

Known limits, measured on Cursor 3.33.23 and Antigravity IDE 1.107.0:

- Cursor refuses Playwright's debugger switches (its own `main.js` exits with "--remote-debugging-port is not supported in this build": the Electron fuse `EnableNodeCliInspectArguments` is off in `Cursor.exe`). The gate therefore runs a copy of the application folder inside the cache with that one fuse byte turned on. The installed Cursor is only read.
- Cursor 3.33.23 (shown as "Grok Build") puts a full-screen sign-in page ("Grok Build's AI features require you to be logged in", Log In and Sign Up) in front of the workbench, and lays the side panels out below the visible window. The command palette and the extension host work behind it, but a mouse click cannot reach the Nexus panel or a vendor chat, so the owner checks stop there.
- Antigravity IDE 1.107.0 opens an onboarding page ("One last thing before getting started...", terms and two optional data-sharing boxes, a Get started button) in front of the workbench. The gate does not accept terms for the person who runs it, so the checks stop there; click Get started once in the isolated profile (`rig-antigravity\vscode\data\user-data`) to continue.
- `Antigravity\Antigravity IDE.exe` (the other folder) exits at start with a V8 snapshot mismatch; the gate uses the `Antigravity IDE` folder.

## Card, spinner and re-point checks

Approval card checks (every step) and Fast checks: a spinner or the card is on screen within 700 ms of the click; the card is up before any "Applying"; the card is a title, one line and rated rows (5 dots each, Speed, Automation and Risk; Speed and Cost for Fast) with no table and no details, at most 35 words; Cancel restores the radio at once; "Applying" shows after Apply; the card does not come back after Apply. `owner-upgrade` checks that Codex runs the current relay after ONE reload (the earlier release's launch folder is re-pointed at the new relay before the vendor reads it).

Two extra scenarios are evidence, not release checks: `owner-exp` (the vendor triggers tried for the items that were called impossible) and `owner-card` (the card in a dark and a light theme: screenshots `card-<theme>-<card>.png` and the contrast of every rating dot, at least 3:1).

## Scenarios

- `owner-clean`, `owner-pin`, `owner-upgrade`: the owner's acceptance tests above.
- `owner-saved`: a saved "Full access" pick from Codex's own menu, then panel changes with an open chat, a side-bar view with no message and a new chat; what each first turn sends compared with its chip; and one confirmation across a window reload with no confirm button. The checks on the labels of the view with no message fail on Codex 26.1218.51550 (DF-211, DF-212) and are not accepted failures.
- `owner-multiwindow`: two windows of the same editor, each with an open Claude Code chat, an open Codex chat and its own Nexus panel. A change made in window A (effort, Fast on and off with the card accepted, approval mode with the card accepted, one guardrail switch) must show in window B's chats and window B's panel within 5 seconds, with no message sent; window A is read in the same five seconds as the control. Window B is a second editor window on another folder, started through the editor's own second-instance hand-over. `NEXUS_REAL_CLIENTS_WARM_MS` (default 30000) lengthens the first-launch wait on a cold cache.
- `owner-editors` (`node test/real-clients/run.mjs owner-editors [cursor|antigravity]`): Cursor and Antigravity IDE with only their own agent (no Claude Code, no Codex extension, installed into a separate `ext-own` folder). The panel shows the approval control alone; a click and a pick made in the portable VS Code (started with the same rig home) change the vendor's own label and file; Undo never leaves a file looser than Manual. Cursor draws no run-mode name on a chat, so its Run Mode settings section is read. Before any click, with the previous release upgraded over, no mode is shown as selected unless the editor's own file proves it. No message is sent.
- `owner-newtab`: with Codex's own saved pick set, the Nexus way to open Codex gives a new tab that shows the panel's effort and Fast before any message, at three levels. Vendor limits (an already open blank view keeps old labels; the chip shows Codex's saved pick) are listed as LIMIT rows, never as passes; the first request must carry the panel's effort and be no looser than the chip.
- `owner-kept`: one confirmation of Fully automated holds after a window reload, an editor restart, in a second window and in a chat opened 16 minutes later; only then is a stricter pick made in one Codex chat, which must survive a reload while the other chats keep following.
- `panel`: 60 real clicks on the effort stops are all shown at once and the last one is saved; no redraw replaces a control under the pointer; no status essays or manual-step text.
- `pinned-relay` (no VS Code, the real `claude.exe` behind the compiled relay): when the launch could not blank an effort pin, a later live change keeps the pinned effort and is reported as not in effect, with the reason.
- `claude`, `codex`, `pinned-blanked` (`-- legacy`): the earlier request-based checks.

## Stand-ins

- The model API base URLs point at the local fake server and the keys are dummies, so no model is called and nothing is paid.
- Codex shows its Fast control only for a ChatGPT login. The rig has none, so the stdio tap (`tap/tap.cs`) answers the one request `account/read` as a ChatGPT account. Nothing else is changed, and the tap log marks the rewritten line.
- The fake model can ask Codex for a run outside the sandbox (`RUNTOOL-ESCALATE:`), which is what makes a Codex session in an asking mode put a question to the person.

## Isolation

The portable VS Code runs with an allow-list environment: `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `CLAUDE_CONFIG_DIR`, `CODEX_HOME` and the Nexus hub all point inside the cache folder. The scripts kill only processes that live in the cache folder. No call waits for ever: a control that cannot be found fails the scenario with `shots/error-<scenario>.png`, and a scenario has a 25 minute limit (75 for the owner scenarios).

An ignored F1 (the command palette did not open) is written to the scenario's `paletteMisses` with the focused element of every frame, a `palette-miss-*.png` screenshot and what brought the palette back, and counted in the summary as `PALETTE NOT OPENED n`. The scenario goes on after a recovery and fails when nothing helps. Look at every counted line before a release.

## Files

- `setup.mjs`, `run.mjs`, `go.mjs`: download, build and install, and scenario runner with the summary.
- `lib.mjs`, `drive.mjs`, `panel.mjs`, `tapread.mjs`, `owner-lib.mjs`: environment, webview and chat helpers, panel reads and real clicks, the reader of the Codex protocol tap, and the owner-test helpers (VSIX build for any tag, install like the upgrade, process timeline, vendor UI readers).
- `host-lib.mjs`, `run-host.mjs`: the Cursor and Antigravity launcher and runner.
- `scn-owner.mjs`: the four owner tests as checks. `scn-owner-clean.mjs`, `scn-owner-pin.mjs`, `scn-owner-upgrade.mjs`: how each scenario gets to the setup state.
- `chips.mjs`: what each Codex permission chip text means, and the judgment every Codex turn gets (a chip stricter than what runs fails; redraws under 250 ms are listed as DF-235 limit rows). `node chips.proof.mjs` proves it without the rig.
- `scn-*.mjs` (others): the earlier scenarios and their checks.
- `fake-model-server.mjs`: Anthropic Messages and OpenAI Responses stand-in that logs every request body.
- `tap/tap.cs`: a transparent stdio tap compiled with the .NET Framework compiler, installed as the user's own Codex executable so the relay's target logs every JSON-RPC line.
- `versions.json`: the pinned VS Code commit, vendor extension versions and Playwright version. Raise them together with `qualified-builds.json`.

Results land in `<cache>/results` (`summary.json`, one JSON per scenario, `*-requests.jsonl` with every model request, `*-tap/` with the Codex protocol) and screenshots in `<cache>/shots`, none larger than 1500 px.
