# Approval Modes Phase 5

**Version**: v4.15.10
**Phase**: 5, Live Proof and User Documentation (documentation and check records; the live proof is not done)
**Base**: commit `156bd0d67` on `feat/v4.15.10-approval-modes`
**Worktree**: `~/.worktrees/nexus-hub-a564dd4d/v4.15.10`

## Sub-tasks

| Task | Outcome |
|---|---|
| T034 | Not done. The settings extension 0.8.13 compiles, passes its unit tests, and is packaged as a VSIX that passes `npm run verify:package`; installing and exercising it in VS Code and Cursor needs the maintainer. |
| T035 | Not done. Fresh Claude Code and Cursor sessions per mode, on a quiet machine, with the proof file `v4.15.10-approval-modes-proof.md`. The D12 value (Claude Code native `auto`) needs the official settings documentation fetched by the maintainer first. |
| T036 | Done. The Approval Modes section of `guides/NEXUS_HUB_SETTINGS.md`. |
| T037 | Done. The Approval Modes section of `docs/reference/settings-preferences.md`. |
| T038 | Done. The decision record moved to `docs/decisions/implemented/policy/`. |

## Phase 5.3 checks

| Check | Result |
|---|---|
| `python scripts/ci/run.py --profile fast` | 19 passed, 0 failed |
| `tests/settings_control`, `tests/validators/test_settings_control_catalog.py`, `tests/installer/test_settings_cli.py` | 472 passed, 14 skipped |
| `extensions/nexus-hub-settings` `npm test` | 588 passed, 3 skipped (34 files) |
| Unicode and markdown conventions on the new text | Part of the fast profile (`validate_unicode_safety`, `check_docs_conventions`); no non-ASCII character in the added lines |

## Verification Expectation

The expectation (run `nexus-hub settings show --json`, then `check_plan_completion.py check-minor <v>`, and see the mode line match the panel) was not exercised on the proving machine. It is exercised by T035. The functional-verification record for this phase is therefore open, not passed.

## CI impact

None. No workflow file changed and nothing was pushed.
