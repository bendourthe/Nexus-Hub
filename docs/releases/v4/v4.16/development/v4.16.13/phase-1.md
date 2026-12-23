# v4.16.13 Phase 1 - Current Model Defaults

**Summary:** What Phase 1 changed, how it was checked, and what it leaves for Phase 2. Key topics: effort defaults, installer upgrade rule, coverage test, proposed known gaps.

**Date:** 2026-12-22
**Baseline:** [baseline.md](baseline.md)
**Real-client result:** [effort-proof.md](effort-proof.md)

## Done

- **Defaults:** High is declared for `claude-opus-5-6`, `claude-sonnet-5-6`, and `claude-fable-5-2`. The four earlier entries stay.
- **Model lists:** the settings list and the Anthropic column of the model map name the four current IDs. The Training page was regenerated.
- **Upgrade rule:** both installers add no new per-model effort entry when the user saved a different level for any model.
- **Coverage test:** every current ID needs an effort default. Older IDs may stay.
- **Release step:** `platform-contract-verification` now compares the models that aliases resolve to with the declared entries.
- **Follow-ups of the installer edit:** 47 line citations in the guide were remapped, and the distribution handbook evidence was refreshed.

## Red Before Green

| Check | Before the fix | After |
|---|---|---|
| Coverage rule with the new ID list and the old defaults | Named the three missing models | Pass |
| Recorded High seeds extend to new models, both installers | Failed | Pass |
| Medium saved for one model, both installers, new defaults only | Failed | Pass |
| Low saved for an older model, both installers, new defaults only | Failed | Pass |

The general `medium`, `low`, and `xhigh` cases already passed, because both installers checked the general key.

## Checks

| Scope | Result |
|---|---|
| Core-settings seeding, Bash and PowerShell 5.1 | 127 passed, 0 skipped |
| Catalog, defaults, lever, and model map validators | 187 passed |
| Settings engine | 519 passed, 4 skipped |
| Settings command line | 19 passed, 11 skipped |
| Other tests that read the changed files | 309 passed, 16 skipped |
| Guide citations and Training stamp | 12 passed, 24 skipped |
| Fast profile | 20 passed, 0 failed |
| Docs checks of the full profile | 10 passed, 0 failed |
| Ruff on the changed Python files | 0 findings |

This machine has no `jq`, so the Bash installer cases are normally skipped here. They ran with the official `jq` 1.8.2 binary, checked against its published SHA-256 and kept in a scratch folder. The skipped cases in the other rows were not investigated one by one; hosted CI runs them.

## Deviation

The plan says to look at existing `claude-*` entries. The installers look at every `modelSettings` entry, because a provider form such as `us.anthropic.claude-...` is also a user's choice. The effect is that they add less, never more.

## Plan delta

**No delta.** The vendor pages, the failing tests, and the client all matched the plan. Phase 2 is unchanged.

## CI impact

No new command, dependency, environment variable, test file, or artifact. The new cases are inside two files that the pipeline already runs.

## Deferred final validation

No Phase 1 task is deferred. The full local gate with coverage and the installer smoke suite belong to T017.

## Proposed Known Gaps

Phase 2 writes these to the shared ledger, after v4.16.12 merges.

- **General level on new models:** a user with a general `xhigh` or `low` gets the vendor default on the current models, because Claude Code ignores the general key there. Remedy: run `/effort`.
- **Different per-model level:** a user who saved a level other than High for one model gets no entry for the new models, so those run at the vendor default until the user chooses.
- **Two starting values:** the installer declares High and the settings extension starts at Medium. Input for v4.18.0 T018.
- **Helper wording:** `claude_effort()` cannot read `auto (currently ...)`.
- **Cursor IDs:** the Cursor model IDs in the plan's routing table are not confirmed.
