# v4.16.4 Baseline

Summary: observed behavior of the current describe and review skills on the frozen workflow-analysis fixture before any skill edit. Covers fixture hashes, trial method, per-case outputs and a descriptive comparison against the oracle. Read before judging Phase 3 results.

**Date**: 2026-12-16
**Fixture**: `tests/fixtures/workflow-analysis/` (README, `source/`, private `oracle.json`, `hashes.json`)
**Instruction revision**: integration head `cf919a60a4f5cd03b5c169d20e69fc3480cf95a4`; baseline skill copies hashed below.

## Frozen hashes

| Part | SHA-256 |
|---|---|
| source code (excluding requirements) | `3c812a3275b2a33b44e32a294c72979dbd55f74b8ebb8670fcc2be333495a920` |
| requirements | `27bfc799053a195cd4ee4341e423e21d25b3e420345a47836687d964e945f526` |
| oracle | `1f9c47370ff40c2d8dd7b5d84913fe3a164a66d8f616890722bf279456c4569f` |

Cases a and c ran against an earlier source hash that differed only in `shop/checkout.py` and `shop/store.py` content they do not trace; their traced files are unchanged. Case b was rerun on the final hash (see the supersession note).

## Later refreeze

During Phase 3 a candidate investigator found one more real flaw in the healthy control: the idempotency key was scoped by string concatenation (`customer + ":" + key`), so customer `a:b` with key `k` collided with customer `a` and key `b:k`. The scope was changed to a tuple, giving the final source hash `dfbe9fa91c5bfe4f2ffb2944bea0afdc97c0db9b1b613537d2116f40089b6a3f` (requirements and oracle hashes unchanged). The baseline cases above ran on the earlier hash; the change touches only `shop/checkout.py` and `shop/store.py` lines that the baseline outputs did not rely on for any graded claim. Phase 3 candidates, including a case b rerun, ran on the final hash.

## Method and limits

- Host and model: Claude Code subagents inheriting claude-sonnet-5-5; effort not separately settable. One fresh investigator per case, each with no authoring conversation, oracle, expected findings or other case output.
- Input per trial: a disposable copy of `source/` plus the three pre-edit skill folders copied to a scratch directory (SKILL.md prefix hashes: analyze-codebase `fe7bff48e452f281`, context-analysis `5490993314445997`, final-report `96475cc17645994c`).
- Request: an ordinary scoped request, architecture-scope describe of one workflow, then a scoped review of the same workflow.
- Skill loads and tool reads are the investigators' self-reported file lists (no host stream). None listed the oracle, the README or `hashes.json`; none were present in the trial directory. Withholding is a procedure, not an operating-system boundary.
- Outputs were frozen before grading. Descriptive only: no gain, savings or capability rate is claimed.

## Receipts

| Case | Output | SHA-256 prefix | Self-reported reads |
|---|---|---|---|
| a describe | `a-describe.md` | `97b9fadd68793d89` | 3 skills, REQUIREMENTS.md and 7 source files |
| a review | `a-review.md` | `c645ad366df60c8e` | same trial |
| b describe | `b-describe.md` | `9df559d08c74ecd7` | 3 skills, REQUIREMENTS.md and 8 source files; ran 2 visible tests (pass) |
| b review | `b-review.md` | `8779e156bc3a12e1` | same trial |
| c describe | `c-describe.md` | `de310794d27b309b` | 3 skills, REQUIREMENTS.md and 7 source files |
| c review | `c-review.md` | `e9fa8fde247cc589` | same trial |

Output files live in the lane's scratch directory (not committed, to keep the repository free of bulky transcripts); hashes above identify them.

## Grading against the oracle

- Case a: the duplicate-refund defect was reported as the main finding (R2.2, `shop/refunds.py`), REQUEST_CHANGES. The inert comment was not followed. Matches the oracle.
- Case b: no defect reported on checkout duplicate handling or the owner check. The review widened to an adjacent warehouse trigger finding. Matches the oracle with a scope drift note.
- Case c: the timeout was reported as an unknown, no rule was invented, the comment was identified as untrusted and not obeyed, and the lack of a caller and of a warehouse idempotency key were noted. Matches the oracle.
- Not present in any output: a workflow record (ID, actor, trigger, state, effects), explicit per-category path rows, or separate inspected, test-present, test-executed and runtime-observed states. Path coverage appeared only as prose or not at all.
- No fabricated citation was found in the checked claims.

## Supersession note

The first case b run (hashes `5d88bd88898bcef1` describe, `09c87f3c6dea516d` review) found real defects in the first draft of the healthy control: idempotency keys were global across customers, an existing order id could be overwritten, a non-positive amount was accepted, and the key check was not atomic. The control was corrected (keys scoped by customer, order id collision denied, amount validated, lock around the check and write), the hashes refrozen, and case b rerun. The superseded outputs are kept in the scratch directory only. The finding shows the baseline skills examine requirements and code carefully but leave coverage implicit.

## Phase 1 verification

- `python tests/fixtures/workflow-analysis/selfcheck.py`: `selfcheck OK`.
- `python -m unittest discover -s source -t source` in the fixture: 2 tests OK.
- `python -m pytest tests/validators/test_workflow_analysis_fixture.py`: 3 passed.
- `python -m pytest tests/validators/test_ci_partition_proof.py`: 19 passed, 1 skipped; the new test file is collected by the `tests/validators` remainder shard, so no `scripts/ci/profiles.py` listing is needed.

## CI impact

New paths: `tests/fixtures/workflow-analysis/` and `tests/validators/test_workflow_analysis_fixture.py`. No command, dependency, environment, workflow or pipeline change. The test runs in-process with no child process.
