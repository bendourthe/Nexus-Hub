# Package and Upgrade Evidence

**Version**: v4.15.8
**Task**: T018

## Package identity

| Item | Value |
|---|---|
| Extension | `nexus-hub.nexus-hub-settings` |
| Version | 0.8.10 (was 0.8.9 at the base; the bump lets an editor treat the package as an upgrade) |
| VSIX | `nexus-hub-settings-0.8.10.vsix`, 517,529 bytes, 43 files |
| VSIX SHA-256 | `bcdd795b6fad9546a6f6de94edd0cdc83879c88ed3047f3b94a35d6f206a0314` |
| Built with | `npm run compile --silent`, `npm run package --silent`, `npm run verify:package --silent` (`Package content verification passed (41 files; 41 required)`) |

The VSIX is not committed (it is ignored); the hash identifies the build from this phase's source. A rebuild from a different line-ending checkout may give a different hash, so compare the per-file results below when in doubt.

## Packaged bytes versus source

Scripted with a temporary extraction (nothing outside a temp directory was written):

- 41 extension files inside the package; 40 compared byte for byte with the built tree; all matched.
- The one difference is the README, which `vsce` rewrites (relative links resolved to the repository URL). That is the packager's normal behavior and not a source difference.
- No source, test, script, source-map or lock file is packaged.
- Packaged version 0.8.10 sorts above 0.8.9.

## Clean install and upgrade preservation, from the packaged bytes

The packaged `out/installationDefaults.js` ran against five sandboxed temporary profiles (a temporary Hub folder, `CLAUDE_CONFIG_DIR` and `CODEX_HOME` set to temporary folders, no real home read or written):

| Profile | Result |
|---|---|
| Factory clean, provider Fast off or absent | Seeded `preferences.json` `{ "default_effort": "medium" }` and `session-defaults.json` with `fastMode: false`, a revision and `codexTabs: true` |
| Factory clean, provider Fast on | Seeded Medium and tabs on; no `fastMode`, so the provider's Fast on is kept |
| Partial upgrade: `preferences.json` exists, `session-defaults.json` absent, provider Fast on | Nothing written; `preferences.json` byte-equal; no conflicting Fast-off choice created |
| Malformed `preferences.json` | Preserved byte for byte; reported as invalid |
| Provider settings unreadable | Nothing written; reported as unresolved |

Preservation of explicit Hub choices, malformed files and a concurrently created file is also covered by the 20 initializer tests in the suite (`installationDefaults.test.ts`).

## Recovery paths

- Hub files: never rewritten by initialization, so there is nothing to recover.
- Native UI adapter: originals are kept under the extension's own global storage `native-ui` receipts; `restoreVendorUi(receiptPath)` restores them only when the vendor file still equals the recorded adapter output.

## Installer wiring review (read only)

`scripts/installer.sh` and `scripts/installer.ps1` build the extension with `npm install`, `npm run compile` and `npx vsce package --no-dependencies`, then run `--uninstall-extension` and `--install-extension <vsix> --force` for each detected editor. This phase added no source file, command or resource, so no installer or parity change is needed. The uninstall-then-force-install order is the Early Installer Preservation Gate concern in the plan; it belongs to the installer owner and is unchanged here.

## Not covered here (maintainer action)

A real editor install of the package, including the editor accepting the upgrade over an installed 0.8.9, needs the maintainer's own editors. Steps are in the final report of this run.
