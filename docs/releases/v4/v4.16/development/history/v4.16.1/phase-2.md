# v4.16.1 Phase 2: reactivate before restart

Recorded 2026-12-16 in the worktree `2026-12-16-v4161-memory-intervention`.

## Done

- T005: `context-degradation/SKILL.md` gains the Step 1 discriminator, the Step 3 ordering rule and the Bucket 1 single-item variant; the restart-first rationalization row and Best Practices bullet are scoped to the saturated case.
- T006: `tests/skills/test_rule_ownership_and_distribution.py` carries the single-ownership, distribution-boundary and point-estimate families plus the phase assertions. Eval delta not measured (needs-live-validation); see `v4.16.1-phase-2-evidence.md`.

## Verification

- Aggregate test: 8 passed. Related hook test: 8 passed.

## CI impact

None beyond existing scope; no remote CI.
