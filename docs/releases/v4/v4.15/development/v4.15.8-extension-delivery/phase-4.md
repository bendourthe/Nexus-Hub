# Phase 4 Evidence

**Version**: v4.15.8
**Phase**: 4, Packaging and Updates
**Tasks**: T017, T018, T019

## T017 Package reconciliation

- Package version bumped to 0.8.10 in `extensions/nexus-hub-settings/package.json` and `package-lock.json` (root entries only; no dependency, range or script changed). The monitors' own version fields were not touched because no monitor change was made.
- Commands: `nexusHubSettings.codexHistory` and `nexusHubSettings.refreshCodexTab` already ship; the palette entry for Refresh was added in Phase 3.
- Resources: `verify:package` requires 41 files and passes; the packaged set contains every compiled module, media file and font, and no developer artifact.
- Installer wiring: unchanged and sufficient (see `package-upgrade.md`).
- Platform capability visibility: `editorCapabilities` and `alertProvidersForEditor` are unchanged and cover VS Code, Cursor and Antigravity.

## Checks

- `npm run compile --silent`: exit 0.
- `npm run package --silent`: `DONE  Packaged: ... nexus-hub-settings-0.8.10.vsix (43 files, 505.4 KB)`.
- `npm run verify:package --silent`: `Package content verification passed (41 files; 41 required).`
- Scripted temporary-directory proof: see `package-upgrade.md`.

## CI impact

None. No workflow, shard, script or dependency changed. The version bump touches only the extension manifest and lock root.
