# v4.16.13 Phase 2 - Final Checks and Publication

**Summary:** What the final phase of v4.16.13 found, fixed, and left open. Key topics: cleared effort levels, false status, gate results, plan delta.

**Date:** 2026-12-23
**Evidence:** [last-phase evidence](../v4.16.13-last-phase-evidence.md)

## Fixed

- **Cleared level:** an upgrade added High for new models after a person had cleared a level. Both installers now treat a cleared level as a choice.
- **Settings report:** a user-level `CLAUDE_CODE_EFFORT_LEVEL` value no longer gives a false `not-covered` status.
- **PowerShell comparison:** a one-item list is no longer treated as its single value.

## Checks

The full gate was not green on this PC. Every failure was run again and traced to machine load, a missing package, or the Microsoft Store Python. The evidence file has the table.

## Local full gate

The full Windows gate ran on commit `188992ec3` with `python scripts/ci/run.py --profile full --platform windows`, split into four lanes with `--only`. It was **not green on this PC**: 76 steps passed and 13 did not. Each of the 13 was then run again and explained. None comes from this plan.

| Group of failures | Follow-up | Result |
|---|---|---|
| 6 steps reached their time limit under load | Same commands with a longer local limit; the shared limits are unchanged | `hook-tests-heavy` 1,920 passed; `hook-tests-rest` 3,081 passed; `validators-a-c-rest` 1,328 passed; `minor-execution-files` 91 passed; `validators-p-z-rest` 1,423 passed; `repo-tests-skills` 2,898 passed, 1 failed (next row) |
| `test_libreoffice_renders_one_png_per_slide` | Fails the same way on `08d3bc65c`: `pypdfium2` is not installed | Whole file, 31 passed, in an environment with the package |
| 4 full-installer PowerShell tests | Fail the same way on `08d3bc65c`: two Python paths are joined into one command. Already in the v4.16 ledger | Pass on standard Python 3.11.15 |
| 5 `test_v415_gate_owns_descendants_until_final_cleanup` cases and `test_interpreter_removal_and_reinstall_preserve_special_hook_absence` | Fail the same way on `08d3bc65c` with the Microsoft Store Python | Pass on standard Python 3.11.15 |
| `test_required_checks_manifest_is_read_from_the_target_ref` | Failed once under load | Passes alone on this branch, on `08d3bc65c`, and on Python 3.11.15 |
| `repo-tests-integrations-map` could not start | `tree_sitter` is not installed | 4 passed in an environment with the package |
| 3 steps passed every test but reported `REAL HOME MODIFIED` for a Python cache file | Run again | 362, 221, and 125 passed, no warning. What changed the file is not known |

One more test, `test_owned_keys_stays_fast_on_a_large_record`, failed once before this gate at about 7 seconds (limit 6) while other suites ran. It takes 0.6 seconds alone and did not fail again.

### After the merge of v4.16.12

`develop` at `d88fb7c78` merged without conflicts. v4.16.12 changes none of the files this plan changed before the merge, and no installer, so the results above still apply to them. On the merged tree the fast profile passed 20 of 20, the static steps passed 48 of 48, and the seeding, catalog, and resolver tests passed (281). The extension test steps of the full gate ran in an environment with the extension packages installed.

## Plan delta

**Incomplete, not blocking.** The plan assumed that a different choice always appears as a saved level. A cleared level is also a choice. The rule was widened inside sub-task 1.3's scope, with new tests for both installers. No later phase is affected.

## CI impact

No pipeline file, command, dependency, or test file was added.

## Known Gaps

DF-217 to DF-223 in the [v4.16 ledger](../../known-gaps.md).
