# v4.15.28 Phase 4 - Local Gate Reliability

**Plan**: [v4.15.28 plan](../../../plans/v4.15.28-approval-friction-and-machine-hygiene.md), tasks T019 to T023

**Date**: 2026-12-12

## Queue re-assessment

No drift in the queue. Two task assumptions were wrong and were corrected from the full-gate output (see Plan delta).

## What changed

- T019: the v4.15 qualification sandbox in `scripts/check_plan_completion.py` runs its gate with `PYTHONNOUSERSITE=1` and a redirected home. On a Microsoft Store Python, pytest exists only in the user package folder, so the sealed gate could not import it and eleven qualifier tests failed. The new `_v415_interpreter_site` passes the running interpreter's own user package folder as `PYTHONPATH`, and only when that folder sits outside the repository. Every other inherited `PYTHON*` variable is still removed.
- T020: eight `echo -e` lines in `scripts/installer.sh` now use `printf '%b...%s...%b\n'`, so a Windows path such as `D:\tools\new` prints literally instead of turning `\n` into a line break.
- T021: `tests/installer/test_workspace_install_output.py` now detects a CLAUDE.md-family file above its scratch folder that the sandbox cannot hide, and in that case expects the project CLAUDE.md row the installer correctly chooses. All layout assertions are unchanged.
- T022: the root `version` fields of the cursor and gemini usage-monitor `package-lock.json` files now match their `package.json` (0.1.4).
- T023: no code change; recorded as DF-178.
- Follow-ups of the installer edits from Phases 2 to 4: the distribution handbook evidence records the new digests of `usage-guard.py` and both installers, with a claim review in `docs/releases/v4/v4.15/development/evidence/v4.15.28-handbooks/distribution-claim-review-v41528.md`; twelve installer line citations in `guides/website/nexus-hub-guide.html` were moved to the edited installers by a line alignment against `8dda9acea`, with no citation landing on a changed line.

## Tests

- `tests/validators/test_check_plan_completion.py`: the eleven failed qualifier tests plus the new `test_v415_interpreter_site_is_passed_only_from_outside_the_repository` pass (14 selected, 14 passed).
- `tests/installer/test_workspace_install_output.py`: 2 passed (bash and Windows PowerShell 5.1).
- `tests/guides/test_v41310_r44_r45_home.py`: 27 passed.
- `check_handbooks.py`: `pass`, no errors.
- T020 functional check (Phase 4 start): a path containing `\n` prints literally through the edited helpers.

## Functional check

The sealed qualifier was exercised through its real boundary: the qualifier tests materialize a Git snapshot, run the compiled gate in a child with the sealed environment, and now reach pytest on this machine's Microsoft Store Python.

## CI impact

The new test lives in an existing file that is already in a Windows validator shard, so `scripts/ci/profiles.py` needs no change. No pipeline file changed. The full local gate started at the end of this phase is the Phase 5 baseline.

## Plan delta

- T019 (Incomplete assumption): the plan listed four candidate sealed launches. The full gate showed only the v4.15 qualification sandbox fails, so only it changed; the `-I` workers in `completion_minor.py` and `minor_close.py` pass and were left as they are.
- T021 (Wrong assumption): the plan said the test fails "on a machine that detects an optional platform". The real cause is that on Windows the temporary folder sits inside the real profile, so the real `~/.claude/CLAUDE.md` is an ancestor of the workspace while HOME points at the sandbox. The installer's precedence rule then correctly selects the project CLAUDE.md path. The fix is in the test, not in the installer.
- T023 (Incomplete): the installer no longer skips the IDE launcher; it tries the bundled `agy` command first. The crash could not be reproduced without the IDE launcher installed, so it is DF-178.
- Consequence for Phase 5: rerun the four failed gate steps (`check_handbooks`, `repo-tests-installer`, `repo-tests-guides-rest`, `repo-tests-governance-validators-a-c-check-plan`) after the running baseline finishes. A release version bump changes both installers again, so `/update release` must refresh the handbook digests and guide citations once more.
