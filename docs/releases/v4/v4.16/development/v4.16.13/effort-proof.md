# v4.16.13 Effort Proof

**Summary:** What Claude Code itself reports for the shipped settings before and after the repair. Read it when checking that the declared effort reaches the current models. Key topics: `/effort status`, alias resolution, no sign-in.

**Date:** 2026-12-22
**Client:** Claude Code 2.1.355 on Windows 11
**Method:** Each case ran `/effort status` in its own throwaway profile. The profile held only `model`, `effortLevel`, and `modelSettings` from `catalog/hooks/settings.json`, taken from the baseline commit ("before") or from this change ("after"). There was no sign-in, no model request, and no cost, and network attempts went to a local listener.

## Results

| Settings | Requested model | Resolved model | Client report |
|---|---|---|---|
| before | `opus` | `claude-opus-5-6` | `Effort level: auto (currently medium)` |
| after | `opus` | `claude-opus-5-6` | `Current effort level: high` |
| before | `sonnet` | `claude-sonnet-5-6` | `Effort level: auto (currently medium)` |
| after | `sonnet` | `claude-sonnet-5-6` | `Current effort level: high` |
| before | `claude-haiku-5-5` | `claude-haiku-5-5` | `Current effort level: high` |
| after | `claude-haiku-5-5` | `claude-haiku-5-5` | `Current effort level: high` |
| before | `claude-fable-5-2` | `claude-fable-5-2` | `Effort level: auto (currently medium)` |
| after | `claude-fable-5-2` | `claude-fable-5-2` | `Current effort level: high` |
| before | `claude-opus-5-5` | `claude-opus-5-5` | `Current effort level: high` |
| after | `claude-opus-5-5` | `claude-opus-5-5` | `Current effort level: high` |

The repair moves Opus 5.6, Sonnet 5.6, and Fable 5.2 from the vendor default to the declared level. Haiku 5.5 and Opus 5.5 are unchanged.

## Limits

- `claude_effort()` in `scripts/dev/settings_proof_spike.py` returns `unreadable` for `Effort level: auto (currently medium)`, so this proof records the full text.
- A signed-in session was not tested here. The [last-phase evidence](../v4.16.13-last-phase-evidence.md) records that check.
- An organization setting can override user settings. That case was not tested.

## Input for v4.18.0 T018

`extensions/nexus-hub-settings/src/installationDefaults.ts` starts with `default_effort: "medium"`, while the installer declares High. This plan changes neither.
