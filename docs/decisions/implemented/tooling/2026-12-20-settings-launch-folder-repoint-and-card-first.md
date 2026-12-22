# Decision: Settings Launch Folder Re-point and Card-First Confirmation

Status: implemented - the earlier launch folder is pointed at the current relay before any other activation work, and the confirmation card opens at the click.

## Problem

After an upgrade the owner's Codex ran the previous release's relay until a second window reload. Codex reads `chatgpt.cliExecutable` once, when its window starts, and this extension wrote the new launcher a few seconds later (after a launcher compile). A real-VS-Code gate reproduced the stale relay in 4 of 4 reloads with a Codex view open. The confirmation card also came after the engine dry run, "Applying" showed before the person had answered, and a second Fast press queued behind the first asked again.

## Decision

1. **Re-point first.** `activate()` first calls `repointLaunchers`, synchronously. For each provider whose launch setting names a folder this extension owns, the folder's `bridge.json` (and, on macOS and Linux, its `bridge` shell script) is rewritten to name this build's relay in its content-addressed runtime folder. The launcher program is not touched. The Windows launcher reads `bridge.json` at every start, so whichever side reads first (the vendor's setting read or this extension's new setting), the process that starts runs this build's relay.
2. **Restart only as a fallback.** When a provider was already running at the write and the vendor's own recovery hook is loaded, one restart is made at window start, never later. That hook exists only for qualified vendor builds, so the re-point above is the primary fix.
3. **Card first.** For an approval mode and for Fast on, the card is raised from data the panel already holds, before the dry run; the dry run runs while the card is up and no write happens before an answer. The card is a title, one line and rated rows. "Applying" is drawn only after approval, and the card closes at the click.
4. **No second Fast request.** A repeated request for the value already held is answered with a refresh, in the panel and in the controller.

## Alternatives considered

- Keep one launch folder per release and rely on the second reload: rejected, it is the reported defect.
- Make the installer stage the new runtime before the window reloads: rejected for now, it needs matching edits in both installers and cannot help a window that is already open.
- A fixed launcher path that never changes: rejected, the Windows launcher program itself is part of the folder and cannot change in an old folder; re-pointing the configuration reaches the same result without a new path.
- Restart Codex's app-server on every panel change so its new-chat labels refresh: rejected, it cuts a running turn and the hook exists only for qualified builds.

## Consequences

Proven by unit tests (`repointLaunchers`, card order, duplicate Fast) and by the real-client gate (`owner-clean`, `owner-upgrade`). Residual risk: if the vendor reads the setting before this extension's first line runs, the old relay still starts and the panel says so in one line.
