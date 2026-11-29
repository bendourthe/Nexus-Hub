# Approval Modes Phase 2

**Version**: v4.15.10
**Phase**: 2, Mode Table, Guard, and Sealed Store
**Base**: Phase 1 commit on `feat/v4.15.10-approval-modes`
**Worktree**: `~/.worktrees/nexus-hub-a564dd4d/v4.15.10`

## Subtasks

| Task | Outcome |
|---|---|
| T009 | `docs/policy/approval-modes.json`: 20 action rows (`approval_page.ACTIONS`) and 8 blocker-category rows, per-mode `ask`/`proceed`/`stop`, five condition ids, limits (spend caps `measured: false`), `guarded_hosts: ["claude"]`. |
| T010 | `docs/policy/approval-modes.md`. |
| T011 | `docs/decisions/proposed/policy/2026-11-11-approval-modes-one-switch.md` with alternatives; the amendment to the 2026-10-13 decision is stated in it. |
| T012 | `scripts/build_approval_modes.py` (repository-internal, `DEV_ONLY_SCRIPTS`) generates the marked block in `scripts/approval_binding.py`; `--check` runs in the fast profile (`hygiene` group). |
| T013 | `tests/validators/test_approval_modes_matrix.py` (18 cases). |
| T014 | `scripts/approval_mode.py`: sealed store (HMAC over the run secret, write counter in `runs/`), `effective`, `write`, `init_default`, `show`. The run-secret reader moved into `approval_binding.run_secret`; `check_plan_completion._secret` calls it. |
| T015, T016 | `catalog/hooks/approval-mode-guard.sh` and `.ps1`. |
| T017 | Registered in `catalog/hooks/settings.json` (PreToolUse, `Write\|Edit\|MultiEdit\|NotebookEdit\|Bash`). |
| T018 | `docs/policy/permission-mode-contract.md`: "Declared exception: approval-mode-guard". |
| T019 | `catalog/hooks/tests/test_approval_mode_guard.py` (138 cases over both implementations) and a contract test in `test_permission_mode_contract.py`. |
| T020, T021 | Handled beside the vendor catalog instead of as a catalog row with `derives` (see Plan delta): `apply.set_approvals` seals the mode, then runs a normal `posture` set under the same confirmation (`set_control(..., _presence_checked=True)`); `require_presence` also refuses a weakening change when `NEXUS_RUNNER_LAUNCH=1`; `show --json` carries an `approvals` object (`schema/show.schema.json`). 17 tests in `tests/settings_control/test_approvals.py`. |
| T022, T023 | `scripts/approval_mode.py` registered in `installer.sh` and `installer.ps1` (BOM kept, parsed clean under Windows PowerShell 5.1). A brand-new install is sealed to `auto`. |
| T024 | `tests/validators/test_approval_mode.py` (31 cases) covers every store failure mode and the named attacks. |

## Plan delta

Disposition: three honest departures, none edits plan prose.

- The vendor catalog admits a write only with a proven Proof Record and a proven version range, and the plan assigns the fresh-session proof of `internal.approval_mode` to Phase 5 (T035), which needs a person on a live host. A catalog row could therefore not be admitted yet. `approvals` is handled by a dedicated path in `apply.py` and `nexus_hub_cli.py` that reuses `require_presence`, `record_lock` and `set_control`. Moving it into a catalog row with `derives` after the proof is a follow-up.
- The Windows owner check on the panel token file (plan 2.5) is not implemented. The token still fits one nonce, one exact change and 30 seconds, and the guard blocks an agent write to the token file. Recorded as not covered.
- The fresh-install test is install-state markers (`VERSION`, `scripts`, `bin`, `runs`, `templates`, `skills`, `hooks` under `~/.nexus-hub`), not the existence of the home directory: the one-line bootstrap creates `~/.nexus-hub/src` before `installer.sh` runs, so the directory alone would make every install look existing.
- `guarded_hosts` lists only `claude`. Cursor, Codex and Copilot receive hooks through other registrations whose delivery of this guard was not verified here; on those hosts `full-auto` runs as `auto`.
- `ACTIONS` has 20 entries, not 12. Eight of them are not named by the plan; their rows and the extra unconditional `auto` asks are author call A10 (documented in the JSON and the policy prose). `test_approval_modes_matrix.py` pins the exact `auto` ask set including them.

## CI impact

- New installed script: `scripts/approval_mode.py` (both installers; installer parity gate covers it).
- New repository-internal script `scripts/build_approval_modes.py` with a fast-profile step (about 0.2 s) and a `DEV_ONLY_SCRIPTS` entry.
- New hook pair; `test_approval_mode_guard.py` launches about 70 PowerShell processes and is added to `HOOK_HEAVY_FILES` so it runs in the heavy hook shard on Linux and the Windows PowerShell 5.1 leg.
- New test files in existing globs: `tests/validators/test_approval_*.py` (validators shard A), `tests/settings_control/test_approvals.py`.
- No remote CI was run.
