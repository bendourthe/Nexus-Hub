# v4.15.29 Phase 4 - Final Duties and Publication

**Plan**: [v4.15.29 plan](../../../plans/v4.15.29-guard-options-and-plan-proof.md), tasks T015 to T020

**Date**: 2026-12-13 to 2026-12-14

**Run**: full-auto, record nonce `58c21df3932bbdf335f4e6075ee24568`, worktree `~/.worktrees/nexus-hub/2026-12-13-v41529-guard-options-and-plan-proof`

## What changed

- Known gaps: QG-24, QG-25 and QG-26 resolved; DF-179 recorded in a new `docs/releases/v4/v4.22/known-gaps.md` under v4.22.21, because the record carries no `carry-gaps` class (`minor_close.py carry` printed `REFUSED: approval-not-covered`) and v4.22.21 owns the fix.
- CHANGELOG entries, last-phase evidence, and the integration through pull request #880 (merged at `e6e987b9b`).
- Two corrections found by the full gate and fixed before the push: a v4.15 version literal in a checker docstring, and T007's refusal of every glob, narrowed to a glob in the first path segment (see the Phase 2 plan delta).

## Tests

See `## Full-suite testing and stabilization` in the [last-phase evidence](../../v4.15.29-last-phase-evidence.md): every step that did not pass under the doubled load passes alone; fast profile 20 of 20 passed.

## CI impact

None beyond the plan's own files; the hosted run on #880 passed every check.

## Deviations

- The first full-gate attempt was believed stopped and was not, so two full gates ran at once; each step that did not pass was rerun alone rather than repeating 8.8 hours of gate.
- Detached reruns started from PowerShell lacked `cat` on PATH; the affected hook shard was rerun from Git Bash.

## Plan delta

**Disposition**: Incomplete (non-blocking).

**Evidence**: T015 assumed the deferred item could stay in the v4.15.29 section; without `carry-gaps` the completion checker would read it as unmet, so it is recorded in the owning plan's ledger.

**Consequence for remaining phases**: none; this is the last phase.
