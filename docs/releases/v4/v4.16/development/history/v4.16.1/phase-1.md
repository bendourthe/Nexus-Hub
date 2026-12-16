# v4.16.1 Phase 1: baseline, placement decision, eval baseline

Recorded 2026-12-16 in the worktree `2026-12-16-v4161-memory-intervention` on develop `cf919a60a`.

## Done

- T001: `development/v4.16.1-phase-1-baseline.md` records quoted state, line counts and the scoped grep counts (all zero) for the four targets.
- T002: `docs/decisions/proposed/policy/2026-12-16-advisory-calibration-clause-placement.md` records the conditional placement, the roster identification and the floor precedence. The report-output contract does not exist, so Phase 4 is gated.
- T003: four frozen fixtures and the grading criterion in `catalog/skills/orchestration/context-degradation/evals/reactivate-before-restart.json`. No live score: the shared evaluator ships no isolation backend and a live run needs paid model calls, so the eval is recorded as needs-live-validation and uncovered.
- T004: focused tests and validators below.

## Verification

- `pytest tests/skills/test_rule_ownership_and_distribution.py tests/validators/test_validate_decision_records.py`: 25 passed.
- `validate_decision_records.py`: 156 records OK. `validate_skills.py --bundles-only`: PASS.

## CI impact

The new `evals/` directory is covered by the existing `catalog` scope; `tests/skills` is collected as a whole directory by the `repo-tests-skills` shard, so the new test file needs no profile entry. No pipeline file changed; no remote CI.
