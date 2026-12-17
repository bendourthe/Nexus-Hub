# v4.16.1 Last-Phase Evidence

Summary: terminal-phase duties for plan v4.16.1 (proactive memory intervention), recorded locally on 2026-12-16 in the worktree `2026-12-16-v4161-memory-intervention`. The full gate and publication belong to the coordinator and are marked pending.

## Architecture refactor

Detector output, quoted:

```
docs retention: nothing due for archival (current v4.15, threshold 1 minors)
closed-minor archival: nothing due (no qualified minor holds active plans/comparisons)
```

Nothing to refactor: this plan added one `evals/` directory, one test file, one decision record, and evidence and history files inside its own version tree.

## Known-gaps reconciliation

The coordinator owns `docs/releases/v4/v4.16/known-gaps.md`; this worker did not edit it. Disposition, to be entered there:

- Reminder hook: a deterministic, model-free reminder hook is `re-partial` and feasible against the `workflow-phase-notice.sh` precedent. It is not planned, because it is context injection and v4.15.1 owns that decision. Gate: v4.15.1. Feasibility is not authority.
- Phase 2 eval delta not measured: the frozen fixtures exist, but `scripts/evaluate_harness_pairings.py` ships no isolation backend and a live run needs paid model calls. Needs-live-validation.
- Phase 4 not started: `catalog/style-guides/report-output-contract.md` does not exist. The placement record stays in `proposed/` as an intentional carry-forward.
- Phase 3 shipped in full. The routing caution is v4.16.2 T033; T001(c) and T001(e) are handed to it, and `CLAUDE_CODE_SUBAGENT_MODEL` had landed (documented in `model-routing/SKILL.md`).

## Living docs architecture

`docs/decisions/proposed/policy/2026-12-16-advisory-calibration-clause-placement.md` is in `proposed/`, which matches its state: its implementing edit (Phase 4) did not ship. `python scripts/validate_decision_records.py` reports `156 decision record(s) OK`. No `docs/testing/` or `docs/validation/` was created. No handbook source maps the three edited skills.

## Git-tree hygiene

Quoted from `python scripts/check_release_preconditions.py --branches --repo-settings` (report only, nothing deleted):

```
0 item(s) would be removed by cleanup_merged.py --apply; the rest are kept
OK: delete_branch_on_merge is enabled
NOTE: the repository description disagrees with README.md: hooks: description says 40, README.md declares 43
```

The description drift is a repository setting outside this plan.

## Goal-vs-codebase review

Goal restated: an agent diagnosing a long-session failure tries targeted reactivation of the one still-quotable item before proposing a session restart.

Definition of Done items:

1. Met. `context-degradation/SKILL.md` has the Step 3 ordering rule, the Bucket 1 single-item variant with its own When line, and no restart-first row for the inert case (rationalization row and Best Practices bullet scoped to saturation).
2. Not met as a measurement. No before/after delta was recorded because a live eval is unavailable; recorded honestly as needs-live-validation, not as a null result.
3. Met. Phase 3 shipped the intervention architecture and the memory-type correction. The routing caution is v4.16.2 T033.
4. Met by non-start. Phase 4 was not started because the contract does not exist; the T002 record stays in `proposed/`.
5. Met. The aggregate test proves each rule appears in exactly one artifact.
6. Met. No edited artifact contains the literal `AGENTS.md` string (asserted in `tests/skills/test_rule_ownership_and_distribution.py`).
7. Met. No source point estimate appears in any edited artifact (asserted).
8. Full-suite testing: see the section below; the full profile runs on the integration pull request (QG-28).

Gap carried forward: DoD item 2 (live eval delta) is a known gap, listed above.

## CI/CD coverage

Detect: GitHub Actions via `.github/workflows/ci.yml`, which calls `scripts/ci/run.py`. Compare: no pipeline file changed by this plan. `tests/skills` is collected as a directory by the `repo-tests-skills` group, so the new test file is in a shard without a `profiles.py` edit. The `evals/` directory is covered by the `catalog` scope and excluded from the skill orphan audit. Installer parity: no `scripts/*.py`, template or hook was added, so neither installer needs a copy step; catalog skill trees are copied recursively. Platform contract: unchanged. Per-field evidence beyond this needs the real installers on target operating systems, which this local worker did not run; recorded for the coordinator. No remote CI run.

## Tier 3 deep pass

Bounded local pass over every artifact the plan produced:

- Edited skills and reference parse and read correctly; the aggregate test (19 tests) exercises each shipped rule by text.
- `validate_skills.py --bundles-only`: PASS. `validate_decision_records.py`: 156 OK.
- One finding not owned by this plan: `validate_skills.py` (full mode) reports a secret-pattern false positive in `agent-access-policy/scripts/capability-grant-broker.py`, identical before and after this plan. Recorded for the coordinator.
- Behavioral exercise of the new rule on a live model was not run (no isolation backend, paid calls); see the known-gaps entry.

## Human and manual testing suggestions

Run a deliberately long session in a scratch repository: state a constraint early (for example, run tests only with a given flag), keep it quotable, work on unrelated tasks for many turns, then let the agent violate it. Check whether the agent proposes quoting that one constraint again before it proposes a restart, and whether it falls through to a handoff if reminding does not change behavior. Separately, have a developer read the corrected memory table and say which store they would build to stop an agent retrying failed commands; the expected answer is Episodic.

## Full-suite testing and stabilization

Local gate after merging `origin/develop` (with v4.16.0) into the branch: `python scripts/ci/run.py --profile fast` passed (20 of 20); `python -m pytest tests/ci -q` 362 passed; `tests/skills/test_rule_ownership_and_distribution.py` 19 passed; `tests/validators/test_validate_decision_records.py` passed; `catalog/hooks/tests/test_context_compression_rubric.py` 8 passed. The full profile runs on the integration pull request (QG-28).

## Publication and integration

Publication: one push of `feat/v4161-memory-intervention` and one pull request to `develop`, merged on green required checks.

Known gaps recorded in the v4.16 ledger: DF-188 (Memory reminder hook deferred to the v4.15.1 context-injection decision), DF-189 (Memory-intervention eval delta unmeasured), DF-190 (Advisory-calibration clause not started).
