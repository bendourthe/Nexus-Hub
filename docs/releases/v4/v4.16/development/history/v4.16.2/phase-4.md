# v4.16.2 Phase 4: declared plan status and the cross-harness authoring rule

Plan: [`v4.16.2-adoption-agent-experience-and-harness-economics.md`](../../../plans/v4.16.2-adoption-agent-experience-and-harness-economics.md).

## Done

- T015: `scripts/enumerate_plan_queue.py` reuses the existing `STATUS_LINE` parser (no second parser). It now validates the leading word of a declared status against a closed vocabulary (`STATUS_VOCABULARY`), warns on an unrecognized value without coercing it, and reports a CONTRADICTION with both sides when a declared status disagrees with task counts. New JSON fields: `warning`, `contradiction`. Exit codes and the undeclared-status note are unchanged. Sunset condition for the undeclared branch is in the module docstring.
- T014: the vocabulary is the one-token set `implementation-plan` already owns and `plan_status.py` enforces (`queued, in-progress, complete, superseded, shipped, blocked`). One sentence in the plan contract now points at the enumerator's validation and CONTRADICTION signal.
- T016: `plan-queue-assessment` Step 2 names the vocabulary and the CONTRADICTION signal and states it never decides membership. Its "Do not infer membership from counts." rule is untouched.
- T017: backfill. `**Status**: queued` added to `v4.17.1`, `v4.17.2`, `v4.19.0`, `v4.20.1`, `v4.20.2`; the free-text `v4.17.0` status normalized to `queued`. Line endings preserved (diff is 1 to 2 lines per file).
- T018: `AGENTS.md` carries a short `#### Cross-harness authoring` rule with the author test; the evidence (50.5 to 18.1 percent) and the three workaround forms live in the new `guides/reference/CROSS_HARNESS_AUTHORING.md`. `AGENTS.md` sits exactly at its doc-budget ceiling, so the rule is 40 words and the redundant "does not re-check" sentence of the agentskills.io paragraph (already in `check_agentskills_conformance.py`'s docstring) and some list text were condensed to net -1 word. `validate_doc_budgets.py` passes.
- T019: `tests/validators/test_plan_queue_status.py` (22 tests), registered in `scripts/ci/profiles.py` (`FULL_WINDOWS_VALIDATORS_PR_FILES`).

## Deviations and drift

- Vocabulary: the plan text names `draft, queued, in-progress, done, discarded`. The repository already enforces a different one-token set (`plan_status.py`, `check_plan_completion.py` regex, and the approval hash). Two vocabularies would conflict, so the existing set was kept and no new word was introduced. `draft` and `discarded` have no equivalent; `superseded` is the nearest to `discarded`.
- Backfill list drift (re-derived at implementation time): of the 14 named plans, `v4.2.0` to `v4.2.3`, `v4.10.1`, `v4.13.0`, and `v4.14.0` are archived or closed and were not rewritten; `v4.15.0` and `v4.15.1` carry tags (shipped) and were left. Plans that still lacked a declared status and are untagged: `v4.17.1`, `v4.17.2`, `v4.19.0`, `v4.20.1`, `v4.20.2` (backfilled) and `v4.17.0` (free text, normalized). Remaining undeclared in the tree: 2 (`v4.15.0`, `v4.15.1`, both shipped).
- Process defect, repaired in this commit: the Phase 2 and Phase 3 commits ticked task lines `T014` to `T019` of the `v4.16.0` plan (and not `T005` to `T013` of this plan) because a helper script in the shared scratchpad was overwritten by a parallel worker. This commit restores the `v4.16.0` plan to its base content and ticks `T005` to `T019` here. Net effect on the branch: the `v4.16.0` plan is byte-identical to its base, and this plan carries 20 ticked tasks.
- This plan's own `**Status**` was left `queued`; it will read as a CONTRADICTION until the coordinator flips it, which is the signal working as designed.

## Verification

- `python -m pytest tests/validators/test_plan_queue_status.py tests/validators/test_enumerate_plan_queue.py -q`: 43 passed. `tests/validators/test_plan_status.py` and the skill/status selectors: 61 passed. CI guard tests `tests/validators/test_ci_partition_proof.py tests/ci`: 381 passed, 1 skipped (run before the final ordering tweak in `profiles.py`; rerun noted below).
- Real tree: `python scripts/enumerate_plan_queue.py --root . --json` lists 67 plans, 19 CONTRADICTION findings (real stale statuses such as `queued` with every task checked), 19 unrecognized legacy status values reported verbatim, 2 undeclared. Exit 0.
- Verification Expectation: a fixture plan declaring `complete` with open tasks produces a CONTRADICTION that keeps both the declared status and the counts (tests `test_complete_with_open_tasks_is_a_contradiction_reporting_both`).
- `check_base_template_parity.py`: exit 0; no `base-*.md` changed. Strict Unicode check on changed Markdown: clean. `validate_skills.py --bundles-only`: PASS.

## CI impact

One test path added to a CI shard list (`scripts/ci/profiles.py`); no workflow, dependency, or job change. The two shard-guard test files pass.

## Plan delta

Incomplete in one respect: the plan's vocabulary and backfill list were stale (see Deviations). Consequence for remaining phases: Phase 6 must note the vocabulary choice in the evidence file and carry the 19 stale CONTRADICTION findings to the coordinator as a known gap (owner: plan queue maintainer).
