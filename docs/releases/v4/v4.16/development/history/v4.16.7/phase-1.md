# v4.16.7 Phase 1: Fast mode on documented keys

Recorded 2026-12-18 in worktree `2026-12-18-v4167-fast-gemini` on develop `89570c409`.

## Done

- T001: `development/v4.16.7/admission.md` records the integration SHA, installed builds, owner decisions, the known-gap texts and the vendor levers re-fetched that day. `fastMode` and `service_tier` are documented; the Antigravity extension exports are not documented by the vendor.
- T002: `development/v4.16.7/fast-decisions.md` chooses the engine preference as owner of the Nexus value and admission on documentation alone (no spend approval is recorded).
- T003: catalog control `fast` with rows `internal.fast`, `claude.fast_mode` and `codex.service_tier`; the new `cost_values`, `absent_values` and `value_aliases` fields; `apply.py` gates turning Fast on behind the presence check and the same for a reset that would restore it; `resolve.py` reports the vendor value, agreement with the Nexus value and "set outside Nexus Hub"; the approval-mode guard `.sh` and `.ps1` also block `settings set|reset|remove-override fast` and writes to `session-defaults.json` and `~/.nexus-hub/preferences.json`.
- T004: the Fast switch goes through the engine control, shows the cost confirmation, derives the session defaults from the engine value, shows the vendor value per host with an explicit apply action, and reads Manual for a Fable model.
- T006: evidence in `development/v4.16.7/phase-1-evidence.md`.

## Not done

- T005 (Fast in open sessions through the relay): the plan requires a recorded approval and a security review before any code, and none exists in this run. No code was written; DF-145 stays open.

## Verification

Engine, catalog and guard tests, the extension suite and a scratch-home run of the CLI and both guard scripts passed. See the evidence file.

## CI impact

One new pytest file under the existing `tests/settings_control` root, one new vitest file under the extension's existing test folder, changed guard and catalog tests. No pipeline file changed and no `scripts/ci/profiles.py` listing is needed.
