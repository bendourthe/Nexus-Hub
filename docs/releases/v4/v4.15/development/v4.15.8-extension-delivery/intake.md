# Extension Delivery Intake

**Version**: v4.15.8
**Tasks**: T001, T002, T004
**Admitted base**: `c3062d9df01b250a45dd5820e28026fa295e3ab7` (branch `feat/v4.15.8-extension-delivery`)
**Plan SHA-256 (git index bytes, LF)**: `cf83c90bb1ab2fa3637f5a8f74fcc4ba88b96dacd71e834b8958674958c3fc40`

## Receipt provenance

The plan describes T001-T003 as coordinator read-only preparation with receipts staged outside the repository. For this run the maintainer decisions of 2026-11-27 satisfied the entry gates and the member was natively admitted, so the same read-only checks were re-run inside the admitted worktree and recorded here directly. No receipt was staged externally, and none was imported.

## T001 Queue, owner checkpoint and installed versions

| Check | Observation |
|---|---|
| Predecessors | v4.15.6 migration campaign closed with approved exceptions; v4.15.7 released (PR #732 `release/v4.15.7-prep` is in the history below the admitted base). Both recorded by the maintainer on 2026-11-27. |
| Owner checkpoint | `f25364a8b2100c1b86cc9f2823e2036af072079b` and `d6f9ec14a6a2ce8762398975b799f8cb15555523` are both ancestors of the admitted base (`git merge-base --is-ancestor` returned success for each). |
| Acknowledgement | The maintainer acknowledged develop's copy of the settings-extension work as the adopted baseline on 2026-11-27. Recorded as instructed; this worker did not obtain it. |
| Extension package version at base | `nexus-hub-settings` 0.8.9 (`package.json`). The plan text names 0.8.2; develop is newer. |
| Settings extension commits after the checkpoint | 10 commits touch `extensions/nexus-hub-settings` since `f25364a8b` (latest `5481ed527`); the baseline is a superset of the checkpoint for the claimed paths. |
| Installed Codex build (read only) | `openai.chatgpt` 26.1120.50957. Its `out/extension.js` SHA-256 is `953a7a049727b87df78b932af62acceaa03419f26b8af6ab793ce62ad5d4e31a`. |
| Reviewed adapter recipe | Codex 26.1021.22027, original `out/extension.js` SHA-256 `a9cc6736...e4f1b926f4e627`. The installed build is not the recipe build. |
| Installed manifest state | The installed Codex manifest already lists `nexusHubSettings.openCodex`, so an earlier Nexus build edited it. Nothing was changed by this run. |

Nothing was installed, moved, written outside the worktree, or changed in any host profile.

## Initialization history and effective-setting precedence

Read from the adopted source, not assumed:

- `~/.nexus-hub/preferences.json` holds the Hub effort (`default_effort`). Absent means no Hub effort choice.
- `~/.nexus-hub/session-defaults.json` holds `fastMode`, `fastRevision` and `codexTabs`. Absent `fastMode` reads as `null`, which means the extension pushes no Fast value to a provider. Absent `codexTabs` reads as `true`.
- `~/.nexus-hub/usage-alerts.json` holds one boolean per provider. Anything other than an explicit `false` reads as on.
- `initializeInstallationDefaults` ran on activation when `VERSION` exists and created each of the first two files independently when absent. It did not parse existing files, so malformed data was preserved but never reported.

## T002 Smallest complete contribution

The checkpoint is already part of the base, so there is nothing left to port. The smallest contribution is the set of corrections below, traced to plan outcomes.

| Outcome | State at base | Gap | Task |
|---|---|---|---|
| Host-scoped alert master | `alertProvidersForEditor`, scoped `writeUsageAlert`, panel master with counts | No test drives the 2/3, 3/3, 0/3, 3/3 sequence with byte-equal off-host flags | T006, T007, T009 |
| First-install defaults | Each absent file is seeded independently | A profile with `preferences.json` and no `session-defaults.json` gets `fastMode: false` even when the provider has Fast on; malformed files are not reported; one missing file is treated as a clean install | T008, T009 |
| Codex History | Quick pick over `CODEX_HOME/session_index.jsonl`, opens `chatgpt.conversationEditor` | Labels render `$(name)` as icons, the index is read through a link-following open, a relative `CODEX_HOME` is accepted, no profile isolation tests | T012, T015 |
| Account boundary for History | Index rows carry only `id`, `thread_name`, `updated_at` | No account field exists to prove isolation (decision D1 in the Phase 3 evidence) | T012 |
| Refresh | Runs from the palette with no Codex editor; without the adapter it restarts Codex and refreshes every panel | Must target only the active Codex editor and no-op clearly otherwise | T012 |
| Adapter | Recipe pinned to build 26.1021.22027; installer is hash-bound | Installed build differs, so only the manifest menu route applies (T011) | T011, T014 |
| Package and upgrade | `verify:package` present | Needs a run against the final source and an isolated clean/upgrade proof | T017, T018 |

Excluded and untouched: effort controls, profile expansion, guardrail redesign, Claude and Cursor adapters, monitor `package.json` dependency changes, Gemini provider mapping, the Cursor encrypted-session repair, and the adjacent 60-second-to-10-second warning change.

## T004 Port

No source was ported: the base already contains the checkpoint. Runnable baseline from the admitted worktree, using `npm ci --silent` then `npm run compile --silent` and `npx vitest run` in `extensions/nexus-hub-settings`:

- Compile: exit 0.
- Tests: 31 files passed, 510 tests passed, 3 skipped.
- `git status` stayed clean after install and compile (`node_modules` and `out` are ignored).
