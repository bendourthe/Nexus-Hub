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

## Second delta: per-tool mode mapping

After the first review, `scripts/nexus_hub_cli.py` changed again. The read-only handbook check reported `distribution: stale evidence -- inputs: scripts/nexus_hub_cli.py`.

| Input | From | To |
|---|---|---|
| `scripts/nexus_hub_cli.py` | e8496c2ac5d6abfff2db4cdd146ea3092672ca54579ee6269e3c3fdb15772057 | 2ddab8d7b913a89a1f8ec68bb00b00f2672a8d8492487c96a555400f6e99bd8d |

- `nexus-hub settings show` and `settings set` accept `--editor-state <json>`, a small object of editor setting keys that the panel read, because the command line cannot read VS Code settings. `show --json` adds `tools` and `mismatches` to the `approvals` object. The help text lists the Cursor CLI and Antigravity CLI as `--tool` values.
- Claim review: the handbook says nothing about the `settings` subcommand arguments or the `approvals` object. "Both installers also distribute nexus_process.py beside native commands" and the other claims named in the first review are unchanged, because the installers did not change in this step. No sentence in the handbook becomes false.

No handbook source, model, composition, generated output or rendered evidence changes. Only the digest of this one input is refreshed, with this section as the content review.

## Guide Citations

`guides/website/nexus-hub-guide.html` cites installer lines in `data-src` attributes, 47 of them. The installer edits moved lines, so every citation was remapped through a line-exact diff of each installer on `develop` against this branch (difflib matching blocks, no offset guessed). 17 citations changed. Every remapped citation points at a line whose text is identical to the line it cited before, and no cited line sat in a changed region.

## Third delta: merge with develop at v4.15.14

`develop` released v4.15.14 while this branch was open, and merging it (`cae7a7265`) moved both installers again. On `develop` the only installer change is the version line: `NEXUS_HUB_VERSION="4.15.8"` became `"4.15.14"` in `installer.sh`, and the matching line changed in `installer.ps1`.

| Input | From (this branch) | From (develop) | To (merge) |
|---|---|---|---|
| `scripts/installer.ps1` | 7cad74d1d96857cbf23685447170fca7f9e62bf258d1085892cb398042d85ad8 | 70dc6a9bd13d20690b54872c2b93e2e840f1592b9c71a078f43078ff05c3eb19 | dd81e254351b46d3336a5ed38ab955cf219d02e296b0ba8d9e0e96899d7863b3 |
| `scripts/installer.sh` | 46f3ca7707af54b3d579f51061519ed5794058be2f5e9c426a06f1db44965a6a | 3eff6d0f7b4c88b3b59bc6aae462b192a222bd6e48615ef885898324c9165471 | 88794027ef0622db2f5f993d0466e626f2effc5dfd2e5411da49fbe5b24142f8 |

- Claim review: the handbook states no installer version, so the version line makes no sentence false. The approval-mode block reviewed in the first delta is unchanged by the merge.
- Guide citations: develop's 47 installer citations in `guides/website/nexus-hub-guide.html` were remapped to the merged installers through the same line-exact diff; 17 changed, and each cited line has the same text as before.

No handbook source, model, composition, generated output or rendered evidence changes. Only the two installer digests are refreshed, with this section as the content review.

## Fourth delta: merge with develop at v4.15.15

`develop` released v4.15.15, and merging it moved both installers again. On `develop` the only installer change is the version line (`NEXUS_HUB_VERSION` 4.15.14 to 4.15.15), as in the third delta.

| Input | From (develop) | To (merge) |
|---|---|---|
| `scripts/installer.ps1` | 4c6827f05618abee43b6f6c9e49257bb2449ffd8f28c21262f9b0459bab25f05 | 1474ecd3f4fa94d9a4774c602709b59413b37604ed173b11f5118b8c0561499d |
| `scripts/installer.sh` | 79bb95fb92f3d2f2ebfb12b449cdc15eea2d7d4beaf2d0f90495ac1c17af8f28 | a09387d379cf6c49539a6bd6d3f0af02fe8d6a27ff7043846f55084a5d26e3bf |

- Claim review: the handbook states no installer version, so no sentence becomes false.
- Guide citations: develop's installer citations were remapped to the merged installers through the same line-exact diff; 17 changed, each to a line with identical text.

No handbook source, model, composition, generated output or rendered evidence changes.
