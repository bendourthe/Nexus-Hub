# v4.16.7 Phase 2: Gemini monitor in VS Code

Recorded 2026-12-18 in worktree `2026-12-18-v4167-fast-gemini` on develop `89570c409`.

## Done

- T007: `languageServer.ts` accepts a VS Code host when the exports of `google.google-antigravity` give a valid endpoint that answers `GetUserStatus` on the loopback address; process discovery stays limited to Antigravity hosts. The provider activates the extension with an eight-second bound, re-reads on `extensions.onDidChange`, shares one request between overlapping refreshes, and the monitor shows an unavailable state with its reason when the source cannot be verified. Monitor version 0.2.0, README and package description updated.
- T008: both installers list the VS Code extensions with a windowless `--list-extensions` and install the Gemini monitor into VS Code when `google.google-antigravity` is present (VS Code becomes the only host when the Antigravity IDE is absent; an unreadable list is skipped with a note). The legacy-extension sweeps were read and do not touch the monitor, so they are unchanged. `configs/installer-parity.json` gained the new helper pair.
- T009: evidence in `development/v4.16.7/phase-2-evidence.md`.
- Follow-ups an installer edit creates, done here under the task prompt: the distribution handbook evidence digests and a claim review under `development/evidence/v4.16.7-handbooks/`, and the guide `data-src` installer line citations remapped by line text.

## Verification

Monitor suite 133 passed, installer smoke 44 passed, routing test 14 passed (bash and PowerShell, five scenarios), installer parity PASS, PowerShell 5.1 parse clean with the byte-order mark kept. Four full-installer PowerShell tests in `tests/installer` fail on this host before reaching any extension step because `...\WindowsApps\python.exe` is a Store alias that PowerShell cannot call; they are unrelated to this change.

## CI impact

Changed installer tests and monitor tests; no new command or dependency and no pipeline file changed.
