# v4.15.28 Phase 5 - Final Gate and Publication

**Plan**: [v4.15.28 plan](../../../plans/v4.15.28-approval-friction-and-machine-hygiene.md), tasks T024 to T027

**Date**: 2026-12-12

## Queue re-assessment

`origin/develop` is still `8dda9acea`, the base of this branch, so no rebase or refresh was needed. No other queued v4.15 plan touches the files this plan changed.

## What changed

- `CHANGELOG.md` `[Unreleased]`: the plan's user-facing changes, with the five capability facts (activation, validation, rollback, boundary, documentation) for the opt-in `nexus-hub worktree project --rename` command and the Claude Code git-guard approve-once path.
- `catalog/skills/workflow/using-git-worktrees/SKILL.md`: documents `project --rename` and its refusal codes.
- Known gaps: v4.16 `BG-28` resolved by T021; v4.15 `QG-24` (ticked prose-ending tasks are unverifiable) and `QG-25` (the `implement_full` end-to-end harness reads the real home folder) added.
- `tests/validators/test_v415_authority_bridge.py`: the two places that seal the child Python (`PYTHONNOUSERSITE=1`, no `PYTHONPATH`) now pass the interpreter's own user package folder when it sits outside the repository, through the T019 helper `check_plan_completion._v415_interpreter_site`. On this machine's Microsoft Store Python, `psutil` exists only in that folder, and eleven tests stopped with "BLOCKED: native-process-observation-unavailable: psutil (ModuleNotFoundError)".
- The plan file was restored to its approved text with only checkboxes ticked (see Plan delta).
- `docs/releases/v4/v4.15/development/v4.15.28-last-phase-evidence.md`: the last-phase evidence.

## Tests

See `## Full-suite testing and stabilization` in the last-phase evidence for the full gate, the reruns, and the targeted runs.

## Functional check

The Tier 3 deep pass in the last-phase evidence exercises each feature through its real boundary (hook children with real payloads, real linked worktrees, the extension in an isolated home).

## CI impact

No pipeline file changed in this phase. The edited test file is already in the `p-z-rest` Windows validator shard. CI installs `psutil` and pytest into the system interpreter, so the edit changes nothing there.

## Plan delta

- Plan text (False assumption, process): Phase 1 edited the plan's free-text Status line and added notes to T003, T018 and T023. That changed the approval hash, and the run record read `record-tampered`. The plan was restored from `8dda9acea` with only checkboxes ticked; the checker then reads `INCOMPLETE` under "run record mode full-auto". Recorded with the unverifiable-task problem as QG-24.
- `run_plan.py reconcile` (Incomplete): it refuses with "native run authority could not be verified", because the checker reports cannot-verify for `gaps.carried`, `archive.minor` and `archive.empty-dirs`. It writes nothing; the run continues on the recorded approvals.
- T019 (Incomplete assumption, second case): the first full gate timed out the `p-z-rest` shard, which hid a second sealed launch with the same cause. The rerun without a time limit showed it in the authority bridge test fixture; fixed in the test, as above.
- T024 (environment): `repo-tests-governance-rest` fails locally only in `tests/e2e/implement_full`, because the harness reads the owner's real `~/.claude/settings.json`, which is in bypass mode. Proven by a run with an empty temporary home ("1 passed"). Recorded as QG-25, not fixed here.
- Consequence for T027: the release version bump edits both installers again, so `/update release` must refresh the distribution handbook digests and the guide's installer citations.
