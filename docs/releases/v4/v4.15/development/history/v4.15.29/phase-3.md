# v4.15.29 Phase 3 - Isolated Home for Every Harness Runner

**Plan**: [v4.15.29 plan](../../../plans/v4.15.29-guard-options-and-plan-proof.md), tasks T012 to T014

**Date**: 2026-12-13

**Run**: full-auto, record nonce `58c21df3932bbdf335f4e6075ee24568`, worktree `~/.worktrees/nexus-hub/2026-12-13-v41529-guard-options-and-plan-proof`, branch `fix/v41529-guard-options-and-plan-proof`

## Queue re-assessment

No drift. No queued plan edits `tests/e2e/implement_full/`.

## What changed

- `tests/e2e/implement_full/run_e2e.py`:
    - `isolate_home(env, home)` points HOME, USERPROFILE, APPDATA, CLAUDE_CONFIG_DIR, CODEX_HOME, XDG_CONFIG_HOME and the global git config at a throwaway home with an empty `.claude/settings.json`. A home that cannot be created stops the run; it never falls back to the real home.
    - `_require_relaunchable_python` starts a child Python under that environment and has it start another. If that fails, the harness stops with a message naming the fix (run from a virtual environment).
    - The stub runner now gets the isolated home (it used `os.environ`), and `build_fixture` runs git with the same environment the children use. `isolated()` for real agents builds on `isolate_home`.
    - The isolated home no longer has `AppData/Local` (see the plan delta).
- `tests/e2e/implement_full/minor_e2e.py`: `Fixture` builds one isolated base environment; the fixture's git calls and every child use it.
- `tests/e2e/implement_full/test_harness.py`: `test_a_bypass_setting_in_the_parent_home_does_not_change_the_result` first asserts that `run_plan.bypass_configured("claude")` reports the bypass file planted in a fake parent HOME and USERPROFILE (negative control), then runs the stub harness with that parent environment and requires `PLAN COMPLETE` with runner exit 0.

## Tests

- `tests/e2e/implement_full/test_harness.py`: 2 passed (185 s) on the owner's machine, whose real `~/.claude/settings.json` has `defaultMode: bypassPermissions`. Before this phase the existing stub test failed there with "bypasses approvals" (QG-25).
- `tests/e2e/implement_full/test_minor_run.py`: see the Phase 4 full-suite record.
- Ruff on the two harness files: one finding, the same import-order finding that exists on develop.

## Functional check

The stub harness runs the real runner, checker and gh stand-in end to end under the isolated home and reaches `PLAN COMPLETE`.

## CI impact

No new test file, command, dependency, environment variable or artifact.

## Deviations

- T012 asked the harness to stop on any Microsoft Store Python outside a virtual environment. Measured on the owner's machine (a Store Python 3.12, no virtual environment): a child Python relaunches itself fine under a redirected USERPROFILE as long as `<home>/AppData/Local` does not exist. With that folder present, the interpreter resolves its own path under the fake home, and every relaunch fails with `FileNotFoundError`. So the harness drops that folder (LOCALAPPDATA stays real, as before) and runs a relaunch probe instead of refusing every Store Python. An unconditional refusal would have failed the plan's own stability gate on this machine.

## Plan delta

**Disposition**: False assumption (non-blocking).

**Evidence**: The plan and the `run_e2e.py` comment assumed that redirecting USERPROFILE breaks a Store Python. The real trigger is an `AppData/Local` folder inside the redirected profile, which the old `isolated()` created itself. The probe first failed on exactly that case, then passed once the folder was dropped.

**Consequence for remaining phases**: none. Real-agent runs (`isolated()`) gain the same fix.
