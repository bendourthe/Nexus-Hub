# Decision: The installers do their own follow-up steps instead of printing optional notes

Status: implemented - `installer.sh` and `installer.ps1` install missing Python packages, install the editor extension without relying on a launcher probe, print the legacy-block actions at the end, and warn about stale Codex desktop paths.
Date: 2026-12-01
Author: Ben Dourthe
Template: Nygard

## Problem

A real Windows install of 4.15.15 on a second computer, and the install log of the first one, ended with steps a person had to do by hand even though the installer could do them:

- `tomlkit` was missing, so the Codex permission sync failed until it was installed by hand. `psutil` was missing, and the installer only said that full `/implement` runs would refuse new hosting dispatches.
- The Nexus-Hub Settings extension did not reach Antigravity. The installer printed `Skipping Antigravity launcher "...\antigravity-ide.cmd": --version exited with code -2147483645.` The cause was reproduced on the first computer: two Antigravity builds share one folder, so `Antigravity IDE.exe` carries V8 14.2 while the folder's snapshot files are from V8 14.6, and the process aborts with "Version mismatch between V8 binary and snapshot". The sibling `Antigravity.exe` in the same folder runs the same `cli.js` and answers `--version` with 1.107.0. An agent on the second computer then suggested an old VSIX (`nexus-hub-settings-0.8.12.vsix`) that an earlier unpack had left in the source tree, because packaging picked the newest file by time and never removed the others.
- Old instruction text outside the managed markers (about 10,000 tokens per file) was reported with a consent token, but the report did not say how to read the diff or give a command that runs as pasted.
- `~/.codex/config.toml`, written by the Codex desktop app, can point at a desktop app version that an update has removed, which makes the Codex helper tools fail until the app is opened once.

## Decision

- **Python packages.** A new helper, `scripts/lib/installer/auto_pip.py`, runs before any platform adapter. For each of `tomlkit`, `PyYAML` (and later `psutil`, with the launcher that imports it) it checks the import in a fresh interpreter, runs `python -m pip install --user <package>` when it fails, and re-checks. One line per package: already present, installed, skipped, or failed with the last pip error line and the manual command. The pip child has no console window and a 300-second limit. Inside a virtual environment `--user` is left out. No `sudo`, no `--break-system-packages`. `NEXUS_HUB_NO_AUTO_PIP=1` turns it off and every missing package then prints `[SKIPPED]` with its manual command.
- **Antigravity.** The selector keeps the `--version` probe, then falls back to the bundled CLI of the same folder (each executable run with `ELECTRON_RUN_AS_NODE=1` against `resources\app\out\cli.js`), then to the first launcher anyway, so the install itself is the final test. Every `*.vsix` in the extension folder is deleted before packaging, so the installed file is the one built in the run. A failed install prints the exit code, the last line the editor printed, the exact `cmd.exe` command, and the path of the new VSIX. Bash gets the last-resort fallback, the stale-file removal, and the same failure line; it has no bundled-CLI search because macOS and Linux launchers are shell scripts, not Electron executables.
- **Legacy blocks.** The report is stored and printed at the end of the install. For each block it adds a read-only review command and a full removal command (`powershell -NoProfile -ExecutionPolicy Bypass -File "<installer>" -RemoveLegacyInstructions <token>` or `bash "<installer>" --remove-legacy-instructions=<token>`), plus a total. Nothing is removed automatically; the consent token rule is unchanged.
- **Codex.** `scripts/lib/installer/codex_stale_paths.py` reads `config.toml`, finds `OpenAI.Codex_<version>_...` folders under `WindowsApps` that do not exist while another installed Codex package does (from `Get-AppxPackage -Name OpenAI.Codex`), and prints one warning. It never edits the file and does nothing outside Windows.
- A step the installer can do itself is not printed as optional. The one remaining opt-in, the shell-profile hook, edits a file outside Nexus-Hub, so the installer still leaves it to the user.

## Alternatives considered

- **Keep printing a pip command.** Rejected: it left the Codex sync failing on a fresh machine and asked for a manual step the installer can run in seconds.
- **Make the packages hard requirements.** Rejected: a machine without network access or with a managed Python would then fail the whole install. A reported failure with the manual command keeps the install going.
- **Install with `--break-system-packages` or `sudo` when pip refuses.** Rejected: it changes a system-owned environment without consent. The pip error is shown and the opt-out is documented.
- **Remove the `--version` probe for Antigravity.** Rejected: the probe correctly skips a stale launcher when a working one exists, as the existing tests show. The fix keeps it as the first choice and adds fallbacks after it.
- **Edit `config.toml` to the new Codex path.** Rejected: the file belongs to the Codex desktop app, which rewrites it when opened, and a path the app did not write could break it again at the next update.
- **Remove legacy blocks automatically.** Rejected: the blocks can contain lines the user kept on purpose; the consent token binds one file state.

## Consequences

- A fresh install makes Codex permission sync and platform-defaults seeding work in the same run, and the final summary no longer lists those as notes.
- The installer now contacts the Python Package Index when a package is missing. The opt-out and the 300-second limit bound that.
- The legacy report moves from the middle of the install output to the end, which is where the person who needs to act will look.
- VS Code and Cursor installs now run through the same bounded, windowless helper as Antigravity, so a hung editor CLI no longer blocks the install indefinitely.
- The distribution handbook inputs `scripts/installer.ps1`, `scripts/installer.sh` and `scripts/lib/integrations/runner.py` changed; the claim review for this change is recorded under `docs/releases/v4/v4.15/development/evidence/installer-auto-followups-handbooks/`.
