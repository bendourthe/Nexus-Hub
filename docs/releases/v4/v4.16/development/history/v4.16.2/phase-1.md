# v4.16.2 Phase 1: harness cost as a named routing concern

Plan: [`v4.16.2-adoption-agent-experience-and-harness-economics.md`](../../../plans/v4.16.2-adoption-agent-experience-and-harness-economics.md).

## Done

- T001, T002, T003: already satisfied on `develop` by commit `a28fea345` (evidence-bound harness cost guidance). Reviewed against sub-tasks 1.1 and 1.2: `model-routing` carries `### Harness cost concern` after Step 3 with the mechanism, the verify-before-assuming result (`unmeasured for this model; verify before assuming`), the benchmark-reading rule (30 tasks per pairing, Holm correction across 14 comparisons, "no difference detected at this power"), the cost-with-quality rule, once-per-plan emission, and the advisory boundary. Two Common Rationalizations rows cover ratio extrapolation and reading a null result as equivalence. `docs/policy/model-routing-in-plan-and-implement.md` records the boundary and cross-links the subagent cost surface in both directions. No ratio table ships. No edit was needed.
- T033: added the advisory-role caution as one paragraph at the end of Step 3 (before the harness concern). It states the finding once, cites `CLAUDE_CODE_SUBAGENT_MODEL` through the existing `Subagent model costs` section without restating the pin rule, and uses the exact citation shape (authors, title, arXiv id, year). No benchmark name, repository URL, or product name; the literal base-instruction filename does not appear.
- T004: `tests/skills/test_skill_contracts.py` (10 tests): harness concern declared, body within the 800-line cap, no `N.NNx` ratio in the body, a rejecting control that proves the detector flags reintroduced ratios, the caution appears once at Step 3, the premise is stated once, the citation carries no URL, and every bundled reference is linked.

## Verification

- `python -m pytest tests/skills/test_skill_contracts.py -q`: 10 passed.
- `python scripts/validate_skills.py --bundles-only`: PASS (0 errors).
- Strict Unicode check on the changed Markdown and test file: clean.
- Verification Expectation (a routing question about `claude-opus-5`): the procedure in the skill returns the explicit `unmeasured for this model; verify before assuming` result (item 2 of the harness concern) and ships no ratio. Observed by reading the shipped procedure and by the negative-control test; no live paid session was run.
- `model-routing` body is 276 lines, under the 500-line target.

## Known gaps

- `tests/skills/test_rule_ownership_and_distribution.py` (created by `v4.16.1` T006) is absent in this worktree. The moved assertion (caution present, premise not restated elsewhere) is covered in `tests/skills/test_skill_contracts.py` instead and is recorded as a gap for the coordinator to fold into the `v4.16.1` aggregate test.
- `catalog/style-guides/report-output-contract.md` (the `v4.16.1` Phase 4 calibration clause) is absent, so this skill states the finding itself. A later calibration clause should convert it to a citation.

## CI impact

No new commands, dependencies, or workflow edits. New test file is under `tests/skills/`, which `repo-tests-skills` already collects by directory.

## Plan delta

No delta. Consequence for remaining phases: none.
