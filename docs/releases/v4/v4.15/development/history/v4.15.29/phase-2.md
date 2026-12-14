# v4.15.29 Phase 2 - Verifiable Task Proof and a One-Token Status

**Plan**: [v4.15.29 plan](../../../plans/v4.15.29-guard-options-and-plan-proof.md), tasks T007 to T011

**Date**: 2026-12-13

**Run**: full-auto, record nonce `58c21df3932bbdf335f4e6075ee24568`, worktree `~/.worktrees/nexus-hub/2026-12-13-v41529-guard-options-and-plan-proof`, branch `fix/v41529-guard-options-and-plan-proof`

## Queue re-assessment

No drift. The two active v4.15 members (v4.15.13, v4.15.24) still carry free-text Status lines; this phase leaves the hash rule unchanged, so their records stay valid. No queued plan edits `check_plan_completion.py`, `plan_status.py` or the plan skill.

## What changed

- `scripts/check_plan_completion.py` `_task_path`: the last word names the proof path, so a final `Proof: <path>` pair works too. One trailing `.`, `,` or `;` and surrounding backticks are removed. A glob in the first path segment (`*.py`, `**/x`), a leading `:`, a bare `.`, an absolute path (including a drive letter) or a `..` part gives no path, so the task stays unmet. A glob under a literal folder (`extensions/*/tests/*.py`) keeps its pathspec meaning.
- `scripts/plan_status.py --check`: also reports each task line whose proof the checker would read as no path (`task T###: ...`) and a `**Status**` value that is not one token (`status: ...`), with exit 3. It uses the checker's own `TASK_RE`, `_task_path` and `STATUS_VALUE_RE`, so the two cannot disagree. A word counts as path-shaped when it holds a `/`, has an extension, or names a file in the repository (such as `Makefile`).
- `catalog/skills/workflow/implementation-plan/SKILL.md` and its `.agents` mirror: the template gains `**Status**: queued`; the strict task-line section requires a bare final path or a final `Proof: <path>` and a one-token Status, explains why, and names the `--check` step.

## Tests

- `tests/validators/test_check_plan_completion.py -k "task_path or proof_label or marked_up or prose or declared_member or plan_status_check or task_needs or range_summary"`: 32 passed. New cases: each accepted proof form, each refused pathspec, a mid-line `Proof:`, three end-to-end fixtures where a ticked task ending in a marked-up path reads `met`, a prose ending that stays `unmet`, the declared-literal check over all 10 `completion_minor.py` member rows, and `plan_status.py --check` on a prose ending and a free-text Status.
- `tests/validators/test_plan_status.py`: 22 passed after its `--check` fixture task line gained a path.
- Manual: `plan_status.py --check` exits 0 on this plan and exits 3 on v4.15.28 (free-text Status plus prose endings) and v4.15.13 (free-text Status).

## Functional check

The end-to-end fixtures drive the real checker CLI (`check`) on a fixture repository: `task.T002 met` for `in \`src/b.txt\`.`, `in src/b.txt.` and `... Proof: src/b.txt`; `task.T002 unmet` for a prose ending.

## CI impact

No new test file, command, dependency, environment variable or artifact. The edited tests are already in their shards.

## Deviations

- `plan_status.py` imports the checker's parser instead of keeping a copy, so `--check` and the checker always agree. Both scripts are installed to the same folder.
- `tests/validators/test_plan_status.py` was edited (outside the plan's write paths): its `--check` fixture ended a task in the word `open`, which the new check correctly reports.

## Plan delta

**Disposition**: Wrong (non-blocking; corrected in Phase 4).

**Evidence**: Comparing old and new parsing across every plan under `docs/releases/` and `docs/archives/`: 287 task paths change, all in shipped or archived plans (mostly prose words losing a trailing period, plus the backticked paths QG-24 named, such as v4.15.28 T012). No active v4.15 member path changes, and all 10 declared rows in `completion_minor.py` still match.

**Consequence for remaining phases**: Phase 4 resolves QG-24 with this evidence. The full gate then showed T007's "refuse glob characters" was wrong for an existing, tested contract: `test_member_archive.py::test_the_final_archive_composes_with_a_member_archived_on_release` proves that folder, glob and dated task paths keep their git pathspec meaning (`extensions/*/tests/*.py` read `unmet` on this branch and `met` on the base commit). Phase 4 narrowed the refusal to a glob in the first path segment, which is what matches any change in the repository.
