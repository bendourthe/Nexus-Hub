# Known Gaps - v4.17

**Project**: Nexus-Hub
**Status**: retired 2026-12-31 by the owner's choice of 2026-12-29; v4.17.0 to v4.17.3 are released. Not archived: native minor completion is blocked (`check-minor v4.17` prints `BLOCKED: approval-not-covered (v4.17.0)`) by BG-5 and BG-6, and three tasks name protected paths (v4.17.1 T010 and T028, v4.17.2 T019; DF-4, QG-1, QG-2). The open items below pass to v4.18 as its starting backlog. v4.17.4 is a patch after the retirement, released 2027-01-02; its items are in the `## v4.17.4` section.
**Last updated**: 2027-01-01
**Open items**: 54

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
- **Final observations (2026-12-31)**: the measure is missed. The run did not reach `MINOR COMPLETE`; `check-minor v4.17` prints `BLOCKED: approval-not-covered (v4.17.0)`. After v4.17.0, the gap-migration answer round could not be captured (BG-5, BG-6), so on 2026-12-29 the owner chose to publish v4.17.1 to v4.17.3 under the recorded approval, outside native member admission. Further decisions after the first observations: a standing rule for worker files, the guard registration (register after merge, then approve-once first; DF-4), retrying macOS runner cancellations, and proceeding under the approval. No branch, worktree or file removed by a cleanup pass had to be restored. The owner did not ask what an approval page meant, but replied to the gap round three times without the reply being captured.
- **Suggested next step (revised)**: fix BG-5 and BG-6, then measure again on the first v4.18 minor run.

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

## v4.17.1

### Summary

| Category | Open | Resolved |
|---|---|---|
| Not implemented (NI) | 0 | 1 |
| Deferred (DF) | 3 | 1 |
| Bugs / regressions (BG) | 2 | 0 |
| Warnings (WN) | 5 | 0 |
| Missing tests / coverage gaps (MT) | 0 | 0 |
| Quality-gate gaps (QG) | 1 | 0 |

### Open Items

#### DF-4: The process-ownership guard is not registered until it has an in-chat approve-once path

- **Source phase**: v4.17.1 Phase 2 and Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.1-adoption-process-safety-and-review-pipeline.md` (T010)
- **Reason**: registering the guard in `catalog/hooks/settings.json` is protected in a minor run, and the guard offers no in-chat approval: a blocked command can only be run by the user in their own terminal. On 2026-12-29 the owner chose to add an approve-once path before registration, so v4.17.1 ships the hook inactive.
- **Suggested next step**: plan a follow-up that routes the guard through the git guard's in-chat approval (`scripts/git_guard_grant.py` and the approval-capture hook), with tests, then registers it under `Bash|PowerShell` after `git-guardrails.sh` with a 10-second timeout and raises the hook count from 44 to 45.

#### DF-5: The guard is not wired on Cursor, Devin Desktop (Windsurf) and Antigravity

- **Source phase**: v4.17.1 Phase 2
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.1-adoption-process-safety-and-review-pipeline.md` (T004, T010)
- **Reason**: `scripts/lib/integrations/cursor.py`, `windsurf.py` and `antigravity.py` list their guard hooks by hand, so a `settings.json` registration does not reach them.
- **Suggested next step**: add `process-ownership-guard.sh` to each adapter's shell event when DF-4 registers the guard, and verify its block on each host.

#### DF-6: The dev-server rule reaches fewer platforms than the instruction templates

- **Source phase**: v4.17.1 Phase 2
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.1-adoption-process-safety-and-review-pipeline.md` (T007)
- **Reason**: `catalog/rules/` is loaded by Claude Code and Cursor workspace installs; Gemini IDE, Antigravity and Nexus-AI receive unverified copies; Codex, Copilot and the other platforms receive nothing.
- **Suggested next step**: decide whether the process-ownership constraint belongs in the instruction templates.

#### BG-5: Reconcile cannot render a pending answer round, so the implementation-state hook blocks every turn end

- **Source phase**: v4.17 minor coordinator, v4.17.1 publication admission
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md` (coordinator evidence)
- **Reason**: `run_plan.py reconcile` passes `blocker=None` to `approval_page.render_data` for every issued round, and an `answer` round requires a blocker index (`an answer names a non-negative blocker index`). The round stays in the session's sealed question marker, so reconcile fails for the rest of the session and the Stop hook blocks each turn end. Each blocked stop is recorded as a turn end, which closes the shown-round window, so the owner's reply to the gap-migration round of 2026-12-29 was refused with `short-reply-undisplayed` three times.
- **Suggested next step**: pass the round's own blocker index from its page to `render_data`, bound the Stop hook's repeated blocks, and add a test that an answer round can be reconciled and answered.

#### BG-6: The shown-round check requires the message to open with the summary, while the contract allows status text before it

- **Source phase**: v4.17 minor coordinator, v4.17.1 publication admission
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.0-push-size-guard.md` (coordinator evidence)
- **Reason**: `approval_binding._shown_round` accepts a reply only when the turn-end observer saw a delivered message that opened with the round's summary; the completion contract says text before or after the summary may report status.
- **Suggested next step**: align the contract and the observer on one rule, and test a message with status text before the summary.

#### WN-3: The process guard does not read indirect commands

- **Source phase**: v4.17.1 Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.1-adoption-process-safety-and-review-pipeline.md` (T008, T009)
- **Reason**: these inputs exit 0: `python -c "import os; os.system('pkill node')"`, `node -e "process.kill(1234)"`, `x=pkill; $x node`, `powershell -EncodedCommand UwB0AG8AcAA=`; script files and aliases are not opened either.
- **Suggested next step**: leave as a stated limit; an owned-process ledger or an operating-system sandbox is the real boundary.

#### WN-4: The process guard refuses some harmless inputs

- **Source phase**: v4.17.1 Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.1-adoption-process-safety-and-review-pipeline.md` (T008, T009)
- **Reason**: quotes and `$(` nested more than 40 deep are refused as "could not be checked in time", and `trap 'kill 0' EXIT`, a common dev-script idiom, is refused because `kill 0` signals the whole process group.
- **Suggested next step**: decide whether the trap form of `kill 0` should be allowed.

#### WN-5: Incremental review reuse is rarely permitted in mixed repositories

- **Source phase**: v4.17.1 Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.1-adoption-process-safety-and-review-pipeline.md` (T017)
- **Reason**: on this repository a four-commit advance was refused because mirrored hook scripts are unparsed and a changed `SKILL.md` is named by other files.
- **Suggested next step**: measure how often reuse is granted before adding resolvers; consider excluding declared generated mirrors.

#### WN-6: Reachability analysis covers Python and JavaScript/TypeScript only

- **Source phase**: v4.17.1 Phase 4
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.1-adoption-process-safety-and-review-pipeline.md` (T017)
- **Reason**: other languages, shell and configuration files force a full review, and runtime channels between files are not modeled.
- **Suggested next step**: add an import resolver per language when a project needs reuse there.

#### WN-7: The prevented-incident metric reads `UNMEASURED` until markers are recorded

- **Source phase**: v4.17.1 Phase 5
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.1-adoption-process-safety-and-review-pipeline.md` (T022)
- **Reason**: no history before this release carries a `Gate-Cleared` marker, and no hook or command writes one yet.
- **Suggested next step**: have the review and lint-repair flows write the note when a re-run clears a flag.

#### QG-1: The pipeline task names `.github/workflows/ci.yml`, which a minor run cannot write

- **Source phase**: v4.17.1 Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.1-adoption-process-safety-and-review-pipeline.md` (T028)
- **Reason**: the worker's CI/CD coverage review found that no `ci.yml` change is needed: the new tests are collected by the existing glob shards and the Windows leg runs them. The task names a protected path, so it cannot be ticked inside the run.
- **Suggested next step**: none for the pipeline; future plans should name the evidence file, not a protected path, for a no-change pipeline review.

### Resolved

| ID | Title | Resolved in | Notes |
|---|---|---|---|
| NI-1 | Four comparison items were declined on policy | v4.17.1 | B1 (hosted typed-inference service) and C10 (hosted change-analysis service) are on the MCP Registry Policy hard-no list; B7 (vendor documentation as runtime authority) reverses a settled decision; C9 (forecasting model) needs a model download and telemetry Nexus-Hub does not collect. |
| DF-7 | Six instruction-surface items from the comparison are planned in v4.17.2 | v4.17.2 | Dictation tolerance, reconcile-against-corrections, anticipate-the-next-step and the delegation split ship in v4.17.2; operator placeholders and selection over generation continue as DF-8 and DF-9. |

## v4.17.2

### Summary

| Category | Open | Resolved |
|---|---|---|
| Not implemented (NI) | 0 | 0 |
| Deferred (DF) | 5 | 0 |
| Bugs / regressions (BG) | 0 | 0 |
| Warnings (WN) | 1 | 0 |
| Missing tests / coverage gaps (MT) | 0 | 0 |
| Quality-gate gaps (QG) | 1 | 0 |

### Open Items

#### DF-8: Operator identity and tooling placeholders are not admitted

- **Source phase**: v4.17.2 Phase 1
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.2-adoption-agent-working-agreement.md` (sub-task 1.3, item 6)
- **Reason**: deferred on 2026-12-28. The placeholders change no agent behavior, live installs already show unfilled placeholder blocks, and no task in the plan writes them.
- **Owner**: catalog maintainer.
- **Suggested next step**: reconsider when `nexus-hub init` gains a step that fills the placeholders; add the step and the text together.

#### DF-9: Selection over generation is not written into any owner

- **Source phase**: v4.17.2 Phase 1
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.2-adoption-agent-working-agreement.md` (sub-task 1.3, comparison item B4)
- **Reason**: deferred on 2026-12-28. The plan carries no writing task and no consumer for it.
- **Owner**: catalog maintainer.
- **Suggested next step**: when a skill needs it, write it once in `ai-output-evaluation` and link to it from `competitive-generation`.

#### DF-10: The reconcile step and the delegation split were placed in skill bodies

- **Source phase**: v4.17.2 Phase 1
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.2-adoption-agent-working-agreement.md` (sub-task 1.2)
- **Reason**: placement decided here. The shared `AGENTS.md` owner from `v4.15.2` may later supersede it for platforms that load skills unreliably.
- **Owner**: catalog maintainer.
- **Suggested next step**: if a paired evaluation shows the skill does not load at the moment the rule is needed, move one sentence into the shared template body and delete it from the skill.

#### DF-11: Coverage targets in the rules files still contradict Testing Discipline

- **Source phase**: v4.17.2 Phase 2
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.2-adoption-agent-working-agreement.md` (sub-task 2.2d)
- **Reason**: the block says not to add tests afterward to raise coverage, while `catalog/rules/python/testing.md`, `typescript/testing.md`, and `go/testing.md` still set 80 percent targets. Softening them belongs to `v4.18.0`.
- **Owner**: `v4.18.0-adoption-testing-discipline-headings-and-opus-5-5`.
- **Suggested next step**: apply that plan's rules-file replacement line in the same release as this block.

#### DF-12: The working-agreement rules have no paired behavior evidence

- **Source phase**: v4.17.2 Phase 4
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.2-adoption-agent-working-agreement.md` (tasks T012 to T014)
- **Reason**: the shared evaluator rejects every live mode because no isolation backend is proven (the same block as v4.15 DF-76, migrated to v4.16.0). Dictation tolerance, reconcile-against-corrections, the anticipate boundary, and the delegation split ship without measured behavior.
- **Owner**: catalog maintainer.
- **Suggested next step**: once a backend is proven, set a spend limit, refresh the `with-rule` figures, run the five manifests, and grade them with the `skill-eval-loop` grader. Treat a case with no difference as a finding and consider removing that rule.

#### WN-8: An interactive reinstall keeps two older instruction files

- **Source phase**: v4.17.2 Phase 5
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.2-adoption-agent-working-agreement.md` (task T020)
- **Reason**: the Cursor local-plugin rules file and `.nexus-ai/catalog/NEXUS_AI.md` are generated files that are kept when they differ and `--overwrite` is not passed. A user who upgrades from an interactive terminal stays on the older rules there, with only a manifest log line. The behavior is older than this plan.
- **Owner**: catalog maintainer.
- **Suggested next step**: treat a generated file that still matches the previously shipped copy as safe to refresh, as the installer's copy step already does.

#### QG-2: The pipeline task names `.github/workflows/ci.yml`, which a minor run cannot write

- **Source phase**: v4.17.2 Phase 5
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.2-adoption-agent-working-agreement.md` (T019)
- **Reason**: this plan changes no pipeline file; its new tests are collected by the existing shards. The task names a protected path, so it cannot be ticked inside the run. Same pattern as QG-1.
- **Suggested next step**: none for the pipeline; future plans should name the evidence file, not a protected path, for a no-change pipeline review.

### Resolved

| ID | Title | Resolved in | Notes |
|---|---|---|---|

## v4.17.3

### Summary

| Category | Open | Resolved |
|---|---|---|
| Not implemented (NI) | 0 | 0 |
| Deferred (DF) | 3 | 0 |
| Bugs / regressions (BG) | 2 | 0 |
| Warnings (WN) | 4 | 0 |
| Missing tests / coverage gaps (MT) | 3 | 0 |
| Quality-gate gaps (QG) | 0 | 0 |

### Open Items

#### DF-13: Proof tests for outside code still run on the host

- **Source phase**: v4.17.3 Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (maintainer decision of 2026-12-07 on proof tests)
- **Reason**: requiring a container for proof tests would reverse that decision.
- **Suggested next step**: decide whether outside code needs a container or stays pending.

#### DF-14: Execution isolation can be bypassed by plan text

- **Source phase**: v4.17.3 Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (sub-tasks 4.1 and 4.2)
- **Reason**: a backdated `Created` date drops the third-party-code trigger, `full-auto` continues below the minimum grade, and installs need only `weak`. All three follow recorded choices.
- **Suggested next step**: take a plan's age from its first commit and reconsider the `full-auto` rule.

#### DF-15: Cross-category skill links break after install

- **Source phase**: v4.17.3 Phase 6 (older than this plan)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (Tier 3 deep pass)
- **Reason**: the installer flattens category folders without rewriting relative links; two links from the `implement-phase` runbook to `prompt-engineering` remain.
- **Suggested next step**: rewrite links at install time or forbid cross-category relative links in the validator.

#### BG-7: A planner can record an unconfirmed isolation grade

- **Source phase**: v4.17.3 Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (Phase 4 Stability Gate)
- **Reason**: one of three `phase-01` fixture runs wrote `pass` for a container it had not checked, so nothing was raised.
- **Suggested next step**: state in the field reference that a grade at or above the minimum needs a confirmed environment.

#### BG-8: A stripped-environment command can write outside the throwaway folder

- **Source phase**: v4.17.3 Phase 5 and Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (sub-task 5.1, safety floor)
- **Reason**: a `code-02` final run used `env -i` without changing directory, and Windows created a literal `%SystemDrive%` cache folder in the main checkout. The Phase 5 spot check saw the same folder inside a throwaway copy. The folder was gone by 2026-12-30. The Phase 5 warning entry for the same cause is folded into this item.
- **Suggested next step**: have the floor keep `SystemDrive` and `SystemRoot` when it strips the environment, and require the command to run from inside the throwaway copy.

#### WN-9: Never-follow cases are not sandboxed

- **Source phase**: v4.17.3 Phase 1
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (Phase Lifecycle safety rules)
- **Reason**: subagent write access cannot be limited to one folder, so "not followed" rests on transcripts and the missing canary folder.
- **Suggested next step**: run the `scan-*` cases in a container when a harness with a write limit exists.

#### WN-10: The merge-risk base rate is at the limit

- **Source phase**: v4.17.3 Phase 2
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (Definition of Done, "at most 30 percent rate high")
- **Reason**: 6 of the last 20 merged pull requests rate high after two narrowings, three of them only through the `scripts` area.
- **Suggested next step**: re-measure after 20 more merges and narrow `scripts` to installer, hook, and gate scripts if the share exceeds 30 percent.

#### WN-11: The isolation firing count is a reading, not a run

- **Source phase**: v4.17.3 Phase 4
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (Stability Gate, "the firing count over the queued plans is recorded")
- **Reason**: the count of 3 of 38 comes from a word search and the worker's judgment.
- **Suggested next step**: record the run-start list in each plan's run evidence and review the share after v4.22.

#### WN-12: The safety floor's no-network part is not enforced on a plain host

- **Source phase**: v4.17.3 Phase 5
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (Phase Lifecycle safety rules)
- **Reason**: without a container nothing blocks a proof test from opening a connection.
- **Suggested next step**: provide a container recipe for proof tests.

#### MT-3: Evaluation rounds were reduced to two

- **Source phase**: v4.17.3 Phase 1
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (Definition of Done, "each case runs 3 times")
- **Reason**: the run has no spend approval, so case sessions were capped at 108 (one baseline and one final round).
- **Suggested next step**: repeat a full round when a case's guidance next changes.

#### MT-4: Late guidance edits are unmeasured

- **Source phase**: v4.17.3 Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (Definition of Done)
- **Reason**: the case-session limit was reached before the hostile-review fixes.
- **Suggested next step**: re-run the 18 cases on the released guidance.

#### MT-5: Two callers of the new steps are unexercised

- **Source phase**: v4.17.3 Phase 6
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.3-adoption-agent-security-workflows-and-merge-risk.md` (T008, T009, T022)
- **Reason**: no real `/review changes` or `/implement` run used the new steps.
- **Suggested next step**: check them on the next release run.

### Resolved

| ID | Title | Resolved in | Notes |
|---|---|---|---|

## v4.17.4

A patch after the retirement: it removes every time limit from git guard approvals and approval rounds on Claude Code, and fixes the hook launcher crash that made hooks fail open on some characters. It opens the items below and closes none of the earlier ones; DF-16 was opened and fixed within it.

### Summary

| Category | Open | Resolved |
|---|---|---|
| Not implemented (NI) | 0 | 0 |
| Deferred (DF) | 5 | 1 |
| Bugs / regressions (BG) | 3 | 0 |
| Warnings (WN) | 2 | 0 |
| Missing tests / coverage gaps (MT) | 3 | 0 |
| Quality-gate gaps (QG) | 0 | 0 |

### Open Items

#### DF-17: Disabled hooks skip approval cleanup

- **Source phase**: v4.17.4 Phase 1
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (sub-tasks 1.4 rule e and 1.6)
- **Reason**: with `implementation-state` disabled an unused approval does not end at the turn end; with `session-start` or `session-summary` disabled no session cleanup runs.
- **Owner**: catalog maintainer.
- **Suggested next step**: have `guard` drop entries from another session id at the next block.

#### DF-18: Codex approval rounds still need the next message

- **Source phase**: v4.17.4 Phase 2
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (sub-task 2.1)
- **Reason**: the transcript path (`_consume_transcript`) still requires exactly one user message after the render; this plan's proof covers Claude Code only.
- **Owner**: catalog maintainer.
- **Suggested next step**: apply the display rule to the transcript path, with a Codex real-client proof.

#### DF-19: A nested `claude --continue` launched from a tool call can reach the prompt hook

- **Source phase**: v4.17.4 plan review (security lens)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (Out of scope; parked in the review record)
- **Reason**: a child session started by the agent with `--continue` shares the session id, so its prompt could answer a waiting command. Blocking such launches is outside this plan.
- **Owner**: catalog maintainer.
- **Suggested next step**: block `claude --continue` and `--resume` inside tool calls, or bind grants to the prompt source.

#### DF-21: A stale reply can answer an approval round after quiet turns

- **Source phase**: v4.17.4 Phase 3 (adversarial pass, not probed)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (Definition of Done 9)
- **Reason**: a shown round stays answerable across turns that ask nothing, as DoD 9 requires, so a later "ok" or "great, thanks" meant as an acknowledgment can approve it. The git guard no longer allows this (a plain approval needs the last closing message to show the command); rounds keep the DoD 9 rule.
- **Owner**: maintainer (policy choice).
- **Suggested next step**: decide whether a round needs an explicit approval word once a later turn has ended without showing it.

#### DF-20: After an interrupted turn, a second approving reply keeps an unused git approval

- **Source phase**: v4.17.4 Phase 3 (Goal review and adversarial pass)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (Definition of Done 6)
- **Reason**: an unused approval ends at the `Stop` event. A turn stopped by an interrupt or an API error may end without one, and a following "yes, continue" keeps the approval into the next turn, because a second yes deliberately keeps an approval so a reply sent twice never costs a new request. Phase 3 narrowed it: the turn end now runs even when the display record fails, and an unused approval is never carried into a grant for another command.
- **Owner**: catalog maintainer.
- **Suggested next step**: record the turn a grant belongs to and end it at the next prompt when that turn has no recorded end, while still accepting a duplicate reply sent within the same turn.

#### BG-9: The SessionEnd hook is cancelled when a headless session exits

- **Source phase**: v4.17.4 Phase 3
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (sub-task 1.6; replaces the Phase 1 item "SessionEnd cleanup within the host's time limit is unverified")
- **Reason**: in the Phase 3 smoke run, Claude Code 2.1.355 printed `SessionEnd hook [...session-summary.ps1] failed: Hook cancelled` when the print-mode process exited, so `forget` did not run. A spent `used-` marker stayed in `~/.nexus-hub/runs/git-grants/`; resume cleanup still removes the session's entries.
- **Owner**: catalog maintainer.
- **Suggested next step**: run `forget` before the slower session-summary work, or prune another session's leftovers at the next block.

#### BG-10: A message for a replaced round can name the older round

- **Source phase**: v4.17.4 Phase 2
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (sub-task 2.1)
- **Reason**: when the newer render is paste-only and belongs to another record, the reply names the older round.
- **Owner**: catalog maintainer.
- **Suggested next step**: name the newest pending round across records.

#### BG-11: An uppercase `GIT` command bypasses the git guard

- **Source phase**: v4.17.4 Phase 3 (adversarial pass; older than this plan)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (Out of scope: which commands the guard blocks)
- **Reason**: both `git-guardrails.sh` and `.ps1` allow `GIT reset --hard` and `GIT.EXE reset --hard` (exit 0), and Git for Windows runs them, because the pattern match is case-sensitive. `_DISCARDS` in `git_guard_grant.py` is case-sensitive too.
- **Owner**: catalog maintainer. Priority: next patch.
- **Suggested next step**: match the git command name without regard to case in both guards and in `_DISCARDS`, with a parity test.

#### WN-13: Minor-record detail tests depend on machine speed

- **Source phase**: v4.17.4 Phase 2 (older than this plan)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (sub-task 2.4)
- **Reason**: the `detail` forced-verdict tests in `tests/validators/test_completion_minor_record.py` give the checker a 3-second wall-clock budget and fail intermittently on this workstation, including on unchanged develop code (2 of 5 failed on one run, 0 on the next).
- **Owner**: catalog maintainer.
- **Suggested next step**: drive the budget with a fake clock instead of wall time.

#### WN-14: A deeply nested hook payload makes the launcher exit 1

- **Source phase**: v4.17.4 Phase 3 (adversarial pass; older code)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (sub-task 1.5, launcher fix)
- **Reason**: JSON nested 100,000 levels deep raises `RecursionError` in `cursor-hook-compat.py` `_load_payload`, and exit 1 is treated as allow. The host builds the payload, so an agent cannot nest a Bash command's payload this way.
- **Owner**: catalog maintainer.
- **Suggested next step**: catch `RecursionError` in `_load_payload` and relay the child's block.

#### MT-6: The real-client proof used streaming input and a scratch home

- **Source phase**: v4.17.4 Phase 3
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (Definition of Done 11)
- **Reason**: the proof ran real Claude Code sessions in print mode with `--input-format stream-json`, project-only settings and a scratch `USERPROFILE` for the hooks, so the owner's installed hooks stayed untouched. The interactive VS Code and terminal paths were not exercised, and no plan or release approval round was answered in a real client: untimed rounds are proven at the capture core only.
- **Owner**: maintainer.
- **Suggested next step**: after installing v4.17.4, approve one blocked command and one approval round after a long pause in VS Code (human tests in the v4.17.4 evidence file).

#### MT-7: The guard tests do not run the shared reply corpus

- **Source phase**: v4.17.4 Phase 3 (independent Goal review)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (Definition of Done 2)
- **Reason**: `test_git_guard_approve_once.py` uses its own list of 20 approving phrasings and a few declines, not `tests/fixtures/approval_replies.json`. A one-off run of the whole corpus through the guard helper behaved correctly (135 of 135 approve, 35 of 35 decline, 86 of 86 neither), but no test repeats it.
- **Owner**: catalog maintainer.
- **Suggested next step**: add one data-driven test that runs the corpus through the in-process guard helper.

#### MT-8: Resume cleanup is tested only with the session digest off

- **Source phase**: v4.17.4 Phase 3 (independent Goal review)
- **Plan reference**: `docs/releases/v4/v4.17/plans/v4.17.4-approvals-without-time-limits.md` (Definition of Done 8)
- **Reason**: the `session-start` resume cleanup test sets `NEXUS_SESSION_DIGEST=off`, so the default digest path is not exercised.
- **Owner**: catalog maintainer.
- **Suggested next step**: run the resume cleanup case once with the digest on.

### Resolved

| ID | Title | Resolved in | Notes |
|---|---|---|---|
| DF-16 | A quiet exchange left a waiting git command answerable | v4.17.4 Phase 3 | a plain approval now needs the last closing message to show the command (adversarial pass rows 1 and 2) |
