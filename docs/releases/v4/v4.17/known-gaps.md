# Known Gaps - v4.17

**Project**: Nexus-Hub
**Status**: in-progress
**Last updated**: 2026-12-29
**Open items**: 11

Release-scoped gaps for the v4.17 minor. The first entry is a follow-up acceptance measure recorded by the v4.13.6 final phase, not a defect: it names what the first real minor-scope run must show.

v4.16 was retired on 2026-12-28 without being archived (DF-253). Its 368 open items, listed in the [v4.16 known gaps](../v4.16/known-gaps.md), are this minor's starting backlog; they are not copied here.

## v4.17.0

### Summary

| Category | Open | Resolved |
|---|---|---|
| Not implemented (NI) | 0 | 0 |
| Deferred (DF) | 3 | 0 |
| Bugs / regressions (BG) | 4 | 0 |
| Warnings (WN) | 2 | 0 |
| Missing tests / coverage gaps (MT) | 2 | 0 |
| Quality-gate gaps (QG) | 0 | 0 |

### Open Items

#### DF-1: The first real minor-scope run has not happened yet

- **Source phase**: v4.13.6 Phase 8 - Architecture Refactor, Known-Gaps Reconciliation, and CI/CD
- **Plan reference**: `docs/releases/v4/v4.13/plans/v4.13.6-minor-scope-implement-and-verified-cleanup.md` (sub-task 8.2, plan-specific notes)
- **Reason**: v4.13.6 proved a two-plan minor only on stand-ins (`tests/e2e/implement_full/test_minor_run.py`). Whether the flow works for a person is measured by the first real `/implement v4.17` run.
- **Acceptance measure**: the run reaches `MINOR COMPLETE v4.17 <head> <nonce>` from `check_plan_completion.py check-minor v4.17` after exactly one approval paste; no branch, worktree, or file removed by the cleanup pass has to be restored afterwards; and the user did not need to ask what the approval page meant before pasting.
- **Owner**: catalog maintainer, at the v4.17 minor-scope run.
- **Suggested next step**: before that run, normalize the older ledgers (v4.13.6 WN-2) so the gap scope parses; record the three observations above in this entry, then mark it RESOLVED or open a BG item for each miss.
- **Observations so far (2026-12-28)**: the run started from one approval, but it needed further decisions: two user-edit-guard baseline decisions, an approval-mode switch to Manual, and a typed withdrawal approval caused by BG-2 and BG-3 below. The "exactly one approval" measure is therefore missed; BG-2 and BG-3 record the causes.

#### DF-2: `git lfs install` and `git lfs update` fail beside the pre-push guard

- **Source phase**: v4.17.0 Phase 5
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md`
- **Reason**: a repository has one `pre-push` file. Where the template guard is installed, `git lfs install` and `git lfs update` report `Hook already exists: pre-push` and exit non-zero, and `--force` replaces the guard. The guard runs `git lfs pre-push` itself, so uploads still work.
- **Suggested next step**: consider a git-lfs-compatible chaining layout, or document a supported way to keep both.

#### DF-3: The pre-push guard's destination query has no time limit

- **Source phase**: v4.17.0 Phase 5
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md`
- **Reason**: the `git ls-remote` call the guard makes has no timeout. macOS has no `timeout` command, and the push has already reached the server when the hook runs, so a slow remote delays the push.
- **Suggested next step**: add a portable time limit to both hook implementations, with a test.

#### BG-1: The PowerShell `commit-msg` install routine writes to `USERPROFILE` while git reads `HOME`

- **Source phase**: v4.17.0 Phase 5 (predates this plan)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md`
- **Reason**: where `HOME` is set and differs from `USERPROFILE`, the installed `commit-msg` hook lands in a template folder git does not read. Outside this plan's scope.
- **Suggested next step**: resolve the template folder through git, as the new pre-push routine does.

#### BG-2: A run approved by a click is not treated as a genuine start

- **Source phase**: v4.17 minor coordinator, v4.17.0 publication admission
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md` (coordinator evidence in `development/v4.17.0-last-phase-evidence.md`)
- **Reason**: the v4.17 record was created from a Claude Code choice-box click. `approval_binding.capture_context_valid` accepts only `host-hook-capture` and `codex-host-transcript` contexts, so `start_approval_genuine` returns false for the click context. Every mode-authorized action (withdraw, correct-read, pause, resume) then fails its final check (`withdrawal-invalid-entry`) even though the approval mode routes it to proceed.
- **Suggested next step**: accept a verified click capture as a genuine start (or refuse click capture for create rounds), and add a test that a click-created minor record can take a mode-authorized withdrawal.

#### BG-3: A folder claim made before the folder exists becomes invalid once it exists

- **Source phase**: v4.17 minor coordinator, v4.17.0 publication admission
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.2-adoption-agent-working-agreement.md`
- **Reason**: v4.17.2 claimed `tests/fixtures/harness_pairings/v4.17.2-working-agreement` without a trailing slash. Admission accepted it while the path did not exist; once the worker created the folder, `_literal_path` raised `implementation-path-kind`, the member read `cannot-verify`, and every other member's publication admission was refused with `coordinator-scope-conflict`. Repaired by withdrawal and readmission with the slash.
- **Suggested next step**: make `claims_precheck.py` and admission refuse a slash-less claim for a path the plan describes as a folder, or normalize it at admission.

#### BG-4: In Manual mode a covered publication action has no native decision path

- **Source phase**: v4.17 minor coordinator, v4.17.0 publication
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md` (evidence in `development/v4.17.0-last-phase-evidence.md`, Publication and integration)
- **Reason**: after the run moved to Manual mode, `record authorize --minor v4.17 --member v4.17.0 --approval-class push-merge` answered `authorization not covered: current host mode requires a genuine manual decision`, while `record block` with the same class refused the blocker with `rejected: the approvals already answer push-merge`. No native round can capture the decision the first command asks for, so the merge of #979 ran under the recorded approval with the host's own permission prompt as the manual step.
- **Suggested next step**: let `record block` accept an `approval-not-covered` blocker when the class is recorded but the current mode refuses automatic continuation, or let `record authorize` accept a captured host permission prompt for a recorded class; add a test for a Manual-mode merge.

#### WN-1: CI does not ShellCheck the extensionless `catalog/hooks/pre-push`

- **Source phase**: v4.17.0 Phase 5
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md`
- **Reason**: the ShellCheck step finds `*.sh` files only, and `scripts/ci/profiles.py` was outside this plan's claims.
- **Suggested next step**: add `catalog/hooks/pre-push` to the `shellcheck installers` arguments in `scripts/ci/profiles.py`.

#### WN-2: The full local profile cannot pass on the maintainer workstation

- **Source phase**: v4.17.0 Phase 5 (predates this plan)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md` (evidence in `development/v4.17.0-last-phase-evidence.md`)
- **Reason**: `python scripts/ci/run.py --profile full` ended with 13 failed steps. All 13 also fail at the unchanged minor base `4c601235b` or pass when given more time:
    - The interpreter lacks `tree_sitter`, `mcp` and a page rasterizer.
    - Windows PowerShell resolves `python` to the Windows Store placeholder.
    - `test_v415_gate_owns_descendants_until_final_cleanup` leaves a child process alive.
    - Four shards need 39 to 52 minutes here against 30- and 40-minute limits.
- **Suggested next step**: document the workstation prerequisites for the full profile, or make the profile report an unavailable dependency as skipped with a reason; investigate the descendant test on this host.

#### MT-1: The pre-push guard is not exercised on macOS (bash 3.2)

- **Source phase**: v4.17.0 Phase 5
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md`
- **Reason**: the hosted macOS job runs only the bootstrap smoke; the guard was proven on Windows (Git Bash and PowerShell 5.1) and WSL Ubuntu.
- **Suggested next step**: add the pre-push test module to a macOS leg.

#### MT-2: No third independent review of the partial-clone and push-URL fixes

- **Source phase**: v4.17.0 Phase 5
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md`
- **Reason**: review round 2 found four partial-clone and push-URL defects; they are fixed with regression tests but were not re-reviewed, because three ready members were waiting on this publication.
- **Suggested next step**: re-run review scenarios N1 to N4 against the released hooks.

### Resolved

| ID | Title | Resolved in | Notes |
|---|---|---|---|
