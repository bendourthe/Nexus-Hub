# v4.16.13 Phase 2 - Final Checks and Publication

**Summary:** What the final phase of v4.16.13 found, fixed, and left open. Key topics: cleared effort levels, false status, gate results, plan delta.

**Date:** 2026-12-23
**Evidence:** [last-phase evidence](../v4.16.13-last-phase-evidence.md)

## Fixed

- **Cleared level:** an upgrade added High for new models after a person had cleared a level. Both installers now treat a cleared level as a choice.
- **Settings report:** a user-level `CLAUDE_CODE_EFFORT_LEVEL` value no longer gives a false `not-covered` status.
- **PowerShell comparison:** a one-item list is no longer treated as its single value.

## Checks

The full gate was not green on this PC. Every failure was run again and traced to machine load, a missing package, or the Microsoft Store Python. The evidence file has the table.

## Plan delta

**Incomplete, not blocking.** The plan assumed that a different choice always appears as a saved level. A cleared level is also a choice. The rule was widened inside sub-task 1.3's scope, with new tests for both installers. No later phase is affected.

## CI impact

No pipeline file, command, dependency, or test file was added.

## Known Gaps

DF-217 to DF-223 in the [v4.16 ledger](../../known-gaps.md).
