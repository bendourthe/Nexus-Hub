# Known Gaps - v4.22

**Project**: Nexus-Hub
**Status**: in-progress
**Open items**: 1

## v4.22.21

### Summary

| Category | Open | Resolved |
|---|---|---|
| Not implemented (NI) | 0 | 0 |
| Deferred (DF) | 1 | 0 |
| Bugs / regressions (BG) | 0 | 0 |
| Warnings (WN) | 0 | 0 |
| Missing tests / coverage gaps (MT) | 0 | 0 |
| Quality-gate gaps (QG) | 0 | 0 |

### Open Items

#### DF-179: The git guard does not see git reached through a variable, an alias or a script

**Source phase**: v4.15.29 Phase 1, 2026-12-13 (recorded here because v4.22.21 owns the fix)

**Plan reference**: [v4.15.29 plan](../v4.15/plans/v4.15.29-guard-options-and-plan-proof.md), Scope Cut-Lines, Deferrable

**Reason**: The destructive rules match the word `git` followed by the subcommand in one segment, so `command git clean -f` and `env git clean -f` are blocked (checked in both siblings on 2026-12-13). A command that never spells both out is not: a git name held in a variable (`g=git; $g clean -f`), a git alias (`git nuke`), a shell alias or function, or a script that runs git. Full command reading is the subject of v4.22.21.

**Suggested next step**: v4.22.21 reads the command into words and resolves variables, git aliases and shell aliases or functions before matching, and treats a script that runs git as unchecked; keep this plan's T005 cases and the accepted false block in its case table.
