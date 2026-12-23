# v4.16.13 Baseline

**Summary:** The state before the v4.16.13 repair: commit, model lists, vendor evidence, and file overlap. Read it to see what the repair changed and why. Key topics: Claude model IDs, effort defaults, alias resolution, overlap check.

**Date:** 2026-12-22
**Baseline commit:** `08d3bc65c5830b5e8db3cd65bab566899d4e026c` (`develop`)
**Worktree:** `~/.worktrees/nexus-hub/2026-12-22-v4.16.13-adoption-opus-5-6-guidance`
**Branch:** `feat/v4.16.13-adoption-opus-5-6-guidance`

## Model Lists Before the Change

| File | Claude IDs |
|---|---|
| `configs/platform-defaults.json` | `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5`, `claude-fable-5-1` |
| `scripts/lib/settings_control/claude_model_ids.json` | the same four IDs |
| `last-known-model-map.json` | the same four IDs |

All three lists were equally old, so the existing equality test passed.

## Vendor Evidence

Both pages were fetched on 2026-12-22 as Markdown.

- [Model configuration](https://code.claude.com/docs/en/model-config), version table: "`opus` resolves to Opus 5.6 and `sonnet` to Sonnet 5.6" (v2.1.354).
- Same page, effort section: "In your user settings file, Claude Code ignores a top-level `effortLevel` key for Opus 5.5, Sonnet 5.5, Haiku 5.5, Fable 5.2, and newer models."
- Same page, default effort: "`medium`: Fable 5.2, Opus 5.5 and later, Sonnet 5.5 and later, and Haiku 5.5".
- Same page, Fable: a saved `claude-fable-5-1` choice moves to the `fable` alias on subscription plans, and "Console accounts, third-party providers, and project, local, or managed settings keep `claude-fable-5-1`". This is why the older entry stays.
- [Models overview](https://platform.claude.com/docs/en/models/overview): the current IDs are `claude-fable-5-2`, `claude-opus-5-6`, `claude-sonnet-5-6`, and `claude-haiku-5-5`.

The behavior matches the plan, so no task changed.

## Overlap Check

- **Minor analysis:** `replan_minor.py` read v4.16.1 and v4.16.13 and found no conflicting pair. No change proposed.
- **Open v4.15 tasks:** the only shared path is `scripts/lib/settings_control/catalog.json`, named by v4.15.10 T020 for the approvals control. This plan edits one unrelated note in that file. No conflict.
- **v4.16.12 (pull request 953):** its files are the settings extension and release documents. It shares only `CHANGELOG.md`, `docs/todos.md`, and the known-gaps ledger, which this plan edits in its final phase after v4.16.12 merges.
- **Parallel plans:** none started. v4.16.1 is a separate plan outside this run's approval.
