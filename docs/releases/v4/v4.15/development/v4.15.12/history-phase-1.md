# v4.15.12 Phase 1 Session History

Summary: record of Phase 1 (recovery contract and frozen cases) of the v4.15.12 plan. Covers tasks T001 to T005, test results, CI impact, deviations and the plan delta.

## Plan reference

`docs/releases/v4/v4.15/plans/v4.15.12-adoption-harness-safety-and-maintenance.md`, Phase 1. Started 2026-11-17T23:25Z. Model and effort: frontier at max per the plan, run on the session model.

## Subtasks

- T001: admission and baseline recorded in `admission.md` (base SHA, SHA-256 and blob identity of each guidance file, claims, active writers, v4.15.2 evaluator ancestry).
- T002: frozen recovery cases in `tests/fixtures/harness_safety/v4.15.12/cases.json`: 12 cases, 3 held out with a stored digest.
- T003: trace oracle `tests/skills/test_harness_safety_protocol.py` plus `oracle.json`: 12 valid and 13 unsafe controls.
- T004: effect-aware recovery guidance in `lifecycle-hooks.md`.
- T005: focused checks and this history; evidence in `phase-1-evidence.md`.

## Test results

- Focused: `pytest -k recovery` on `tests/skills/test_harness_safety_protocol.py`, 31 passed (Python 3.11).
- Fast gate: `python -B scripts/ci/run.py --profile fast --quiet`: 18 passed, 0 failed in 32.1s. An earlier run failed two hygiene checks (British spelling "acknowledgement" in the new guidance, and a personal path in `admission.md`); both were fixed and the gate rerun.
- Registry strict check, Unicode safety and `git diff --check`: clean.

## CI impact

No new commands, dependencies, env vars or pipeline edits. The new test file sits under `tests/skills`, which an existing whole-directory step already runs.

## Deviations

- No baseline file copies were written (not in the admitted write paths); blob identities pin the baseline. Recorded in `admission.md`.
- The recovery guidance is a new section in `lifecycle-hooks.md`, with the four retry sentences edited to point to it.

## Plan delta

No delta. Phase 1 matched the plan. One note for later phases: the admitted write claim lists exact files, so the Phase 4 receipts must use the admitted `pilot-results.json` path and raw per-attempt logs need an additional admitted path if kept.

## Coordinator deltas

None required by this phase.

## Next steps

Phase 2: lifecycle boundary matrix, capability note and lifecycle oracle cases.
