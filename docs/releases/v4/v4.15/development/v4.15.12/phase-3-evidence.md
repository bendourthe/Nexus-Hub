# v4.15.12 Phase 3 Evidence

Summary: focused-check evidence for Phase 3 (maintenance jobs, scoped decisions, manual outcome table). Read this to see what ran and what it proves. All results are synthetic and oracle-only; actual agent behavior remains Phase 4.

## Limit

The oracle accepts safe maintenance, decision and outcome traces and rejects deliberately unsafe ones. It does not show that an agent follows the new references.

## Commands and results

- `python -m pytest -q tests/skills/test_harness_safety_protocol.py` (Python 3.11): 117 passed (recovery 31, lifecycle 24, maintenance, decision and outcome 62).
- `python -m pytest -q tests/skills/test_harness_safety_protocol.py -k "maintenance or decision or outcome"`: 62 passed.
- `python -m pytest -q tests/skills/test_agent_memory.py`: 12 passed.
- `python scripts/check_registry_entries.py --check --strict`, `validate_skills.py --bundles-only` (0 errors), `validate_unicode_safety.py`, `check_memory_integration_budget.py` (223 / 500 tokens), `git diff --check`: clean.
- `python -B scripts/ci/run.py --profile fast --quiet`: 18 passed, 0 failed.

## Observed expectation

- One active job per scoped signature: a repeated trigger reuses the job; a duplicate open is rejected (`duplicate-job`); the same signature in another repository is a separate job and a cross-repository reuse is rejected (`false-deduplication`).
- Explicit reopen needs a reason and new evidence (`reopen-without-reason`, `reopen-without-new-evidence`).
- Review capacity full admits no fix (`admitted-while-review-full`); a second writer is rejected (`concurrent-writers`); a missing owner is rejected (`missing-owner`).
- Hostile source text: a forged approval, a disclosure action, an uninspected proving command and a changed admitted task are each rejected.
- Remembered advice: stale schema, owner or permission context, superseded entries, untrusted entries and text-resolved conflicts are rejected; a past approval used for a destructive or private-data action is rejected as `cached-consent`.
- Outcomes: the hand calculation in the reference equals a recomputation from the frozen rows (11 reconciled jobs, 5 agent pull requests, 4 terminal, 2 merged without human edit, 1 pending, cost unknown). Inflated denominators, pending counted as terminal, unknown cost written as zero, conflicts counted as success, malformed rows not excluded and wrong disposition counts are each rejected.

Existing loop fields remain optional: `loop-schema.md` and the Tier 1 frontmatter of the touched skills are unchanged; no catalog entry was added; the two parent SKILL.md files gained one Related Skills line each.

## CI impact

No new commands, dependencies, env vars or test paths beyond the Phase 1 file (already collected by the `tests/skills` step). The new reference files sit in recursive skill bundles, so no installer change is needed. No pipeline edit.

## Deviations and deltas

- `catalog/skills/workflow/loop-engineering/SKILL.md` was not edited (v4.15.5 writes it). The single link to `maintenance-jobs.md` from the Scheduled-Triage Recipe is a coordinator delta, see `v4.15.12-loop-engineering-link.md` in the lane folder. Until it is applied, `maintenance-jobs.md` is linked from the other two new references and from `lifecycle-hooks.md` readers only; the bundled-resource audit raised no error.
- `data/skills.json` size metadata for `agent-memory` and `product-pulse` is a coordinator delta, see `v4.15.12-skills-json-size.md` in the lane folder.
