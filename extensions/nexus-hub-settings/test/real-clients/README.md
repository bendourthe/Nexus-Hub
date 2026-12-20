# Real-client gate

Summary: a repeatable local gate for the Nexus Hub Settings panel and relay. It drives a portable VS Code that has the real Claude Code and Codex extensions and the VSIX of this checkout, against a local fake model server, with real mouse clicks. It reads the model requests the vendors send and takes screenshots. It is the required check before any release that changes the panel, the relay or the launcher. It runs on Windows only, downloads vendor binaries, and is not part of CI.

## Why it exists

Unit tests drive the panel and the relay with stand-ins. Every defect of v4.16.9 passed them: a slider that lost clicks, a Fast card in the wrong section, Codex Fast reset by the vendor client on every turn, a Claude Code label that never redraws. Only the real vendor clients show what a chat actually sends.

## Run it

1. In `extensions/nexus-hub-settings`, once: `npm ci`.
2. Once per machine: `npm run test:real-clients:setup`. It downloads a portable VS Code at the commit in `versions.json`, the two vendor extensions at the versions in `versions.json`, and Playwright, all into the cache folder. Nothing is installed into your own VS Code, profile or Python. It warns when the Python on PATH has no `tomlkit` module (run `python -m pip install tomlkit`). The settings engine runs with the Python found on PATH (or `NEXUS_REAL_CLIENTS_PYTHON`), which the gate names in the cache's own VS Code settings because the cache's home folder is empty.
3. Each time: `npm run test:real-clients` (all scenarios, about 25 minutes) or `npm run test:real-clients -- codex` (one of `claude`, `codex`, `panel`, `pinned-blanked`, `pinned-relay`). It compiles, packages the VSIX, installs it into the portable VS Code, copies this checkout's engine scripts into the cache's own hub, runs the scenarios and prints `PASS` or `FAIL` per check. The exit code is non-zero when a check fails.

The cache folder is `%LOCALAPPDATA%\nexus-hub-real-clients` unless `NEXUS_REAL_CLIENTS_CACHE` names another one. It never lives in the repository.

## What it proves

- `panel`: 60 real clicks on the effort stops are all shown at once and the last one is saved; no redraw replaces a control under the pointer; no status essays or manual-step text.
- `claude`: an effort change reaches the next request of an open chat and its label redraws; Fast reaches the next request; a new chat starts with the panel's effort and Fast; approval changes allow or block the tool call in open and new chats; the Fast card sits under the Fast switch.
- `codex`: the first turn of a chat follows the panel; later changes reach the open chat and new chats; Fast sends `service_tier: priority` in open and new chats; approval changes apply to open and new chats.
- `pinned-blanked`: with an effort pinned in the Claude settings, live changes in a chat the relay launched reach the next request, because the launch blanks the pin.
- `pinned-relay` (no VS Code, the real `claude.exe` behind the compiled relay): when the launch could not blank the pin, a later live change keeps the pinned effort and is reported as not in effect, with the reason.

## Isolation

The portable VS Code runs with an allow-list environment: `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `CLAUDE_CONFIG_DIR`, `CODEX_HOME` and the Nexus hub all point inside the cache folder. The model API base URLs point at the local fake server and the keys are dummies, so no model is called and nothing is paid. The scripts kill only processes that live in the cache folder. No call waits for ever: a control that cannot be found fails the scenario with `shots/error-<scenario>.png`, and a scenario has a 25 minute limit.

## Files

- `setup.mjs`, `run.mjs`, `go.mjs`: download, build and install, and scenario runner with the summary.
- `lib.mjs`, `drive.mjs`, `panel.mjs`, `tapread.mjs`: environment, webview and chat helpers, panel reads and real clicks, and the reader of the Codex protocol tap.
- `scn-*.mjs`: the scenarios and their checks.
- `fake-model-server.mjs`: Anthropic Messages and OpenAI Responses stand-in that logs every request body.
- `tap/tap.cs`: a transparent stdio tap compiled with the .NET Framework compiler, installed as the user's own Codex executable so the relay's target logs every JSON-RPC line.
- `versions.json`: the pinned VS Code commit, vendor extension versions and Playwright version. Raise them together with `qualified-builds.json`.

Results land in `<cache>/results` (`summary.json`, one JSON per scenario, `*-requests.jsonl` with every model request, `*-tap/` with the Codex protocol) and screenshots in `<cache>/shots`, none larger than 1500 px.
