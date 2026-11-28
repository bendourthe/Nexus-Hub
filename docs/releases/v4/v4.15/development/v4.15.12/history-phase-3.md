# v4.15.12 Phase 3 Session History

Summary: record of Phase 3 (maintenance jobs and decisions) of the v4.15.12 plan. Covers tasks T010 to T014, results, CI impact, deviations and plan delta.

## Plan reference

`docs/releases/v4/v4.15/plans/v4.15.12-adoption-harness-safety-and-maintenance.md`, Phase 3. Frontier at max per the plan.

## Subtasks

- T010: `loop-engineering/references/maintenance-jobs.md` created. The link from `loop-engineering/SKILL.md` is a coordinator delta (claimed by v4.15.5), so T010 stays unchecked until it is applied.
- T011: `agent-memory/references/scoped-decisions.md` linked from `agent-memory/SKILL.md`.
- T012: `product-pulse/references/maintenance-outcomes.md` linked from `product-pulse/SKILL.md`, with a hand calculation on synthetic rows.
- T013: 10 maintenance, 9 decision and 2 outcome cases (held-out subsets frozen), with 21 valid and 32 unsafe controls in the oracle.
- T014: focused checks and this history; evidence in `phase-3-evidence.md`.

## Test results

All oracle tests 117 passed; the phase expectation `-k 'maintenance or decision or outcome'` 62 passed; fast gate 18 passed; registry, bundle audit, budget, Unicode and diff checks clean.

## CI impact

None. No pipeline file was edited.

## Deviations

- Link from `loop-engineering/SKILL.md` deferred to the coordinator because v4.15.5 owns that file.
- T010 and the first exit item are left unchecked pending the link delta.
- Maintenance case ids contain `mnt`, `dec` and `out` prefixes so the plan's `-k` filter selects them by test name.

## Plan delta

No delta to the plan text. One dependency note for the coordinator: the maintenance-jobs link depends on v4.15.5 landing first.

## Coordinator deltas

- `v4.15.12-loop-engineering-link.md` and `v4.15.12-skills-json-size.md` in the lane folder.

## Next steps

Phase 4: pilot protocol (T015). It needs the merged v4.15.11 `schemas.md` read, adapter fit and an enforceable run bound; T015 stays open if any is missing.
