# Decision: Seed two editor defaults into an installed Antigravity IDE

Status: implemented - a global `antigravity2` install pins `antigravity.autoOpenFiles` false and `workbench.editor.enablePreview` true in an existing IDE profile, seed-if-absent

## Problem

Files an agent edits open as tabs in the Antigravity IDE and crowd the tab bar. Two settings control it. Both vendor defaults already avoid the clutter, but a user who set `enablePreview` false or `autoOpenFiles` true gets it back, and a pinned value survives a vendor default change.

## Decision

- `scripts/lib/integrations/_antigravity_editor.py` merges the two keys into `User/settings.json` of `Antigravity IDE` and the legacy `Antigravity` directory, only when the `User` directory already exists. It runs once from `Antigravity20Integration.install_global`, so both installers get it and neither installer script changes.
- Seed-if-absent. An explicit different value is kept and reported with one hint naming the key and the overwrite command. `ctx.overwrite` (the installer's `--overwrite`, also used by `repair`) replaces it; no new flag exists.
- The file is JSONC, so it is edited as text by value span. Comments, other keys, indentation and line endings survive, the write is UTF-8 without BOM and atomic, and an unscannable file is left untouched with a report line.
- The file is not recorded in the install manifest, so uninstall and drift checks never treat the editor's own settings as Nexus-Hub-owned.
- Evidence (2026-11-30): the installed vendor extension manifest (`google-antigravity` 1.12.0) for `antigravity.autoOpenFiles`, and the VS Code preview-mode documentation for `workbench.editor.enablePreview`. Recorded in `docs/policy/platform-defaults-levers.md`.

## Alternatives considered

- **Declare the keys in `configs/platform-defaults.json`.** Rejected: that source drives per-platform CLI defaults and derived artifacts with a fixed per-platform path, while this target is an editor profile with several OS-specific candidates, and the file is JSONC where that seeder rewrites plain JSON and would drop comments.
- **Parse and re-dump with `json`.** Rejected: it deletes user comments and trailing commas.
- **Create the editor directory when missing.** Rejected: it would create config for software the user does not have.
- **Always overwrite.** Rejected: it would reset a deliberate user choice on every install.
- **A new opt-out flag or environment variable.** Rejected: setting the opposite value already opts out, and the existing overwrite mode already applies the default.
- **Do nothing.** Rejected: the maintainer asked for the pin, and the cost is two keys.

## Consequences

- A clean IDE profile gains two lines; a profile that already matches is byte-identical after a second run.
- A user who deliberately keeps the opposite value sees one hint line per key on each global install.
- The `Antigravity` legacy directory is also seeded when present.

## Risks

- The IDE could rename a key; the effect is an inert line in `settings.json`.
- A comment after the last member on the same line moves to the inserted line's end; no content is lost.
- Live behavior in a running IDE was not exercised; the evidence is the vendor manifest and documentation.
