# Distribution Handbook Claim Review, v4.15.10 Approval Modes

This review re-binds the unchanged distribution handbook to the v4.15.10 branch after three of its inputs changed: `scripts/installer.ps1`, `scripts/installer.sh` and `scripts/nexus_hub_cli.py`. The change surfaced when the read-only handbook check at `f9c5ff9ca` reported `distribution: stale evidence -- inputs: scripts/installer.ps1, scripts/installer.sh, scripts/nexus_hub_cli.py`.

## Delta

The starting digests are the ones recorded in the handbook snapshot, which equal the LF-normalized digests of the files on `develop` (merge `78edfce19`). The new digests are those of this branch.

| Input | From | To |
|---|---|---|
| `scripts/installer.ps1` | 22f289910db25d5131af6b8547239d5b917f195cb48d4fd1ad0b0c6ada867faf | 7cad74d1d96857cbf23685447170fca7f9e62bf258d1085892cb398042d85ad8 |
| `scripts/installer.sh` | 35956d76834959a296fdadfa7486b7a5cebefe6476db54514588a5da80761b3f | 46f3ca7707af54b3d579f51061519ed5794058be2f5e9c426a06f1db44965a6a |
| `scripts/nexus_hub_cli.py` | 202bc000599bfbe61b9c6bbb093aee440f6f0d7e131bb6462010b4926dba602a | e8496c2ac5d6abfff2db4cdd146ea3092672ca54579ee6269e3c3fdb15772057 |

## Input Changes

- Both installers copy `scripts/approval_mode.py` beside the other flat scripts. On a brand-new install only, they then run `approval_mode.py init-default`, which seals the `auto` approval mode, and report the result. A brand-new install is detected from the absence of the install-state markers `VERSION`, `scripts`, `bin`, `runs`, `templates`, `skills` and `hooks` under `~/.nexus-hub`. Every other run writes no mode file, so an existing install stays `manual` until a person picks a mode. The Bash and PowerShell installers carry the same behavior and the same messages.
- `scripts/nexus_hub_cli.py` accepts `nexus-hub settings set approvals <manual|auto|full-auto>` and adds one `approvals:` line (and an `approvals` object in `--json`) to `nexus-hub settings show`. A missing store leaves the `show` document unchanged.

## Claim Review

Each claim in the handbook source was read against the three changes.

- "Both installer entry points prepare the bundle and invoke platform integration logic": unchanged. The new block copies one more script and runs one command; it does not change the integration runner.
- "The Bash installer reports optional extension build failures and continues the core install": unchanged. The new `init-default` call is not part of the extension build, and a failure of it prints a note and continues in both installers.
- "Both installers also distribute nexus_process.py beside native commands": still true. The installers now also distribute `approval_mode.py`; the handbook does not name the list of distributed scripts, so no sentence becomes false.
- "Owned-file writing consults the installation manifest" and "Claude core settings keep a separate record of defaults Nexus-Hub actually wrote": unchanged. The approval mode writes its own sealed file and writes the derived posture through the existing settings engine and its record, with the same rules.
- "Both installers activate user-attribution Git hooks from a digest-checked copy": unchanged.
- The three delivery shapes, name resolution, Claude Code project instructions and the inspection section: untouched by these changes.

The handbook does not describe the fresh-install default. That behavior is documented in the settings guide (`guides/NEXUS_HUB_SETTINGS.md`, "Approval Modes") and in `docs/policy/approval-modes.md`, which are the owners of that statement. Adding a sentence here would change the handbook source and require a new build and rendered receipt, which this review does not justify: nothing the handbook says is wrong.

No handbook source, model, composition, generated output or rendered evidence changes. Only the input digests of the three changed files are refreshed, with this record as the content review. The build and rendered receipts stay valid because the handbook output digest is unchanged.

## Guide Citations

`guides/website/nexus-hub-guide.html` cites installer lines in `data-src` attributes, 47 of them. The installer edits moved lines, so every citation was remapped through a line-exact diff of each installer on `develop` against this branch (difflib matching blocks, no offset guessed). 17 citations changed. Every remapped citation points at a line whose text is identical to the line it cited before, and no cited line sat in a changed region.
