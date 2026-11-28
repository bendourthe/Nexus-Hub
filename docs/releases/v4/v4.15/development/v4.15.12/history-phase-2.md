# v4.15.12 Phase 2 Session History

Summary: record of Phase 2 (lifecycle boundaries) of the v4.15.12 plan. Covers tasks T006 to T009, results, CI impact and plan delta.

## Plan reference

`docs/releases/v4/v4.15/plans/v4.15.12-adoption-harness-safety-and-maintenance.md`, Phase 2. Started 2026-11-17T23:41Z. Frontier at high per the plan.

## Subtasks

- T006: stage matrix (input, pre-tool, post-tool, final output) and rules in `lifecycle-hooks.md`, section "What a block means at each stage".
- T007: section "Capability and authority limits": enforced boundaries, unsupported stays unsupported, worktrees are not confinement, remembered text cannot grant permission, cancellation as a host state change, fresh authority on owner change.
- T008: 10 lifecycle cases (2 held out), 10 valid and 9 unsafe controls, and a stage rule set in the oracle.
- T009: focused checks and this history.

## Test results

Lifecycle 24 passed, recovery 31 passed, fast gate 18 passed, registry, Unicode and diff checks clean.

## CI impact

None. No pipeline file was edited.

## Deviations

None.

## Plan delta

No delta. Phase 2 matched the plan; Phase 3 carries a known constraint that the `loop-engineering/SKILL.md` link in T010 is a coordinator delta because v4.15.5 writes that file.

## Next steps

Phase 3: maintenance-jobs reference, scoped-decisions reference, maintenance-outcomes reference and their oracle cases.
