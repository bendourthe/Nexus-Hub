# Decision: Refresh an unedited managed file without asking

Status: implemented in v4.15.18 - both installers refresh a managed file silently when it still equals the copy the previous release shipped; only a real user edit reaches the end-of-run confirmation

## Problem

In an interactive install, `Safe-Copy` (`installer.ps1`) and `safe_copy` (`installer.sh`) kept every managed file whose bytes differed from the new catalog version and listed it under "Existing customizations detected" with one `Overwrite these with the Nexus-Hub version? [y/N]` prompt. A difference was treated as a user edit, but most differences were just the previous release's copy. The v4.15.17 upgrade showed it on two computers: `completion_gate.py`, `nexus_hub_cli.py` and `MANIFEST.sha256` were listed although nobody had edited them. A prompt that fires on every release teaches the user to answer `y` without reading, which is the habit that would overwrite a real edit.

## Decision

- **Read the previous fingerprints first.** At startup each installer reads `~/.nexus-hub/MANIFEST.sha256`, the SHA-256 list the previous install shipped, before this run replaces it.
- **Same bytes as the previous release means unedited.** When a destination differs from the new version but its hash equals the previous manifest's entry for the same repository path, the file is refreshed without asking.
- **The manifest itself always refreshes.** It is regenerated for every release and is not a user file.
- **Everything else is unchanged.** A file that matches no previous copy (a user edit, or an install from a CRLF checkout whose hashes differ) is still kept and listed for the single confirmation. `--yes`, `--force` and non-interactive runs still refresh everything.

## Alternatives considered

- **Keep asking for every difference.** Rejected: it is the false prompt described above, repeated on every release that changes a managed script.
- **Record per-file install hashes in a separate state file.** Rejected: the shipped manifest already holds the exact hashes, and a second record would need its own migration and repair path.
- **Back up and overwrite every differing file silently.** Rejected: a real user edit would be replaced without the user deciding, and the backup would be easy to miss.

## Consequences

- Upgrades stop listing files the user never touched, starting with the upgrade to v4.15.18 itself, because an upgrade runs the new release's installer against the previous release's manifest.
- A file edited by the user and then restored to exactly the previous release's bytes refreshes silently, which is correct because the bytes are the shipped ones.
- Tests: `tests/installer/test_no_prompt_install.py` drives both installers' own helpers for a previous-release copy, a user edit, and the manifest.
