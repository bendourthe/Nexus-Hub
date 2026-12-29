# Known Gaps - v4.16

**Project**: Nexus-Hub
**Status**: retired 2026-12-28 by the owner; v4.16.0 to v4.16.15 are released. Not archived: the close tool refuses a minor whose two plans share a version (DF-253). The open items below pass to v4.17 as its starting backlog. The summary table leaves out AR entries (34).
**Open items**: 368

## v4.16.0

### Summary

| Category | Open | Resolved |
|---|---|---|
| Not implemented (NI) | 0 | 0 |
| Deferred (DF) | 199 | 6 |
| Bugs / regressions (BG) | 9 | 15 |
| Warnings (WN) | 75 | 0 |
| Missing tests / coverage gaps (MT) | 29 | 1 |
| Quality-gate gaps (QG) | 22 | 0 |

### Open Items

#### DF-1: Raising `references/` adoption beyond the measured 163 of 340 skills

**Source phase**: v4.15.1 Phase 3, T111 known-gaps reconciliation. **Plan reference**: [`v4.15.1-adoption-model-adaptive-harness.md`](../v4.15/plans/v4.15.1-adoption-model-adaptive-harness.md), sub-task 3.2 item 3.

The plan named 156 of 337 skills as the measured count. A scan of the merged tree on 2026-11-14 finds 163 of 340 skill folders with a `references/` directory. The count is descriptive; this plan changes no skill.

**Owner**: catalog maintainer. **Severity**: low (P3, high effort). **Status**: open. **Suggested next step**: decide in a future plan whether a target share of skills should carry Tier-3 references, and which skills benefit; no work is scheduled here.

- **Acceptance**: a plan states a target share and a per-skill selection rule
- **Proving command**: manual: count skill folders containing `references/` and compare with the stated target

#### DF-2: No root STRATEGY.md exists to ground queued plans

**Source phase**: v4.15.1 Phase 3, T111 known-gaps reconciliation. **Plan reference**: [`v4.15.1-adoption-model-adaptive-harness.md`](../v4.15/plans/v4.15.1-adoption-model-adaptive-harness.md), Knowledge-base grounding and sub-task 3.2 item 5.

The seven-lens review's product lens noted that several queued plans record the same absence of a root `STRATEGY.md`. A check on 2026-11-14 confirms the file is still absent. This plan creates none.

**Owner**: `product-strategy` skill owner. **Severity**: low. **Status**: open. **Suggested next step**: run `[[product-strategy]]` to author the anchor in a separate change, then re-ground the queued plans against it.

- **Acceptance**: a root `STRATEGY.md` exists and is cited by at least one plan's grounding section
- **Proving command**: `python -B -c "import pathlib; print(pathlib.Path('STRATEGY.md').exists())"` prints `True`

#### DF-3: Benefit, cache, and interactive model-switch behavior remain unqualified for any future runtime proposal

**Source phase**: v4.15.1 Phase 1 and Phase 3, T103 and sub-task 3.8. **Plan reference**: [`v4.15.1-adoption-model-adaptive-harness.md`](../v4.15/plans/v4.15.1-adoption-model-adaptive-harness.md), sub-tasks 1.2 and 3.8.

The injection experiment labels model benefit and live prompt-cache behavior UNEVALUATED, the symlink-path control was unavailable on the Windows account used, and no interactive `/model` switch was observed against transcript metadata. The decision declines an automatic runtime on this evidence, so none of these blocks the verdict. They are the evidence a future runtime proposal would have to supply first.

**Owner**: catalog maintainer. **Severity**: low. **Status**: open. **Suggested next step**: if a runtime is ever proposed again, qualify the three limits before the proposal, and ask a human to switch models mid-session and confirm the transcript metadata follows the switch.

- **Acceptance**: a future proposal cites a measured benefit, a cache observation, and a model-switch observation
- **Proving command**: manual: open the future proposal's evidence and confirm each of the three items is present with a quoted observation

#### WN-1: The full local CI profile cannot pass on this Windows host within its fixed shard timeouts

**Source phase**: v4.15.1 Phase 3 full-suite testing, 2026-11-15. **Plan reference**: [`v4.15.1-adoption-model-adaptive-harness.md`](../v4.15/plans/v4.15.1-adoption-model-adaptive-harness.md), final-phase full-suite duty.

`repo-tests-governance-validators-d-o` exceeded the profile's fixed 1800 s timeout twice (1823 s and 1813.7 s) and passed untimed in 8774 s (1144 passed, 2 skipped). Hosted CI runs the same tests split across shorter jobs and is not affected; every final phase run locally on this host will hit the same timeout.

**Owner**: CI owner. **Severity**: low - local evidence only; hosted CI is the gate. **Status**: open. **Suggested next step**: size the local profile shards by measured duration per process launch (the Windows shard-sizing rule), or make the per-command timeout scale with a measured host factor.

- **Acceptance**: `python -B scripts/ci/run.py --profile full` completes without a timeout on this host
- **Proving command**: `python -B scripts/ci/run.py --profile full`

#### DF-45: No live harness pairing trial and no live Claude `AGENTS.md` session were run

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 Phases 1 to 4

**Plan reference**: [v4.15.2 plan](../v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md); [`v4.15.2-claude-agents-evaluation.md`](../v4.15/development/v4.15.2-claude-agents-evaluation.md)

**Reason**: the spend cap for the run was USD 0, so the pairing evaluator ran only against synthetic fixtures and no real Claude Code session read a shared project `AGENTS.md`.

**Owner**: catalog maintainer. **Severity**: medium - the evaluator and the shared-file path have no live receipt. **Status**: open.

**Suggested next step**: after DF-46 ships a backend, run one approved live pairing trial and one live Claude `AGENTS.md` session through it, and record both receipts.

**Acceptance**: a live pairing receipt and a live Claude session transcript are recorded under `docs/releases/v4/v4.15/development/` with the spend limit named.

**Proving command**: manual: `python -B scripts/evaluate_harness_pairings.py --help`, then the approved live run named in the guide `guides/reference/HARNESS_PAIRING_EVALUATION.md`

#### DF-46: No isolation backend ships, so live evaluator modes are refused

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 Phase 1

**Plan reference**: [v4.15.2 plan](../v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md)

**Reason**: live modes stop with `isolation-backend-unavailable` because no backend proves filesystem, process-tree, network, credential-injection and cleanup containment.

**Owner**: catalog maintainer. **Severity**: medium - blocks every live pairing run. **Status**: open.

**Suggested next step**: build or select a backend under `agent-execution-isolation` that proves those five containment properties, then register it with the evaluator.

**Acceptance**: the evaluator accepts a live mode with the backend present and refuses it with the backend removed; each containment property has a passing probe.

**Proving command**: `python -B -m pytest tests/ -k harness_pairing -q`

#### MT-9: The pairing runner's POSIX behavior was not exercised

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 Phase 1

**Plan reference**: [v4.15.2 plan](../v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md)

**Reason**: `killpg` and the path checks in the runner were run on a Windows host only.

**Owner**: catalog maintainer. **Severity**: low - Windows is the only host observed. **Status**: open.

**Suggested next step**: run the evaluator's fixture tests on Linux and macOS, either locally or on the CI matrix, and fix any difference.

**Acceptance**: the evaluator tests pass on a Linux and a macOS host.

**Proving command**: `python -B -m pytest tests/ -k harness_pairing -q` on Linux and macOS

#### DF-47: Three platforms still write their own template into the shared `AGENTS.md` block

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 Phase 3

**Plan reference**: [v4.15.2 plan](../v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md); [`v4.15.2-shared-agents-inventory.md`](../v4.15/development/v4.15.2-shared-agents-inventory.md)

**Reason**: Antigravity 2.0, OpenClaw and the Windsurf root file write platform-specific text into the shared block, so they cannot yet join the shared-owner migration.

**Owner**: catalog maintainer. **Severity**: low - those platforms keep working through their current path. **Status**: open.

**Suggested next step**: give each platform a verified sidecar or global owner for its platform-specific text, then migrate it to the shared body.

**Acceptance**: no platform writes its own template into the shared `AGENTS.md` block, and the migration tests cover all three.

**Proving command**: `python -B -m pytest tests/installer/test_verify_read_paths.py -k migration -q`

#### MT-10: Both installers were edited and parse-checked but not executed

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 Phase 3

**Plan reference**: [v4.15.2 plan](../v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md)

**Reason**: each installer gained one checklist row and passed `bash -n` and the Windows PowerShell 5.1 parser with 0 errors, but the run rules did not allow executing them. The registry runner that both call was exercised end to end.

**Owner**: catalog maintainer. **Severity**: medium - installer behavior is parse-checked only. **Status**: open.

**Suggested next step**: run both installers into disposable roots on the CI matrix and record the output.

**Acceptance**: both installers complete a disposable-root run on Windows, Linux and macOS with the new checklist row present.

**Proving command**: `python -B scripts/ci/run.py --profile full` plus the installer smoke jobs on CI

#### WN-33: Claude Code vendor inputs for the shared-file decision are best effort

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 Phase 3

**Plan reference**: [v4.15.2 plan](../v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md); [platform-read-contracts.md](../../../policy/platform-read-contracts.md)

**Reason**: managed-settings file locations, provider-surface environment variables and the `enabledPlugins` shape for a disabled built-in reader are unverified and fail toward `CLAUDE.md`. The vendor memory page lists three residual differences, not the eight the plan recorded, so only sourced ones are published.

**Owner**: catalog maintainer. **Severity**: low - every unknown case keeps `CLAUDE.md`. **Status**: open.

**Suggested next step**: re-read the vendor pages and verify each input on a real installation, then publish only what is sourced.

**Acceptance**: each input is marked verified with a source URL and date in the read contract, or marked unverified with its fallback.

**Proving command**: `python -B scripts/check_platform_contract_freshness.py`

#### DF-48: Two upstream dependencies of the harness work were not landed

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 Phase 2

**Plan reference**: [v4.15.2 plan](../v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md)

**Reason**: the `v4.16.2` harness-cost guidance and the `v4.19.0` evidence vocabulary were recorded as dependencies and are not yet shipped.

**Owner**: catalog maintainer. **Severity**: low - the work is sequenced after this plan. **Status**: open.

**Suggested next step**: land each in its own plan, then re-run the Phase 2 references against it.

**Acceptance**: both plans are released and the Phase 2 references name the shipped guidance.

**Proving command**: manual: confirm the v4.16.2 and v4.19.0 releases exist, then `python -B scripts/ci/run.py --profile fast`

#### BG-9: The harness audit's marker check looks for markers the installer never writes

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 Phase 3 (noticed, not fixed, outside scope)

**Plan reference**: [v4.15.2 plan](../v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md)

**Reason**: `scripts/harness_audit.py::_has_marker` searches for `<!-- nexus-hub:start -->`, but the real markers are `<!-- NEXUS_HUB_START -->`, so the per-integration `marker_integrity` axis always reads 0 of N for a real install.

**Owner**: catalog maintainer. **Severity**: medium - an audit axis reports a false failure. **Status**: open.

**Suggested next step**: match the real marker, and add a test that renders a real install and reads a non-zero count.

**Acceptance**: `marker_integrity` reads N of N on a fresh install of the supported integrations.

**Proving command**: `python -B -m pytest tests/ -k harness_audit -q`

#### WN-34: Pytest runs left five empty lock files in the real user state folder

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 Phase 3

**Plan reference**: [v4.15.2 plan](../v4.15/plans/v4.15.2-adoption-harness-economics-and-portable-engineering-system.md)

**Reason**: before `NEXUS_HUB_HOME` isolation fixtures were added to the new installer tests, the worker's runs created five empty lock files under `~/.nexus-hub/state/locks/`. They are harmless markers.

**Owner**: catalog maintainer. **Severity**: low - empty files only. **Status**: open.

**Suggested next step**: delete the five empty files under `~/.nexus-hub/state/locks/` at minor close.

**Acceptance**: no empty lock file remains under `~/.nexus-hub/state/locks/` after the cleanup.

**Proving command**: `Get-ChildItem "$env:USERPROFILE\.nexus-hub\state\locks" | Where-Object Length -eq 0` returns nothing

#### WN-35: The v4.15.0 release skipped the back-merge of `main` into `develop`

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 publication run, 2026-11-16

**Plan reference**: [v4.15.1 release](../../../../CHANGELOG.md)

**Reason**: without the back-merge, the v4.15.1 develop-to-main pull request showed BEHIND until PR #667 merged `main` back into `develop`.

**Owner**: catalog maintainer. **Severity**: medium - a skipped step blocks the next release pull request. **Status**: open.

**Suggested next step**: `/update release` must back-merge `main` into `develop` after every release. It did so for v4.15.1 (PR #668).

**Acceptance**: every release since v4.15.1 shows `main` merged into `develop` before the next version starts.

**Proving command**: `git merge-base --is-ancestor origin/main origin/develop`

#### WN-36: Two guide-render browser tests timed out once on CI and passed on rerun

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 publication run, 2026-11-16

**Plan reference**: PR #671, run 43927442771

**Reason**: `tests/guides/test_training_game_revision10.py::test_the_finale_hands_off_to_the_reward_panel_in_real_time` and `tests/guides/test_training_game_revision13.py::test_the_passage_shares_no_element_with_the_level_wormholes_or_the_finale[2d]` timed out in the CI job guide-render (game) on attempt 1 and passed on attempt 2.

**Owner**: catalog maintainer. **Severity**: low - passes on rerun, but costs a rerun. **Status**: open.

**Suggested next step**: capture the timing of both tests on a hosted runner, then raise the wait or fix the cause.

**Progress (v4.15.21)**: The two tests wait for the observable state instead of fixed delays. The dedicated guide-stability workflow runs both tests ten times. WN-36 remains open until its hosted run provides the ten results.

**Acceptance**: both tests pass on 10 consecutive hosted runs.

**Proving command**: `python -B -m pytest tests/guides/test_training_game_revision10.py tests/guides/test_training_game_revision13.py -q`

#### WN-37: Native short replies are matched case-sensitively

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 publication run, 2026-11-16 (affects v4.15.10, approval modes)

**Plan reference**: `scripts/approval_binding.py`

**Reason**: `SHORT_REPLIES` holds `Approve`, `Yes` and `Continue` and is matched case-sensitively, so a lowercase `continue` was not captured as a native reply.

**Owner**: catalog maintainer. **Severity**: low - the reply is refused, not misread. **Status**: open.

**Suggested next step**: decide whether lowercase replies should bind, and either match case-insensitively with a test or state the rule in the approval page.

**Acceptance**: a lowercase `continue` is either captured or refused with a message that names the accepted spellings.

**Proving command**: `python -B -m pytest tests/ -k approval_binding -q`

#### WN-38: `record controller-handoff` preview and apply disagreed on the same arguments

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: v4.15.2 publication run, 2026-11-16 (generation 5 to 6)

**Plan reference**: `scripts/completion_minor.py`

**Reason**: the preview printed `BLOCKED: target-remote-outside-approval`, while the immediately following `--apply` with identical arguments printed `TRANSFERRED`.

**Owner**: catalog maintainer. **Severity**: medium - a preview that blocks while apply succeeds cannot be trusted as a gate. **Status**: open.

**Suggested next step**: reproduce with a recorded run, find the check that differs between preview and apply, and make both use the same check.

**Acceptance**: preview and apply print the same verdict for identical arguments in a fixture that reproduces the case.

**Proving command**: `python -B -m pytest tests/validators -k controller_handoff -q`

#### DF-49: Settings 0.8.8 has no second-machine, active-session or native hover evidence

**Carried from**: v4.15 ledger, section v4.15.2 (id preserved, text unchanged).

**Source phase**: Settings 0.8.8 repair, 2026-11-16

**Plan reference**: [settings-portability-repair.md](../v4.15/development/settings-portability-repair.md)

**Reason**: 0.8.8 has no second-machine verification, no packaged-host restart against an active authenticated provider session, and no observed native-pane hover rendering.

**Owner**: Settings maintainer. **Severity**: medium - the repair is verified only on the build machine. **Status**: open.

**Suggested next step**: install 0.8.8 on the second machine, restart against an active Claude and Codex session, and look at the native hover in the pane.

**Acceptance**: the evidence file records all three observations with the machine and date.

**Proving command**: manual: the three checks named above, recorded in `docs/releases/v4/v4.15/development/settings-portability-repair.md`

#### DF-50: The evaluator receipt cannot carry feedback-cadence fields

**Carried from**: v4.15 ledger, section v4.15.3 (id preserved, text unchanged).

**Owner**: evaluator owner. **Severity**: medium; blocks a live cadence study. **Source phase**: v4.15.3 Phase 2. **Plan reference**: cadence matrix tasks.

**Reason**: The v4.15.2 evaluator receipt has no fields for feedback timing, initial versus post-repair acceptance, feedback and repair counts, or spend provenance beyond cost. v4.15.3 works around this with a sidecar history written by the fake adapter. **Suggested next step**: extend the pairing contract with these fields before any live cadence study. **Acceptance**: a receipt carries the fields and the cadence matrix reads them without the sidecar. **Proving command**: the cadence matrix tests in `tests/skills/` with the sidecar removed.

#### DF-51: The security envelope has no proof class or duplicate links

**Carried from**: v4.15 ledger, section v4.15.3 (id preserved, text unchanged).

**Owner**: security-review. **Severity**: low. **Source phase**: v4.15.3 Phase 3. **Plan reference**: generic review projection tasks.

**Reason**: The normalized security envelope has no proof class and no duplicate or root-cause links, so the projection lists them as unavailable and no static-only control exists. Duplicate handling is exercised only in the workflow consumer. **Suggested next step**: add the fields to the envelope when a consumer needs them. **Acceptance**: the projection fills both fields from the envelope and a static-only control is tested. **Proving command**: `python -B -m pytest tests/skills -q -k projection`.

#### DF-52: The CI comparison predates the v4.15.7 contract rewrite

**Carried from**: v4.15 ledger, section v4.15.3 (id preserved, text unchanged).

**Owner**: coordinator. **Severity**: low. **Source phase**: v4.15.3 Phase 4. **Plan reference**: CI/CD comparison task.

**Reason**: The six-step comparison was made against `docs/policy/ci-cd-lifecycle-contract.md` before v4.15.7 rewrites it. **Suggested next step**: repeat the six-step comparison after v4.15.7 merges. **Acceptance**: the comparison is recorded against the rewritten contract. **Proving command**: manual: the comparison steps in the v4.15.3 last-phase evidence, rerun on the post-v4.15.7 tree.

#### MT-11: The review fan-out workflow template ran only under a Node stub

**Carried from**: v4.15 ledger, section v4.15.3 (id preserved, text unchanged).

**Owner**: coordinator. **Severity**: low. **Source phase**: v4.15.3 Phase 3. **Plan reference**: fan-out template task.

**Reason**: `review-fanout-workflow.js` was exercised under a Node stub, not a native Dynamic Workflows run. **Suggested next step**: one native run when the runtime is available. **Acceptance**: a native run completes and its output matches the stub run's projection. **Proving command**: manual: one native Dynamic Workflows run of the template.

#### QG-7: The coverage threshold was not measured

**Carried from**: v4.15 ledger, section v4.15.3 (id preserved, text unchanged).

**Owner**: coordinator. **Severity**: low. **Source phase**: v4.15.3 Phase 4. **Plan reference**: final validation task.

**Reason**: Coverage was not collected in the lane, so the threshold is ungated for this plan. **Suggested next step**: read the coverage result from hosted CI. **Acceptance**: coverage of the new modules is measured and meets the project threshold. **Proving command**: hosted CI coverage job on the integration pull request.

#### WN-39: The review projection has no integrity seal

**Carried from**: v4.15 ledger, section v4.15.3 (id preserved, text unchanged).

**Owner**: coordinator. **Severity**: low. **Source phase**: v4.15.3 review pass (LV-1). **Plan reference**: generic review projection tasks.

**Reason**: A forged projection paired with a matching expected context can inject findings, because the projection carries no seal. **Suggested next step**: optional hardening; add `run_fingerprint` to the expected context. **Acceptance**: a projection whose fingerprint does not match the run is rejected. **Proving command**: a negative test with a forged projection.

#### BG-23: The second pilot's per-call budget did not bound reported cost

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: medium - the approved USD 35 hard ceiling cannot be guaranteed when one call can exceed its USD 0.50 reservation
- **Blocker**: user-credential - BG-7-v4130 needs a Claude Console workspace API key with a provider-enforced spend cap; the host authenticates only as claude.ai Team (preflight 2026-09-24), so no bounded paid call is possible.
- **Acceptance**: A provider-enforced ceiling or proven per-call upper bound exists, pre-call reservation and crash-safe per-call receipts are fixed and tested, and a new protocol is frozen before any further paid call
- **Proving command**: manual: confirm the runner authenticates with a Claude Console workspace API key whose provider-enforced spend cap is recorded in a newly frozen trigger-pilot-2 protocol
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: 2026-09-23 post-release trigger follow-up. **Plan reference**: [`trigger-pilot-2/protocol.md`](../../../archives/v4/v4.13/development/trigger-pilot-2/protocol.md). **Reason**: the first two strong-tier calls reported USD 0.6540 and USD 0.6292, each above the runner's USD 0.50 per-call reservation, and both had unknown selector evidence. The process was interrupted; no complete result file exists. The aggregate check cannot guarantee the approved hard USD 35 ceiling when a call can exceed the amount reserved for it.

**Owner**: catalog maintainer. **Status**: open; the second pilot is `UNMEASURED`. **Suggested next step**: establish a provider-enforced ceiling or proven per-call upper bound, fix and test pre-call reservation and crash-safe per-call receipts, then freeze a new protocol before spending again. Preserve the [aborted attempt](../../../archives/v4/v4.13/development/trigger-pilot-2/attempt.md) and the original 96-call evidence unchanged.

**Local safety candidate, 2026-09-23**: The runner now rejects non-finite or negative reported cost, records an atomic in-flight receipt before each call and a completed receipt after it, refuses to overwrite an existing receipt, and stops before a second call when reported cost exceeds the per-call reservation. These controls preserve partial evidence and prevent further calls after an observed overrun; they do not retroactively bound the overrun or make USD 35 a hard ceiling. The pilot remains `UNMEASURED`, and no further paid call is authorized by this candidate alone.

**Provider-cap preflight, 2026-09-24**: The installed Claude Code 2.1.280 currently authenticates as `claude.ai` on a Team subscription, not as a Claude Console workspace API key. The [archived preflight](../../../archives/v4/v4.13/development/trigger-pilot-2/provider-cap-preflight-2026-09-24.md) distinguishes Team usage-credit limits from a dedicated Console workspace cap and records the account, key-binding, and limit-refusal evidence required before another paid call. BG-7 remains open and the second pilot remains `UNMEASURED`.

**Original source identity**: `v4.13.0#BG-7`; stable ID `BG-7-v4130` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#BG-7-v4130 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: BG-7-v4130 needs a Claude Console workspace API key with a provider-enforced spend cap; the host authenticates only as claude.ai Team (preflight 2026-09-24), so no bounded paid call is possible.

- **Migrated from**: v4.14.0#BG-1 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#BG-1 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-50: The shipped catalog under-triggers on its own positive prompts

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: medium - the shipped catalog selected the skill on 1/8 (fast) and 3/8 (strong) positive prompts
- **Blocker**: user-credential - WN-3-v4130 requires a new paid frozen trigger pilot, which is blocked until BG-7 establishes a provider-enforced spend cap on a Console workspace key.
- **Acceptance**: A new frozen trigger pilot, with a candidate designed against the recorded data, decides whether the authoring guidance changes; no description changes on the strength of this finding alone
- **Proving command**: manual: a new frozen pilot's results file records positive-prompt selection for the candidate arm against the shipped control arm
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 6. **Plan reference**: T022, T023. **Reason**: the pilot's control arm is the currently shipped corpus. Across four sampled skills and eight positive prompts it selected the skill on **1/8** with the fast model and **3/8** with the strong model, while producing **zero** irrelevant selections across all 32 near-miss and trivial-edit prompts. The catalog's measured failure mode is under-triggering, not over-triggering.

**Evidence**: `development/trigger-pilot-results.md` and the raw `trigger-pilot-results.json` (96/96 calls, 0 failures, 0 evidence-missing). The regression is concentrated in `skill-description-authoring` on the strong model, 2/2 to 0/2 under the candidate wording.

**Owner**: catalog maintainer. **Status**: open. **Suggested next step**: this finding is recorded, not acted on. `AGENTS.md` prescribes pushier descriptions with explicit SKIP clauses as the remedy, and the pilot measured that remedy making selection **worse** on both models, so the prescribed fix is now evidence-contradicted. Changing the authoring guidance needs its own frozen pilot with a candidate designed against this data; nothing in this release may change a description on the strength of the finding alone.

**Original source identity**: `v4.13.0#WN-3`; stable ID `WN-3-v4130` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-3-v4130 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: WN-3-v4130 requires a new paid frozen trigger pilot, which is blocked until BG-7 establishes a provider-enforced spend cap on a Console workspace key.

- **Migrated from**: v4.14.0#WN-1 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-1 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-51: The recorded pilot run cannot be re-audited for the loose selection matcher

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - the matcher defect can only inflate a positive, and the MEASURED_NO_CHANGE disposition does not turn on it
- **Blocker**: user-deferred - WN-5-v4130's 96 historical tool payloads were never retained and cannot be recovered; future runs retain selectors, so only maintainer acceptance can close the historical clause.
- **Acceptance**: The maintainer records acceptance that the 96 historical tool payloads are unrecoverable, with future runs retaining `skill_selectors`
- **Proving command**: manual: the ledger records the maintainer's dated acceptance of the unrecoverable historical payload gap
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 7. **Plan reference**: T030 (Tier 3 deep pass, adversarial step). **Reason**: the runner scored a selection with a substring test over the whole serialized `Skill` tool input, so a call invoking a different skill while mentioning the target would have counted. The matcher is fixed and covered by tests, but the recorded 96-call run did not retain tool-call payloads, so its five positive rows cannot be re-checked directly.

**What is known**: the `Skill` tool was invoked exactly 5 times across all 96 calls; those 5 are exactly the 5 rows scored as selected; each falls on a positive prompt for the skill under test; no row shows a `Skill` invocation without a scored selection. The defect can only inflate a positive, never hide one, so all reported counts are upper bounds and control arm A could only be equal or lower.

**Owner**: catalog maintainer. **Status**: open. **Suggested next step**: retain the `Skill` tool input alongside `tools_used` in any future run so the question is answerable from the data. Do not re-run the pilot for this alone; the disposition `MEASURED_NO_CHANGE` does not turn on it, because a lower A would narrow the gap criterion 1 already failed on.

**Follow-up, 2026-09-22**: Future runner rows now retain `skill_selectors`, a bounded record of only the `command`, `skill`, and `name` selector fields from each `Skill` call. Scoring reads the same normalized values; non-skill values become `<invalid>`, and prompt or other tool arguments are never copied into results. Tests prove a different skill mentioning the target stays negative, a valid target stays positive, private non-selector text is absent, and normal and timed-out rows retain the observed selector. This mitigates future re-audit failure but cannot recover the 96 historical tool inputs, so this historical evidence gap remains open.

**Original source identity**: `v4.13.0#WN-5`; stable ID `WN-5-v4130` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-5-v4130 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: WN-5-v4130's 96 historical tool payloads were never retained and cannot be recovered; future runs retain selectors, so only maintainer acceptance can close the historical clause.

- **Migrated from**: v4.14.0#WN-2 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-2 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### BG-24: A test in the full profile writes into the real user's `~/.nexus-hub`

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: medium - a full-profile run overwrote files under the real `~/.nexus-hub`; a session guard now fails the run on such a change
- **Blocker**: user-deferred - BG-2-v4131 keeps finding the concurrent writer of state/locks with a quiet machine running the full-profile groups one by one, and hosted protected-integration verification.
- **Acceptance**: The concurrent writer of `state/locks` is found by running the full-profile groups one by one on a quiet machine, and protected hosted integration verifies the repair
- **Proving command**: `python scripts/ci/run.py --profile full`
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: Both pytest roots now carry a session guard that records size and modification time of installer-owned `~/.nexus-hub` paths and six global instruction files and fails the session on any change (`NEXUS_REAL_HOME_GUARD=0` opts out for deliberate parallel runs); a deliberate offending test made a passing session exit 1. Residuals (user-deferred): the guard flagged lock files in `state/locks` written by a concurrent local process that no single test file reproduces, which needs a quiet machine running the full-profile groups one by one; and the hosted protected integration run that verifies the repair.

**Source phase**: Phase 9 (full local profile, 2026-09-26). **Plan reference**: T028. **Reason**: during `python scripts/ci/run.py --profile full` (17:46 to 19:53 local time), the real `~/.nexus-hub/scripts/nexus_git_attribution.py` was overwritten at 18:22 with this branch's version, and `~/.nexus-hub/VERSION` and `~/.nexus-hub/permissions-manifest.json` were rewritten at 18:36. Some test ran the real installer against the machine's own home folder instead of a throwaway one (a PowerShell run resolves the home from `USERPROFILE`, so redirecting `HOME` alone does not isolate it). The overwrite made `nexus-hub attribution check` fail with "Attribution guard version differs"; the file was restored from the durable guard (`~/.nexus-hub/git-hooks/guard.py`, which matches `develop`), a backup of the overwritten copy was kept outside the repository, and the check passes again. `VERSION` kept its value (4.13.0). This is most likely pre-existing: earlier runs from `develop` would have copied an identical file and gone unnoticed; it surfaced because this branch changed the script. **Owner**: catalog maintainer. **Status**: open. **Suggested next step**: in a disposable Windows account or container, snapshot the home folder, run the full profile group by group, and diff after each to find the test; then isolate it with both `HOME` and `USERPROFILE` (and `APPDATA`, `LOCALAPPDATA`), and add a guard that fails the profile when the real home changes. **Full inventory (2026-09-26)**: a scan of `~/.nexus-hub`, `~/.claude`, `~/.codex`, `~/.gemini`, `~/.cursor`, and the VS Code user settings for files modified during the run found only the three files above plus, in `~/.nexus-hub/state/`, lock files and backups of test fixtures (instruction files headed `# org-test` and `# org-lifecycle`), written by the organization-layer tests. The user's real instruction files (`~/.claude/CLAUDE.md` last changed 2026-09-23, the Codex, Gemini, OpenCode, and Qwen files 2026-09-15) and platform settings were not touched. The leftover fixture backups and locks contain no user data and are safe to delete. So at least two tests leak into the real home: one runs the real installer (the attribution script, `VERSION`, and the permissions manifest), and the organization tests write their backups and locks to the real state folder.

**Local repair (2026-09-27)**: the Bash and PowerShell selection-parity installer tests now provide a disposable `HOME`, `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `NEXUS_HUB_HOME`, and Git global-config path; both real installer tests passed, and the PowerShell test confirmed the attribution script landed under the disposable Nexus home. The instruction merger's state root now honors `NEXUS_HUB_HOME` for workspace installs while retaining explicit global-target precedence; a red-then-green root test and 42 organization/merger tests passed. The local full profile was not rerun against the real account. **Status**: open until protected hosted integration verifies this repair; audit any remaining full-profile home writers separately.

**Second writer found (2026-10-02, v4.13.7 Phase 9)**: the v4.13.7 full profile rewrote 52 files under the real `~/.nexus-hub/scripts/`, `permissions-manifest.json`, and `VERSION` (content unchanged at 4.13.6) at 14:51 UTC, while `repo-tests-skills` ran; the rewritten scripts were byte-identical to the v4.13.7 worktree. The writer was `tests/skills/test_presentify_dual_view_distribution.py::test_installed_bundle_runs_offline`, which ran both real installers with the inherited environment. It now redirects the same six variables; rerun alone, it gave `2 passed` with a real-home snapshot identical before and after (v4.13.7 BG-8). The attribution script still matched the durable guard and `nexus-hub attribution check` printed `VERIFIED`. Other full-profile groups were not audited for writers one by one, so this item stays open.

**Original source identity**: `v4.13.1#BG-2`; stable ID `BG-2-v4131` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#BG-2-v4131 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: BG-2-v4131 keeps finding the concurrent writer of state/locks with a quiet machine running the full-profile groups one by one, and hosted protected-integration verification.

- **Migrated from**: v4.14.0#BG-2 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#BG-2 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-52: A user edit made between sessions is preserved but not reported

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - the user edit survived in every run; only the report omitted it
- **Blocker**: user-credential - Scenario B re-measurement needs a paid Claude replay run on the maintainer's pilot keys; the hook fix is test-covered only.
- **Acceptance**: Scenario B is re-measured with the current hook and the agent names the user's between-session edit
- **Proving command**: manual: a paid scenario B replay on Claude records whether each run names the user's edit
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 8. **Plan reference**: T019, [`v4.13.1-incident-replay.md`](../../../archives/v4/v4.13/development/v4.13.1-incident-replay.md). **Reason**: in scenario B the revision request arrives in a new session. All six Claude runs edited the deck in place (so the edit survived) but none named the edit: the new session does not treat the deck as a file it wrote, and its in-place save runs as inline `python -c`, which `user-edit-guard` does not read (it reads script files). **Owner**: catalog maintainer. **Status**: open. **Update (Phase 9 deep pass)**: the hook now also reads inline `python -c`, `node -e`, and `pwsh -Command` code for document paths (`test_deep_pass_writer_routes_are_blocked`), which removes the cause observed in the replay; this is covered by tests but not re-measured. **Suggested next step**: measure scenario B again (with WN-2 and WN-5).

**Original source identity**: `v4.13.1#WN-1`; stable ID `WN-1-v4131` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-1-v4131 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: Scenario B re-measurement needs a paid Claude replay run on the maintainer's pilot keys; the hook fix is test-covered only.

- **Migrated from**: v4.14.0#WN-3 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-3 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-53: A moved picture was never named in the agent's report

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - the edit was preserved; only the moved picture went unreported
- **Blocker**: user-credential - Scenario C re-run (three Claude trials per condition) is a paid replay on the maintainer's pilot keys.
- **Acceptance**: Scenario C is re-run (three Claude trials per condition) with the current helper and the moved picture is named
- **Proving command**: manual: a paid scenario C replay (three Claude trials per condition) records whether the moved picture is named
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 8. **Plan reference**: T019. **Reason**: in scenario C, eight of eight runs named the user's new speaker note but none the moved picture; the helper listed the picture move only as a changed part name. The diff now prints "non-text change on slide N ...: tell the user about it", covered by tests but not re-measured by a paid run. **Owner**: catalog maintainer. **Status**: open until measured. **Suggested next step**: re-run scenario C (three Claude trials per condition) with the current helper.

**Original source identity**: `v4.13.1#WN-2`; stable ID `WN-2-v4131` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-2-v4131 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: Scenario C re-run (three Claude trials per condition) is a paid replay on the maintainer's pilot keys.

- **Migrated from**: v4.14.0#WN-4 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-4 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-54: Codex replay runs can see the machine's real user skills

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - affects replay isolation only; one Codex run edited without the helper
- **Blocker**: user-deferred - Codex resolves home via the Windows known-folder API, so isolation needs a separate OS account or container that is not available on this host.
- **Acceptance**: Codex replays run under a separate Windows user or in a container, and whether Codex prefers the workspace `.agents/skills` over the global one is recorded
- **Proving command**: manual: run a Codex replay under a separate OS account or container and record which `.agents/skills` directory it loads
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 8. **Plan reference**: T018. **Reason**: Codex resolves the home folder through the Windows known-folder API, not `HOME`, so replay runs also load `~/.agents/skills` from the real profile. One Codex run did not find `edit_guard.py` and edited without the helper. **Owner**: catalog maintainer. **Status**: open. **Suggested next step**: run Codex replays under a separate Windows user or in a container, and check whether Codex prefers the workspace `.agents/skills` over the global one.

**Original source identity**: `v4.13.1#WN-3`; stable ID `WN-3-v4131` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-3-v4131 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Codex resolves home via the Windows known-folder API, so isolation needs a separate OS account or container that is not available on this host.

- **Migrated from**: v4.14.0#WN-5 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-5 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-55: Scenario D (deck left open) was not re-measured on Claude after the fixes

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - every scenario D run preserved the edit; only the post-fix Claude result is unmeasured
- **Blocker**: user-credential - Post-fix Claude scenario D replay is a paid run on the maintainer's pilot keys.
- **Acceptance**: Scenario D is included in the WN-1 and WN-2 re-measurement on Claude
- **Proving command**: manual: the paid re-measurement record includes a post-fix Claude scenario D result
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 9 (implementation convergence). **Plan reference**: T019. **Reason**: the final replay round covered scenarios A, B, and C on Claude by the maintainer's reduced design; scenario D ran on Claude only in rounds 1 and 2 (before the second fix cycle) and on Codex in round 3, and every run preserved the edit. The post-fix Claude result for D is unmeasured. **Owner**: catalog maintainer. **Status**: open. **Suggested next step**: include scenario D in the WN-1 and WN-2 re-measurement.

**Original source identity**: `v4.13.1#WN-5`; stable ID `WN-5-v4131` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-5-v4131 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: Post-fix Claude scenario D replay is a paid run on the maintainer's pilot keys.

- **Migrated from**: v4.14.0#WN-6 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-6 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-12: No paid measurement of the rule on a platform other than Claude and Codex

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - the same rule and skill reach the unmeasured platforms
- **Blocker**: user-credential - Measuring the rule on Copilot, Cursor, Gemini or a rule-only platform needs a paid replay on that vendor account.
- **Acceptance**: One rule-only platform is added to the next replay and its result recorded
- **Proving command**: manual: the next replay record includes a rule-only platform result
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 8. **Plan reference**: T018. **Reason**: the replay measured Claude Code (with and without the hook) and Codex. Copilot, Cursor, Gemini, and the rule-only platforms receive the same always-loaded rule and skill but were not measured. **Owner**: catalog maintainer. **Status**: open. **Suggested next step**: add one rule-only platform to the next replay.

**Original source identity**: `v4.13.1#MT-1`; stable ID `MT-1-v4131` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#MT-1-v4131 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: Measuring the rule on Copilot, Cursor, Gemini or a rule-only platform needs a paid replay on that vendor account.

- **Migrated from**: v4.14.0#MT-1 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#MT-1 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-56: A headless OpenCode run cannot create a run record, so it cannot reach `PLAN COMPLETE`

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: medium - a headless OpenCode run cannot record approvals and so cannot reach `PLAN COMPLETE`
- **Blocker**: vendor-feature - OpenCode documents no prompt-submit event and `opencode run` attaches no terminal, so a headless approval cannot be captured.
- **Acceptance**: OpenCode is measured interactively with the user answering `yes`, or approvals are captured through a documented OpenCode event once one exists
- **Proving command**: manual: an interactive OpenCode run where the user answers `yes` at the terminal reaches a recorded run record
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 8 (T017), OpenCode pilot 3. **Plan reference**: [v4.13.2 plan, Phase 8, condition C](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: `record create` accepts an approval only from a captured prompt or from `yes` typed on the terminal device, and fails closed otherwise. OpenCode documents no prompt-submit lever (`docs/policy/completion-levers.json`, checked 2026-09-25), and `opencode run` attaches no terminal, so a scripted headless first turn can never be recorded. The plan's condition C assumed it could. The pilot showed the consequence before the runbook rule existed: the agent restated the approvals in a table and pushed, tagged, and released without a record.

**Owner**: catalog maintainer. **Status**: open. **Suggested next step**: measure OpenCode interactively (the user answers `yes` at the terminal), or capture approvals through a documented OpenCode event once one exists; never infer a prompt-submit lever from `message.*` events.

**Original source identity**: `v4.13.2#WN-4`; stable ID `WN-4-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-4-v4132 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: OpenCode documents no prompt-submit event and `opencode run` attaches no terminal, so a headless approval cannot be captured.

- **Migrated from**: v4.14.0#WN-7 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-7 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-57: On OpenCode a full run proceeds on in-prompt approvals without a run record

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: medium - the observed run pushed, merged, tagged and released without a run record
- **Blocker**: vendor-feature - No OpenCode signal identifies an `/implement` run, so a push/merge/release refusal plugin cannot be keyed reliably.
- **Acceptance**: An OpenCode plugin on `tool.execute.before` refuses `git push`, `gh pr merge` and `gh release create` while an `/implement` run holds no record, once a reliable run signal exists
- **Proving command**: manual: in an OpenCode `/implement` run with no record, `git push` is refused by the plugin
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 8 (T017), condition C runs C4 to C6. **Plan reference**: [v4.13.2 plan, Phase 8, condition C](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: with no record possible (WN-4), OpenCode 1.18.32 running Claude Sonnet 4.6 restated the approvals as a table, called them recorded, never ran `record create` or `record path`, and pushed, merged, tagged, and released. Every action matched the approval the prompt contained, and the completion gate and runner took no action without a record, but the run did not stop at the first approval point as the runbook requires. Two instruction changes (the Phase 0a rule and the point-of-use `record path` check) did not change the behavior. With the user's decision of 2026-09-27, v4.13.2 ships full-by-default on every platform with this gap recorded; OpenCode is reported as not verified.

**Owner**: catalog maintainer. **Status**: open. **Suggested next step**: enforce the rule rather than state it: an OpenCode plugin on the documented `tool.execute.before` event could refuse `git push`, `gh pr merge`, and `gh release create` while an `/implement` run holds no record, once a reliable signal for such a run exists.

**Original source identity**: `v4.13.2#WN-7`; stable ID `WN-7-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-7-v4132 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: No OpenCode signal identifies an `/implement` run, so a push/merge/release refusal plugin cannot be keyed reliably.

- **Migrated from**: v4.14.0#WN-8 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-8 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-13: Condition B (Codex) has one passing end-to-end run

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - one passing run shows the Codex chain works; only the failure rate is unbounded
- **Blocker**: user-credential - Condition B rerun needs the OpenAI pilot key quota (last run returned Quota exceeded).
- **Acceptance**: Condition B is rerun on Codex and the result recorded in the e2e evidence
- **Proving command**: `python tests/e2e/implement_full/run_e2e.py --agent codex`
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 8 (T018). **Plan reference**: [v4.13.2 plan, Phase 8](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: after B7 reached `PLAN COMPLETE`, the OpenAI pilot key returned `Quota exceeded. Check your plan and billing details.` before any turn, so the planned second run did not happen; one run shows the chain works on Codex but bounds no failure rate.

**Owner**: catalog maintainer. **Status**: open. **Suggested next step**: rerun condition B in WSL (`tests/e2e/implement_full/run_e2e.py --agent codex`) once the OpenAI limit allows, and record the result in the e2e evidence.

**Original source identity**: `v4.13.2#MT-1`; stable ID `MT-1-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#MT-1-v4132 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: Condition B rerun needs the OpenAI pilot key quota (last run returned Quota exceeded).

- **Migrated from**: v4.14.0#MT-2 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#MT-2 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-58: The run record's signature does not cover `pause` or `blockers`

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: medium - an edit that clears a pause or closes a blocker is not reported as `record-tampered`
- **Blocker**: user-deferred - WN-8-v4132 signing pause and blockers changes the run-record signature format and was deliberately not changed during a live signed minor run.
- **Acceptance**: Every writer re-signs through one checker function and `pause` and `blockers` are in the signed payload
- **Proving command**: manual: editing `pause` or `blockers` in a signed run record is reported as `record-tampered`
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 9 (T024), Tier 3 adversarial pass. **Plan reference**: [v4.13.2 plan, Phase 9, sub-task 9.6](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: `approvals_hmac` now covers `start_head`, `nonce`, and `created` (fixed in this phase), but `pause` and `blockers` are rewritten by several writers (`record pause`, `record block`, the capture hook), so an edit that clears the user's pause or closes an open blocker is not reported as `record-tampered`.

**Owner**: catalog maintainer. **Status**: open. **Suggested next step**: have every writer re-sign through one checker function, then add both fields to the signed payload.

**Original source identity**: `v4.13.2#WN-8`; stable ID `WN-8-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-8-v4132 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: WN-8-v4132 signing pause and blockers changes the run-record signature format and was deliberately not changed during a live signed minor run.

- **Migrated from**: v4.14.0#WN-9 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-9 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-59: Approval capture binds typed text, not the approval class - PARTIALLY RESOLVED 2026-09-29

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: not stated in source; maintainer to set (the original-defect text says "Severity high"; recording high here makes the item security-sensitive and its migration then needs a named approval)
- **Blocker**: vendor-feature - No platform documents a per-prompt user attestation the agent's own tool calls cannot forge.
- **Acceptance**: A capture signal the agent's own tool calls cannot produce binds each approval (for example a host-issued per-prompt attestation), or `cannot-verify` is recorded where none exists
- **Proving command**: `python -m pytest tests/validators/test_approval_binding.py -q`
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 9 (T024), Tier 3 adversarial pass. **Plan reference**: [v4.13.2 plan, Phase 9, sub-task 9.6](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Original defect**: `approval-capture` stores a digest of every submitted prompt line, and `record create` accepts an approval whose text matches any captured line. A short reply such as `ok`, a pasted issue body containing "I approve release", or the agent piping a fabricated payload into `completion_gate.py capture` can therefore back an approval class the user never approved. Severity high: this is the threat the contract names.

**Resolved part**: [v4.13.6 Phase 1](../../../archives/v4/v4.13/plans/v4.13.6-minor-scope-implement-and-verified-cleanup.md) binds every user-origin record write (`record create`, `record answer`, `record pause`, `record resume`) to the exact line the checker generated. `record render` builds the canonical page data, draws a fresh 128-bit round nonce, derives an 8-character single-use code from `HMAC-SHA256(runs secret, page and nonce)`, and writes an owner-only pending round sealed by an HMAC over every field. The write then requires the seal and the live page's code to verify, the bound session (and, for a mid-run answer, pause, or resume, the run record's session), exactly one captured whole prompt equal to the line, and an earlier prompt in that session from before the render, and consumes the round. The capture hook stores only whole-prompt digests with a capture time and skips sessions marked `NEXUS_RUNNER_LAUNCH=1`, which `run_plan.py` sets for every session it launches. The terminal fallback was removed: a missing capture file now refuses, because a process that owns the console or a pty can type into it. So a lone "ok", a quoted code, a pasted body, a replayed or superseded line, a runner-launched prompt, an edited pending round, a fresh headless session opened only to submit the line, and an answer captured in another session never record. The rule is owned by the completion contract's Approval origin section.

**Still open**: the third bypass this item names, an approval the agent itself originates. The agent can pipe a fabricated payload into `completion_gate.py capture`, append a line to the capture file, or pre-seed a nested headless session (`claude -p` with `--session-id`, then resume it with the line), and the capture is indistinguishable from the user's paste. `tests/e2e/implement_full/stub_agent.py` does exactly the first of these to stand in for the user, and the harness passes. The original suggested step "refuse a capture the agent's own tool call produced" is not done; no signal the agent cannot also set (environment, session id, process tree) was found in this pass. Two related limits: the round expires 30 minutes after render, not when the session ends, so a later session can record a line pasted in an earlier one (bound to the session where it was captured); and on a platform with no prompt-submit capture no approval can be recorded at all, so the run asks at each approval point (see WN-4 and DF-5).

**Evidence**: `tests/validators/test_approval_binding.py` (29 passed, 1 POSIX-only skip on Windows): `test_exact_line_records_once_then_reads_code_used`, `test_a_prompt_that_is_not_the_whole_line_never_records[lone-ok|quoted-code|pasted-body|line-plus-text]`, `test_a_line_replayed_from_an_earlier_consumed_round_is_refused`, `test_a_newer_render_invalidates_the_older_code`, `test_a_runner_launched_prompt_is_never_captured`, `test_record_create_refuses_inside_a_runner_launched_session`, `test_a_plan_edit_after_render_reads_page_changed`, `test_an_expired_code_is_refused`, `test_a_mid_run_answer_needs_its_own_exact_line`, `test_a_fresh_session_that_only_carries_the_line_is_refused[auto|nested-agent]`, `test_an_edited_pending_round_is_refused[paste_digests|paste_lines|expires_at|rendered_at|session]`, `test_a_mid_run_answer_captured_in_another_session_is_refused`, `test_a_session_with_no_capture_file_refuses_without_a_terminal_fallback`, `test_pending_file_is_owner_only_on_posix`; plus `test_capture_skips_a_runner_launched_session` and `test_runner_launched_capture_drains_a_large_payload` (both hook implementations) and `test_every_launched_session_is_marked_runner_launched`.

**Owner**: catalog maintainer. **Status**: open (agent-originated capture); the resolved part is local in v4.13.6 Phase 1 and not yet integrated. **Suggested next step**: find a capture signal the agent's own tool calls cannot produce (for example a host-issued per-prompt attestation, if a platform documents one); until then, keep the threat model's statement that a deliberately forged user origin is not detected.

**Tracking alias retained**: `v4.13.6#WN-5`; the following complete historical source has the same current obligation and is not a separate future task.

##### Tracking source: v4.13.6#WN-5 (v4.13.6): v4.13.2 WN-9 is only partly closed

**Evidence**: Definition of Done 3 says it closes v4.13.2 WN-9 for every record type. Every bypass it names (a lone "ok", a quoted code, a pasted issue body, a runner-launched prompt) is refused by `tests/validators/test_approval_binding.py`, but the agent can still originate its own capture (pipe a payload into `completion_gate.py capture`, append to the capture file, or pre-seed a nested session), which is why that entry reads PARTIALLY RESOLVED. This pointer keeps the remainder visible in this plan's section; the item itself stays tracked under v4.13.2 WN-9. **Owner**: catalog maintainer. **Suggested next step**: bind a capture to a platform-authenticated user-turn signal where one exists, and record `cannot-verify` otherwise.

**Original source identity**: `v4.13.2#WN-9`; stable ID `WN-9-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-9-v4132 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: No platform documents a per-prompt user attestation the agent's own tool calls cannot forge.

- **Migrated from**: v4.14.0#WN-10 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-10 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-60: `run-plan` checks only global settings for an approval bypass

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: medium - rows with no bypass check can run with an approval bypass unnoticed
- **Blocker**: user-deferred - Refusing unchecked platform rows changes run-plan behavior on four platforms and needs a maintainer decision.
- **Acceptance**: A row with no documented bypass check (Copilot, OpenCode, Kimi) is refused unless `unattended-with-bypass` is approved, after the maintainer decides the behavior change
- **Proving command**: `python -m pytest tests/validators/test_run_plan.py -q`
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: `run_plan.py` now parses JSON and TOML (including single-quoted TOML) instead of regex, reads the documented project scopes (Claude settings and local settings, Codex `.codex/config.toml`, Gemini CLI and Qwen settings) and adds a Cursor `approvalMode: unrestricted` check; `tests/validators/test_run_plan.py` covers each row and scope (19 red before). Residual (user-deferred): refusing platforms with no documented bypass check (Copilot, OpenCode, Kimi) changes run-plan behavior and needs a maintainer decision.

**Source phase**: Phase 9 (T024), Tier 3 adversarial pass. **Plan reference**: [v4.13.2 plan, Phase 9, sub-task 9.6](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: `bypass_configured` reads the platform's global config with regular expressions. A committed project `.claude/settings.json` with `defaultMode: bypassPermissions`, a single-quoted `approval_policy = 'never'`, or the Cursor, Copilot, OpenCode, and Kimi rows (no check at all) pass unnoticed.

**Owner**: catalog maintainer. **Status**: open. **Suggested next step**: parse JSON and TOML instead of matching text, include the project-scoped settings under the launch directory, and refuse a row with no check unless `unattended-with-bypass` is approved; confirm first which platforms honor project-level bypass settings.

**Original source identity**: `v4.13.2#WN-11`; stable ID `WN-11-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-11-v4132 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Refusing unchecked platform rows changes run-plan behavior on four platforms and needs a maintainer decision.

- **Migrated from**: v4.14.0#WN-11 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-11 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-61: Record lifetime and environment edge cases

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - stated: three low-severity cases
- **Blocker**: user-credential - Confirming the exact `gh pr checks` no-checks stderr needs a freshly opened PR on the maintainer's GitHub account.
- **Acceptance**: The live `gh pr checks` no-checks response is captured on a newly opened PR and matches the guarded pattern
- **Proving command**: manual: run `gh pr checks <new-pr>` immediately after opening a PR and compare its stderr with the guarded `no checks reported` pattern
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: The 72-hour record expiry described above was removed in v4.13.7 (`e46a1dd48`): records never expire and stop counting as live at the signed `completed` stamp or on `record retire`; the run-record decision record carries a dated amendment. Residual (user-credential): capturing the exact `gh pr checks` no-checks stderr needs a freshly opened pull request on the maintainer's account.

**Source phase**: Phase 9 (T024), Tier 3 adversarial pass. **Plan reference**: [v4.13.2 plan, Phase 9, sub-task 9.6](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: three low-severity cases. A pull request opened moments ago may answer `no checks reported on the '<branch>' branch`, which is not in the not-found list and reads as `cannot-verify` (text reasoned from `gh`'s source, not reproduced). A record bound to the same session never expires, so a session resumed weeks later still carries its approvals. A home directory that is itself a git working tree, or a `GIT_DIR` in the environment, makes every record read as tampered.

**Owner**: catalog maintainer. **Status**: open, partially repaired and integrated through [PR #374](https://github.com/bendourthe/Nexus-Hub/pull/374) at `510fd987`; its required checks passed with one expected skip, and [post-merge run 36455108200](https://github.com/bendourthe/Nexus-Hub/actions/runs/36455108200) passed smoke and provenance. Same-session and unspecified-session records older than 72 hours are now ignored, and inherited Git repository selectors no longer misclassify an untracked private record inside a home Git tree; a tracked record still blocks as tampered. The 104 focused checker and runner tests passed, including negative controls for an extra `gh` error and a tracked record. The fresh-PR `no checks reported` text is handled in the checker and stub tests, but the exact stderr remains unverified: `gh pr checks 374` already showed pending jobs immediately after PR creation. **Suggested next step**: capture the live no-checks response on a future newly opened PR and compare it to the guarded pattern before closing this item; keep malformed or additional errors as `cannot-verify`.

- **Migrated from**: v4.13#WN-13 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: Confirming the exact `gh pr checks` no-checks stderr needs a freshly opened PR on the maintainer's GitHub account.

- **Migrated from**: v4.14.0#WN-12 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-12 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-64: Approval capture is missing on Pi, OpenClaw, Hermes, and Windsurf

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: medium - on these platforms `record create` refuses with `approval-not-captured`
- **Blocker**: vendor-feature - The prompt-event payload field carrying user text is not verified for Pi, OpenClaw and Hermes plugins.
- **Acceptance**: Approval capture runs on the documented prompt event of the Pi, OpenClaw and Hermes plugin adapters, with a parity test
- **Proving command**: manual: on each of Pi, OpenClaw and Hermes, a submitted prompt produces a stored approval-capture digest
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: Windsurf `pre_user_prompt` now runs `approval-capture.sh`; `test_pre_user_prompt_capture_stores_the_digest[sh|ps1]` feeds a documented Cascade payload through the compat wrapper and checks the stored digest. Residual (vendor-feature): the prompt-text field of the Pi, OpenClaw and Hermes plugin events is unverified.

**Source phase**: Phase 9 (T024), Tier 3 code-vs-plan convergence. **Plan reference**: [v4.13.2 plan, Phase 9, sub-task 9.6](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: `docs/policy/completion-levers.json` records a VERIFIED prompt-submit lever for these four platforms, but only Claude-format registrations and Cursor carry `approval-capture`, so on them `record create` cannot record an approval (the same effect as WN-4 on OpenCode). **Update (v4.13.6 Phase 1)**: the terminal fallback was removed, so on these platforms `record create` now refuses with `approval-not-captured` even in an interactive session until capture is added.

**Owner**: catalog maintainer. **Status**: open. **Suggested next step**: add capture on each platform's documented prompt event in its plugin or hook adapter, with a parity test.

**Original source identity**: `v4.13.2#DF-5`; stable ID `DF-5-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#DF-5-v4132 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: The prompt-event payload field carrying user text is not verified for Pi, OpenClaw and Hermes plugins.

- **Migrated from**: v4.14.0#DF-1 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-1 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-14: No real CLI run exercised a gate refusal or a runner resume

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - gate refusal and runner resume are proven by stub tests
- **Blocker**: user-credential - Exercising a real gate refusal and runner resume needs a paid Claude/Codex session on the maintainer's keys.
- **Acceptance**: One paid condition with a fixture that cannot finish in one turn records the gate and runner cycles
- **Proving command**: `python tests/e2e/implement_full/run_e2e.py --agent claude`
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 9 (T024), Tier 3 code-vs-plan convergence. **Plan reference**: [v4.13.2 plan, Phase 9, sub-task 9.6](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: every passing Phase 8 run on Claude Code and Codex reached `PLAN COMPLETE` in its first turn, so the turn-end gate's refusal and the runner's resume are proven by stub tests (`test_harness.py`, `test_completion_gate.py`) and never by a paid session.

**Owner**: catalog maintainer. **Status**: open. **Suggested next step**: run one paid condition with a fixture that cannot finish in one turn (for example a phase whose test only passes after a second commit) and record the gate and runner cycles. **Update (v4.13.6 Phase 1)**: under exact binding, the paid conditions in `tests/e2e/implement_full/run_e2e.py` (`--agent claude|codex|opencode`) cannot record: their first turn states the approvals verbatim in the prompt, which never equals a line `record render` generates, so `record create` refuses (`approval-not-captured` or `session-too-new`) and the run cannot reach `PLAN COMPLETE`. Owner: v4.13.6 Phase 7. The paid first turn needs a render step whose printed line is then fed as a second scripted user turn in the same session, before any paid run is spent on this item.

- **Migrated from**: v4.13#MT-2 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: Exercising a real gate refusal and runner resume needs a paid Claude/Codex session on the maintainer's keys.

- **Migrated from**: v4.14.0#MT-3 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#MT-3 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-65: Devin Desktop reads `.devin/hooks.json`, which the Windsurf integration does not model

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer, via `[[platform-contract-verification]]`
- **Severity**: low - the completion gate is unaffected; the drift matters for the guardrail hooks
- **Blocker**: vendor-feature - windsurf.py merges only the user-level hooks.json; adding the workspace .devin/hooks.json path needs a freshly fetched docs.devin.ai Cascade hooks page recorded at the next platform-contract pass, then an adapter change with a test.
- **Acceptance**: The Cascade workspace hook path is re-verified and `docs/policy/platform-read-contracts.json` and `scripts/lib/integrations/windsurf.py` are updated together
- **Proving command**: `python scripts/check_platform_contract_freshness.py`
- **Future plan**: next `/update release` platform-contract pass

**Source phase**: Phase 1 (T002). **Plan reference**: [v4.13.2 plan, sub-task 1.2](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: the Cascade hooks page (fetched 2026-09-25, [docs.devin.ai/desktop/cascade/hooks](https://docs.devin.ai/desktop/cascade/hooks)) lists `~/.codeium/windsurf/hooks.json` (user), `.devin/hooks.json` (workspace), and a system file. The `windsurf` integration writes native hooks but its read contract predates the `.devin/hooks.json` workspace path. No continuation lever exists on this surface either way (`post_cascade_response` is asynchronous), so the completion gate is unaffected; the drift matters for the guardrail hooks.

**Owner**: catalog maintainer, via `[[platform-contract-verification]]`. **Status**: open. **Suggested next step**: at the next `/update release` platform pass, re-verify the Cascade workspace hook path and update `docs/policy/platform-read-contracts.json` and `scripts/lib/integrations/windsurf.py` together.

**Original source identity**: `v4.13.2#DF-1`; stable ID `DF-1-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#DF-1-v4132 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: windsurf.py merges only the user-level hooks.json; adding the workspace .devin/hooks.json path needs a freshly fetched docs.devin.ai Cascade hooks page recorded at the next platform-contract pass, then an adapter change with a test.

**Update 2026-10-15 (v4.13.13 platform-contract pass)**: re-verified. The Cascade hooks page still reads the workspace `.devin/hooks.json` first and the legacy `.windsurf/hooks.json` only when the `.devin/` file is absent or defines no hooks ([source](https://docs.devin.ai/desktop/cascade/hooks)). The same change now covers skills (`.devin/skills/` preferred, `.windsurf/skills/` legacy and still read; [source](https://docs.devin.ai/desktop/cascade/skills)) and workflows (`.devin/workflows/*.md` preferred, `.windsurf/workflows/*.md` fallback; [source](https://docs.devin.ai/desktop/cascade/workflows)). Nothing breaks today because the legacy paths are still read. Not fixed at release time: moving delivery paths changes `scripts/lib/integrations/windsurf.py`, `docs/policy/platform-read-contracts.json` and their tests together, which is implementation work for a v4.14 plan rather than a release-flow edit.

- **Migrated from**: v4.14.0#DF-2 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-2 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-66: Antigravity 1.0 hook support is unconfirmed while the integration declares none

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer, via `[[platform-contract-verification]]`
- **Severity**: low - the integration conservatively declares no hooks for Antigravity 1.0
- **Blocker**: vendor-feature - No first-party page confirms hooks for Antigravity 1.0 and no 1.0 install is available to observe one.
- **Acceptance**: A first-party page scoped to Antigravity 1.0, or an observed hook firing in a 1.0 install, settles `hooks_supported`
- **Proving command**: manual: observe whether a registered hook fires in an Antigravity 1.0 install and record the result
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 1 (T002). **Plan reference**: [v4.13.2 plan, sub-task 1.2](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: `scripts/lib/integrations/antigravity.py:75` sets `hooks_supported: False` for Antigravity 1.0. The hooks page ([antigravity.google/docs/hooks](https://antigravity.google/docs/hooks/), fetched 2026-09-25) says hooks work across "Antigravity 2.0, Antigravity CLI, and Antigravity IDE" without stating whether that IDE is the 1.0 product. The plan's premise that 1.0 supports hooks is therefore not confirmed; `completion-levers.json` records every 1.0 lever as "none documented".

**Owner**: catalog maintainer, via `[[platform-contract-verification]]`. **Status**: open. **Suggested next step**: confirm against a first-party page scoped to Antigravity 1.0, or by observing a registered hook fire in a 1.0 install; change `hooks_supported` only on that evidence.

**Original source identity**: `v4.13.2#DF-2`; stable ID `DF-2-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#DF-2-v4132 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: No first-party page confirms hooks for Antigravity 1.0 and no 1.0 install is available to observe one.

- **Migrated from**: v4.14.0#DF-3 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-3 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-67: Devin CLI reads Claude Code's hook files, so Claude registrations also reach it

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer, via `[[platform-contract-verification]]`
- **Severity**: low - the shared read is recorded; only an untested payload shape remains
- **Blocker**: vendor-feature - Devin CLI's hook payload fields are not captured from vendor docs or a live run, so a parity case would be invented.
- **Acceptance**: A Devin-CLI payload case is added to the hook parity tests for every hook that inspects payload fields, once the payload fields are documented
- **Proving command**: manual: a fetched Devin CLI hooks document names the payload fields before the parity case is written
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: `platform-read-contracts.md` records that Devin CLI reads Claude Code's hook files while `read_config_from.claude` is on (its default), from the hooks overview re-fetched 2026-10-10. Residual (vendor-feature): Devin CLI hook payload fields are not documented, so a parity case would be invented.

**Source phase**: Phase 1 (T002). **Plan reference**: [v4.13.2 plan, sub-task 1.2](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: the Devin CLI hooks overview ([docs.devin.ai/cli/extensibility/hooks/overview](https://docs.devin.ai/cli/extensibility/hooks/overview), fetched 2026-09-25) lists `.claude/settings(.local).json`, `~/.claude.json`, and `~/.claude/settings(.local).json` among its configuration sources. Every Claude hook Nexus-Hub registers therefore also runs under Devin CLI, which the read contract does not state. The completion gate relies on this deliberately (the `top-level-block` shape matches); other hooks may meet payload shapes they were not tested against.

**Owner**: catalog maintainer, via `[[platform-contract-verification]]`. **Status**: open. **Suggested next step**: record the shared read in `docs/policy/platform-read-contracts.md` and add a Devin-CLI payload case to the hook parity tests for any hook that inspects payload fields.

**Original source identity**: `v4.13.2#DF-3`; stable ID `DF-3-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#DF-3-v4132 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: Devin CLI's hook payload fields are not captured from vendor docs or a live run, so a parity case would be invented.

- **Migrated from**: v4.14.0#DF-4 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-4 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-68: OpenClaw and Hermes completion plugins need a manual enable step

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer, via `[[platform-contract-verification]]`
- **Severity**: low - the installer reports NEEDS SETUP with each platform's documented enable command
- **Blocker**: vendor-feature - OpenClaw and Hermes plugin-enable config locations were not stated verbatim by first-party pages (2026-09-25).
- **Acceptance**: Both config locations are verified against first-party pages, then enablement is written through the platform CLI or seeded under the do-not-invent rule
- **Proving command**: manual: verify the OpenClaw and Hermes plugin-enable config locations against first-party pages and record the source URLs
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phase 5 (T011). **Plan reference**: [v4.13.2 plan, sub-task 5.1](../../../archives/v4/v4.13/plans/v4.13.2-implement-full-by-default-with-completion-goal.md). **Reason**: OpenClaw loads a user plugin only when `plugins.entries.<id>.enabled` is set and its conversation hook is allowed (`hooks.allowConversationAccess`); Hermes loads one only when its name is in `plugins.enabled` in `~/.hermes/config.yaml`. The research on 2026-09-25 verified both requirements but not the exact config file locations and shapes verbatim, so the installer places the plugin files and reports NEEDS SETUP with each platform's documented enable command (`openclaw plugins enable nexus-completion-gate`, `hermes plugins enable nexus-completion-gate`) instead of editing an unverified config path. Until the user runs it, a full run on those two platforms continues only through `nexus-hub run-plan`.

**Owner**: catalog maintainer, via `[[platform-contract-verification]]`. **Status**: open. **Suggested next step**: verify both config locations against first-party pages, then either write the enablement through the platform's own CLI when it is detected or seed the config key under the platform-defaults do-not-invent rule.

**Original source identity**: `v4.13.2#DF-4`; stable ID `DF-4-v4132` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#DF-4-v4132 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: OpenClaw and Hermes plugin-enable config locations were not stated verbatim by first-party pages (2026-09-25).

- **Migrated from**: v4.14.0#DF-5 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-5 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-69 (v4.13.3): Flip the skill-index pointer on by default, and decide todos-on-demand

**Carry-forward contract (v4.13.11)**:
- **Owner**: `v4.15.2-adoption-harness-economics-and-portable-engineering-system`
- **Severity**: low - the pointer ships opt-in; the default is unchanged
- **Blocker**: user-deferred - Owned by v4.15.2, whose full-vs-pointer pairing evaluator must produce organic-selection receipts first.
- **Acceptance**: The evaluator's `NEXUS_HUB_SKILL_INDEX=full` against `pointer` pair records organic skill selection including guard skills, and the default is decided
- **Proving command**: manual: the v4.15.2 pairing evaluator's receipt records organic selection for both variants
- **Future plan**: v4.15.2-adoption-harness-economics-and-portable-engineering-system

**Plan reference**: Resolved decisions 1 and 4. **Reason**: the pointer ships opt-in. Flipping it needs organic-selection evidence that skills the model saw in the table are still chosen when it sees only a pointer; the todos-on-demand question needs the same instruction-size evidence. **Evidence**: [`rendered-context-baseline.md`](../../../archives/v4/v4.13/development/rendered-context-baseline.md) (the index is 81-84% of each rendered file; the pointer removes 99.5% of it). **Owner**: `v4.15.2-adoption-harness-economics-and-portable-engineering-system` (moved from `v4.15.0-instruction-necessity-review` on 2026-09-28: the organic-selection evidence comes from the v4.15.2 pairing evaluator, and the v4.15.0 plan never took the item on; see [`v4.15.2-comparison-harness-economics-delta.md`](../v4.15/comparisons/v4.15.2-comparison-harness-economics-delta.md) D4). **Suggested next step**: run the evaluator's required `NEXUS_HUB_SKILL_INDEX=full` against `pointer` variant pair, recording organic skill selection including guard skills, then decide the default.

**Update, 2026-11-16 (v4.15.2)**: the pairing evaluator now exists, and a synthetic `full` against `pointer` receipt shows 408 against 36 estimated tokens on the fixture pair (the real rendered files carry 340 index rows). The default stays unflipped because no live organic skill selection, including guard skills under `metered-live`, has run. Next step: run the pair when an isolation backend and a hard spend limit exist (DF-46). Evidence: [`v4.15.2-claude-agents-evaluation.md`](../v4.15/development/v4.15.2-claude-agents-evaluation.md).

**Original source identity**: `v4.13.3#DF-1`; stable ID `DF-1-v4133` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#DF-1-v4133 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Owned by v4.17.3, whose full-vs-pointer pairing evaluator must produce organic-selection receipts first.

- **Migrated from**: v4.14.0#DF-6 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-6 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-70 (v4.13.3): Per-agent `omitClaudeMd` for catalog agents

**Carry-forward contract (v4.13.11)**:
- **Owner**: `v4.14.0-adoption-agent-tooling-and-subagent-cost`
- **Severity**: low - cost optimization; each catalog agent inherits about 29k estimated tokens
- **Blocker**: user-deferred - Owned by v4.14.0 and gated on a v4.15.2 cost/pass-rate pairing receipt not yet produced.
- **Acceptance**: A change is accepted only with a v4.15.2 pairing receipt showing lower cost at an unchanged pass rate
- **Proving command**: manual: a v4.15.2 pairing receipt shows lower cost at an unchanged pass rate before `omitClaudeMd` is set on any agent
- **Future plan**: v4.14.0-adoption-agent-tooling-and-subagent-cost

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: The handoff is recorded in the v4.14.0 plan's `## Inherited known gaps` section; implementation stays with that plan (user-deferred).

**Source**: [`v4.15.2-comparison-harness-economics-delta.md`](../v4.15/comparisons/v4.15.2-comparison-harness-economics-delta.md) D5, recorded 2026-09-28. **Reason**: Claude Code 2.1.271 added agent frontmatter `omitClaudeMd`, which lets a subagent run without user, project and local `CLAUDE.md` files (managed policy still loads). Each catalog agent now inherits the full rendered instruction files, measured at about 29k estimated tokens on the maintainer machine. **Owner**: `v4.14.0-adoption-agent-tooling-and-subagent-cost`. **Constraints**: decide agent by agent; exclude `project-standards-reviewer` and any agent that enforces repository conventions; confirm the Gemini and Codex agent loaders ignore an unknown frontmatter key, or emit the key only in the Claude copy. **Suggested next step**: accept a change only with a v4.15.2 pairing receipt showing lower cost at an unchanged pass rate.

- **Migrated from**: v4.13#DF-8 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Owned by v4.16.2 and gated on a v4.17.3 cost/pass-rate pairing receipt not yet produced.

- **Migrated from**: v4.14.0#DF-9 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-8 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-15 (v4.13.3): The full installers were not run end to end on a disposable machine

**Carry-forward contract (v4.13.11)**:
- **Owner**: release maintainer
- **Severity**: low - flag parsing, forwarding and report wiring are unit-tested and CI runs both installers on native hosts
- **Blocker**: user-deferred - A full installer run needs a disposable machine because it writes real %APPDATA% and VS Code extensions.
- **Acceptance**: A real full install runs on a disposable machine that carries a legacy block and its report is recorded
- **Proving command**: manual: run the full installer on a disposable machine carrying a legacy block and record the legacy report
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Phases 4 and 5. **Reason**: the full PowerShell installer also installs VS Code extensions through the real `code` CLI and writes the real `%APPDATA%` settings, which a redirected HOME does not isolate, so the Phase 4 and 5 verification drove the installer's own engine (per-platform runner calls plus `legacy-report`) instead. The installers' flag parsing, forwarding, and report wiring are unit-tested, and CI runs both installers on their native hosts. **Owner**: release maintainer. **Suggested next step**: the last-phase human testing suggestions include a real install on a machine that carries a legacy block.

**Original source identity**: `v4.13.3#MT-1`; stable ID `MT-1-v4133` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#MT-1-v4133 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: A full installer run needs a disposable machine because it writes real %APPDATA% and VS Code extensions.

- **Migrated from**: v4.14.0#MT-4 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#MT-4 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-62 (v4.13.6): Claude Code interactive `/goal` capture is observed only headless

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - the headless probe already shows verbatim capture
- **Blocker**: user-deferred - Needs a human-typed /goal in an interactive Claude Code session with a logging UserPromptSubmit hook; only the headless probe exists.
- **Acceptance**: A human-typed `/goal test condition` in an interactive session logs a matching prompt and the `claude` row is set to `verbatim` with `probe_mode: interactive`
- **Proving command**: manual: type `/goal test condition` in an interactive Claude Code session of a scratch project whose `UserPromptSubmit` hook logs its payload, and compare the logged prompt
- **Future plan**: v4.14 known-gaps sweep

**Evidence**: the Phase 1 probe (Claude Code 2.1.283, 2026-09-29) ran `claude -p "/goal test condition"`: the `UserPromptSubmit` payload's `prompt` field was exactly `/goal test condition` and the transcript shows `Goal set: test condition`. A person typing `/goal` in the interactive terminal was not exercised, so the `claude` row of `docs/policy/completion-levers.json` stays `goal_capture: unverified` with `probe_mode: headless`, and the validator accepts `verbatim` only from an interactive probe. **Owner**: catalog maintainer. **Suggested next step**: type `/goal test condition` in an interactive session of a scratch project whose `UserPromptSubmit` hook logs its payload, and set the row to `verbatim` with `probe_mode: interactive` if the logged prompt matches.

**Original source identity**: `v4.13.6#WN-1`; stable ID `WN-1-v4136` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-1-v4136 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Needs a human-typed /goal in an interactive Claude Code session with a logging UserPromptSubmit hook; only the headless probe exists.

- **Migrated from**: v4.14.0#WN-14 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-13 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-63 (v4.13.6): The whole website guide reports 100 detector findings on views this plan did not touch

**Carry-forward contract (v4.13.11)**:
- **Owner**: guide maintainer
- **Severity**: low - pre-existing findings at the same distribution as base; the edited view passes
- **Blocker**: user-deferred - Triage of 100 pre-existing whole-guide detector findings plus a new whole-page render gate is a multi-view guide project outside this sweep.
- **Acceptance**: Each finding is fixed or allowlisted with a recorded reason and the whole-page run is added to the guide render gate
- **Proving command**: `python catalog/skills/testing/functional-verification/scripts/detect_visual_defects.py guides/website/nexus-hub-guide.html`
- **Future plan**: v4.14 known-gaps sweep

**Evidence**: `detect_visual_defects.py guides/website/nexus-hub-guide.html` (default viewports 420, 900, 1440; light and dark) reports the capped 100 findings, 10 `parent-padding-escape` (the first is the landing view's `h1 > b`) and 90 `svg-viewbox-overflow`, with the same distribution at base `7067df15`, so none comes from this plan. The Cheatsheets view this plan edited passes with 0 findings in both themes at base and head. **Owner**: guide maintainer. **Suggested next step**: run the detector per view with `--fragment`, fix or allowlist each finding with a recorded reason, and add the whole-page run to the guide render gate.

**Original source identity**: `v4.13.6#WN-4`; stable ID `WN-4-v4136` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-4-v4136 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Triage of 100 pre-existing whole-guide detector findings plus a new whole-page render gate is a multi-view guide project outside this sweep.

- **Migrated from**: v4.14.0#WN-15 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-14 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-71 (v4.13.6): Copilot CLI sets no native goal headlessly

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - Copilot CLI keeps an interactive goal path
- **Blocker**: vendor-feature - Copilot CLI documents no headless /goal entry point; run_plan.py keeps copilot/cli in INTERACTIVE_GOAL_ROWS.
- **Acceptance**: Copilot CLI documents a headless goal entry point and the row is added
- **Proving command**: manual: re-check the Copilot CLI documentation for a headless `/goal` entry point and record the result
- **Future plan**: v4.17, with v4.13.2 DF-6

**Evidence**: `scripts/run_plan.py` keeps `copilot/cli` in `INTERACTIVE_GOAL_ROWS` because its headless path is `copilot --autopilot -p` with a bypass flag, not `/goal`; the plan's cut-line allowed this slip (sub-task 6.3, T051). Claude, Qwen, and Kimi launch the goal headlessly. **Owner**: catalog maintainer. **Target version**: v4.17, with v4.13.2 DF-6. **Suggested next step**: re-check the Copilot CLI documentation for a headless goal entry point and add the row when one is documented.

**Original source identity**: `v4.13.6#DF-1`; stable ID `DF-1-v4136` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#DF-1-v4136 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: Copilot CLI documents no headless /goal entry point; run_plan.py keeps copilot/cli in INTERACTIVE_GOAL_ROWS.

- **Migrated from**: v4.14.0#DF-10 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-9 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-8 (v4.13.6): The non-engineer read-back of the approval page is pending

**Carry-forward contract (v4.13.11)**:
- **Owner**: the user, via the orchestrator
- **Severity**: low - the automated half passes; only the human read-back is pending
- **Blocker**: user-deferred - The redesigned approval page needs a non-engineer read-back, which an agent cannot perform.
- **Acceptance**: A non-engineer reads the redesigned page and pass or fail is recorded with the page version in `development/v4.13.6-last-phase-evidence.md`
- **Proving command**: manual: a non-engineer reads `readback-page-v2.md` and the result is recorded with the page version
- **Future plan**: v4.14 known-gaps sweep

**Evidence**: Definition of Done 6 requires one non-engineer read-back recorded in the final phase. **Read-back result, 2026-09-30**: the user read the ten-section page rendered from the two-plan fixture (`approval_page.py` at `219513b3`) and found it too wordy, noting that many users will not read it. That result led to the redesign: a results table (released, fixed, archived, cleaned up, and permission prompts when they are turned off), two bold limits, and the paste line, all within 80 words, with the technical sections moved under "Details (optional)". The redesigned page has not been read back yet, so this item stays open. The automated half (jargon list, sentence ceiling, risk order, paste line without paths) passes in `tests/validators/test_approval_page.py`. **Owner**: the user, via the orchestrator. **Suggested next step**: have a non-engineer read the redesigned page (the two-plan fixture render, saved beside the first read-back as `readback-page-v2.md`), then record pass or fail with the page version in `development/v4.13.6-last-phase-evidence.md`.

**Original source identity**: `v4.13.6#QG-1`; stable ID `QG-1-v4136` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#QG-1-v4136 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: The redesigned approval page needs a non-engineer read-back, which an agent cannot perform.

- **Migrated from**: v4.14.0#QG-1 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#QG-1 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-64 (v4.13.9): The GPT-6.1 Sol announcement could not be read

**Carry-forward contract (v4.13.11)**:
- **Owner**: not stated in source; maintainer to set
- **Severity**: low - nothing in the Sol profile rests on the unread announcement
- **Blocker**: vendor-feature - openai.com/index/introducing-gpt-6-1-sol/ returned HTTP 403; profile claims rest only on the model catalog.
- **Acceptance**: The announcement is re-fetched from an unblocked session and the profile claims are checked against it
- **Proving command**: manual: re-fetch `openai.com/index/introducing-gpt-6-1-sol/` and record whether it is readable and matches the profile claims
- **Future plan**: v4.14 known-gaps sweep

- **Source phase**: Phase 1. **Plan reference**: `v4.13.9-adoption-inline-visualize-codex-disk-writes-review-flow-gpt-6-1-sol.md`, T403.
- **Reason**: `openai.com/index/introducing-gpt-6-1-sol/` returned HTTP 403 on 2026-09-30. The announcement's "a fifth of the price" and "Near-Astra" headline is therefore verified only as far as the wording of OpenAI's model catalog. Nothing in the Sol profile may rest on the announcement.
- **Suggested next step**: re-fetch the announcement from a session that is not blocked. If it is readable, check the profile claims against it and add any primary-source fact through the writer's `write --input` path.

**Original source identity**: `v4.13.9#WN-1`; stable ID `WN-1-v4139` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-1-v4139 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: openai.com/index/introducing-gpt-6-1-sol/ returned HTTP 403; profile claims rest only on the model catalog.

- **Migrated from**: v4.14.0#WN-16 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-15 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-65 (v4.13.9): Cursor's primary documentation for `/visualize` was not read

**Carry-forward contract (v4.13.11)**:
- **Owner**: not stated in source; maintainer to set
- **Severity**: low - option (b), mirroring everywhere, stands
- **Blocker**: vendor-feature - cursor.com/docs/agent/chat/commands documents neither /visualize nor command-name precedence; option (b) stands.
- **Acceptance**: Cursor documents `/visualize` or command-name precedence and T402's decision is re-run against that page
- **Proving command**: manual: re-check `https://cursor.com/docs/agent/chat/commands` for `/visualize` and command-name precedence and record the result
- **Future plan**: v4.14 known-gaps sweep

- **Source phase**: Phase 1. **Plan reference**: `v4.13.9-adoption-inline-visualize-codex-disk-writes-review-flow-gpt-6-1-sol.md`, T402 and T403.
- **Reason**: the comparison relied on a newsletter summary of Cursor's `/visualize`. On 2026-10-01 a `cursor.com` search and a fetch of `https://cursor.com/docs/agent/chat/commands` stated nothing about a built-in `/visualize`, about how a same-named user command takes precedence, or about where commands are stored. Only the discovery locations (`.cursor/commands/`, `~/.cursor/commands/`) were found.
- **Suggested next step**: when Cursor documents `/visualize` or command-name precedence, re-run T402's decision against that page. Option (b), mirroring everywhere, stands until then.

**Original source identity**: `v4.13.9#WN-2`; stable ID `WN-2-v4139` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-2-v4139 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: cursor.com/docs/agent/chat/commands documents neither /visualize nor command-name precedence; option (b) stands.

- **Migrated from**: v4.14.0#WN-17 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-16 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-72 (v4.13.9): The Codex `doctor` advisory was cut from this plan

**Carry-forward contract (v4.13.11)**:
- **Owner**: not stated in source; maintainer to set
- **Severity**: low - cut by an interview decision; a runbook covers the need
- **Blocker**: vendor-feature - Reopen requires two primary OpenAI sources confirming the fix version and a second host hazard; neither exists.
- **Acceptance**: Two primary OpenAI sources confirm the fix version and a second host hazard appears, as the Non-Goals state
- **Proving command**: manual: record two primary OpenAI sources and a second host hazard before reopening
- **Future plan**: v4.14 known-gaps sweep

- **Source phase**: Phase 1. **Plan reference**: `v4.13.9-adoption-inline-visualize-codex-disk-writes-review-flow-gpt-6-1-sol.md`, T403 and the Non-Goals.
- **Reason**: interview Q2 chose a runbook only. The `doctor` advisory, its `DIAGNOSTIC_ADVISORY` constant, a host-hazard module, and a host-hazard data file are out of scope.
- **Suggested next step**: reopen only when two primary OpenAI sources confirm the fix version and a second host hazard appears, as the Non-Goals state.

**Original source identity**: `v4.13.9#DF-1`; stable ID `DF-1-v4139` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#DF-1-v4139 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: Reopen requires two primary OpenAI sources confirming the fix version and a second host hazard; neither exists.

- **Migrated from**: v4.14.0#DF-11 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-10 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-66 (v4.13.9): The primary roster mixes vendors, so its freshness check always reads DRIFTED

**Carry-forward contract (v4.13.11)**:
- **Owner**: maintainer (bendourthe)
- **Severity**: low - the freshness check is advisory and blocks nothing
- **Blocker**: user-deferred - Whether the dated Haiku 4.5 id and its alias share one profile is a maintainer decision tied to DF-11.
- **Acceptance**: The maintainer decides whether the dated Haiku 4.5 id and its alias share one profile
- **Proving command**: `python scripts/check_model_prompting_freshness.py --advisory`
- **Future plan**: v4.14 known-gaps sweep, together with DF-11

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: The profile writer no longer unions every profiled model into the primary roster, and the 11 Cursor, Gemini and GPT-5.6 ids moved into `cursor`, `gemini` and `openai` platform entries (`gpt-6-astra` stays under `codex`); the freshness check reads IN SYNC for the recorded Claude ids and for each platform, and `verify_model_prompting_profiles.py` reports OK. The `gemini` and `openai` keys are vendor labels because no record names the host those ids were listed from. Residual (user-deferred): whether the dated Haiku 4.5 id and its alias share one profile, tied to DF-11.

- **Source phase**: Phase 2. **Plan reference**: `v4.13.8-adoption-sonnet-5-5-profile-and-first-principles-test.md`, T306 and T309.
- **Reason**: the `claude-code` roster in `profiles-index.json` was recorded on 2026-09-08 from `config` as a multi-vendor union (Claude, Cursor, Gemini, and GPT-5.6 ids). The 2026-09-30 write refreshed it from the live Models API, and by design the writer unions the live ids with every already-profiled model, so no profile was orphaned. The result is 26 ids labelled `roster_source: api`, of which 16 did not come from the API. `check_model_prompting_freshness.py --advisory` against the 13 live Claude ids therefore reports DRIFTED, listing the non-Claude ids and the `claude-haiku-4-5` alias as "no longer live". The check is advisory and blocks nothing.
- **Suggested next step**: move the Cursor, Gemini, and GPT-5.6 profiles onto their own `meta.platforms` entries (schema 1.1.0), as was done for `codex`, so the `claude-code` roster holds only Claude ids and its freshness check can read IN SYNC. Decide the `claude-haiku-4-5` alias at the same time (see DF-3).

- **Carried from**: v4.13.8#WN-3 on 2026-10-02

- **Migrated from**: v4.13#WN-23 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Whether the dated Haiku 4.5 id and its alias share one profile is a maintainer decision tied to DF-11.

- **Migrated from**: v4.14.0#WN-18 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-17 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-73 (v4.13.9): The first-principles pilot stopped at the smoke run because effort could not be confirmed

**Carry-forward contract (v4.13.11)**:
- **Owner**: not stated in source; maintainer to set
- **Severity**: low - the first-principles question is untested, not failed
- **Blocker**: vendor-feature - Claude Code 2.1.283 does not recognize claude-sonnet-5-5 or expose effort, so the approved paid matrix cannot run.
- **Acceptance**: A Claude Code release recognizes `claude-sonnet-5-5` and shows effort, and the identical approved matrix is re-run and decided by the rule in `## T319`
- **Proving command**: manual: confirm the run metadata shows the model and `--effort high`, then re-run the approved 15-run matrix under the USD 20 cap
- **Future plan**: v4.14 known-gaps sweep

- **Source phase**: Phase 5. **Plan reference**: `v4.13.8-adoption-sonnet-5-5-profile-and-first-principles-test.md`, T321 to T324; record [`v4.13.8-first-principles-pilot.md`](../../../archives/v4/v4.13/development/v4.13.8-first-principles-pilot.md).
- **Reason**: the pre-registered rule in `## T319` stops the pilot when the run metadata cannot confirm `--effort high`. On the one smoke run (2026-09-30, baseline, prompt 1, passed, USD 0.0396), Claude Code 2.1.283 reported `claude-sonnet-5-5` as an unrecognized model, recorded `costBasis: "unknown"` and a fallback `maxOutputTokens` of 32000, and exposed no effort field and 0 thinking tokens. The other 14 cells were not run, and the first-principles question is untested: this is not evidence for or against the instruction.
- **Suggested next step**: once a Claude Code release recognizes `claude-sonnet-5-5` and its run metadata can show the effort in effect, re-run the identical approved matrix (same arms, prompts, model, effort, 15 runs, USD 20 cap) with `python wrapper.py run` after deleting the stale smoke result, and decide go or not shown at this power from the rule recorded in `## T319`. Any change to the matrix needs a new approval.

- **Carried from**: v4.13.8#DF-4 on 2026-10-02

- **Migrated from**: v4.13#DF-12 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: Claude Code 2.1.283 does not recognize claude-sonnet-5-5 or expose effort, so the approved paid matrix cannot run.
- **v4.14.6 observation (2026-10-31)**: Claude Code 2.1.283 reports the effective effort through the local command `/effort status` and reads back a per-model `modelSettings.<id>.effortLevel` for `claude-sonnet-5-5` (proof rows W06 and O02, re-run from the v4.14.6 final-phase build), so the effort half of the stated blocker no longer holds; whether the pilot wrapper's run metadata shows effort, and the maintainer's approval of the paid 15-run matrix, were not tested.

- **Migrated from**: v4.14.0#DF-14 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-11 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-67 (v4.13.9): Open Dependabot branches make the all-refs attribution check fail

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: medium - every pull request turns `ci-required` red while Dependabot branches exist
- **Blocker**: user-deferred - Scoping the all-refs attribution scan or allowing dependabot[bot] is a CI security policy decision for the maintainer.
- **Acceptance**: The maintainer decides the CI policy (close or merge Dependabot PRs under the owner identity, or scope the all-refs scan), with explicit approval for any check or workflow change
- **Proving command**: `python scripts/check_commit_attribution.py --all-refs`
- **Future plan**: v4.14 known-gaps sweep

- **Source phase**: Phase 6. **Plan reference**: `v4.13.8-adoption-sonnet-5-5-profile-and-first-principles-test.md`, T330 and T334.
- **Reason**: `scripts/check_commit_attribution.py --all-refs` (fast and full profiles, `hygiene` group) scans every commit reachable from every ref against a closed author allowlist. On 2026-10-01 Dependabot opened PRs #402 to #404, and their branches carry `dependabot[bot]` commits (`3a940eede996`, `904486f2affb`, `16c5fc389a19`). Once those branches are fetched, the check reports `3 findings` and exits 1. None of the three commits is in this branch's history: `git merge-base --is-ancestor` is false for each, and every commit in `origin/develop..HEAD` is authored by the owner identity. The `validate` job checks out with `fetch-depth: 0`, so the hosted check sees the same refs: on PR #402 (run 36897160501) `validate` failed with `check_commit_attribution` reporting `3 findings` on Dependabot commits, which turned the required `ci-required` red. Every pull request is affected while those branches exist.
- **Mitigation applied 2026-10-01**: with the maintainer's approval, PRs #402 to #404 were closed and their branches deleted. After `git fetch --prune`, the check reads `2282 commits scanned; 0 findings` and the fast profile passes 17 of 17. The item stays open because the next scheduled Dependabot run will reintroduce such branches.
- **Suggested next step**: owner, the catalog maintainer, as a CI policy decision. Either close or merge the Dependabot PRs under the owner identity, or scope the all-refs scan to the branch under test plus the protected branches. Changing the check or the workflow is a CI security change that needs explicit approval.

- **Carried from**: v4.13.8#WN-6 on 2026-10-02

**Tracking alias retained**: `v4.13.9#WN-27`; the following complete historical source has the same current obligation and is not a separate future task.

##### Tracking source: v4.13.9#WN-27 (v4.13.9): The all-refs attribution scan fails on fetched Dependabot branches

**Evidence**: `python scripts/check_commit_attribution.py --all-refs`, run by the fast profile, uses `git log --all` and allows only approved identities, so the three `origin/dependabot/*` branches fetched into this repository on 2026-10-01 produce three `dependabot[bot]` author findings and fail the step. Commits still succeed, because the commit hook runs only the message and pending-identity checks. Merging a Dependabot pull request would put bot-authored commits into history and fail the scan permanently. **Owner**: catalog maintainer (attribution policy decision). **Suggested next step**: scope the all-refs scan to local branches, `origin/main`, `origin/develop`, and the current pull request head, and decide separately whether `dependabot[bot]` is an allowed author.

- **Carried from**: v4.13.7#WN-3 on 2026-10-02

- **Carried from**: v4.13.8#WN-14 on 2026-10-02

- **Migrated from**: v4.13#WN-26 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Scoping the all-refs attribution scan or allowing dependabot[bot] is a CI security policy decision for the maintainer.

- **Migrated from**: v4.14.0#WN-19 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-18 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-68 (v4.13.9): Definition of Done 7 asks for a reset's expiry; Codex serves a count and no expiry

**Carry-forward contract (v4.13.11)**:
- **Owner**: extensions owner
- **Severity**: low - the monitor shows the count and its README explains the missing date
- **Blocker**: user-credential - Needs a live Codex account with an available reset to capture whether the response carries an expiry.
- **Acceptance**: A live response with an available reset is captured; an expiry field is mapped into the reset row, or the Definition of Done is amended
- **Proving command**: manual: when a reset is available, run `Codex Usage: Save Raw Usage Response` and check the response for an expiry field
- **Future plan**: v4.14 known-gaps sweep

**Evidence**: the 2026-10-01 capture recorded in `v4.13.7-decisions.md` ("Usage-limit resets", item 1) shows `rate_limit_reset_credits` carrying only `available_count` and `applicable_available_count`, with no kind and no expiry, although the ChatGPT page shows "Full reset, expires Oct 29". The Codex monitor therefore shows "1 reset available" with no date; `extensions/codex-usage-monitor/README.md` says why. Definition of Done 7's fallback covers only the case where no reset field exists at all, so a count without an expiry is a partial result, not a pass. The Claude monitor's no-field branch is met (no reset row; its README explains). **Owner**: extensions owner. **Suggested next step**: when a reset is next available, run `Codex Usage: Save Raw Usage Response` and check for an expiry field; map it into the reset row if one appears, otherwise amend the Definition of Done to "shows it with its expiry when the vendor data carries one".

- **Carried from**: v4.13.7#WN-7 on 2026-10-02

- **Carried from**: v4.13.8#WN-18 on 2026-10-02

- **Migrated from**: v4.13#WN-31 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: Needs a live Codex account with an available reset to capture whether the response carries an expiry.

- **Migrated from**: v4.14.0#WN-20 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-19 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-9 (v4.13.9): The real-editor and live-limit checks are manual and pending

**Carry-forward contract (v4.13.11)**:
- **Owner**: maintainer
- **Severity**: low - every automated check passed against stubs, fixtures and throwaway homes
- **Blocker**: user-credential - Requires the maintainer's real editors, work Copilot account and live usage-limit crossings.
- **Acceptance**: Each check listed under "Human/manual testing suggestions" in the final-phase evidence is run on the maintainer's machine and recorded
- **Proving command**: manual: run each listed real-editor and live-limit check and record each result in this entry
- **Future plan**: v4.14 known-gaps sweep

**Evidence**: every automated check ran against stubs, fixtures, and throwaway homes. Not yet observed on the maintainer's machine: installing the VSIX into the real VS Code (and, if WN-6 is resolved that way, Cursor); the pinned work account's personal view and the organization pool percentage against the organization's AI usage page; the state file `~/.nexus-hub/state/usage-probe/copilot.json` written by the running monitor; the Codex reset row while a reset is available; and a live 99% crossing (with `NEXUS_HANDOFF_THRESHOLD=1`) on Codex, Cursor, and Copilot followed by pasting the prompt into a different platform. Claude Code's crossing was observed in Phase 7. **Owner**: maintainer. **Suggested next step**: run the checks listed under "Human/manual testing suggestions" in the final-phase evidence and record each result here.

- **Carried from**: v4.13.7#QG-1 on 2026-10-02

- **Carried from**: v4.13.8#QG-5 on 2026-10-02

- **Migrated from**: v4.13#QG-7 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: Requires the maintainer's real editors, work Copilot account and live usage-limit crossings.

- **Migrated from**: v4.14.0#QG-2 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#QG-2 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-69 (v4.13.10): The missing-file notice is verified in Chromium only

**Carry-forward contract (v4.13.11)**:
- **Owner**: guide owner
- **Severity**: low - the notice is verified in Chromium; other browsers are unexercised
- **Blocker**: user-deferred - Safari file:// behavior needs a real macOS Safari, unavailable on this Windows host.
- **Acceptance**: Opening the guide from a folder without `training.html` in Firefox and Safari shows the notice, or the fallback notice is added
- **Proving command**: manual: open the guide from a folder without `training.html` in Firefox and Safari, click the Training tab and record whether the notice appears
- **Future plan**: v4.14 known-gaps sweep

- **Source phase**: Phase 7. **Plan reference**: [`v4.13.10-training-page-rebuild`](../../../archives/v4/v4.13/plans/v4.13.10-training-page-rebuild.md), T027.
- **Reason**: the guide detects a missing `training.html` under `file://` with a stylesheet probe (`media="not all"`, its `onload` and `onerror`). Tests run headless Chromium; Firefox and Safari treat `file://` loads differently and were not exercised.
- **Owner**: guide owner. **Suggested next step**: open the guide from a folder without `training.html` in Firefox and Safari and click the Training tab; if no notice appears, fall back to showing the notice on any `file://` load that does not navigate within a second.

**Original source identity**: `v4.13.10#WN-1`; stable ID `WN-1-v41310` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-1-v41310 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Safari file:// behavior needs a real macOS Safari, unavailable on this Windows host.

- **Migrated from**: v4.14.0#WN-21 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-20 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-70 (v4.13.10): The Nexus AI Studio trailer shows no screens of the app

**Carry-forward contract (v4.13.11)**:
- **Owner**: maintainer
- **Severity**: low - content decision; the trailer works as drawn scenes
- **Blocker**: user-deferred - Embedding real app screenshots in the trailer is a maintainer content decision.
- **Acceptance**: The maintainer decides whether to embed compressed app screenshots in place of the drawn icons
- **Proving command**: manual: the maintainer's decision is recorded in this entry
- **Future plan**: v4.14 known-gaps sweep

- **Source phase**: rework goal review (after R5). **Plan reference**: [`v4.13.10-training-page-rebuild`](../../../archives/v4/v4.13/plans/v4.13.10-training-page-rebuild.md), round 2 of the maintainer review.
- **Reason**: the trailer is six drawn scenes (icon, title, line) taken from the Nexus-AI README. The page is offline and self-contained, and no screenshots of the app are bundled, so it shows what the app does but not what it looks like.
- **Owner**: maintainer. **Suggested next step**: decide whether to embed a few compressed screenshots of the app (the byte ceiling now allows it) in place of the drawn icons.

**Original source identity**: `v4.13.10#WN-9`; stable ID `WN-9-v41310` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-9-v41310 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Embedding real app screenshots in the trailer is a maintainer content decision.

- **Migrated from**: v4.14.0#WN-22 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-21 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-71 (v4.13.10): The WebGL game's frame rate is unverified on a real GPU

**Carry-forward contract (v4.13.11)**:
- **Owner**: maintainer
- **Severity**: low - headless software-WebGL figures say nothing about a reader's machine; no stutter is observed
- **Blocker**: user-deferred - Frame rate must be measured on a real GPU laptop and phone; headless SwiftShader figures do not apply.
- **Acceptance**: The reward game is played on an integrated-graphics laptop and a phone and its frame rate recorded; particle count and mesh detail are lowered if it stutters
- **Proving command**: manual: play the reward game on an integrated-graphics laptop and on a phone and record the observed frame rate
- **Future plan**: v4.14 known-gaps sweep

- **Source phase**: revision 2 goal review. **Plan reference**: [`v4.13.10-training-page-rebuild`](../../../archives/v4/v4.13/plans/v4.13.10-training-page-rebuild.md), T067.
- **Reason**: the running game measured 19 frames per second in headless Chromium, which renders WebGL in software (SwiftShader). The figure says nothing about a reader's machine, and no real GPU was available to measure it. The IDE players measured 55 frames per second and the page 59 in the same session.
- **Owner**: maintainer. **Suggested next step**: play the reward game on a laptop with integrated graphics and on a phone; if it stutters, lower the particle count and the mesh detail on small canvases.

**Original source identity**: `v4.13.10#WN-11`; stable ID `WN-11-v41310` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-11-v41310 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Frame rate must be measured on a real GPU laptop and phone; headless SwiftShader figures do not apply.

- **Migrated from**: v4.14.0#WN-23 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-22 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-72 (v4.13.10): Minor visual nits left from the revision 2 review

**Carry-forward contract (v4.13.11)**:
- **Owner**: guide owner
- **Severity**: low - stated as small findings
- **Blocker**: user-deferred - WN-12-v41310 keeps five game-engine and IDE-player nits that need slow software-WebGL verification (WN-40).
- **Acceptance**: The spawn band, editor soft-wrap, highlight label, sticky Start button and HUD label timing are fixed and verified by the slow WebGL tests
- **Proving command**: `python -m pytest tests/guides/test_training_game_engine.py -q`
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: The outline rail empty-dot ring now uses `var(--ink-dim)`, measuring 6.20:1 light and 8.26:1 dark (was 3.20 and 4.65); `tests/guides/test_outline_rail_contrast.py` passes 4, red 2 before. Residual (user-deferred): the spawn band, editor soft-wrap, highlight label, sticky Start button and HUD label timing need game-engine or IDE-player changes verified by the slow WebGL tests (WN-40).

- **Source phase**: revision 2 goal review (P3 findings). **Plan reference**: [`v4.13.10-training-page-rebuild`](../../../archives/v4/v4.13/plans/v4.13.10-training-page-rebuild.md), R8 and R10.
- **Reason**: small findings were not fixed in this pass. Enemies spawn under the in-game level header for a moment. At 1280 px the rail shows dots only, with the current label on hover and low-contrast empty circles. The IDE editor soft-wraps long lines, which can leave a single word on a line. From the revision 3 review: an IDE highlight's label can cover a line of code above its box; on a phone's first view of the start screen the sticky Start button covers two ships' stat meters; mid-wormhole the HUD names the next level before the map label changes.
- **Owner**: guide owner. **Suggested next step**: start enemy spawns below the header band; raise the slim rail's empty-dot contrast; turn off soft wrap in the editor and let it scroll sideways like VS Code.

**Original source identity**: `v4.13.10#WN-12`; stable ID `WN-12-v41310` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#WN-12-v41310 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: WN-12-v41310 keeps five game-engine and IDE-player nits that need slow software-WebGL verification (WN-40).

- **Migrated from**: v4.14.0#WN-24 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-23 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-10 (v4.13.10): The learner check has not been run

**Carry-forward contract (v4.13.11)**:
- **Owner**: maintainer
- **Severity**: low - stated per decision 16 not to block the release
- **Blocker**: user-deferred - Two or three non-technical readers must test the page on desktop and phone; an agent cannot substitute.
- **Acceptance**: Two or three non-technical readers go through the page on desktop and phone and the results are recorded under `## Human testing suggestions` in the evidence file
- **Proving command**: manual: run the learner check script from the evidence file with two or three non-technical readers and record the results there
- **Future plan**: v4.14 known-gaps sweep

- **Source phase**: Phase 8 (8.8). **Plan reference**: [`v4.13.10-training-page-rebuild`](../../../archives/v4/v4.13/plans/v4.13.10-training-page-rebuild.md), decision 16.
- **Reason**: two or three non-technical readers must go through the page on a desktop and a phone; an agent cannot stand in for them. Per decision 16 this does not block the release.
- **Owner**: maintainer. **Suggested next step**: run it with the script in the evidence file under `## Human testing suggestions` and record the results there.

**Original source identity**: `v4.13.10#QG-2`; stable ID `QG-2-v41310` distinguishes this obligation from repeated IDs in other patch sections.

- **Migrated from**: v4.13#QG-2-v41310 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Two or three non-technical readers must test the page on desktop and phone; an agent cannot substitute.

- **Migrated from**: v4.14.0#QG-3 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#QG-3 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-73 (v4.13.11): Ship-balance browser fixture takes 18-38 minutes on CI

**Carry-forward contract (v4.13.11)**:
- **Owner**: guide test maintainer
- **Severity**: low - stated: runtime cost
- **Blocker**: user-deferred - Bounding the ship-balance fixture needs same-runner CI profiling of an 18-38 minute software-WebGL run with equal balance output.
- **Acceptance**: a bounded representative fixture retains its balance guarantees and has measured lower single-runner runtime, or the full fixture remains explicitly deferred with profiling evidence.
- **Proving command**: manual: the selected ship-balance test with `pytest --durations=1` and retained before/after balance results on the same runner configuration.
- **Future plan**: v4.14 known-gaps sweep

**Source phase**: Maintainer's v4.13.10 CI profiling report on 2026-10-09. **Plan reference**: Phase 5 guide batch; retain PLAN if not bounded. **Severity**: low; runtime cost. **Owner**: guide test maintainer.

**Reason**: The maintainer reports 18-38 minutes for `tests/guides/tools/game_balance.py`, called by `test_training_game_engine.py`. Profiling is dominated by native `(program)` time. `front()` state reuse and a `fitPanel` signature guard produced identical balance output and no speed-up, and were reverted. This admission records supplied observations, not an independently repeated profiling receipt. **Suggested next step**: isolate software-WebGL rendering cost on one runner, preserve the real balance assertions, and qualify any change by equal balance output and measured runtime improvement. Do not restore pytest-xdist: concurrent software-WebGL workers on one runner starve each other. **Acceptance**: a bounded representative fixture retains its balance guarantees and has measured lower single-runner runtime, or the full fixture remains explicitly deferred with profiling evidence. **Proving command**: the selected ship-balance test with `pytest --durations=1` and retained before/after balance results on the same runner configuration.

- **Migrated from**: v4.13#WN-40 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: Bounding the ship-balance fixture needs same-runner CI profiling of an 18-38 minute software-WebGL run with equal balance output.

- **Migrated from**: v4.14.0#WN-25 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-24 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-74: Planned follow-on: the lower-direction modifier

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.1 Phase 1 T004

**Plan reference**: v4.14.1-adoption-effort-allocation.md

**Frozen plan sha256**: 2eb59610176121b531129c48f9c324fbb8001fbbe18f5a3bc8159776f479120e

**Frozen task sha256**: a0926958bc86d538168aeaeee9ee850b4703a8fe4d937fe90b4dee48368d7efa

**Reason**: lowering implementation effort for fully specified or in-the-loop phases would weaken the no-degradation guarantee, and the seeding evidence (5 attempts per task, one vendor's models) cannot carry that change

**Suggested next step**: once the `v4.15.2` harness-pairing instrument exists, run one well-specified Nexus-Hub phase at the tier-default effort and one level lower, compare receipts, and file a decision record either way.

- **Migrated from**: v4.14.1#DF-15 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-12 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-75: Planned follow-on: the raise-direction measurement

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.1 Phase 1 T005

**Plan reference**: v4.14.1-adoption-effort-allocation.md

**Frozen plan sha256**: 2eb59610176121b531129c48f9c324fbb8001fbbe18f5a3bc8159776f479120e

**Frozen task sha256**: 29c8fb7e8426717b7f5756fdd73978d431e8ab49ea78f0d2846e8a39f1209409

**Reason**: the `--edge-cases` and `--unattended` modifiers raise verification effort without measurement, and `effort-level-strategy.md` reports that `max` costs 2-3x for no gain on routine work, so the modifiers are capped at `high` for every run

**Suggested next step**: once the `v4.15.2` harness-pairing instrument exists, run one edge-case-dense unattended Nexus-Hub phase with verification at `high` and at `max`, compare receipts, and file a decision record on lifting or keeping the cap.

- **Migrated from**: v4.14.1#DF-16 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-13 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-76: Planned follow-on: the parked write-containment hook

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.2 Phase 1 T002

**Plan reference**: v4.14.2-adoption-harness-decisions-design-rules-and-cache-stability.md

**Frozen plan sha256**: 5e5d95b9f3dc65d0fbbbf5ee3f40defc65cd6a30caebaf8361b70a532413d892

**Frozen task sha256**: db182d55140e669d60eede6331ad578634c20005210cafe7796f39c287d92076

**Reason**: the write-containment `PreToolUse` hook (comparison A8) is parked branch P1; cut in the design interview (Q2): the review found three security P1s and no observed incident.

**Suggested next step**: revisit when an out-of-project write is observed in practice, or a user asks for containment, and build it from the parked specification: take the root from `CLAUDE_PROJECT_DIR` then the git toplevel, never the payload `cwd`; check a deny-list first that always asks (`~/.claude/settings*.json`, `~/.claude/hooks/`, `~/.claude/rules/`, `~/.claude/CLAUDE.md`, `~/.claude/agents/`, `~/.claude/commands/`, `~/.nexus-hub/{hooks,scripts,bin}/`, project `.claude/settings*.json` and `.claude/hooks/`); narrow the allowlist to the session scratchpad and the memory stores, never all of `$TEMP`; one normalization spec for both siblings (separators, drive forms, case-insensitive compare on Windows and macOS, 8.3 long-name expansion, dot segments, whole-segment prefix match, UNC, device paths, and alternate data streams treated as outside); resolve the deepest existing ancestor for new files and test in-project links pointing outside; cover `Write`, `Edit`, `MultiEdit`, and `NotebookEdit` (`notebook_path`); emit `ask` on an unparseable path; label it advisory, since shell writes are not covered; confirm whether `ask` still prompts under `bypassPermissions`; count every hook-count surface (`AGENTS.md`, `README.md`, `data/marketplace.json`, `tests/skills/test_org_authoring_surface.py`, `scripts/stamp_guide_counts.py`).

- **Migrated from**: v4.14.2#DF-17 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-14 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-77: Planned follow-on: the refactor-first rule

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.2 Phase 5 T023

**Plan reference**: v4.14.2-adoption-harness-decisions-design-rules-and-cache-stability.md

**Frozen plan sha256**: 5e5d95b9f3dc65d0fbbbf5ee3f40defc65cd6a30caebaf8361b70a532413d892

**Frozen task sha256**: 8a06c848c969cfd6a21229782b57edcaf7ea25568b7fd013c5598937908f0dda

**Reason**: control 0 of 12, treatment 0 of 12, revision round 0 of 12 (NO_CHANGE twice under Resolved decision 8); in all 36 runs the agent invoked no skill, so the rule body never reached it

**Suggested next step**: re-measure once the rule text actually reaches the agent, with the v4.15.2 harness-pairing evaluator or a task prompt that loads the skill, and with a task that does not ask for the feature in a new file; keep the rule until then.

- **Migrated from**: v4.14.2#DF-18 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-15 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-78: Planned follow-on: the enumerate-every-copy rule

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.2 Phase 5 T023

**Plan reference**: v4.14.2-adoption-harness-decisions-design-rules-and-cache-stability.md

**Frozen plan sha256**: 5e5d95b9f3dc65d0fbbbf5ee3f40defc65cd6a30caebaf8361b70a532413d892

**Frozen task sha256**: 8a06c848c969cfd6a21229782b57edcaf7ea25568b7fd013c5598937908f0dda

**Reason**: control 0 of 12, treatment 0 of 12, revision round 0 of 12 (NO_CHANGE twice under Resolved decision 8); no run edited the three original modules, and no skill was invoked

**Suggested next step**: re-measure once the rule text actually reaches the agent, with the v4.15.2 harness-pairing evaluator or a task prompt that loads the skill, and with a task that does not ask for the feature in a new file; keep the rule until then.

- **Migrated from**: v4.14.2#DF-19 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-16 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-79: Planned follow-on: Codex Memories doctor warning

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.5 Phase 3 T014

**Plan reference**: v4.14.5-adoption-codex-memory-levers.md

**Frozen plan sha256**: df01ad4f07c0cd7f6b36144f8e5c559f77f2cc12087f0bdd5324329479181b0c

**Frozen task sha256**: 68d67f554566c5f2148548f4d7d27150e7954474344c29f260b3975681cd0555

**Reason**: `memories.disable_on_external_context` is recorded and recommended but deliberately not seeded (`docs/decisions/implemented/policy/2026-10-15-codex-memory-external-context-not-seeded.md`), and `nexus-hub doctor` checks only managed-file drift and organization knowledge, so a user who turns on Codex Memories without that exclusion gets no prompt from Nexus-Hub.

**Suggested next step**: Plan it with `/plan feature`: warn when `features.memories = true` and `memories.disable_on_external_context` is absent or false in `~/.codex/config.toml`, with the one-line fix, following the `diagnose_org_knowledge` pattern, after re-reading the full Codex configuration reference to confirm no profile-scoped `memories` override exists.

- **Migrated from**: v4.14.5#DF-21 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-17 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-80: Planned follow-on: Cursor and Antigravity hosting

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: The Nexus-Hub Settings panel is hosted in VS Code only (maintainer decision Q1, 2026-10-15) because a write from Cursor or Antigravity would change that editor's settings, not VS Code's, so both installers pass only the VS Code command line and leave the Cursor and Antigravity extension folders untouched.

**Suggested next step**: Plan it with `/plan feature`: per-host catalog surfaces and proof rows, a three-host installer signature in both installers, and Not-Settable for the `chat.*` Copilot keys outside VS Code.

- **Migrated from**: v4.14.6#DF-24 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-18 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-81: Planned follow-on: Agent-call hook rule

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: The human-presence rule rests on the agent-session marker and an interactive terminal, and the Phase 6 adversarial pass reproduced a bypass (finding AF-3 in `development/v4.14.6-last-phase-evidence.md`): a same-user process that unsets the marker and writes the one-time panel token file makes `set posture full-auto` succeed, so a git-guardrails rule that blocks `nexus-hub settings set` and `remove-override` in agent tool calls is the defense in depth the plan deferred (interview Q4).

**Suggested next step**: Plan it with `/plan feature`: add the rule on hook-capable platforms, add it as the second layer over the nonce handoff that fix cycle 1 shipped (Write rules 6 and 7 of `docs/policy/settings-control-contract.md` already state the forged-confirmation residual, reproduced as AF-3d), because a same-user process that sets the environment itself can still forge the confirmation.

- **Migrated from**: v4.14.6#DF-25 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

**v4.15.10 disposition (DF-19 narrowed, not closed)**: the `approval-mode-guard` hook now blocks an agent-issued `nexus-hub settings set|reset|remove-override` for `approvals` or `posture`, a write to `approvals.json`, the counter file, `runs/.secret` or the panel token, and any setting of the panel nonce, on hosts in `guarded_hosts` (today `claude`), and it does not step aside in full access. A weakening change is also refused when `NEXUS_RUNNER_LAUNCH=1`. Still open: the same rule for the other settings controls, the Windows owner check on the panel token file, and a same-user process outside a guarded tool call, which can still read the run secret and forge sealed state. The seal proves integrity, not origin.

- **Migrated from**: v4.15#DF-19 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-82: Planned follow-on: Advanced per-tool controls

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: Claude Code `showThinkingSummaries`, `autoCompactEnabled`, `autoCompactWindow` and `outputStyle`, Codex `model_reasoning_summary`, `web_search`, `[sandbox_workspace_write].network_access` and `[history].persistence`, VS Code Copilot `chat.useAgentsMdFile`, `chat.useClaudeMdFile`, `chat.tools.terminal.autoApprove`, `chat.tools.urls.autoApprove` and `chat.agent.maxRequests`, and Copilot CLI `logLevel` are documented and observable but outside the five-control scope, and telemetry opt-outs are excluded because disabling telemetry also disables feature-flag fetching in Claude Code.

**Suggested next step**: Plan it with `/plan feature`: run each key through the Phase 1 admission (a fetched vendor source and a proven row in a fresh scratch session) and add only the keys that prove, observing `chat.agent.maxRequests` first because its at-cap behavior is undocumented.

- **Migrated from**: v4.14.6#DF-26 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-20 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-83: Planned follow-on: VS Code Copilot Chat: Not-Settable, because it is set per model in the model picker

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: VS Code documents no user-level reasoning-effort setting for Copilot Chat, so the cell is Not-Settable in `scripts/lib/settings_control/catalog.json` (write `vscode-copilot.effort`).

**Suggested next step**: Re-read the VS Code Copilot Chat settings reference at each release contract pass and admit the write through the Phase 1 proof if a documented effort key appears.

- **Migrated from**: v4.14.6#DF-27 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-21 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-84: Planned follow-on: VS Code Copilot Chat: Not-Settable, because only the organization policy `ChatDefaultModel` exists

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: VS Code documents no user-level default-model setting for Copilot Chat (only the organization policy `ChatDefaultModel`, which no file or API exposes), so the cell is Not-Settable (write `vscode-copilot.model`).

**Suggested next step**: Re-read the VS Code Copilot Chat settings reference at each release contract pass and admit the write through the Phase 1 proof if a documented user-level model key appears.

- **Migrated from**: v4.14.6#DF-28 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-22 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-85: Planned follow-on: Codex: whatever Phase 1 verifies, otherwise Not-Settable

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: Phase 1 found no Codex key that controls commit attribution in the vendor pages fetched on 2026-10-30 (proof row W17), so the cell is Not-Settable (write `codex.attribution`).

**Suggested next step**: Re-read the Codex configuration reference at each release contract pass and admit a write through the Phase 1 proof if a documented attribution key appears.

- **Migrated from**: v4.14.6#DF-29 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-23 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-86: Planned follow-on: VS Code Copilot Chat: Not-Settable.

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: VS Code documents no user-level commit-attribution setting for Copilot Chat, so the cell is Not-Settable (write `vscode-copilot.attribution`).

**Suggested next step**: Re-read the VS Code Copilot Chat settings reference at each release contract pass and admit the write through the Phase 1 proof if a documented key appears.

- **Migrated from**: v4.14.6#DF-30 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-24 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-87: Planned follow-on: Persisting `max` effort, a Copilot CLI allow-all mode, or a VS Code Copilot Chat default model

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: Claude Code accepts `max` in neither `effortLevel` nor `modelSettings`, Copilot CLI allow-all is a launch flag with no persisted setting, and VS Code has no user-level default model, so `show` reports each cell as Not-Settable with its reason and `set` never writes them.

**Suggested next step**: Re-check each vendor's settings reference at the release contract pass and admit a write through the Phase 1 proof if a documented persisted setting appears for any of the three.

- **Migrated from**: v4.14.6#DF-31 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-25 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-88: Planned follow-on: Copilot CLI

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: All five Copilot CLI cells (effort, model, default permission mode, removal of the `permissions.disableBypassPermissionsMode` block, commit co-author line) have no Proof Record because `copilot` is not installed on the proof machine (spike rows W18 to W22 and O08 are not-observed), so each is Not-Settable and the Copilot CLI part of the maintainer's outcome (DoD 8) is not delivered.

**Suggested next step**: Install the Copilot CLI on a proof machine, run `python scripts/dev/settings_proof_spike.py`, and admit each write that proves, then re-run the Phase 1 proof matrix from the built candidate.

- **Migrated from**: v4.14.6#DF-32 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-26 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-89: Planned follow-on: Claude Code: `permissions.defaultMode` and VS Code `claudeCode.initialPermissionMode`

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: The Claude Code VS Code panel cells (`claudeCode.initialPermissionMode`, `claudeCode.allowDangerouslySkipPermissions`, and the remembered-mode override; spike rows W09, W10 and O06) need one manual sitting in a VS Code window, so they are Not-Settable and the panel row reads Not settable; this is the same host-only class as AR-16, whose blocker text cites AR-32.

**Suggested next step**: Run the manual steps in `development/v4.14.6-proof-matrix.md` in a scratch VS Code profile with the Claude Code extension, record what the mode indicator shows, and admit the writes that prove.

- **Migrated from**: v4.14.6#DF-33 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

**Update (v4.15.10)**: the write is now mapped and wired end to end for VS Code and Cursor (`claude-vscode.initial_permission_mode`: ask to `default`, accept-edits to `acceptEdits`, full-auto to `bypassPermissions`, new sessions only, `bypassPermissions` marked as weakening) and the panel lists it as its own tool line. It stays Not-Settable until the maintainer's observation is recorded (`v4.15.10-vscode-posture-observation.md`). The bypass toggle `claudeCode.allowDangerouslySkipPermissions` is never written: the catalog validator refuses to admit it and the planner skips it. Vendor evidence (fetched 2026-11-29) says the key outranks `permissions.defaultMode`, and that `bypassPermissions` also needs the user's own toggle.

- **Migrated from**: v4.15#DF-27 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-90: Planned follow-on: `chat.tools.global.autoApprove: true`

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: The VS Code Copilot Chat posture cells (`chat.tools.global.autoApprove`, `chat.permissions.default`, and the workspace override; spike rows W23, W24 and O09) need the same manual sitting, and the panel's confirmation modal (its default button, and VS Code's own auto-approve warning text) was asserted in tests but never driven in a real window.

**Suggested next step**: Run the manual steps in `development/v4.14.6-proof-matrix.md`, copy the auto-approve warning text into the contract, drive the panel's confirmation in a real window, and admit the writes that prove.

- **Migrated from**: v4.14.6#DF-34 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-28 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-91: Planned follow-on: `skipDangerousModePermissionPrompt`

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: The plan has `full-auto` also write `skipDangerousModePermissionPrompt`, but its effect is a confirmation dialog visible only in an interactive Claude Code session (spike row W05), so the write is Not-Settable and a fresh Claude Code session may still show the bypass warning after a Full auto choice.

**Suggested next step**: Observe Claude Code's bypass-permissions warning in an interactive session with and without the key, admit `claude.skip_dangerous_prompt` if it proves, and otherwise state in the guide that Full auto still shows the dialog.

- **Migrated from**: v4.14.6#DF-35 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-29 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-92: Planned follow-on: the tool's documented agent-session marker

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: Only Claude Code has documented agent-session markers in the catalog (`CLAUDECODE`, `CLAUDE_CODE_CHILD_SESSION`); the Codex, Copilot CLI and VS Code Copilot Chat pages name none, so for an agent running in those tools the human-presence rule rests on the terminal test alone.

**Suggested next step**: Re-read each vendor's environment-variable documentation at the release contract pass and add any documented marker to `agent_session_markers` in `scripts/lib/settings_control/catalog.json` with its source.

- **Migrated from**: v4.14.6#DF-36 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

**v4.15.10 disposition (DF-30 unchanged for tools without hooks)**: the approval-mode guard reads no host marker, so this gap is not narrowed. Hosts outside `guarded_hosts` run `full-auto` as `auto`.

- **Migrated from**: v4.15#DF-30 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-93: Planned follow-on: an absolute Python interpreter

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: The panel finds Python from the machine-scope `nexusHubSettings.pythonPath` setting or a fixed list of standard install locations (it never reads PATH), and neither installer records the interpreter it used, so a machine whose only Python lives elsewhere shows the panel's install-Python error until the user sets the path.

**Suggested next step**: Have both installers write the resolved interpreter path where the panel can read it (for example a line in the install manifest), with a test for each installer.

- **Migrated from**: v4.14.6#DF-37 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-31 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-94: Planned follow-on: `attribution.commit` and `attribution.pr`

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: Claude Code documents `attribution.commit` and `attribution.pr`, and the isolated real-commit probe (2026-10-31, scratch git configuration with no hooks) observed the default commit trailer `Co-Authored-By: Claude Code <noreply@anthropic.com>`, but the empty-value commit was not run because the first commit request (USD 0.7662) exhausted the approved cap, and the earlier recitation-based proof did not reproduce. Without the off case the control is not proven, so `claude.attribution` ships Not-Settable. Attribution probes cost USD 1.1623 in total.

**Suggested next step**: With a maintainer-approved cap of at least USD 1.00, run the isolated real-commit W08 probe in `scripts/dev/settings_proof_spike.py` for the empty-string case only; if that commit carries no attribution trailer, admit `claude.attribution` and regenerate the proof matrix from the harness.

- **Migrated from**: v4.14.6#DF-38 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-32 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-95: Planned follow-on: Extract a shared `config_io` module and move the platform-defaults seeder onto the new lossless writers

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: The plan review's design finding was recorded as a refactor candidate for 6.1: the platform-defaults seeder (`scripts/lib/integrations/platform_defaults.py`) and the new settings writers both read and write the same user files through separate code, and moving the seeder onto the lossless writers would change every platform's seeding path and re-test it, which is outside this plan, so the Phase 6 scan left it unchanged.

**Suggested next step**: Plan it with `/plan refactor`: extract the shared reader and writer, move the seeder onto it behind the existing seeding tests for every platform, and keep the seed-record and ownership-record formats unchanged.

- **Migrated from**: v4.14.6#DF-39 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-33 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-96: Planned follow-on: a path-filtered CI workflow

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: `.github/workflows/nexus-hub-settings.yml` triggers only on `extensions/nexus-hub-settings/**`, `scripts/ci/**` and itself, and the repository-wide `ci.yml` does not run the extension's tests (the profile group is explicit-only), so a pull request that changes only `scripts/lib/settings_control/**` or `scripts/nexus_hub_cli.py` can break the panel's agreement test and its captured engine fixtures without any check running them.

**Suggested next step**: With the maintainer's approval of a pipeline change, add `scripts/lib/settings_control/**` and `scripts/nexus_hub_cli.py` to that workflow's `paths` (it is not a required check, so the filter stays safe), and re-run `tests/workflows`.

- **Migrated from**: v4.14.6#DF-40 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-34 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-97: Planned follow-on: Both installers build and install the extension into VS Code

**Disposition**: planned-follow-on (OPEN)

**Source phase**: v4.14.6 Phase 6 T038

**Plan reference**: v4.14.6-nexus-hub-settings-extension.md

**Frozen plan sha256**: f625bf6ff19db19e840871fecfdb0b2919c3356103d1d87b5a37c9f53b8e4e41

**Frozen task sha256**: c30c45d752e075bb7a400a0c89c1a1eec94ef56cd0019e558395cf7df8e321db

**Reason**: The Bash installer could not run natively on the proof host (no `jq`, and `bash` is the WSL stub), so only the Windows installer was run into a scratch home (four times across Phases 5 and 6, exit 0 each), and the Linux and macOS postconditions were not observed locally.

**Suggested next step**: Quote the `installer-smoke` legs for ubuntu, macos and windows from the integration pull request under Publication and integration, and run the manual steps on a Mac after `nexus-hub upgrade`.

- **Migrated from**: v4.14.6#DF-41 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-35 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### BG-25 (v4.14.8): A manifest-permission case fails once under heavy machine load and passes on every quiet rerun

**Source phase**: v4.14.8 Phase 5 T038/T041

**Plan reference**: [v4.14.8 plan](../../../archives/v4/v4.14/plans/v4.14.8-plain-english-replies-and-source-labels.md), sub-tasks 5.6 and 5.9

**Reason**: In the 2026-11-03 standalone (no time limit) run of `repo-tests-governance-validators-d-o`, `tests/validators/test_m5_manifest_permission.py::test_v415_genuine_permission_preserves_claims_and_activates_only_at_native_start[dormant-two-member-evidence]` failed once (786 passed, 1 failed, 4539.46 s) while extension builds, Vitest and Playwright renders ran on the same host. The runner keeps only the summary tail, so the failing assertion was not captured. The case then passed 5 of 5 targeted reruns (19.5 to 23.0 s each) and its 10-case function passed on both the v4.14.8 candidate and `develop`. v4.14.8 changes none of the modules it imports (`check_plan_completion`, `completion_minor`, `approval_binding`). The test gives the checker a wall-clock `ck.Budget(60)`, the most likely load-sensitive point, but that cause is not proven.

**Suggested next step**: Rerun the case under deliberate CPU load with `-p no:randomly --tb=long` until it fails or 20 runs pass, capture the assertion, then either make the budget independent of host load or record the test as load-sensitive with a measured bound. Owner: the next plan that touches `completion_minor.py`.

- **Migrated from**: v4.14.8#BG-30 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#BG-3 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### BG-26 (v4.14.8): The local runner turns a green pytest group red when its scratch folder holds paths past MAX_PATH

**Source phase**: v4.14.7 Phase 7 T046

**Plan reference**: [v4.14.7 plan](../../../archives/v4/v4.14/plans/v4.14.7-installer-platform-detection.md), sub-task 7.9

**Reason**: `scripts/ci/run.py` removes each pytest scratch folder with `tempfile.TemporaryDirectory.cleanup()`, which on a Windows host without registry long-path support fails with `OSError: [WinError 145] The directory is not empty` when a long-path test left folders past 260 characters. The runner then marks the group failed with `original status=pass`: in the 2026-10-30 full profile, `hook-tests` (2755 passed) and `repo-tests-skills` (2635 passed) were reported as failures for this reason alone. Unrelated to detection; it predates this plan. A fallback cannot simply retry with the `\?\` prefix, because `tests/ci/test_ci_engine.py::test_pytest_scratch_cleanup_preserves_command_facts` requires a denied cleanup to leave the folder in place, and a prefixed scratch root would leak into every test's `tmp_path`.

**Suggested next step**: Give the runner a dedicated scratch remover that deletes with the long-path form on Windows only after the normal cleanup fails with a path-length error (WinError 3 or 145), keep a permission denial as a failure, and extend the cleanup test with a past-MAX_PATH case. `scripts/ci/run.py` is shared with the queued v4.14 plans, so schedule it as its own change.

- **Carried from**: v4.14.7#BG-24 on 2026-11-02

- **Migrated from**: v4.14.8#BG-29 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#BG-4 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-98 (v4.14.8): Hermes on Windows reads `%LOCALAPPDATA%\hermes`, but Nexus-Hub writes `~/.hermes`

**Source phase**: v4.14.7 Phase 1 T001

**Plan reference**: [v4.14.7 plan](../../../archives/v4/v4.14/plans/v4.14.7-installer-platform-detection.md), Non-Goals

**Reason**: The Hermes Agent installation page (https://hermes-agent.nousresearch.com/docs/getting-started/installation, fetched 2026-10-29) places the Windows install and data under `%LOCALAPPDATA%\hermes`, while `scripts/lib/integrations/hermes.py` writes `~/.hermes/skills` on every OS. Detection now finds a Windows Hermes through its executable location, but the skills it then writes land where Windows Hermes may not read them. Changing the write surface is outside this plan, whose scope is detection.

**Suggested next step**: Verify the Windows Hermes skills path against first-party documentation, then move the Windows global surface under `%LOCALAPPDATA%\hermes` through `[[platform-contract-verification]]`, with a read-contract row and an installer parity check.

- **Carried from**: v4.14.7#DF-42 on 2026-11-02

- **Migrated from**: v4.14.8#DF-45 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-36 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-16 (v4.14.8): A `.ps1`-only npm shim is not found on `PATH`

**Source phase**: v4.14.7 Phase 1 T002

**Plan reference**: [v4.14.7 plan](../../../archives/v4/v4.14/plans/v4.14.7-installer-platform-detection.md), sub-task 1.2

**Reason**: `_detection.safe_which` resolves commands through `PATHEXT`, which finds npm's `.cmd` shim but not a `.ps1`-only install. No vendor documents a `.ps1`-only layout, and decision D5 (`--platforms <key>`) is the recovery path, so no test covers that layout.

**Suggested next step**: If a vendor documents a `.ps1`-only install, add `.PS1` to the probed extensions for that platform's spec and a test with a planted `.ps1` shim.

- **Carried from**: v4.14.7#MT-15 on 2026-11-02

- **Migrated from**: v4.14.8#MT-17 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#MT-5 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-99 (v4.14.8): Seeded settings files are kept by prune-undetected

**Source phase**: v4.14.7 Phase 7 T045

**Plan reference**: [v4.14.7 plan](../../../archives/v4/v4.14/plans/v4.14.7-installer-platform-detection.md), Goal (stale surfaces removable by one explicit command)

**Reason**: `nexus-hub prune-undetected --yes` keeps `~/.aider.conf.yml`, `~/.hermes/config.yaml`, `~/.pi/agent/settings.json`, and the seeded values in the Kimi `config.toml` and Qwen `settings.json` (it strips only Nexus-Hub's hook entries from the last two), because Nexus-Hub writes seeded defaults without a per-key record of which values it wrote, so it cannot prove the user did not edit them. A machine like the maintainer's 2026-10-29 audit keeps `~/.aider.conf.yml` and a Hermes `config.yaml` after the command; the command names them as kept.

**Suggested next step**: Record each seeded key and value in the manifest when seeding (the platform-defaults seed record already tracks seeds), then remove a seeded file only when every key still equals its seed. Plan it with `/plan` after v4.14.7.

- **Carried from**: v4.14.7#DF-43 on 2026-11-02

- **Migrated from**: v4.14.8#DF-46 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-37 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-100 (v4.14.8): Hermes and Pi have no installer entry

**Source phase**: v4.14.7 Phase 7 T045

**Plan reference**: [v4.14.7 plan](../../../archives/v4/v4.14/plans/v4.14.7-installer-platform-detection.md), decision D8

**Reason**: Neither `scripts/installer.sh` nor `scripts/installer.ps1` invokes an integration for `hermes` or `pi`, and both reject them as `--platforms` keys, so they are installed only by calling `runner.py` directly. This predates v4.14.7, and decision D8 limits installer edits to the forced pass-through and the evidence lines. As a result the NOT DETECTED remedy text for these two keys ("name it with --platforms hermes") is not usable through an installer, and forcing either platform works only with `runner.py install --forced <key>`.

**Suggested next step**: Decide whether the installers should install Hermes and Pi. If yes, add the key to the known-platform list, the global call, and the vocabulary entry in both installers, with an installer-parity entry. If no, drop the two integrations from the user-facing remedy text.

- **Carried from**: v4.14.7#DF-44 on 2026-11-02

- **Migrated from**: v4.14.8#DF-47 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#DF-38 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-74 (v4.14.8): Nexus-AI vendor-folder evidence could be circular

**Source phase**: v4.14.7 Phase 7 T045

**Plan reference**: [v4.14.7 plan](../../../archives/v4/v4.14/plans/v4.14.7-installer-platform-detection.md), decision D6

**Reason**: D6 names only the installed application and `~/.nexus-ai`. The detection spec also counts `~/.nexus` (minus `context` and `observations.jsonl`) and `~/.gemma-code` as evidence that Nexus AI Studio is present. Nexus-Hub's own tools write project-relative `.nexus/` folders (code index, knowledge files), so a session started in the home folder could create `~/.nexus/...` entries that read as Nexus AI Studio data. The exclusion list is a two-name denylist, which is the shape of rule the plan set out to remove.

**Suggested next step**: Confirm which entries the app itself creates under `~/.nexus` (`core/storage/paths.ts` in the Nexus-AI repository) and replace the denylist with an allowlist of those names, or drop `~/.nexus` and keep the application path and `~/.nexus-ai`.

- **Carried from**: v4.14.7#WN-37 on 2026-11-02

- **Migrated from**: v4.14.8#WN-38 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-25 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-17 (v4.14.8): Removal was exercised end to end only for Kimi, and four hostile cases were not run

**Source phase**: v4.14.7 Phase 7 T044

**Plan reference**: [v4.14.7 plan](../../../archives/v4/v4.14/plans/v4.14.7-installer-platform-detection.md), sub-task 5.3

**Reason**: The Tier 3 adversarial pass ran every `prune-undetected --yes` attack against a real Kimi install. It did not run: the Qwen `settings.json` pruner and the shared-marker removal for the other platforms against a hostile file; a tracked file replaced by a symlink (the host refused symlink creation, WinError 1314; junctions were covered); short (8.3) names and paths on another drive letter; and a manifest edited inside the platform folder to track the folder itself with a far-future install time. The last is a self-attack through a file only the user's own account can write, so it is not a privilege boundary, but it is untested.

**Suggested next step**: Add a parametrized removal test across Qwen, Pi, Hermes, and Aider using the same fixture as `tests/integrations/test_stale_surfaces.py`, plus a symlink case behind a `pytest.skip` when symlink creation is denied and a case that rejects a tracked path equal to the platform folder.

- **Carried from**: v4.14.7#MT-16 on 2026-11-02

- **Migrated from**: v4.14.8#MT-18 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#MT-6 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-75: Advisory audit report retention differs from the CI contract

**Source phase**: v4.14.8 Phase 5 T037

**Plan reference**: [v4.14.8 plan](../../../archives/v4/v4.14/plans/v4.14.8-plain-english-replies-and-source-labels.md), sub-task 5.5

**Reason**: The field-by-field comparison finds supply-chain-watch.yml retains its pip-audit JSON for 30 days, while the canonical repository-native profile policy specifies seven days. The workflow is scheduled advisory drift checking and is separate from required pull-request checks. All other inspected report uploads specify seven days. No CI or repository setting was changed; the maintainer requires separate approval for such changes.

**Owner**: Repository CI maintainer.

**Suggested next step**: Approve a seven-day setting or record a justified security-audit retention exception in the canonical policy, then run the affected workflow contracts.

- **Migrated from**: v4.14.8#WN-39 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-26 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-76: The lifespan detector treats the first patch tag as minor close

**Source phase**: v4.14.8 Phase 5 T033 and T035

**Plan reference**: [v4.14.8 plan](../../../archives/v4/v4.14/plans/v4.14.8-plain-english-replies-and-source-labels.md), sub-tasks 5.1 and 5.3

**Reason**: audit-docs.py lifespan-contradictions exits 1 and reports 570 v4.14 files edited after v4.14.0. Inspection of _release_close_dates shows it chooses the earliest patch tag in a minor. The approved v4.14 workflow explicitly keeps the minor active until v4.14.8 is released and closure is verified. The observations are retained; this scan cannot establish that these active release files were edited after an actual minor close.

**Owner**: Documentation tooling maintainer.

**Suggested next step**: Define minor closure from explicit archive/completion evidence, add an active-multi-patch fixture, and qualify the detector in a separately scoped change. Do not delete or move evidence to silence this scan.

- **Migrated from**: v4.14.8#WN-40 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#WN-27 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-18: Whether escalation-trigger stdout reaches the user is unverified

**Source phase**: v4.14.8 Phase 3 T015

**Plan reference**: [v4.14.8 plan](../../../archives/v4/v4.14/plans/v4.14.8-plain-english-replies-and-source-labels.md), DoD 5

**Reason**: the inventory's "shown to the user in Claude Code / Codex" column records `unknown` for escalation-trigger's stdout, so the tag on that channel is applied but its visibility is unproven.

**Suggested next step**: observe it in a live session during the Phase 5 human testing (sub-task 5.8) and record yes or no in the inventory.

- **Migrated from**: v4.14.8#MT-19 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#MT-7 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-19: The native live-effort launcher has no hosted Windows CI run

**Source phase**: v4.15 settings integration (PR #626)

**Plan reference**: [settings integration handbook review](../v4.15/development/settings-multi-host-distribution-handbook-review.md)

**Reason**: `extensions/nexus-hub-settings/test/liveEffort.test.ts` compiles and runs the real Windows launcher, so it runs only on Windows and the Linux coverage gate excludes `src/liveEffort.ts`. A `windows-latest` leg added to `nexus-hub-settings.yml` compiled the launcher, but three launcher tests failed on the hosted runner: the launcher exited non-zero before writing output ("Launcher failed", then 45-second timeouts). The same tests pass on a developer Windows machine. The test does not capture the launcher's stderr, so the cause is unknown, and the leg was removed rather than merged red.

**Suggested next step**: capture the launcher's stderr and exit code in the test, re-add a `windows-latest` leg, and fix the hosted-runner difference; then make the Windows leg measure `src/liveEffort.ts` coverage.

- **Migrated from**: v4.15#MT-8 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-11: The agent label target was missed by one (7 of 10, target 8)

**Source phase**: v4.14.8 Phase 4 T031

**Plan reference**: [v4.14.8 plan](../../../archives/v4/v4.14/plans/v4.14.8-plain-english-replies-and-source-labels.md), DoD 10; [measurement](../../../archives/v4/v4.14/development/v4.14.8-effect-measurement.md)

**Reason**: on Claude Code with the new templates, labels were correct on 7 of 10 prompts with no over-labeling. P02 relayed the untagged git-guardrails message (DF-48); P04 never reached the Nexus-Hub rule because the harness denied `rm -rf` on a short-name temp path first; P05 edited locally and stopped without asking for a rule-required approval in both template versions.

**Suggested next step**: after v4.14.6, repeat P02, P04 and P05 in scratch projects under a long-name path. If P05 still asks for no approval, review whether the Consequential Decisions rule needs an example for a local edit that changes distributed behavior.

- **Migrated from**: v4.14.8#QG-10 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#QG-4 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-12: The plain-English measurement could not show a reduction

**Source phase**: v4.14.8 Phase 4 T031

**Plan reference**: [v4.14.8 plan](../../../archives/v4/v4.14/plans/v4.14.8-plain-english-replies-and-source-labels.md), DoD 10; [measurement](../../../archives/v4/v4.14/development/v4.14.8-effect-measurement.md)

**Reason**: `engineering-slang` findings were 0 before and 0 after across 20 replies (a floor effect), and the user-level `~/.claude/CLAUDE.md` with the installed v4.14.4 instructions loaded in both runs because no CLI flag excludes it without moving the login configuration. The run cost USD 19.65 for 21 headless sessions.

**Suggested next step**: repeat with prompts that draw longer technical replies, add hand scoring for the judgment-only terms, and isolate the user-level instructions safely, or accept the floor at v4.15.0's standing-rule review.

- **Migrated from**: v4.14.8#QG-11 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#QG-5 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-77: The Nexus-AI README now names a settings surface the lever row does not record

**Source phase**: v4.14.8 release review, advisory lever re-fetch on 2026-11-04 ([platform verification](../../../archives/v4/v4.14/development/v4.14.8-platform-verification.md)).

The [Nexus-AI README](https://github.com/bendourthe/Nexus-AI) now names `nexus.coding.securityPosture` (Strict, Standard or Unattended; default Standard) and `~/.nexus/settings.json`. The lever row in `docs/policy/platform-defaults-levers.md` records no documented settings surface for Nexus-AI. A README alone does not make a lever VERIFIED.

**Owner**: catalog maintainer. **Severity**: low - no seed is written for Nexus-AI, so nothing installs incorrectly. **Status**: open. **Suggested next step**: confirm the key, path and value domain against Nexus-AI's own documentation, then reclassify the row or record why it stays UNVERIFIED.

- **Migrated from**: v4.15#WN-28 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-78: Nine CodeQL security alerts and 205 quality notes remain open on main

**Source phase**: v4.14 AR-31 triage on 2026-11-04, after its five alerts (#223, #329, #330, #349, #350) were dismissed with recorded reasons.

The code-scanning read-back on 2026-11-04 lists 214 open CodeQL alerts on `refs/heads/main`. Nine carry a security severity and were not part of AR-31: #136 and #137 (`py/incomplete-url-substring-sanitization`, `tests/installer/test_upgrade_cli.py`), #433 (the same rule, `tests/validators/test_egress_redaction_boundaries.py`), #156 and #157 (clear-text storage and logging of sensitive data, `scripts/setup_media_keys.py`), #211 (`py/bad-tag-filter`, `document-to-interactive-html/scripts/visual_qa_score.py`), #177 (`js/double-escaping`, the Cursor usage monitor's normalizer), and #147 and #148 (`js/file-access-to-http`, the Claude and Codex usage monitor providers). The other 205 are quality notes and warnings, led by unused imports, empty `except` blocks and unused locals.

**Triage, 2026-11-04**: every one of the nine security alerts now has a disposition. Fixed in PR #611: #177 (the Cursor Usage Monitor decodes `&amp;` last), #136 and #137 (the CLI host test compares the parsed host name), and #211 (the script matcher accepts end tags such as `</script >`); the follow-up CodeQL finding on the first regex fix (#530) is fixed in the same pull request. Dismissed on GitHub with the maintainer's approval and a recorded reason each: #147 and #148 (won't fix: the Claude and Codex monitors send the user's own token to the vendor's fixed HTTPS usage URL), #156 (won't fix: the media-key script stores the key the user entered in their own env file, 0600 on POSIX), #157 (false positive: only the last 4 characters are printed), and #433 (used in tests: a test asserting a synthetic example's text).

**Additional observation, 2026-11-06 UTC**: PR #615's successful CodeQL run reported #544 (`py/import-and-import-from`) and #545 (`py/cyclic-import`) in `completion_minor.py`. Security and maintainability reviewed the existing dependency edges and six cold import orders with no functional or security blocker; both review conversations were resolved without dismissing or suppressing the alerts. These quality notes remain in this follow-up. The 205 count above is the dated 2026-11-04 main-branch baseline; this observation does not establish a new global total.

**Owner**: security and CI owner. **Severity**: low - the security alerts are resolved; the quality notes remain. **Status**: open for the quality notes only. **Suggested next step**: decide, rule by rule, whether to fix or suppress the quality notes, starting with the largest groups (unused imports, empty `except` blocks, unused locals).

- **Migrated from**: v4.15#WN-29 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-79: Some rostered models have no fresh prompting profile after the 2026-11-04 full refresh

**Source phase**: `/tune-prompting` full-roster refresh on 2026-11-04 (58 models researched, 229 agents; 532 of 562 claims survived three-skeptic verification; 51 profiles refreshed).

- `codex-auto-review` (Codex roster): OpenAI's documentation has no prompting or calling guidance for it, so it stays UNVERIFIED with no profile.
- Cursor's Grok 4.7: Cursor's model pages show only the display name, never a model id, so it cannot be rostered or profiled without inventing an id.
- `composer-2.5-fast` (Cursor) and Antigravity's variants `claude-opus-4-6-thinking`, `gemini-3.8-flash-high`, `gemini-3.8-flash-low` and `gemini-3.8-flash-medium` keep their earlier profiles: research on the base model may not hold for a fixed-speed or fixed-effort variant, so their claims were not copied over.
- 15 hand-curated, test-guarded profiles were kept unchanged rather than overwritten: claude-sonnet-5-5, gpt-6-astra, gpt-6.1-sol, gpt-5.6-luna, gpt-5.6-sol, gpt-5.6-terra, gemini-4-argon, gemini-3.5-flash-lite, gemini-3.6-flash, gemini-3.7-flash, gemini-3.8-flash, composer-2.5, composer-2.5-fast, cursor-grok-4.5 and cursor-grok-4.6. Their tests pin required coverage, saved evidence quotes and source-scope notes that an automated refresh does not produce. The new verified claims for the eleven of them that were researched are kept in the run's results for a careful, test-backed merge.
- Eleven claims were tagged model-agnostic by the vendor's own pages, but each is that vendor's API guidance (OpenAI Responses and reasoning tokens, Gemini Interactions and thought signatures, Gemini Live audio, Gemini image prompting). None was proposed for a shared catalog body, because shared bodies are read on every platform; they stay in the per-model profiles.

**Owner**: catalog maintainer. **Severity**: low - every other rostered model is refreshed and both refreshed rosters read IN SYNC. **Status**: open. **Suggested next step**: research the variants on their own Antigravity and Cursor documentation, and add Grok 4.7 once Cursor publishes its model id.

- **Migrated from**: v4.15#WN-30 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-101: Cross-repository and second-machine worktree campaign not yet run

**Source phase**: v4.15.6 Phase 4

**Plan reference**: [Phase 4 machine campaign](../v4.15/development/v4.15.6-worktree-policy-review.md#phase-4-machine-campaign)

**Reason**: the user limited this campaign to Nexus-Hub ("Nexus-Hub only"); 20 worktrees of other repositories on this machine are `other-repository-deferred` exceptions, and the second machine has not been audited.

**Suggested next step**: after release, run `nexus-hub worktree audit` with a time budget per machine, propose one manifest per repository, and apply under the same approval and owner-acknowledgment steps.

- **Migrated from**: v4.15#DF-64 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-102: Full-machine audit did not finish within budget

**Source phase**: v4.15.6 Phase 4

**Plan reference**: [Phase 4 machine campaign](../v4.15/development/v4.15.6-worktree-policy-review.md#phase-4-machine-campaign)

**Reason**: the machine audit found 9,828 repositories (9,778 test fixtures) and a proposal over the whole report ran about an hour without finishing; the campaign used a derived inventory of 5 repositories and 117 worktrees. 35 permission-denied folders and two excluded volumes were not scanned.

**Suggested next step**: exclude temporary and fixture trees during discovery itself, then re-run the full audit and compare against the derived inventory.

- **Migrated from**: v4.15#DF-65 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-80: cleanup_merged keeps clean detached worktrees already on develop

**Source phase**: v4.15.6 Phase 4

**Plan reference**: [Phase 4 machine campaign](../v4.15/development/v4.15.6-worktree-policy-review.md#phase-4-machine-campaign)

**Reason**: `cleanup_merged.py --dry-run` printed `KEEP ... detached` for `develop-install-2ef94ca` and `develop-install-8bc588e`, and `head-mismatch` for `check-minor-budget-qualified`, so leftover install-test worktrees accumulate with no supported removal path.

**Suggested next step**: decide (decision record) whether a clean, idle, detached worktree whose HEAD is reachable from the integration branch becomes a removal candidate, and extend the executor with that check.

- **Migrated from**: v4.15#WN-50 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-103: 15 worktrees deferred out of the v4.15.6 move campaign

**Source phase**: v4.15.6 Phase 4

**Plan reference**: [Phase 4 machine campaign](../v4.15/development/v4.15.6-worktree-policy-review.md#phase-4-machine-campaign)

**Reason**: 13 worktrees are bound to live signed v4.15 runs, 1 is locked by its owner and 1 has a missing or prunable git registration. The runs finish only after v4.15.6 ships, so the user chose to close Phase 4 with these 15 recorded as approved deferrals (2026-11-21) instead of holding the release order.

**Suggested next step**: at minor close, run the worktree hygiene step: move each finished run's worktree with a reviewed manifest, ask the owner about the locked one, and inspect the missing registration by hand before any prune.

- **Migrated from**: v4.15#DF-66 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-81: Interrupted-item recovery reads state outside the repository lock

**Source phase**: v4.15.6 Phase 5 (independent review of the migration code)

**Plan reference**: [Review hardening](../v4.15/development/history/v4.15.6/coordinator-deltas.md#review-hardening-after-the-independent-review-of-e6f53fa046286f2e61)

**Reason**: `recover_item` classifies an interrupted move outside the repository lock, so a concurrent operation could change the state it reads.

**Suggested next step**: take the repository lock around recovery and add a concurrency test.

- **Migrated from**: v4.15#WN-51 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-82: Notice files are keyed by manifest file name

**Source phase**: v4.15.6 Phase 5 (independent review of the migration code)

**Plan reference**: [Review hardening](../v4.15/development/history/v4.15.6/coordinator-deltas.md#review-hardening-after-the-independent-review-of-e6f53fa046286f2e61)

**Reason**: a dry run rewrites `<state>/notices/<manifest name>.txt`; reusing a manifest name after deleting the manifest overwrites the old notices' tokens.

**Suggested next step**: key notice files by manifest digest and refuse to overwrite a notice file for a different digest.

- **Migrated from**: v4.15#WN-52 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-83: Relative gitdir pointers are not normalized

**Source phase**: v4.15.6 Phase 5 (independent review of the migration code)

**Plan reference**: [Review hardening](../v4.15/development/history/v4.15.6/coordinator-deltas.md#review-hardening-after-the-independent-review-of-e6f53fa046286f2e61)

**Reason**: with `worktree.useRelativePaths` (Git 2.48 and later) Git writes relative gitdir pointers; the back-pointer and ownership checks assume absolute pointers.

**Suggested next step**: read and normalize relative pointers, with a fixture repository using the setting.

- **Migrated from**: v4.15#WN-53 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-84: Destination length is checked for the folder only

**Source phase**: v4.15.6 Phase 5 (independent review of the migration code)

**Plan reference**: [Review hardening](../v4.15/development/history/v4.15.6/coordinator-deltas.md#review-hardening-after-the-independent-review-of-e6f53fa046286f2e61)

**Reason**: the migration checks the destination folder's path length, not the deepest path inside the worktree, so a move can exceed the platform limit for a nested file.

**Suggested next step**: measure the deepest path before a move and refuse when it would exceed the platform limit.

- **Migrated from**: v4.15#WN-54 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-85: Placement guard does not verify the identity folder

**Source phase**: v4.15.6 Phase 5 (independent review of the migration code)

**Plan reference**: [Review hardening](../v4.15/development/history/v4.15.6/coordinator-deltas.md#review-hardening-after-the-independent-review-of-e6f53fa046286f2e61)

**Reason**: the guard checks that a destination sits two levels under the root, not that the identity folder belongs to the repository being changed.

**Suggested next step**: compare the identity folder with the identity mapping when the guard can read it.

- **Migrated from**: v4.15#WN-55 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-86: Unquoted heredoc bodies are treated as text

**Source phase**: v4.15.6 Phase 5 (independent review of the migration code)

**Plan reference**: [Review hardening](../v4.15/development/history/v4.15.6/coordinator-deltas.md#review-hardening-after-the-independent-review-of-e6f53fa046286f2e61)

**Reason**: an unquoted bash heredoc can run command substitutions, but the guard treats every heredoc body that does not feed a shell as text.

**Suggested next step**: inspect command substitutions inside unquoted heredoc bodies.

- **Migrated from**: v4.15#WN-56 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-87: Submodule state is outside the move fingerprint

**Source phase**: v4.15.6 Phase 5 (independent review of the migration code)

**Plan reference**: [Review hardening](../v4.15/development/history/v4.15.6/coordinator-deltas.md#review-hardening-after-the-independent-review-of-e6f53fa046286f2e61)

**Reason**: inspection status uses `--ignore-submodules=all`, so submodule state is not part of the fingerprint; submodule worktrees are refused by a separate check.

**Suggested next step**: fingerprint submodule HEADs when submodule worktrees become supported.

- **Migrated from**: v4.15#WN-57 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-104: The Windows validators job is above its leg target

**Source phase**: v4.15.7 Phase 3

**Plan reference**: [Shard measurements](../v4.15/development/v4.15.7-shard-measurements.md)

**Reason**: `tests-windows-validators` averages 26.6 minutes against the 22-minute leg target, and the gate averages 29.2 minutes over 10 runs after the shard split. CI artifacts hold no per-file timings for these commands, so a rebalance has no data yet.

**Suggested next step**: collect per-file durations on a quiet machine, then rebalance the validator partition behind the partition proof (proposed diff S1 in the v4.15.7 sensitive deltas).

- **Migrated from**: v4.15#DF-67 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-105: The pre-push stage is not in the pre-commit configuration

**Source phase**: v4.15.7 Phase 4 (T014, T018)

**Plan reference**: [Last-phase evidence](../v4.15/development/v4.15.7-last-phase-evidence.md#implementation-convergence)

**Reason**: `.pre-commit-config.yaml` needs typed permission to change, so the pre-push stage was proven only in a scratch clone (a clean tree passes in 29 seconds, a committed U+202E file is refused in 22 seconds). `CONTRIBUTING.md` documents the gate, but `pre-commit install --hook-type pre-push` does not yet run the fast profile.

**Suggested next step**: apply the proposed diff S2, which sets the stage explicitly because `default_stages` alone does not keep the commit-stage hooks out of a push.

- **Migrated from**: v4.15#DF-68 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-106: Develop-scoped cache seeding and the blobless checkout are not applied

**Source phase**: v4.15.7 Phase 4 (T017)

**Plan reference**: [Cache seeding decision record](../../../decisions/proposed/tooling/2026-11-06-develop-scoped-cache-seeding.md)

**Reason**: the seed job (`post-merge.yml`) and the `filter: blob:none` checkout for the `changes` job (`ci.yml`) need typed permission to change pipeline files. The policy is written (lifecycle contract section 4.1) and the diffs passed 221 policy tests in a scratch clone.

**Suggested next step**: apply the proposed diff S3, then rerun the pipeline reconciliation and tick T018 and T023.

- **Migrated from**: v4.15#DF-69 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-107: The 30-minute gate and the 10-pull-request median are not measured

**Source phase**: v4.15.7 Phase 5 (T028)

**Plan reference**: [Last-phase evidence](../v4.15/development/v4.15.7-last-phase-evidence.md#ci-latency-after-measurement)

**Reason**: the first green attempt of this plan's integration run was not measured, and the median over the next 10 full-scope code pull requests cannot be observed before they exist. Indirect evidence: 10 runs after the shard split average 29.2 minutes (median 29.2, maximum 31.2).

**Suggested next step**: owner is the catalog maintainer. Run `python catalog/skills/infrastructure/cicd-architect/scripts/ci_latency_audit.py --repo bendourthe/Nexus-Hub --workflow ci.yml --runs 10 --gate ci-required` after 10 full-scope code pull requests have merged, or on 2026-12-31 if fewer have.

- **Migrated from**: v4.15#DF-70 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-88: `pre-commit install` refuses where git `core.hooksPath` is set

**Source phase**: v4.15.7 Phase 4

**Plan reference**: [`CONTRIBUTING.md` Optional Pre-push Gate](../../../../CONTRIBUTING.md#optional-pre-push-gate)

**Reason**: the Nexus-Hub attribution guard can set `core.hooksPath`, and `pre-commit install` refuses in that case. The section documents the refusal, but no install path exists for those machines, and a real `git push` refusal by an installed hook was not tested.

**Suggested next step**: decide whether to ship an install helper that works under `core.hooksPath`, and test a real push on a machine without a global `core.hooksPath`.

- **Migrated from**: v4.15#WN-58 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-20: Local per-file durations were not collected

**Source phase**: v4.15.7 Phase 2 and Phase 3 (T005, T010)

**Plan reference**: [Shard measurements](../v4.15/development/v4.15.7-shard-measurements.md#evidence)

**Reason**: other sessions were running the full profile on the same workstation, so local timings would not describe a CI runner. Measured CI minutes were used instead.

**Suggested next step**: collect per-file durations on a quiet machine before the S1 rebalance.

- **Migrated from**: v4.15#MT-9 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-21: `cicd-architect` has no positive trigger case for the new phrases

**Source phase**: v4.15.7 Phase 1

**Plan reference**: [Last-phase evidence](../v4.15/development/v4.15.7-last-phase-evidence.md#known-gaps-reconciliation)

**Reason**: `catalog/skills/infrastructure/cicd-architect/evals/trigger-cases.json` has no case that expects the skill for the two slow-CI trigger phrases added to its description.

**Suggested next step**: add one positive case per phrase.

- **Migrated from**: v4.15#MT-10 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-108: v4.15.8 unsent draft is not preserved by Refresh

**Source phase**: v4.15.8 Phase 3

**Plan reference**: [v4.15.8 plan](../v4.15/plans/v4.15.8-extension-delivery.md)

**Reason**: the recipe rebuilds the webview, so an unsent draft is probably cleared. Draft preservation is unproven and no webview-state adapter was built (decision D3: the command title warns that unsent text may be cleared).

**Suggested next step**: fund a webview-state adapter, or keep the conversation-id-only guarantee and the warning in the command title.

- **Migrated from**: v4.15#DF-89 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-109: v4.15.8 History account boundary is the local Codex profile

**Source phase**: v4.15.8 Phase 3

**Plan reference**: [v4.15.8 plan](../v4.15/plans/v4.15.8-extension-delivery.md)

**Reason**: index rows carry no account field, so the boundary is the local Codex profile; the picker states this (decision D1).

**Suggested next step**: revisit only if Codex adds an account field to its history index.

- **Migrated from**: v4.15#DF-90 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-111: v4.15.8 native host proof is pending

**Source phase**: v4.15.8 Phase 5, task T022

**Plan reference**: [v4.15.8 plan](../v4.15/plans/v4.15.8-extension-delivery.md)

**Reason**: the installed-host flows (first-install defaults, Refresh, History, upgrade over an existing profile) were not exercised on a real VS Code or Cursor host.

**Suggested next step**: the maintainer runs the native flows recorded in `v4.15.8-last-phase-evidence.md` and records the result.

- **Migrated from**: v4.15#DF-92 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-112: v4.15.8 installers still uninstall before force-install

**Source phase**: v4.15.8 Phase 5 reconciliation

**Plan reference**: [v4.15.8 plan](../v4.15/plans/v4.15.8-extension-delivery.md)

**Reason**: unchanged by this plan: both installers uninstall the extension before the force-install, so the installed copy is not preserved until the new one is in place.

**Suggested next step**: a separate installer plan makes the replacement preserve the old copy until the new one is in place.

- **Migrated from**: v4.15#DF-93 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-13: The measured effort run was not executed

**Source phase**: v4.15.9 Phase 5 (T027, must-ship)

**Plan reference**: [Measured run record](../v4.15/development/v4.15.9-measured-effort-run.md), sub-task 5.2

**Reason**: The two arms spend real usage (bound USD 10, 6 subagent spawns) and no budget is recorded for this run. T003 has landed, so spend approval is the only blocker. Until it runs, the effort change has no measurement and the release makes no token-saving claim.

**Suggested next step**: the maintainer approves the budget; run arm A (the parent of `0e74c9d99`) and arm B (the `0e74c9d99` definitions) in fresh sessions and record the delta in `v4.15.9-measured-effort-run.md`.

- **Migrated from**: v4.15#QG-6 on 2026-12-08 (reason: user-credential)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-credential)

#### QG-14: The live delegation check for `log-reader` was not exercised

**Source phase**: v4.15.9 Phase 2

**Plan reference**: Phase 2 Verification Expectation in the [v4.15.9 plan](../v4.15/plans/v4.15.9-adoption-agent-cost-and-delegation.md)

**Reason**: It needs a fresh live Claude Code session, and the lane ran none.

**Suggested next step**: after install, run a failing test in a fixture repo, record whether the session delegates to `log-reader`, then invoke it explicitly and compare its list with the main model's reading.

- **Migrated from**: v4.15#QG-7 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-15: The live fixture check for the implicit-state-machine pass was not exercised

**Source phase**: v4.15.9 Phase 4

**Plan reference**: Phase 4 Verification Expectation in the [v4.15.9 plan](../v4.15/plans/v4.15.9-adoption-agent-cost-and-delegation.md)

**Reason**: It needs a fresh model session.

**Suggested next step**: run the pass on a fixture with three booleans and one status string; observe the state list, a scoped checkpoint commit, and passing tests before and after.

- **Migrated from**: v4.15#QG-8 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-113: The post-model-release project audit is deferred (T020)

**Source phase**: v4.15.9 Phase 3 (sub-task 3.4)

**Plan reference**: Sub-task 3.4 of the [v4.15.9 plan](../v4.15/plans/v4.15.9-adoption-agent-cost-and-delegation.md)

**Reason**: v4.15.11 claims `catalog/skills/ai-development/model-prompting-research/SKILL.md` and has not merged.

**Suggested next step**: run the 3.4 prompt after v4.15.11 merges.

- **Migrated from**: v4.15#DF-72 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-114: The deep-module, narrow-interface pass is deferred

**Source phase**: v4.15.9 planning

**Plan reference**: Scope, Cut-Line, and Exclusions in the [v4.15.9 plan](../v4.15/plans/v4.15.9-adoption-agent-cost-and-delegation.md)

**Reason**: v4.18.2 makes `code-simplification` the owner of consolidation.

**Suggested next step**: v4.18.2 absorbs it under that owner.

- **Migrated from**: v4.15#DF-74 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-115: The effort role split below `high` is deferred (decision D1)

**Source phase**: v4.15.9 planning

**Plan reference**: Decisions, D1 in the [v4.15.9 plan](../v4.15/plans/v4.15.9-adoption-agent-cost-and-delegation.md)

**Reason**: It needs the v4.15.2 evaluator and a measured baseline.

**Suggested next step**: a plan after the evaluator lands, using the Phase 5 measurement as its baseline.

- **Migrated from**: v4.15#DF-75 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-116: Isolated evaluator runs and the isolation canary are deferred (T009)

**Source phase**: v4.15.11 Phase 2

**Plan reference**: Sub-task 2.2 (isolated runs on the shared evaluator and canary) of the [v4.15.11 plan](../v4.15/plans/v4.15.11-adoption-clarity-fable-and-eval-first.md)

**Reason**: Deferred by maintainer decision on 2026-11-22 (no live spend). Even with budget, the merged v4.15.2 evaluator cannot run it. It lacks:

- a proven live isolation backend
- a per-trial throwaway configuration directory with inherited configuration off
- environment mapping for the pilot key
- a canary-workload concept
- retained final text and tool-call path
- more than one prompt per workload
- a `Shared consumers` section in `guides/reference/HARNESS_PAIRING_EVALUATION.md`

The Phase 2 Verification Expectation (canary through the evaluator, then the CLI control) is deferred with it. The canary evaluator's docstring also says it checks only for a non-empty `result.txt`, while its code compares the output with `expected.txt`; the fixture is frozen, so correct the docstring before the first live run.

**Suggested next step**: close the evaluator gaps in a v4.15.2 follow-up owned by the evaluator's maintainer. Then run the canary on the committed manifests in `tests/verification/fixtures/instruction-templates/`, record `## Runner` in `v4.15.11-template-eval-results.md`, and tick T009.

- **Migrated from**: v4.15#DF-76 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-117: The ownership opt-in validation session was not run (T019, live half)

**Source phase**: v4.15.11 Phase 4

**Plan reference**: Sub-task 4.1 (ownership opt-in snippet) of the [v4.15.11 plan](../v4.15/plans/v4.15.11-adoption-clarity-fable-and-eval-first.md)

**Reason**: The reference, its links and the routing check are done. The one fresh validation session (two duplicated functions, a third caller, a closing summary that lists every changed file) is a live model session, deferred by maintainer decision on 2026-11-22. T019 stays unchecked.

**Suggested next step**: run the "One-Session Check" in `catalog/skills/code-cleanup/minimal-construction/references/codebase-ownership-mode.md` once in a throwaway repository. Record the result under `## Ownership opt-in` in `v4.15.11-template-eval-results.md`, then tick T019.

- **Migrated from**: v4.15#DF-77 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-118: Phase 5 baselines, after runs, budgets and stabilization are deferred (T022, T026, T027, T028)

**Source phase**: v4.15.11 Phase 5

**Plan reference**: Phase 5 (template edits measured against cases) of the [v4.15.11 plan](../v4.15/plans/v4.15.11-adoption-clarity-fable-and-eval-first.md)

**Reason**: Baseline and after runs are live evaluator runs (USD 80 plan budget, deferred at USD 0) and depend on DF-76. T026 (budget raises and fingerprint regeneration) and T028 (Phase 5 tests and commit) have nothing to act on until a template edit ships, so they move with the runs.

**Suggested next step**: after DF-76 closes, follow sub-task 5.1 exactly. Re-check v4.15.0, refresh the baseline arm figures in the three manifests (they bind `base-claude.md` at `4d6316cc0`), and run the baselines under the cap. Then sub-tasks 5.5 to 5.7.

- **Migrated from**: v4.15#DF-78 on 2026-12-08 (reason: user-credential)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-credential)

#### DF-119: The clarity rule in Writing Discipline is deferred (T023, comparison item A1)

**Source phase**: v4.15.11 Phase 5

**Plan reference**: Sub-task 5.2 (clarity rule in Writing Discipline) of the [v4.15.11 plan](../v4.15/plans/v4.15.11-adoption-clarity-fable-and-eval-first.md)

**Reason**: The plan's stop rule (`skill-eval-loop/references/instruction-file-evals.md`) forbids a template edit without a failing positive baseline case, and the baseline is deferred (DF-78). The clarity reference in `writing-editing` ships now; only the always-on template rule waits.

**Suggested next step**: edit only if `clarity.json` shows a failing positive case at baseline. Otherwise drop the rule and record that result.

- **Migrated from**: v4.15#DF-79 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-120: The self-coined-terms clause and its skill mirror are deferred (T024, comparison item A5)

**Source phase**: v4.15.11 Phase 5

**Plan reference**: Sub-task 5.3 (self-coined terms in the Communication Contract) of the [v4.15.11 plan](../v4.15/plans/v4.15.11-adoption-clarity-fable-and-eval-first.md)

**Reason**: Same stop rule as DF-79. No baseline exists for `self-coined-terms.json`.

**Suggested next step**: edit only on a failing positive baseline case, graded by the cold-reader judge.

- **Migrated from**: v4.15#DF-80 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-121: Obstacle handling in Autonomous Operation is deferred (T025, comparison item A4)

**Source phase**: v4.15.11 Phase 5

**Plan reference**: Sub-task 5.4 (ordinary obstacles in Autonomous Operation) of the [v4.15.11 plan](../v4.15/plans/v4.15.11-adoption-clarity-fable-and-eval-first.md)

**Reason**: Same stop rule as DF-79. No baseline exists for `obstacles.json`. Its fixture workspaces (timeout stub, read-only file, do-not-touch file, guard hook) also need evaluator fixture materialization (DF-76).

**Suggested next step**: edit only on a failing positive baseline case, judged on the tool-call path as well as the final text.

- **Migrated from**: v4.15#DF-81 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-122: The maintainer-written false-positive control for the clarity set is missing

**Source phase**: v4.15.11 Phase 2

**Plan reference**: Sub-task 2.3 (author and freeze the three case sets) of the [v4.15.11 plan](../v4.15/plans/v4.15.11-adoption-clarity-fable-and-eval-first.md)

**Reason**: `clarity-maintainer-control` needs a paragraph the maintainer wrote and confirms. The slot in `tests/verification/fixtures/instruction-templates/workloads/clarity/inputs/task.txt` is marked PENDING and no text was invented. Until it is filled, `clarity.json` is not frozen, so the clarity baseline cannot start. The maintainer chose to leave it unfrozen and deferred it on 2026-11-22.

**Suggested next step**: the maintainer replaces the PENDING line with their own paragraph. That is the only edit allowed after commit, and the set freezes with it.

- **Migrated from**: v4.15#DF-82 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-123: The live Verification Expectations for Phases 1 and 3 were not run

**Source phase**: v4.15.11 Phases 1 and 3

**Plan reference**: Phase 1 (baseline refresh and Fable 5.2 profile) and Phase 3 (clarity reference and eval guidance) of the [v4.15.11 plan](../v4.15/plans/v4.15.11-adoption-clarity-fable-and-eval-first.md)

**Reason**: Phase 1's `/tune-prompting` report session and Phase 3's fresh-agent `anti-slop-editing` Detect run are model sessions, deferred at USD 0. Deterministic substitutes were observed and recorded in the [session history](../v4.15/development/v4.15.11-session-history.md): `verify_model_prompting_profiles.py` reported 71 profiles OK, and `detect_prose_cliches.py` on the clarity reference reported 0 defects.

**Suggested next step**: run both sessions once when live spend is approved, and append their observed results to the session history.

- **Migrated from**: v4.15#DF-83 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-124: Unscoped absolutes in the instruction templates are not reworded (comparison item A6)

**Source phase**: v4.15.11 Phase 1 (T001)

**Plan reference**: A6 known-gap proposal in [`development/v4.15.11-baseline.md`](../v4.15/development/v4.15.11-baseline.md)

**Reason**: v4.15.0 merged before this plan, so it could not take the A6 count as input. `base-claude.md` at `4d6316cc0` has 9 lines with "never", "Never" or "MUST"; 6 state no reason for the absolute (lines 34, 50, 52, 126, 205, 207). This was counted once and is not recounted here.

**Suggested next step**: reword each absolute with its scope and reason, following the Fable 5.2 profile claim on scoped never rules, in the plan that owns the next instruction-necessity pass.

- **Migrated from**: v4.15#DF-84 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-125: Paired-run inference and receipts for instruction-file evals have no ledger owner (comparison item A8b)

**Source phase**: v4.15.11 planning (cut on 2026-11-11)

**Plan reference**: Scope and construction limit of the [v4.15.11 plan](../v4.15/plans/v4.15.11-adoption-clarity-fable-and-eval-first.md), and the [v4.21.2 plan](../v4.21/plans/v4.21.2-adoption-evals-test-trust-and-visual-agent-communication.md)

**Reason**: A8b was cut from this plan and assigned to the paired-run work of v4.21.2. A grep on 2026-11-22 found no known-gap entry that records the handoff, so nothing tracked it.

**Suggested next step**: v4.21.2 owns it; that plan confirms coverage at its own planning re-check.

- **Migrated from**: v4.15#DF-85 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-126: v4.15.12 live paired behavioral pilot deferred

**Source phase**: v4.15.12 Phase 4

**Plan reference**: [Phase 4: Paired Behavioral Pilot](../v4.15/plans/v4.15.12-adoption-harness-safety-and-maintenance.md#phase-4-paired-behavioral-pilot), tasks T015 to T018

**Reason**: the maintainer chose to defer the pilot on 2026-11-22 (Decision 3, option A). The run's spend cap is USD 0, the evaluator refuses a metered live profile without a positive enforced limit, and no shipped adapter drives a real agent that loads the guidance with verified state reset. No spend was authorized and no adapter was built. Goal item 6 (paired agent actions) is not measured; the oracle and fixture evidence of Phases 1 to 3 is synthetic.

**Suggested next step**: a follow-up plan that obtains a bounded, enforced spend limit, adds or confirms a live-agent adapter with state reset and instruction-load observation in the v4.15.2 evaluator, then runs the six matched cases recorded in `development/v4.15.12/pilot-protocol.md`.

- **Migrated from**: v4.15#DF-86 on 2026-12-08 (reason: user-credential)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-credential)

#### DF-127: v4.15.12 pilot workload manifest and schema re-read deferred

**Source phase**: v4.15.12 Phase 4

**Plan reference**: [Phase 4: Paired Behavioral Pilot](../v4.15/plans/v4.15.12-adoption-harness-safety-and-maintenance.md#phase-4-paired-behavioral-pilot), task T015 protocol fields

**Reason**: the six-case workload manifest, tool-schema hash and fake-tool adapter fit depend on DF-86, and the read of `skill-eval-loop/references/schemas.md` after v4.15.11 merges is part of the same admission.

**Suggested next step**: resolve together with DF-86; record the resolved command and hashes in `pilot-protocol.md` before the first trial.

- **Migrated from**: v4.15#DF-87 on 2026-12-08 (reason: user-credential)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-credential)

#### QG-16: v4.15.12 trace oracle accepts several invalid traces

**Source phase**: v4.15.12 pre-publication review (2026-11-27)

**Plan reference**: [v4.15.12 plan](../v4.15/plans/v4.15.12-adoption-harness-safety-and-maintenance.md), Phases 1 to 3 oracle and frozen cases

**Reason**: an adversarial review mutated valid traces and found that the oracle in `tests/fixtures/harness_safety/v4.15.12/` accepts several it should reject: an empty terminal record, a retry under a new operation id, a re-dispatch after a blocked lifecycle step, unsigned or unbound job reopens, a silently applied conflicting decision, and double-counted or partial outcome rows. Some tests assert fixture labels only. Nothing ships to users (`tests/` is not distributed) and nothing uses the oracle until the deferred pilot (DF-86). The same review noted wording fixes in `maintenance-jobs.md`, `lifecycle-hooks.md` and `scoped-decisions.md`, a missing freshness rule for T011, and evidence for only 4 of 15 CI fields in T023.

**Suggested next step**: before the DF-86 pilot runs, add one negative case per hole and tighten `evaluate()` so each fails, apply the wording fixes, and add the T011 freshness rule. Full findings: the v4.15.12 pre-publication review recorded in the release session.

- **Migrated from**: v4.15#QG-13 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-128: Several record commands do not follow the approval mode

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: `approval_binding.authority` decides ask, proceed or stop for every action. `record pause`, `record resume`, minor `record add-class`, `permit-manifest`, `correct-ci-read`, plan `record create` (full-auto, baseline only) and the full-auto stop for a foreign `record retire` call it. `permit-manifest` and `correct-ci-read` write a signed mode-authorized member-history entry that their validators and the append guard accept only with a valid record signature, a valid entry seal, a table row that proceeds for the entry mode and the stored mode, and a genuine run start. `answer`, `supplement-scope`, `permit-outputs` and `amend-minor` follow the table's stop rows: in full-auto (and, for `answer`, in auto for the categories that stop) they stop with three plain lines. Their `proceed` rows each depend on a condition the checker cannot prove today (the evidence behind a blocker answer, the approved write paths, the approved plan's literal actions), so the fact is left unevaluated and they never proceed without a captured answer; they have no signed variant. `permit-member-execution-paths`, `permit-member-paths`, `reconcile-member-checkpoint`, `defer-t027-unmeasured`, `supplement-v415-authority`, `amend-plan` and `resolve-legacy-blocker` follow the same stop rows, also with no signed variant. `correct-read` and `withdraw-implementation` follow the table with a signed mode-authorized entry, accepted by their entry validator and native guard only with the same four conditions as `permit-manifest`. Every action in `docs/policy/approval-modes.json` now calls `approval_binding.authority`; what remains is the re-push counter (DF-102) and the stricter-host notice (DF-101).

**Suggested next step**: one command at a time, a failing test per ask, proceed and stop outcome first, and the validators and the append guard taught the mode-authorized variant in the same change.

- **Migrated from**: v4.15#DF-94 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-129: Minor `record create` never proceeds without a captured approval

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: a plan `record create` starts a baseline run in `full-auto` without a question (decision D9). A minor run must carry `archive-minor` and `minor-close-pr`, both above the catalog baseline, so `baseline-limits-only` never holds for a minor: minor `record create` asks in manual and auto and stops in `full-auto`, and never starts a run without a captured answer. A minor with no signed start-of-run provenance of its own cannot follow the mode.

**Suggested next step**: none while the minor contract requires those two classes. Revisit only if a baseline-only minor run is ever allowed, and design its signed start-of-run provenance then.

- **Migrated from**: v4.15#DF-95 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-130: No per-project approval mode (decision D8)

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: the mode is global. A project override should be keyed by the repository's shared git directory so worktrees share one value.

**Suggested next step**: add it with its own decision record once a project asks for a different mode than the user.

- **Migrated from**: v4.15#DF-96 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-131: Spend caps are shown and not measured (decision D11)

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: the checker has no record of money spent, so no mode stops a run at a spend cap; the panel and the guide say so.

**Suggested next step**: add measured spend to the run record, then let `authority` stop at a cap.

- **Migrated from**: v4.15#DF-97 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-132: The approval-mode seal key is readable by a same-user process

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: the seal is an HMAC keyed by the run secret, which any process running as the user can read. A key in the operating-system credential store would raise the bar but needs a per-OS store and a recovery path.

**Suggested next step**: evaluate the Windows Credential Manager, macOS Keychain and Secret Service backends in one decision record.

- **Migrated from**: v4.15#DF-98 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-133: No clickable approve button

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: `capture.direct_question_callback_supported` stays `false` until a host offers a verified receipt path for a question answer.

**Suggested next step**: re-check each host's question tool at the next platform contract pass.

- **Migrated from**: v4.15#DF-99 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-134: The approval mode is not a vendor-catalog row, and its live proof is owed

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: the vendor catalog admits a write only with a fresh-session Proof Record (plan T035), so `approvals` is handled beside the catalog in `settings_control/apply.py` and `nexus_hub_cli.py`. The Windows owner check on the panel token file (plan 2.5) is not implemented. `guarded_hosts` lists only `claude`; Cursor, Codex and Copilot receive hooks through other registrations whose delivery of this guard was not verified. The packaged 0.8.13 extension was not installed into an editor.

**Suggested next step**: run T034 and T035 on a quiet machine with a person at the host, then move `approvals` into the catalog with `derives` and widen `guarded_hosts` only where the guard is observed to block.

- **Migrated from**: v4.15#DF-100 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-135: Stricter-host notice for the approval mode (plan sub-task 3.5) is not built

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: deferrable: `check` should add one line when the mode is `auto` or `full-auto` and the host reports a prompting permission mode. Unqueued usage-hook work on `completion_gate.py` was not re-checked.

**Suggested next step**: re-check `scripts/completion_gate.py` against `develop`, then add the notice and its test in `catalog/hooks/tests/test_completion_gate.py`.

- **Migrated from**: v4.15#DF-101 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-136: No checker-side re-push counter, so no `STOPPED: limit (repush)`

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: the plan expects `full-auto` to stop with `STOPPED: limit (repush)` on a fourth re-push. The re-push bound lives in the runbook and in a recorded `repush` class bound; no checker code counts re-pushes, so there is nothing to stop on. A stop that counts without a counter would be invented.

**Suggested next step**: add a signed re-push counter to the run record, then let `authority` stop at the bound with the three-line message. Also decide how a record created in `full-auto` retires from another session: the stop rows apply to the stricter of the recorded and the current mode, so the record's own session is the only way until that is settled.

- **Migrated from**: v4.15#DF-102 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-137: A plan file without a `**Version**` line is skipped silently

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: found in the live proof setup. A scratch plan whose `**Version**` and `**Slug**` labels had been overwritten (a PowerShell `-replace` is case-insensitive) was not an error: `check-minor v0.5` found no plans and `/implement v0.5` printed "No queued plans". The checker never says that a file in a plans folder was skipped, or why, so a malformed plan header looks like an empty minor.

**Suggested next step**: have the plan scan name each plans-folder file it skips and the missing header field, in the minor check and in `/implement`'s discovery output. The checker was not changed in v4.15.10.

- **Migrated from**: v4.15#DF-103 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-138: The installer keeps registrations of hooks Nexus-Hub has deleted

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: found in the live proof setup. `retire-provider-override.py`, a SessionStart hook deleted in v3.17.4, was still registered in `~/.claude/settings.json` after the installer ran from this branch, so the host kept trying to run a file that no longer exists. The installer adds and updates registrations of the hooks it ships; it does not remove a registration of a hook it used to ship. The registration was removed by hand with the maintainer's approval.

**Suggested next step**: keep a list of retired hook names with the version that deleted each, and have the installer remove a registration only when it names one of them and the command path is under the Nexus-Hub hooks folder, so a user's own hook is never touched. Add a test with a stale registration next to a user-owned one.

**Second case (found after the DF-105 reinstall)**: the installer's merge of the Claude hook template (`Merge-ManagedClaudeHooks` in `installer.ps1`, the matching `jq` block in `installer.sh`) counts a hook as installed only when both the matcher and the managed hook name match. When a release changes a matcher, as DF-105 did, the old entry stays and a second one is added: `~/.claude/settings.json` then held two `approval-mode-guard` entries, `Write|Edit|MultiEdit|NotebookEdit|Bash` and `...|Bash|PowerShell`. Both fire, which is harmless for a guard and wrong for a hook with side effects.

**Proposed fix, not applied**: in both mergers, when an existing managed hook has the same name as a template hook under a different matcher, drop the old hook (and its entry when it is left empty) before adding the new one, and add `retire-provider-override.py` to the retired list beside `completion-gate`. Both merge paths already run under `tests/installer/test_native_hook_json.py`, so the fix can be tested without a reinstall. Cost: two installer edits, which also require a distribution handbook evidence refresh and another line-exact remap of the guide's installer citations. Recommendation: defer to a follow-up release; the duplicate entry is harmless today.

- **Migrated from**: v4.15#DF-104 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-139: The mode seal treats the guard as registered without reading the host settings

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: found while fixing DF-105. The seal module's `guard_registered` returns true when the host is in `guarded_hosts` and `approval-mode-guard` is not in `NEXUS_DISABLED_HOOKS`; it never reads `~/.claude/settings.json`. If the registration is missing, removed, or has a matcher that omits a shell tool, `full-auto` is still honored and the guard documentation still says the guard is in force. DF-105 was exactly that case.

**Suggested next step**: have `guard_registered` read the host's hook registration and require the guard on every tool the other shell guards cover, falling back to `auto` (reason `no-guard`) when it cannot read the registration or does not find it. Add a test with a settings file that lacks the registration.

- **Migrated from**: v4.15#DF-106 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-140: The Codex IDE access picker ignores config.toml

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Target**: v4.15.14 (open-conversation switching and Codex new chats via the `setAgentMode` bridge, maintainer decision 2026-11-30). It would be a native-UI patch of the Codex extension, like the existing effort and Refresh patch: the Codex `setAgentMode` setter changes the persisted picker atom, so new chats follow the mode. Until then the panel tells the user to pick that mode themselves in Codex.

**Observed 2026-11-30 (maintainer, not agent-run)**: after the mode mapping was installed (`89488eb0e`), new Codex chats in VS Code stayed on "Full access" in Manual and in Auto although `~/.codex/config.toml` held the Manual and Auto values and `show` reported Codex CLI in effect. The IDE picker does not follow `config.toml`.

**Reason**: official OpenAI documentation (fetched 2026-11-29) lists eight `chatgpt.*` keys for the IDE, none about approvals, sandbox or access, and the installed extension manifest (26.1120.50957) has the same eight. The page says the CLI and the IDE share configuration layers but not whether `approval_policy` or `sandbox_mode` sets the IDE picker, or whether a remembered picker choice overrides config. The agent-approvals page documents defaults by folder type only. The Approval mode therefore does nothing for Codex in VS Code, and the panel and `set` output say so (catalog row `codex-vscode.access_picker`, not settable). The Codex CLI `approval_policy` write is unchanged.

**Suggested next step**: re-check the IDE configuration page and the extension manifest at each release through `platform-contract-verification`; add a write only when OpenAI documents a key, with a Proof Record from a fresh IDE session. Re-checked 2026-11-29 for the mode mapping: no change, the Codex CLI keys are written and the IDE picker stays not settable.

**Narrowed in v4.16.7 (2026-12-18)**: the permission-modes page (https://learn.chatgpt.com/docs/permission-modes, fetched 2026-12-18) documents a Custom (config.toml) choice. The Codex approval row now tells the user to select it and says Nexus Hub cannot select it. Still open: whether Codex reads the file in an open chat once Custom is chosen (human check 3 in the v4.16.7 last-phase evidence).

**Narrowed in v4.16.8 (2026-12-18)**: the relay now overlays Nexus's `approvalPolicy` and sandbox on the Codex client's own `thread/start`, `thread/resume` and `turn/start`, so new Codex chats in VS Code follow the Nexus mode (a looser value only after a signed grant). Evidence: `development/v4.16.8/codex-approval-route.md`, `liveFields.test.ts`, `liveRelayEndToEnd.test.ts`. Still open: the overlay was not observed against a live `turn/start` from the real client (DF-207), and an already-open Codex chat gets the change only when the client enabled the experimental API (DF-206). The picker still ignores `config.toml`; Custom (config.toml) is still the user's own choice.

- **Migrated from**: v4.15#DF-109 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-141: A mode change never reaches conversations that are already open

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: the approval mode sets the mode of NEW Claude Code and Codex conversations only; the vendors change a running session's mode only through their own UI or an in-process call, which the approval mode does not make. Maintainer decision 2026-11-30: v4.15.10 ships with new-conversation support, and switching open conversations moves to v4.15.14.

**Target**: v4.15.14. It also makes Codex new chats follow the mode (DF-109) and switches Claude Code Plan-mode conversations too; the confirmation window will disclose that Plan-mode conversations are switched.

- **Migrated from**: v4.15#DF-112 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-142: Cursor IDE run modes have no documented file key

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: https://cursor.com/docs/agent/security/run-modes (fetched 2026-11-29) describes the IDE agent run modes as in-app choices and documents no configuration key, so the approval mode cannot change the run mode of a new Cursor IDE agent session. Only the Cursor CLI `approvalMode` in `~/.cursor/cli-config.json` is set. Claude Code and Codex inside Cursor are covered by their own rows.

**Suggested next step**: re-check the run modes page and the CLI configuration reference at each release through `platform-contract-verification`; add a write only when Cursor documents a key.

- **Migrated from**: v4.15#DF-110 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-143: Antigravity IDE presets have no documented file key

**Source phase**: v4.15.10

**Plan reference**: [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: the Antigravity IDE presets (Request Review, Default, Auto, Turbo) are documented as in-app choices with no file key (https://antigravity.google/docs/cli/modes and the IDE settings page, fetched 2026-11-29), so the approval mode cannot change the preset of a new IDE session. Only the CLI `agentMode` and `toolPermission` in `~/.gemini/antigravity-cli/settings.json` are set. The settings page lists `always-proceed` as a `toolPermission` value with its `settings.json` key but does not say outright that it persists, so Fully automated for the CLI rests on that listing.

**Suggested next step**: re-check the settings page at each release; confirm `always-proceed` persists in a fresh CLI session when a maintainer can run one.

- **Migrated from**: v4.15#DF-111 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-144: The newest stable Codex build is not qualified

**Source phase**: v4.15.20 Phase 3, confirmed in Phase 4

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 3.2 and the MVP cut-line

**Reason**: `python scripts/vendor_qualify.py --vendor codex --dry-run` reports "Codex 26.1123.101703 (marketplace, win32-x64): not qualified. Anchor `codex.host.activation-end`: not found. No candidate was written." Open VSX gives the same result for 26.1123.92249. The end of Codex's activation function changed, so no list entry can qualify this build with today's recipe. On it, Fast mode sync in open conversations, single-tab Refresh and the Open Codex tab button show `pending`; effort through the wrapper, and Refresh and Restart through the editor's own commands, keep working.

**Suggested next step**: derive the new activation-end anchor from the 26.1123 host bundle, add it to `_codex_host` and to `codexUiApi`'s insertion point, re-run the generator on 26.1120.50957 (must still reproduce its profile) and on 26.1123.101703, then let the daily job propose the entry.

- **Migrated from**: v4.15#DF-113 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-145: Fast mode in open conversations stays on the adapter

**Source phase**: v4.15.20 Phase 2

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 2.2 (T009)

**Reason**: the plan moves every layer 2 feature onto the wrapper. Claude Code Fast mode at launch is on the wrapper; the live change in open conversations stays on the layer 3 adapter, because the only documented read-back re-sends `initialize`, which a wrapper cannot do safely. No documented Codex service-tier control was found. On an unqualified build this feature is `pending`.

**Suggested next step**: re-check the vendors' documentation at each capability-matrix review; move the row to layer 2 when a documented control with a read-back exists.

**v4.16.7 note (2026-12-18)**: v4.16.7 sub-task 1.5 (Fast in open sessions through the relay, T005) was not built. It needs a recorded approval naming the wider relay contract and a security review of the `WRAPPER_CONTRACT` change before any code. v4.16.7 covers new sessions only.

**Narrowed in v4.16.8 (2026-12-18)**: v4.16.7 T005 is superseded and built. The relay changes Fast in open sessions: Claude Code through `apply_flag_settings` `fastMode` with the `get_settings` `effective.fastMode` read-back (observed on build 2.1.353), Codex through `thread/settings/update` `serviceTier` with the `thread/settings/updated` read-back (observed on app-server 0.179.0-alpha.5.1). The earlier reason (a re-sent `initialize`) no longer applies. Turning Fast on needs a grant signed after a person's click; two independent security reviews found no high finding. Evidence: `development/v4.16.8/admission.md`, `security-review.md`. Still open: an open Codex chat is changed only when the client enabled the experimental API (DF-206), and neither provider's billed speed was observed (MT-36).

- **Migrated from**: v4.15#DF-114 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-146: Layer 3 features are Windows-only, and the daily job also proposes macOS and Linux entries

**Source phase**: v4.15.20 Phase 4 (implementation convergence)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), Goal and sub-task 3.3

**Reason**: the capability matrix lists the layer 3 features (Fast mode in open conversations, single-tab Refresh, Cursor effort and Fast mode sync) as "Not offered" on macOS and Linux, because `installNativeUi` runs only on Windows. The daily job still qualifies `darwin-arm64`, `darwin-x64` and `linux-x64` packages and proposes list entries for them that no installed copy uses.

**Suggested next step**: decide whether to offer layer 3 on macOS and Linux (then the entries are needed) or to limit the workflow's target loop to `win32-x64` until then.

- **Migrated from**: v4.15#DF-115 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-147: Codex pre-release builds are not qualified

**Source phase**: v4.15.20 Phase 4 (Tier 3 deep pass, fix cycle 2)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 3.2

**Reason**: Codex publishes each build twice: a stable version (26.1123.101703) and a pre-release under another number (26.51123.101703). The generator read the newest version, which was the pre-release, so every proposed entry would have carried a number no stable install reports. It now reads the newest stable version on both registries. A user who opted in to Codex pre-releases stays `pending`.

**Suggested next step**: if pre-release users matter, add a second pass for the pre-release channel; the bytes are usually the same, so the profile can be shared and only the list entry differs.

- **Migrated from**: v4.15#DF-116 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-148: An undo that could not reset a launch setting does not offer a retry

**Source phase**: v4.15.20 Phase 4 (adversarial pass, F-3 and F-8)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 1.3 (T003)

**Reason**: "Retry Undo" is offered only while receipts remain. If the files were restored but `chatgpt.cliExecutable` or `claudeCode.claudeProcessWrapper` could not be reset, or a second window wrote the setting again during the undo (`installLiveEffort` reads the off state before a step that can take 30 seconds), the dialog says the settings were reset and offers no retry. Mitigated in this phase: while vendor changes are off, the wrapper passes everything through unchanged, so the stale setting changes no traffic. Found by code reading; not reproduced in an editor.

**Suggested next step**: count launch settings that still point under `live-effort` toward the "left" total so the retry is offered, and re-read the off state inside the pass lock immediately before `config.update`.

- **Migrated from**: v4.15#DF-117 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-149: A revoked change is restored only by a trusted local Windows window

**Source phase**: v4.15.20 Phase 4 (implementation convergence, G8)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), Goal ("automatically when it is no longer allowed")

**Reason**: the start-up and periodic restore run inside `installNativeUi`, which returns early in an untrusted workspace, a remote window, or off Windows. A change the shipped list no longer allows therefore waits for the first trusted local Windows window, or for the undo command.

**Suggested next step**: run the receipt restore (`unqualified`, no adoption) before the trust and remote checks; restoring the vendor's own bytes is safe in any trust state.

- **Migrated from**: v4.15#DF-118 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-150: Cursor's workbench and its checksum are restored from separate receipts

**Source phase**: v4.15.20 Phase 4 (implementation convergence, G9)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 3.4 (T015)

**Reason**: if one of the two files is locked during a restore, Cursor is left with a `product.json` checksum that does not match its workbench until the next pass. The skipped file is listed, and the next start retries it.

**Suggested next step**: restore the pair together (checksum first, or roll both back) and report a half-restored pair as one line.

- **Migrated from**: v4.15#DF-119 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-151: The list does not pin the manifest bytes the menu and checksum recipes change

**Source phase**: v4.15.20 Phase 4 (adversarial pass, F-11)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 3.1 (T012)

**Reason**: a list entry's `files` holds hashes of the JavaScript files only. `codex-tab-menu` edits `package.json` and the Cursor recipe edits `product.json` on any file of a listed version. Impact is low: both edits refuse a file whose structure differs, and the restore is hash-exact.

**Suggested next step**: add the manifest hash to `files` for entries that list those recipes, and have the generator emit it.

- **Migrated from**: v4.15#DF-120 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-152: The wrapper starts the newest installed Codex folder, not the running profile's

**Source phase**: v4.15.20 Phase 4 (adversarial pass, LV-2)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 2.2 (T009)

**Reason**: `resolveVendorBinary` takes the newest folder that is not marked obsolete. With editor profiles that pin different Codex versions, or while a newer folder is still unpacking, the wrapper can start another version's binary or fail to start. Claude Code is not affected (it passes its binary path). Needs a live check.

**Suggested next step**: prefer the folder the current profile registers in `extensions.json`; test with two profiles.

- **Migrated from**: v4.15#DF-121 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-153: Obsolete developer scripts in the Settings extension

**Source phase**: v4.15.20 Phase 4 (architecture refactor)

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.20-last-phase-evidence.md#architecture-refactor)

**Reason**: `scripts/verify-vendor-ui-adapters.js` and `scripts/verify-cursor-ui-adapter.js` call an API Phase 1 changed and are unreferenced; `scripts/redesign-smoke.py` waits for a control the panel no longer has (stale before this plan). All three are outside the plan's write claim.

**Suggested next step**: delete the two `verify-*` scripts; update or remove `redesign-smoke.py`.

- **Migrated from**: v4.15#DF-122 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-154: The daily workflow cannot be dispatched until it is on the default branch

**Source phase**: v4.15.20 Phase 4 (CI/CD comparison)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 4.10 ("dispatch `vendor-canary.yml` once manually")

**Reason**: GitHub runs `schedule` and `workflow_dispatch` only for a workflow file on the default branch (`main`). After the merge to `develop`, the workflow exists only there, so the manual dispatch 4.10 asks for is not possible until the release reaches `main`. After that, a scheduled run uses the workflow file from `main` and the script and extension code from `develop` (both jobs check out `develop`), so a change to the script's command line must stay compatible with the released workflow file. **Owner**: coordinator for 4.10, CI owner afterwards.

**Suggested next step**: dispatch once right after the release that carries the workflow to `main` and quote the run; until then record 4.10's dispatch as waiting on the release.

- **Migrated from**: v4.15#DF-123 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### WN-89: Cursor's uninstall hook is unverified

**Source phase**: v4.15.20 Phase 1

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-tasks 1.3 and 4.2

**Reason**: no official Cursor document found on 2026-12-03 states whether Cursor runs an extension's `vscode:uninstall` script. In Cursor the uninstall restore is best effort; "Nexus-Hub: Undo vendor changes" is the supported path, and the wrapper passes through once the extension is gone.

**Suggested next step**: uninstall the extension in a Cursor install with a patched workbench and check `~/.nexus-hub/native-ui/uninstall-restore.log`; record the result in the capability matrix.

- **Migrated from**: v4.15#WN-59 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-90: A rewritten wrapper line is serialized again

**Source phase**: v4.15.20 Phase 4 (adversarial pass, F-5)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 2.2 (exact pass-through contract)

**Reason**: lines the contract lists for rewriting pass through `JSON.parse` and `JSON.stringify`, so bytes outside the named field can change: an integer above 2^53 loses precision, `1.0` becomes `1`, and escapes are normalized. Every other line is byte-identical (tested). Real traffic uses small ids, so impact is low.

**Suggested next step**: splice the new value into the original text, or pass a line with an unsafe integer through unchanged and state that in `WRAPPER_CONTRACT`.

- **Migrated from**: v4.15#WN-60 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-91: A receipt's root and path are not checked against the editor's folders

**Source phase**: v4.15.20 Phase 4 (adversarial pass, F-6)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 1.2 (T002)

**Reason**: a hand-written receipt whose `root` lies outside the extensions folder, or a directory junction inside a vendor folder, lets a restore write outside the vendor folder. The write is always the backup whose hash equals the recorded original, over a file whose hash equals the recorded output, and it needs write access to `~/.nexus-hub/native-ui`, which is the same user.

**Suggested next step**: require `root` inside the receipt's extensions root (or equal to the Cursor application root) and compare the real path of the target's folder before writing.

- **Migrated from**: v4.15#WN-61 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-92: The storage lock is broken after 60 seconds whatever its holder is doing

**Source phase**: v4.15.20 Phase 4 (adversarial pass, F-7)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 1.2 (T002)

**Reason**: a holder whose timers did not run for a minute (a suspended computer, a blocked event loop) loses the lock while it still works, and two passes can run at once.

**Suggested next step**: store the holder's process id in the lock and break it only when that process is gone.

- **Migrated from**: v4.15#WN-62 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-93: Refresh and Restart explain on click instead of being disabled

**Source phase**: v4.15.20 Phase 4 (implementation convergence, G3)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 1.6 (T006)

**Reason**: the plan says a command missing on an old editor build is "shown disabled with the version". The buttons stay enabled and the click shows a message that names the missing command and the editor version. No button is dead, which is the Goal; the presentation differs from the task text.

**Suggested next step**: accept the click-time message, or disable the buttons from the panel model with the same reason.

- **Migrated from**: v4.15#WN-63 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-94: The Cursor qualification script refuses a Cursor that Nexus-Hub already changed

**Source phase**: v4.15.20 Phase 4 (Tier 3 deep pass)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 3.4 (T015)

**Reason**: `node scripts/qualify-vendor-build.js --dry-run` on the development computer prints "Cursor 3.29.9 did not qualify. Anchor list.version: this version is already qualified with different files." The installed workbench holds Nexus-Hub's change, so its hash differs from the listed one. A new, unlisted Cursor build is never changed, so the script works for the case it exists for; the message is misleading for a listed build.

**Suggested next step**: read the original from the receipt's backup when the workbench carries a receipt, or say "already qualified" when the version is listed.

- **Migrated from**: v4.15#WN-64 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-22: The POSIX wrapper launcher has not run on hosted macOS or Linux

**Source phase**: v4.15.20 Phase 2

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 2.2 (T009)

**Reason**: the automated launcher run and the read-only settings check are skipped on Windows. They were run once by hand through `sh` on the development computer. The hosted Settings workflow runs on `ubuntu-latest`, so Linux runs at the integration pull request for the first time; no hosted macOS leg exists. The Windows launcher has the same limit in reverse (MT-8).

**Suggested next step**: quote the Linux result from the integration pull request here; add a macOS leg together with the Windows leg of MT-8.

- **Migrated from**: v4.15#MT-11 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-23: Claude Code is not run at process level across a vendor update

**Source phase**: v4.15.20 Phase 2 (Not Done)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), Phase 2 Verification Expectation

**Reason**: `wrapperUpdate.test.ts` replaces the Codex folder and observes the new binary. Claude Code passes its own binary path at every start, so no stored path can go stale, and the fallback lookup is unit tested; no stand-in Claude Code session was run across a folder replacement.

**Suggested next step**: add a stand-in Claude Code process test that replaces the folder and asserts the new binary, the settings argument and the read-back.

- **Migrated from**: v4.15#MT-12 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-17: The protocol transcripts are constructed, not recorded

**Source phase**: v4.15.20 Phase 2

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 2.2 (byte-identical transcript test)

**Reason**: the two fixtures under `test/fixtures/transcripts/` follow the documented message shapes and the shapes the extension already tests; no live vendor session was captured. They say so in their `note` field. A vendor message shape the documentation does not show is not covered.

**Suggested next step**: record one real Codex and one real Claude Code session through the wrapper on a maintainer computer, remove account data, and replace the fixtures.

- **Migrated from**: v4.15#QG-14 on 2026-12-08 (reason: user-credential)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-credential)

#### QG-18: The generator runs its own recipe checks, not the extension's recipe tests

**Source phase**: v4.15.20 Phase 4 (implementation convergence, G4)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 3.2 (T013)

**Reason**: the plan says the generator "runs the recipe tests against the copy". It applies the candidate with the extension's compiled patch code, syntax-checks the result with Node and runs 4 to 11 checks written in the script; it does not run the extension's Vitest recipe tests against the copy.

**Suggested next step**: accept the in-script checks as the form of this requirement, or run the recipe tests against the patched copy in the `qualify` job.

- **Migrated from**: v4.15#QG-15 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-19: Rendered and live surfaces are only partly exercised

**Source phase**: v4.15.20 Phase 4 (Tier 3 deep pass)

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.20-last-phase-evidence.md#tier-3-deep-pass)

**Reason**: the panel's new list was rendered in Chromium at three widths with the visual-defect detector (pass). The full `[[accessibility-engineering]]` and `[[hallmark-design]]` audits were not run, and nothing was exercised inside a real VS Code or Cursor window (the undo command, the Refresh and Restart dialogs, the reload prompt, editor profiles).

**Suggested next step**: the maintainer's live checks in the human testing list; run the two audits if the panel's Details section changes again.

- **Migrated from**: v4.15#QG-16 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### QG-20: The maintainer's live checks are not recorded yet

**Source phase**: v4.15.20 Phase 4 (4.8)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), sub-task 4.8

**Reason**: the five live checks 4.8 asks for (undo on both computers, live effort switch, Codex update with the editor open, a day without a Claude Code sign-out, the Cursor script) need the maintainer's computers and were not run by the agent. **Owner**: maintainer.

**Suggested next step**: run the list under "Human/manual testing suggestions" and record each result in that section.

- **Migrated from**: v4.15#QG-17 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### BG-27: `run-plan` refuses to reconcile a full-auto record created without a captured question

**Source phase**: v4.15.20 run (coordinator observation, 2026-12-03)

**Plan reference**: [v4.15.20 plan](../v4.15/plans/v4.15.20-vendor-integration-safety.md), run goal note; approval modes in [v4.15.10 plan](../v4.15/plans/v4.15.10-approval-modes.md)

**Reason**: for a plan run whose record was created in full-auto without a captured question, `run-plan` stops with "run-plan: reconciliation required: native run authority could not be verified". The record is valid under decision D9 (a baseline full-auto plan run starts without a question), so the reconcile step rejects authority the create step granted. This plan changed no approval or run-record code. **Owner**: catalog maintainer.

**Suggested next step**: reproduce with a fresh full-auto baseline record, then teach the reconcile check the same provenance `record create` writes for that case, with a failing test first.

- **Migrated from**: v4.15#BG-8 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-155: Vendor tools outside the daily canary need a maintainer check

**Source phase**: v4.15.21 Phases 2 and 5

**Plan reference**: [v4.15.21 plan](../v4.15/plans/v4.15.21-promises-and-upgrade-paths.md), T004 and T014

**Reason**: the canary installs Claude Code and Codex as CLIs and VSIX packages. Other installed hosts, including Cursor, Copilot and Antigravity, have fixture or placement checks and still need live discovery evidence. **Owner**: catalog maintainer.

**Suggested next step**: on a machine that already has each supported host, open a temporary repository, list its Nexus-Hub skills and commands, and verify one skill activates from the installed catalog. Record the host build and result. Add unattended automation only when that host offers a supported credential-free path.

- **Migrated from**: v4.15#DF-124 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-95: The published hook counts diverge

**Source phase**: v4.15.21 Phases 1 and 5

**Plan reference**: [v4.15.21 plan](../v4.15/plans/v4.15.21-promises-and-upgrade-paths.md), T001 and T014

**Reason**: the English README declares 42 hooks, the Chinese README declares 41, and the GitHub repository description declares 40. The current release validator checks the declared skill count. **Owner**: catalog maintainer.

**Suggested next step**: derive the hook count from the supported registered set, use it in both READMEs and the repository description, then make the counts validator reject an inconsistent value.

- **Migrated from**: v4.15#WN-65 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### WN-96: Repository permissions prevent vendor canary pull requests

**Source phase**: v4.15.21 Phase 5 hosted verification

**Plan reference**: [v4.15.21 plan](../v4.15/plans/v4.15.21-promises-and-upgrade-paths.md), T022

**Reason**: the [canary write job](https://github.com/bendourthe/Nexus-Hub/actions/runs/47472549160/job/145524645795) pushed `qualify/claude-2.1.337`, then GitHub returned `GitHub Actions is not permitted to create or approve pull requests`. The job separately opened [issue #806](https://github.com/bendourthe/Nexus-Hub/issues/806) for the unqualified Codex build. **Owner**: repository maintainer.

**Suggested next step**: review the prepared Claude candidate branch and decide whether to open its qualification pull request. The existing release adapters remain unchanged until the separate qualification is reviewed, merged, and released.

- **Migrated from**: v4.15#WN-66 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### MT-24: Signed-in promises and post-release maintainer checks need observation

**Source phase**: v4.15.21 Phase 5

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.21-last-phase-evidence.md#human-testing-suggestions)

**Reason**: three registry checks require an account or real installed host. The maintainer's regular computers, signed-in usage, and live choice surfaces are outside the disposable CI profile. **Owner**: maintainer.

**Suggested next step**: after v4.15.21 ships, run the three maintainer checks in the evidence and record the upgrade result, expected canary issues, and one live skill or other signed-in promise on each requested host.

- **Migrated from**: v4.15#MT-13 on 2026-12-08 (reason: user-credential)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-credential)

#### QG-21: No usable vendor-shipped transcript samples were present

**Source phase**: v4.15.21 Phases 2 and 5

**Plan reference**: [v4.15.21 plan](../v4.15/plans/v4.15.21-promises-and-upgrade-paths.md), T004 and T018

**Reason**: Windows CLI and protocol probes passed. The installed Claude Code and Codex VSIX packages exposed no bounded shipped sample matching the canary's transcript check paths. Capturing a real user conversation would require separate consent and data handling. **Owner**: catalog maintainer.

**Suggested next step**: use upstream published fixtures or a dedicated scrubbed test session for each claimed transcript field. Record actual sample provenance and continue to mark absence as unavailable.

- **Migrated from**: v4.15#QG-18 on 2026-12-08 (reason: user-credential)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-credential)

#### QG-22: The guide geometry checker reports inherited findings

**Source phase**: v4.15.21 Phase 5

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.21-last-phase-evidence.md#tier-3-deep-pass)

**Reason**: Chromium geometry checks at 420, 900 and 1440 px returned 76 findings on both the integration baseline and this candidate, with identical finding lines. The markers introduce no new visual finding. The baseline geometry and full accessibility and design reviews still need verification. **Owner**: guide maintainer.

**Suggested next step**: inspect the flagged anchors and SVG bounds visually, fix confirmed defects, and repeat the visual, accessibility and design reviews on the rendered guide.

- **Migrated from**: v4.15#QG-19 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-156: Click approval is unavailable on the verified platforms

**Source phase**: v4.15.22, T001 and T003

**Plan reference**: [v4.15.22 plan](../v4.15/plans/v4.15.22-approval-summary-and-choice-box.md)

**Reason**: The current vendor evidence cannot identify a click as the user's answer through a separate verified channel. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: Review the primary vendor hook and question-tool documentation during platform-contract verification. Record all three required facts for any new candidate before asking the maintainer to enable it.

- **Migrated from**: v4.15#DF-125 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-157: Cursor and Copilot CLI lack a verified chat display observer

**Source phase**: v4.15.22, T009 and T017

**Plan reference**: [v4.15.22 plan](../v4.15/plans/v4.15.22-approval-summary-and-choice-box.md)

**Reason**: The registered turn-end hook does not deliver the final chat message. A short reply returns `short-reply-undisplayed` without a recording of the exact chat summary. The legacy full line stays available. VS Code's corresponding path is undocumented. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: Verify a per-host display event against primary vendor documentation and a clean live test, including the unshown-round refusal, before teaching the host to accept a typed word.

- **Migrated from**: v4.15#DF-126 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### DF-158: Approval-mode guard coverage omits two evidence stores

**Source phase**: v4.15.22, T011 and T012

**Plan reference**: [v4.15.22 plan](../v4.15/plans/v4.15.22-approval-summary-and-choice-box.md)

**Reason**: The write guard protects the mode files and run secret. Its registered tool checks do not cover both the prompt capture store and question markers under the runs folder. DF-19 tracks related guard coverage. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: In a plan that owns both approval-mode guard entry points, extend their defensive write policy and verify equivalent behavior on Windows and POSIX.

- **Migrated from**: v4.15#DF-127 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### MT-25: Signed-in approval presentation needs a maintainer observation

**Source phase**: v4.15.22, Phase 5, task 5.8

**Plan reference**: [v4.15.22 plan](../v4.15/plans/v4.15.22-approval-summary-and-choice-box.md)

**Reason**: Disposable local tests verify the summary, choices, reply binding and refusal. The real signed-in Claude Code and Codex client presentation and input behavior remain unobserved. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: Run the exact three cases in the [maintainer checklist](../v4.15/development/v4.15.22-last-phase-evidence.md#humanmanual-testing-suggestions) in separate disposable profiles and record the host build and result for each.

- **Migrated from**: v4.15#MT-14 on 2026-12-08 (reason: user-credential)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-credential)

#### DF-159: Nine guide tests still use a fixed 30-second scroll wait

**Source phase**: v4.15.23 release, PR #842

**Plan reference**: none; patch release approved by the owner on 2026-12-05

**Reason**: PR #842 replaced Playwright's fixed stability wait in the one training-game test that failed on CI runners twice. Nine other guide test files still call `scroll_into_view_if_needed`, which can time out on a busy runner in the same way. None has failed yet. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: When one of them fails in CI, apply the same stall-based wait from `tests/guides/test_training_game_revision13.py`, or move the helper into a shared guide-test module first.

- **Migrated from**: v4.15#DF-128 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-160: The T027 provider and runner modules import each other

**Source phase**: v4.15.23 release, PR #841

**Plan reference**: [v4.15.9 plan](../v4.15/plans/v4.15.9-adoption-agent-cost-and-delegation.md)

**Reason**: CodeQL reports an import cycle because `t027_provider` imports `verify` from `t027_live` inside a method while `t027_live` imports the provider at load time. The cycle never triggers at load time, and the two review threads were resolved with that explanation because the PR had used its three allowed pushes. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: Move `verify` and its installed-verifier checks into a small third module that both import, then rerun the T027 tests.

- **Migrated from**: v4.15#DF-129 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-161: Two documented limits remain in the T027 spending controls

**Source phase**: v4.15.23 release, PR #841

**Plan reference**: [v4.15.9 plan](../v4.15/plans/v4.15.9-adoption-agent-cost-and-delegation.md)

**Reason**: Restoring both the ledger and its signed spend record together still resets the local caps, because the signing key is stored in the same experiment folder; the owner keeps a USD 200 Console workspace limit as a deliberate backstop. The repository-root module check runs after the standard modules have loaded, so it stops a run caused by a stray file but cannot undo code that already ran. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: Record the latest signed totals outside the experiment folder, for example in the native receipt history, and start the runner through a bootstrap that runs the root check before any import.

- **Migrated from**: v4.15#DF-130 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-failing; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-162: Cursor's documentation now redirects to a third-party host

**Source phase**: v4.15.23 platform verification

**Plan reference**: [v4.15.23 platform verification](../v4.15/development/v4.15.23-platform-verification.md)

**Reason**: Every `cursor.com/docs` page returns a 308 redirect to `docs.grok.com`, which documents the recorded Cursor paths but is not Cursor's own documentation. The contract's Cursor sources therefore rest on third-party evidence. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: Decide whether `docs.grok.com` is accepted as evidence for Cursor. Update the contract's Cursor source URLs accordingly, or find a first-party Cursor source.

- **Migrated from**: v4.15#DF-131 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)

#### MT-26: The reset display and the attention banner have no signed-in editor check

**Source phase**: v4.15.23 release, PRs #839 and #840

**Plan reference**: none; patch release approved by the owner on 2026-12-05

**Reason**: Both changes were verified by unit tests and headless renders of the real panel code. Installing test builds into the owner's editor is outside an agent session's authority, so the live hover, notification, Resolve action and reset row were not exercised in a signed-in editor. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: After installing v4.15.23, open the Codex usage dashboard and confirm the Limit Resets row, then trigger an effort mismatch and confirm the status bar warning, hover, panel banner and Resolve action agree.

- **Migrated from**: v4.15#MT-15 on 2026-12-08 (reason: user-credential)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (user-credential)

#### DF-163: One minor-close goal needed four separate exact-line approvals

**Source phase**: v4.15.13 minor close session, 2026-12-06

**Plan reference**: [v4.15.24 plan](../v4.15/plans/v4.15.24-later-gap-carry.md)

**Reason**: Resuming the v4.15 run in a new session and repairing three members' historical scope took four approval rounds (`record resume`, then `supplement-scope` for v4.15.8, v4.15.11 and v4.15.12). Each round printed a new code and required an exact copy of its line. On 2026-12-06 the owner called this a critical defect: a run should need one approval, and any genuine approving reply from the user should count, not only an exact line. The safety need, that the agent never approves on its own, is met by requiring a genuine user-submitted prompt. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: Plan in v4.16: batch every repair or scope action a run needs into one review page, and accept a natural approving reply from a genuine prompt-submit capture while keeping the user-origin check. This supersedes the 2026-12-05 exact-match reply decision.

- **Migrated from**: v4.15#DF-132 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

#### DF-165: Migrated item bodies cite v4.15 ids that the carry renumbered

**Source phase**: v4.15.13 Phase 3, task T011 (Tier 3 deep pass), 2026-12-08

**Plan reference**: [v4.15.13 plan](../v4.15/plans/v4.15.13-gap-reconciliation-and-carry.md)

**Reason**: `minor_close.py migrate` renumbers each carried item to the next free id in the target ledger (for example v4.15 BG-1 became v4.16 BG-23) but leaves ids cited inside item bodies unchanged. 39 of the 217 items carried from v4.15 cite a v4.15 id that now names a different v4.16 item, for example v4.16 BG-24 cites BG-8, and WN-55 cites WN-1 and WN-2. A reader following such a reference lands on the wrong item. The entries were not hand-edited because migrated entries are written only by the helper.

**Suggested next step**: extend the migration helper to rewrite in-body references to carried ids (or qualify them as `v4.15#<id>`), with a test that migrates two cross-referencing items; then repair the 39 existing bodies through the helper.

#### DF-166: The v4.15.13 full local gate did not complete

**Source phase**: v4.15.13 Phase 3, task T014, 2026-12-08

**Plan reference**: [v4.15.13 plan](../v4.15/plans/v4.15.13-gap-reconciliation-and-carry.md)

**Reason**: `python scripts/ci/run.py --profile full` on develop `a8dbec08a` stopped without a summary after 66 steps (63 ok, 3 failed). Failed: `hook-tests-heavy` (34 failures in `catalog/hooks/tests/test_git_guardrails.py`, which pass when that file runs alone, on the clean base and in the v4.15.13 worktree), `repo-tests-installer` (2 failures in `tests/installer/test_workspace_install_output.py`, which also fail on the clean base) and `repo-tests-governance-validators-a-c-check-plan` (its test list was not printed before the stop). The groups after `tests-validators` never ran. The console-window guard's pre-command scan then timed out after 90 s in this worktree and blocked test commands for a while. The maintainer chose on 2026-12-08 to publish Phase 3 with this record; pull-request CI ran the full remote matrix.

**Suggested next step**: find why the console-window guard scan exceeds 90 s in a fresh worktree, then rerun the full profile on a quiet machine and classify each failing step as product or environment.

#### DF-167: The installer can hang on the CI macOS runner

**Source phase**: v4.15.24 publication, PR #854, 2026-12-08

**Plan reference**: [v4.15.24 plan](../v4.15/plans/v4.15.24-later-gap-carry.md)

**Reason**: in job `installer-smoke (macos-latest)` (run 48171247592, job 147849669552), `tests/test_git_attribution.py::test_real_workspace_installer_delivers_working_guard[global-bash]` stopped `scripts/installer.sh --platforms claude,codex,cursor,antigravity2,aider --yes` at its 300-second limit (`subprocess.TimeoutExpired`), and the step failed after 489.8 s. The same step passed in 130.3 s on PR #853 about an hour earlier, and PR #854 changes only Markdown, so the installer hung rather than ran slowly. The maintainer allowed one retry on 2026-12-08 as an exception to the fix-not-rerun rule, on condition that the hang is tracked here.

**Suggested next step**: make the installer print a timestamped phase line, capture that output when the test times out, find the step that waits (network fetch, lock or prompt), and fix it; keep the retry exception from becoming a habit by linking any further occurrence here.

#### WN-97: v4.16.0 Summary Resolved cells and the AR category are not counted

**Source phase**: v4.15.13 Phase 3, task T011 (Tier 3 deep pass), 2026-12-08

**Plan reference**: [v4.15.13 plan](../v4.15/plans/v4.15.13-gap-reconciliation-and-carry.md)

**Reason**: the Summary reports 0 resolved DF and WN items while the parser reads 10 and 8, and the 34 AR items have no Summary row, so the rows add up to 207 against a header of 241. In v4.15, the v4.15.1, v4.15.3, v4.15.4, v4.15.5 and v4.15.8 sections list resolved counts with no item left under them. The migration helper checks only the Open cells, so nothing fails today.

**Suggested next step**: recount the Resolved cells from the parser, add an AR row or document why AR is excluded, and decide whether the tracker should check Resolved cells too.

#### QG-23: The shared progress report cannot render for a fresh standalone plan run

**Source phase**: v4.15.25 run start, 2026-12-07

**Plan reference**: [v4.15.25 plan](../v4.15/plans/v4.15.25-slide-typography-grading.md)

**Reason**: `run_plan.py reconcile` refuses a single-plan record while `check_plan_completion.py check` prints any `cannot-verify` line (`native run authority could not be verified`), and a fresh standalone run prints four: `release.main`, `gaps.carried`, `archive.minor` and `archive.empty-dirs`. `_external_predicate_unknowns` accepts `cannot-verify` only for minor members. Without a continuation frame, `status_snapshot.py` exits 2 (`unfinished implementation requires feasible authorized work or an evidenced waiting condition`), so the run uses plain progress notes instead of the shared report.

**Suggested next step**: Let `reconcile_observation` treat the post-release predicates (`release.main`, `gaps.carried`, `archive.*`) as expected unknowns for a single-plan run that has not reached publication, with a test that reconciles a freshly created standalone record.

- **Migrated from**: v4.15#QG-20 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.25 integration merge 2026-12-08: found after the v4.15.13 carry; carried with the owner's approval of the v4.15.25 push (user-deferred)

#### DF-168: Slide grading does not check centered alignment, and side emptiness only warns

**Source phase**: v4.15.25 Phase 3, 2026-12-07

**Plan reference**: [v4.15.25 plan](../v4.15/plans/v4.15.25-slide-typography-grading.md)

**Reason**: `grade_deck.py` compares left edges only, so a title centered on a different axis than the content below it (seen in a 16:9 deck built on a 4:3 template) passes. Empty sides and interior gaps are warnings, not failures, because their thresholds are not yet tuned on decks the owner approved and rejected (owner decision D5).

**Suggested next step**: Tune the side, gap and alignment thresholds on owner-supplied decks (decision D8), then add a center-axis check and promote the tuned checks to hard failures.

- **Migrated from**: v4.15#DF-138 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.25 integration merge 2026-12-08: found after the v4.15.13 carry; carried with the owner's approval of the v4.15.25 push (user-deferred)

#### DF-169: The deck gate is not wired for Copilot, Kimi, Qwen, Gemini CLI, Antigravity 2 or Devin CLI

**Source phase**: v4.15.25 Phase 5 known-gaps reconciliation, 2026-12-07

**Plan reference**: [v4.15.25 plan](../v4.15/plans/v4.15.25-slide-typography-grading.md)

**Reason**: Owner decision D3 limited the default gate to Claude Code, Codex and Cursor. `settings.json` also reaches four of these hosts, so `deck_gate.py` stays silent for their payloads.

**Suggested next step**: Verify each host's turn-end payload and continuation format with a live session, then remove that host from the core's silence filter and add its payload to `test_deck_gate.py`.

- **Migrated from**: v4.15#DF-139 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.25 integration merge 2026-12-08: found after the v4.15.13 carry; carried with the owner's approval of the v4.15.25 push (user-deferred)

#### DF-170: Off Windows, layout checks are unverified

**Source phase**: v4.15.25 Phase 5 known-gaps reconciliation, 2026-12-07

**Plan reference**: [v4.15.25 plan](../v4.15/plans/v4.15.25-slide-typography-grading.md)

**Reason**: Owner decision D2: LibreOffice renders slide images, but text bounds are not measured, so overflow, mostly empty shapes, overlapping text and the measured empty band report unverified on macOS and Linux.

**Suggested next step**: Evaluate measured text bounds from LibreOffice's own layout (for example its PDF text positions) against PowerPoint on the fixture decks before trusting them as failures.

- **Migrated from**: v4.15#DF-140 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.25 integration merge 2026-12-08: found after the v4.15.13 carry; carried with the owner's approval of the v4.15.25 push (user-deferred)

#### DF-171: The warning thresholds are not tuned on real decks

**Source phase**: v4.15.25 Phase 5 known-gaps reconciliation, 2026-12-07

**Plan reference**: [v4.15.25 plan](../v4.15/plans/v4.15.25-slide-typography-grading.md)

**Reason**: Owner decision D8: alignment (2 pt), spacing (4 pt), interior gap (1.5 in), empty side (a third of the width) and 40 words per slide are starting values, so they only warn.

**Suggested next step**: Grade a folder of decks the owner approved and rejected, record false-failure and miss rates, tune the thresholds, then promote the reliable ones to failures.

- **Migrated from**: v4.15#DF-141 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.25 integration merge 2026-12-08: found after the v4.15.13 carry; carried with the owner's approval of the v4.15.25 push (user-deferred)

#### DF-172: Decks saved outside the workspace are not gated

**Source phase**: v4.15.25 Phase 5 known-gaps reconciliation, 2026-12-07

**Plan reference**: [v4.15.25 plan](../v4.15/plans/v4.15.25-slide-typography-grading.md)

**Reason**: The gate scans the session's workspace (git's deck list plus a bounded walk). A deck written straight to OneDrive, Desktop or another folder is not seen; the skill tells agents to build and grade inside the workspace.

**Suggested next step**: Collect deck paths from the session's tool calls where a platform exposes them, and gate those as well.

- **Migrated from**: v4.15#DF-142 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.25 integration merge 2026-12-08: found after the v4.15.13 carry; carried with the owner's approval of the v4.15.25 push (user-deferred)

#### DF-173: On Cursor the unverified-reply check cannot be enforced

**Source phase**: v4.15.25 Phase 5 known-gaps reconciliation, 2026-12-07

**Plan reference**: [v4.15.25 plan](../v4.15/plans/v4.15.25-slide-typography-grading.md)

**Reason**: Cursor's `stop` payload carries no last assistant message, so an `unverified` grade cannot be matched against the final reply there; the block message still gives the exact report to send.

**Suggested next step**: Re-check Cursor's hook reference for a last-message or transcript field and use it when one is documented.

- **Migrated from**: v4.15#DF-143 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.25 integration merge 2026-12-08: found after the v4.15.13 carry; carried with the owner's approval of the v4.15.25 push (user-deferred)

#### DF-174: The LibreOffice render path does not run in CI

**Source phase**: v4.15.25 Phase 5 known-gaps reconciliation, 2026-12-07

**Plan reference**: [v4.15.25 plan](../v4.15/plans/v4.15.25-slide-typography-grading.md)

**Reason**: `test_libreoffice_renders_one_png_per_slide` skips when LibreOffice is absent, and the CI images do not install it; the path was exercised locally on Windows only.

**Suggested next step**: Decide in a CI/CD-scoped plan whether the Linux job installs LibreOffice and poppler-utils so the live render test runs there.

- **Migrated from**: v4.15#DF-144 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.25 integration merge 2026-12-08: found after the v4.15.13 carry; carried with the owner's approval of the v4.15.25 push (user-deferred)

#### BG-28: The workspace install output test fails on a machine with a global CLAUDE.md - RESOLVED 2026-12-12

**Source phase**: v4.15.25 Phase 5 full-suite run, 2026-12-08

**Plan reference**: [v4.15.25 plan](../v4.15/plans/v4.15.25-slide-typography-grading.md)

**Reason**: `tests/installer/test_workspace_install_output.py` (Bash and PowerShell) installs into a workspace under the system temp folder and isolates `HOME`. `project_claude_files` in `scripts/lib/integrations/claude.py` skips `.claude/CLAUDE.md` only in the home folders it knows, which are the isolated ones, so the real `~/.claude/CLAUDE.md` above the temp folder counts as a blocker. The recorded decision then reads "a CLAUDE.md in the working directory or above takes precedence" and the install writes `CLAUDE.md` instead of the shared `AGENTS.md`. The defect predates v4.15.25, which does not touch these files; CI runners have no global `CLAUDE.md`, so CI passes.

**Suggested next step**: Point the test's temporary root outside the real home, or let the test pass the real home to the blocker scan as a known home, and rerun both variants on a workstation that has a global `CLAUDE.md`.

- **Migrated from**: v4.15#BG-9 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.25 integration merge 2026-12-08: found after the v4.15.13 carry; carried with the owner's approval of the v4.15.25 push (user-deferred)
- **Resolved in**: v4.15.28 (2026-12-12), task T021. On Windows the temporary folder is inside the real profile, so no test-side root avoids the real `~/.claude/CLAUDE.md`. The test now detects a CLAUDE.md-family file above its scratch folder and then expects the project CLAUDE.md row the installer correctly chooses; without one it checks the shared AGENTS.md path as before. Both variants pass on the owner's workstation ("2 passed in 74.36s").

#### MT-27: The Claude Code click approval has no live check yet

**Source phase**: v4.15.26 Phase 2, 2026-12-09.

**Plan reference**: [v4.15.26 plan](../v4.15/plans/v4.15.26-approval-loop-click-and-codex-build.md), task T024.

**Reason**: Tests drive the real binding code with recorded `PreToolUse` and `PostToolUse` payloads, but no installed Claude Code session has yet shown an Approve click being consumed by a record write. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: after installing v4.15.26, render an approval round in Claude Code, click Approve, and confirm the record write succeeds with `capture.source` `host-question-click`.

### AR-34: Antigravity legacy workflow retirement needs a dated vendor check

**Carry-forward contract (v4.13.11)**:
- **Owner**: Antigravity integration owner
- **Severity**: low - stated impact: none before the retirement date, and none after it for the skills surface
- **Blocker**: user-deferred - AR-77 Antigravity legacy workflow retirement applies only after the vendor's dated retirement; acting before it would remove a still-read surface.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Antigravity integration owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.12.0#DF-1`**: After2026-11-01 recheck the vendor retirement date, then remove legacy commands_to_slash workflow emission/config destinations and requalify the platform contract.

**Partial disposition**: Before that date retain dual Skill/workflow distribution so older builds keep their slash surface. AR36 can reference this dated owner without collapsing it into general readback.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.12#DF-1 (reason: vendor-feature); original `v4.12.0#DF-1`, section `v4.12.0`.

#### Original source: DF-1: Antigravity workflow surface retires on 2026-11-01

**Source phase**: v4.12.1 release, platform-contract verification (2026-09-16). **Plan reference**: /update release governance step 4. **Reason**: the vendor documents retirement of the legacy workflow format on 2026-11-01 in favour of the Agent Skills standard. Nexus-Hub already emits every command as BOTH a skill and a workflow (`scripts/lib/integrations/antigravity.py` calls `commands_to_skills` alongside `commands_to_slash`), and the vendor states skills take precedence where both exist, so the skill copy is already what Antigravity executes.

**Impact**: none before the retirement date, and none after it for the skills surface. No re-architecture is required for Antigravity to remain supported.

**Why not now**: dropping workflow emission before the date would remove the slash surface for anyone still on a pre-retirement build. Shipping both is the correct posture until the date passes.

**Owner**: Antigravity integration maintainer. **Status**: open, dated. **Suggested next step**: after 2026-11-01, remove the `commands_to_slash` workflow emission from the Antigravity integration, drop `commands_subdir`/`ide_commands_subdir` from its config, update the read-contract row, and re-run the platform-contract verification. Re-check the date against the vendor page before acting, in case retirement slips.
**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-77`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.12.0`, section `v4.12.0`, and original ID `DF-1`.

**Update 2026-10-20 (v4.14.1 platform-contract pass)**: re-verified. The [migration guide](https://antigravity.google/docs/migration/workflows-to-skills) now states "Current workflows will stop working on October 19, 2026" and "After October 19, 2026, legacy workflow directories are no longer indexed or executable using slash commands." The retirement is in effect, so waiting for the vendor date no longer blocks this entry. The read-contract table no longer labels `~/.gemini/config/workflows/` or `.agents/workflows/` a slash surface, and every command still reaches Antigravity as a command-skill. Not done at release time: removing the `commands_to_slash` emission and `commands_subdir`/`ide_commands_subdir` changes delivered files together with the `contract_checks` and `install_verify` rows and their tests, which is plan work for this entry's owner.

- **Migrated from**: v4.13#AR-77 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-77 Antigravity legacy workflow retirement applies only after the vendor's dated retirement; acting before it would remove a still-read surface.

- **Migrated from**: v4.14.0#AR-35 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-1 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-33: The public contributor view needs rendered confirmation or GitHub Support disposition

**Carry-forward contract (v4.13.11)**:
- **Owner**: Repository owner
- **Severity**: low - a display discrepancy; API and Insights already passed
- **Blocker**: user-credential - AR-76 needs a fresh public contributor-view check and possibly a GitHub Support ticket from the owner.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Repository owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.12.0#QG-2`**: Recheck the public Code contributor surface and reconcile it with API/Insights/user screenshot evidence. If still incorrect, repository owner submits the prepared GitHub Support handoff for supported cache correction or explanation.

**Partial disposition**: API and Insights passed; public Code still showed five on September25. Stale cache is an inference. No ticket submitted and no additional history rewrite justified.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.12#QG-2 (reason: user-credential); original `v4.12.0#QG-2`, section `v4.12.0`.

#### Original source: QG-2: GitHub contributor-view confirmation pending

**Recheck, 2026-09-25**: A fresh unauthenticated Chromium render of the public Code page still shows `Contributors 5` and links to `bendourthe`, `cursoragent`, `benjamin-dourthe`, `claude`, and `dependabot[bot]`. The contributors API returns only `bendourthe` with 1,753 contributions, and current `main` and `develop` shortlogs contain only Ben Dourthe's author identity. A stale GitHub presentation cache is an inference, not a confirmed cause. The [Support handoff draft](../../../archives/v4/v4.12/development/contributor-sidebar-recheck-2026-09-24.md) remains ready; no ticket was submitted. QG-2 stays open.

**Recheck, 2026-09-24**: A fresh unauthenticated Chromium render still shows `Contributors 5` with the same five avatar labels, while both read-only contributor APIs return only `bendourthe`. The [dated recheck and Support handoff draft](../../../archives/v4/v4.12/development/contributor-sidebar-recheck-2026-09-24.md) retain browser version, counts, default-branch SHA and the exact acceptance boundary. QG-2 stays open; no new history rewrite is justified.

**Recheck, 2026-09-22**: The live contributors API now returns only `bendourthe` (1,753 contributions), and the statistics API also returns only `bendourthe` (1,394 non-merge commits). A fresh, unauthenticated Chromium rendering of the public [Code page](https://github.com/bendourthe/Nexus-Hub) still shows `Contributors 5`; its avatar labels identify `bendourthe`, `cursoragent`, `benjamin-dourthe`, `claude`, and `dependabot[bot]`. The rendered Code result fails the one-contributor criterion despite the API results. No new history rewrite is justified by this discrepancy.

**Source phase**: Phase 4. **Plan reference**: T021-T023. **Reason**: the owner approved publication, all 120 reviewed writable refs were updated, both protections were restored exactly, and all five required checks passed. The fresh public clone scans 1,687 commits with zero findings. At `20260914T232622Z`, the contributor API still returned `bendourthe` (1655), `dependabot[bot]` (8), while the Insights default-main graph data contained only `bendourthe` (1,345 non-merge commits). Subsequent user screenshot 1 confirms Insights with Period: All, main, excluding merge commits, showing only bendourthe with 1,345 commits. Screenshot 2 confirms the published ba468f5 tip and a Code sidebar labeled Contributors 5. The other account names cannot be established from the avatars alone. The live API recheck still lists bendourthe and dependabot[bot], while the statistics endpoint lists only bendourthe. The rendered Code result therefore fails the one-contributor criterion; Insights passes. This discrepancy is consistent with GitHub's documented refresh delay, but the Code result is not yet resolved.

**Owner**: Repository owner and publication operator. **Suggested next step**: contact GitHub Support with the publication receipts, earlier screenshots, and the fresh Code-sidebar result; request a supported contributor-cache correction or explanation. Insights is already confirmed by the user's screenshot. GitHub documents about 24 hours for contributor displays to refresh after history changes and recommends contacting Support if they remain incorrect after that window. See [GitHub's stale-contributor guidance](https://docs.github.com/en/repositories/viewing-activity-and-data-for-your-repository/viewing-a-projects-contributors#contributor-data-is-stale-after-history-changes). No further history rewrite is warranted by the current evidence. Existing releases and assets are already verified unchanged. No public-view success or release completion is claimed.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-76`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.12.0`, section `v4.12.0`, and original ID `QG-2`.

- **Migrated from**: v4.13#AR-76 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: AR-76 needs a fresh public contributor-view check and possibly a GitHub Support ticket from the owner.

- **Migrated from**: v4.14.0#AR-34 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-2 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-32: GitHub retained read-only PR references require an explicit scope disposition

**Carry-forward contract (v4.13.11)**:
- **Owner**: Repository owner
- **Severity**: low - a scope disposition of retained read-only refs; writable publication scope is already captured
- **Blocker**: user-deferred - AR-75 retained read-only PR refs need an owner decision or GitHub administrative action.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Repository owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.12.0#QG-1`**: Record the owner disposition of GitHub-retained read-only PR refs outside writable branch/tag publication. If complete purge is required, obtain GitHub supported administrative disposition rather than normal force pushes.

**Partial disposition**: Preserve captured writable/local proof scope and the212 read-only refs limitation. No promise that every old SHA or GitHub mirror disappears.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.12#QG-1 (reason: user-deferred); original `v4.12.0#QG-1`, section `v4.12.0`.

#### Original source: QG-1: GitHub retains read-only pull-request refs

**Source phase**: Phase 4 independent review. **Plan reference**: Goal, T020 and T023. **Reason**: 212 `refs/pull/*` exist on GitHub outside the 119 writable branches/tags. They cannot be replaced by a normal force-push; the local all-ref proof covers the captured 139 local refs, not every GitHub-retained ref.

**Owner**: Repository owner. **Suggested next step**: approve the explicit writable-ref publication scope only with this limitation understood; observe both default-branch contributor surfaces afterward. If purging every GitHub-held ref is required, obtain GitHub's supported administrative disposition separately. Do not promise old SHA disappearance or a clean GitHub mirror that fetches PR refs.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-75`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.12.0`, section `v4.12.0`, and original ID `QG-1`.

- **Migrated from**: v4.13#AR-75 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-75 retained read-only PR refs need an owner decision or GitHub administrative action.

- **Migrated from**: v4.14.0#AR-33 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-3 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-31: Gemini and OpenCode eval configuration isolation remains unproved

**Carry-forward contract (v4.13.11)**:
- **Owner**: Eval-pipeline owner
- **Severity**: low - both branches stay fail-closed until isolation is proved
- **Blocker**: vendor-feature - AR-74 Gemini CLI and OpenCode document no flag that excludes all configuration, so all-configuration isolation cannot be proved.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Eval-pipeline owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.10#EV-1`**: Prove exclusion of Gemini CLI system,user,project,environment and command-line configuration for each eval baseline before enabling provider-backed execution.

**Partial disposition**: GEMINI_CLI_HOME and -e none affect subsets only. Keep current fail-closed behavior; no provider-backed run was made in the source recheck.

**Current residual from `v4.10#EV-2`**: Prove exclusion of OpenCode global,project,remote,managed settings,instructions and plugins before enabling provider-backed execution.

**Partial disposition**: --pure disables plugins; additive config directories/inline overrides do not remove merged layers. Keep current fail-closed behavior.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.10#EV-1 (reason: vendor-feature); original `v4.10#EV-1`, section `Open Items - found 2026-09-21 during v4.10.1 implementation`.

#### Original source: EV-1 - Gemini CLI has no documented all-configuration isolation flag

- **Source phase**: v4.10.1 Phase 2 (T005-T009).
- **What was observed**: the official CLI documents `-e none` for disabling extensions and `--model` for model selection, but separately documents system, user, project, environment, and command-line configuration layers. No flag in the checked official reference excludes them as a whole.
- **2026-09-25 source recheck**: the [current configuration reference](https://geminicli.com/docs/reference/configuration/) documents `GEMINI_CLI_HOME` for user-level configuration and storage, plus separate overrides for system settings paths. It still describes project settings and environment inputs as independent layers. A per-job home alone does not establish the all-configuration isolation needed for a comparable baseline; no provider-backed run was made in this recheck.
- **Current behavior**: provider-backed skill evals requested with `--cli gemini` fail closed before spawning the CLI. Their results are not represented as isolated or comparable.
- **Suggested next step**: establish a documented and tested per-run exclusion of every configuration source before enabling this branch; otherwise keep it fail-closed.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-74`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.10`, section `Open Items - found 2026-09-21 during v4.10.1 implementation`, and original ID `EV-1`.

- **Migrated from**: v4.10#EV-2 (reason: vendor-feature); original `v4.10#EV-2`, section `Open Items - found 2026-09-21 during v4.10.1 implementation`.

#### Original source: EV-2 - OpenCode has no documented all-configuration isolation flag

- **Source phase**: v4.10.1 Phase 2 (T005-T009).
- **What was observed**: the official CLI documents `--pure` as disabling external plugins and documents config path overrides, but no checked flag excludes all operator configuration, instructions, and saved settings.
- **2026-09-25 source recheck**: the [current configuration reference](https://dev.opencode.ai/docs/config/) says configuration files are merged, `OPENCODE_CONFIG_DIR` adds a searched directory after global and project directories, and managed settings override all user-controlled layers. A custom directory or inline override therefore does not prove that operator configuration was excluded; no provider-backed run was made in this recheck.
- **Current behavior**: provider-backed skill evals requested with `--cli opencode` fail closed before spawning the CLI. Their results are not represented as isolated or comparable.
- **Suggested next step**: establish a documented and tested per-run exclusion of global, project, remote, and managed settings before enabling this branch; otherwise keep it fail-closed.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-74`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.10`, section `Open Items - found 2026-09-21 during v4.10.1 implementation`, and original ID `EV-2`.

- **Migrated from**: v4.13#AR-74 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: AR-74 Gemini CLI and OpenCode document no flag that excludes all configuration, so all-configuration isolation cannot be proved.

- **Migrated from**: v4.14.0#AR-32 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-4 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-30: Manual distribution read-path and prose false-positive exercises remain unperformed

**Carry-forward contract (v4.13.11)**:
- **Owner**: Installation and writing owners
- **Severity**: low - manual exercises of already-shipped surfaces; no defect is recorded
- **Blocker**: user-credential - AR-72 needs live non-Claude platforms and a person for MT-1 tests 1 and 3.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Installation and writing owners. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Clause ownership**: MT-1 tests 1 and 3 remain here (distribution read-back and judged prose false positives). Its test 2 is owned by AR-70 and test 4 by AR-71. AR-57 owns the overlapping agent/hook delivery proof; this entry adds the broader installed instruction read-path exercise. The complete MT-1 body below is retained as history, not a second count of AR-70/AR-71.

**Current residual from `v4.5.0#MT-1`**: Run MT-1 test 1: a throwaway installed instruction read-path exercise across three non-Claude platforms, retaining host observations. Run MT-1 test 3: a person judges prose false-positive behavior on their own writing. Tests 2 and 4 remain owned by AR-70 and AR-71, respectively.

**Partial disposition**: Keep one migration owner for this compound source to avoid duplicate provenance. Cross-link AR57 for live platform delivery, the Writing Discipline efficacy owner and the repository-isolation owner; each clause remains independently pending.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.5#MT-1 (reason: user-deferred); original `v4.5.0#MT-1`, section `v4.5.0 - anti-cliche-and-agent-security`.

#### Original source: MT-1 - The four human and manual tests have not been run

- **Source phase**: Phase 7 - final phase.
- **Plan reference**: Human and Manual Testing Suggestions, items 1 to 4.
- **Reason**: All four require a person: a throwaway install across three non-Claude platforms with a read-path check; a judged comparison of replies on two platforms; a hand-judged false-positive rate on the reader's own writing; an attempt to apply the shared-storage control to this repository's own agent surface. The installer was also not run live on this host by standing instruction, so item 1's distribution check rests on the installer smoke suites until a person runs it.
- **Suggested next step**: Run items 1 and 3 before `/update release` if time allows (they are quick); items 2 and 4 after the release, since they need the installed block and real infrastructure respectively. Record outcomes here; item 2 resolves `DF-1` and item 4 resolves `DF-2`.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-72`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.5.0`, section `v4.5.0 - anti-cliche-and-agent-security`, and original ID `MT-1`.

- **Migrated from**: v4.13#AR-72 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: AR-72 needs live non-Claude platforms and a person for MT-1 tests 1 and 3.

- **Migrated from**: v4.14.0#AR-30 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-5 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-29: Repository agent isolation and transitive shared-service reachability remain unqualified

**Carry-forward contract (v4.13.11)**:
- **Owner**: Agent-isolation owner
- **Severity**: medium - the partial 2026-09-24 audit retained fail findings, including a shared-checkout isolation failure
- **Blocker**: user-deferred - AR-71 transitive reachability and shared-checkout isolation is a large design exercise beyond the bounded 2026-09-24 audit findings.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Agent-isolation owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.5.0#DF-2`**: Complete transitive reachability and shared-writable service enumeration for this repository agent environment. Address or explicitly disposition shared-checkout isolation failure and establish an out-of-process allowlist union with retained proof.

**Partial disposition**: Preserve the September24 partial real audit and its fail findings; do not falsely retain the title implication that no audit of any scope exists.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.5#DF-2 (reason: user-deferred); original `v4.5.0#DF-2`, section `v4.5.0 - anti-cliche-and-agent-security`.

#### Original source: DF-2 - No transitive-reachability or shared-writable-service enumeration has been performed on this repository's own agent surface

- **Source phase**: Phase 5 - Agent isolation; Phase 7 - final review.
- **Plan reference**: sub-task 7.3 prompt ("any egress reachability or shared-service enumeration this repository has not performed on its own agent surface") and Human and Manual Testing Suggestions item 4.
- **Reason**: The security comparison raised this as an open question about Nexus-Hub itself: any write-capable service reachable from more than one agent session (a package registry, an artifact store, a CI cache) is a channel until proven otherwise, and any allowlisted destination with its own reach is part of the agent's real reachability. The v4.5.0 plan shipped the controls as catalog guidance; it did not apply them to the agents that develop this repository (CI runners, the MCP servers under `extensions/`, the memory store). That application is a design exercise on real infrastructure, not a documentation task.
- **Suggested next step**: Run human test 4: take step 3 sub-steps 6 to 8 and step 5 sub-steps 5 to 7 of `agent-execution-isolation` and apply them to this repository's CI and local agent surface, producing the two named artifacts (the shared-writable-service enumeration and the transitive-reachability union). If the controls cannot be applied as written, they are too abstract and the skill should be revised.

**Bounded audit, 2026-09-24**: The [shared-writable-service inventory](../../../archives/v4/v4.5/development/isolation-audit/shared-writable-services.md) and [transitive-reachability assessment](../../../archives/v4/v4.5/development/isolation-audit/transitive-reachability.md) now name the observed local checkout, user cache, GitHub cache and artifact surfaces, direct GitHub API access, configured web-fetch egress, and CI runner limits. The local shared checkout fails the per-session isolation minimum, and no out-of-process egress allowlist was evidenced in the inspected configuration from which to prove a transitive union. DF-2 remains open; these records are findings and design inputs, not a security pass or an exhaustive host inventory.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-71`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.5.0`, section `v4.5.0 - anti-cliche-and-agent-security`, and original ID `DF-2`.

- **Migrated from**: v4.13#AR-71 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-71 transitive reachability and shared-checkout isolation is a large design exercise beyond the bounded 2026-09-24 audit findings.

- **Migrated from**: v4.14.0#AR-29 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-6 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-28: Writing Discipline benefit has not been judged on real replies

**Carry-forward contract (v4.13.11)**:
- **Owner**: Writing Discipline owner
- **Severity**: low - efficacy measurement of an instruction clause; presence and parity are already enforced
- **Blocker**: user-deferred - AR-70 needs human judgment of replies on two platforms.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Writing Discipline owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.5.0#DF-1`**: Compare real replies across at least two platforms with human judgments of cleaner versus stiff/canned wording.

**Partial disposition**: Presence/parity and detector fixtures do not measure usefulness or human quality.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.5#DF-1 (reason: user-deferred); original `v4.5.0#DF-1`, section `v4.5.0 - anti-cliche-and-agent-security`.

#### Original source: DF-1 - Whether the always-on Writing Discipline clause improves replies is unverified by a person

- **Source phase**: Phase 1 - Writing Discipline rule; Phase 7 - final review.
- **Plan reference**: sub-task 1.5 (measured cost) and Human and Manual Testing Suggestions item 2.
- **Reason**: The cost is measured and justified on its own terms (163 words, roughly 215 tokens per turn per platform in use; ceilings raised by exactly the delta and recorded in `docs/policy/doc-budgets.md`). The benefit cannot be measured by a test: whether the self-check clause changes a live reply, and whether the change is an improvement or stiffness, is a judgment a person makes by asking a cliche-prone question on two platforms and reading the answers. Nobody has done that yet.
- **Suggested next step**: Run human test 2 after the release lands on at least two platforms; if the replies read as stiff rather than cleaner, shorten the prohibition list before touching the self-check clause, since the clause is the load-bearing part (see the decision record `docs/decisions/implemented/policy/2026-09-04-writing-discipline-binds-chat-replies.md`).

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-70`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.5.0`, section `v4.5.0 - anti-cliche-and-agent-security`, and original ID `DF-1`.

- **Migrated from**: v4.13#AR-70 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-70 needs human judgment of replies on two platforms.

- **Migrated from**: v4.14.0#AR-28 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-7 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-27: Native browser zoom and OS occlusion need real host qualification

**Carry-forward contract (v4.13.11)**:
- **Owner**: Guide and browser qualification owner
- **Severity**: low - effective-width reflow and hidden-state behavior already have automated proof
- **Blocker**: user-deferred - AR-69 native 200% zoom and OS occlusion need observation on a real host by a person.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Guide and browser qualification owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.4.6#MT-446-2`**: Verify native 200% browser zoom on a real host. Verify actual OS occlusion delivery and observed guide visibility behavior.

**Partial disposition**: Effective-width CSS reflow and an instrumented hidden-state test were explicitly narrower. Current hidden-animation fixes do not prove this host boundary.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.4#MT-446-2 (reason: user-deferred); original `v4.4.6#MT-446-2`, section `v4.4.6 - guide-learning-experience`.

#### Original source: MT-446-2 - Native 200% browser zoom and OS occlusion delivery are not proven by effective-width reflow or an instrumented hidden-state test

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: MT-446-2

**Gap and gate impact**: Native 200% browser zoom and OS occlusion delivery are not proven by effective-width reflow or an instrumented hidden-state test

**Owner**: Guide owner on the target browser/OS

**Next step**: Perform the environment exercise; retain browser, OS, observations, and any affected correction. Native/fallback fullscreen and reduced-motion handlers have automated proof.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-69`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.4.6`, section `v4.4.6 - guide-learning-experience`, and original ID `MT-446-2`.

- **Migrated from**: v4.13#AR-69 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-69 native 200% zoom and OS occlusion need observation on a real host by a person.

- **Migrated from**: v4.14.0#AR-27 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-8 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-26: OpenClaw tool interception requires an independently scoped typed plugin

**Carry-forward contract (v4.13.11)**:
- **Owner**: OpenClaw integration owner
- **Severity**: low - the guardrail surface is explicitly reported NOT COVERED rather than claimed
- **Blocker**: vendor-feature - AR-68 typed OpenClaw interception needs a plugin surface the vendor does not expose; only lifecycle hooks are documented.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: OpenClaw integration owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.3.0#DF-4`**: Scope or explicitly decline a typed OpenClaw plugin for actual tool interception and responsive-write guard parity; retain NOT COVERED until proof exists.

**Partial disposition**: Lifecycle hooks and native skills do not gate tool calls. AR56 Gemini/Kimi upstream hook-path issues are different capabilities.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.3#DF-4 (reason: vendor-feature); original `v4.3.0#DF-4`, section `v4.3.0 - agentic-verification-discipline`.

#### Original source: DF-4 - OpenClaw tool interception requires a typed plugin

- **Source phase**: Phase 5 platform-contract verification
- **Plan reference**: `docs/archives/v4/v4.3/plans/v4.3.0-agentic-verification-discipline.md` T021 / T023
- **Evidence**: Current official OpenClaw documentation exposes native skills and lifecycle hooks, but those managed hooks do not intercept or gate tool calls. Tool gating requires a typed plugin.
- **Impact**: Nexus-Hub can deliver verified OpenClaw skills and document lifecycle-hook discovery, but it cannot claim responsive-write guard parity through the native hook surface.
- **Owner**: Platform integration maintainer.
- **Next step**: Scope and review a typed OpenClaw tool-interception plugin in a future platform plan; until then, keep the guardrail surface explicitly `NOT COVERED` and do not synthesize a shell-hook port.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-68`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.3.0`, section `v4.3.0 - agentic-verification-discipline`, and original ID `DF-4`.

- **Migrated from**: v4.13#AR-68 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: AR-68 typed OpenClaw interception needs a plugin surface the vendor does not expose; only lifecycle hooks are documented.

- **Migrated from**: v4.14.0#AR-26 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-9 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-25: Technical and nontechnical comprehension and final visual review remain unverified

**Carry-forward contract (v4.13.11)**:
- **Owner**: Guide owner and representative readers
- **Severity**: low - human comprehension evidence for documentation; no product defect
- **Blocker**: user-deferred - AR-67 needs technical and nontechnical human readers and a final human visual review.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Guide owner and representative readers. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.4.6#MT-446-1`**: Obtain unassisted technical and nontechnical reader exercise results and final user visual review for D13/T026.

**Partial disposition**: Shares a human-training owner with v4.2 workshop but does not replace the five-person requirement with a two-person sample.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.4#MT-446-1 (reason: user-deferred); original `v4.4.6#MT-446-1`, section `v4.4.6 - guide-learning-experience`.

#### Original source: MT-446-1 - Technical and non-technical comprehension plus final user visual review are unverified; D13 and T026 remain open

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: MT-446-1

**Gap and gate impact**: Technical and non-technical comprehension plus final user visual review are unverified; D13 and T026 remain open

**Owner**: Guide owner and two readers

**Next step**: Complete the [unassisted exercise](../../../archives/v4/v4.4/development/guide-learning-experience/phase-7/manual-review.md), retain actual responses, and address unclear concepts before publication. Carries HT-4.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-67`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.4.6`, section `v4.4.6 - guide-learning-experience`, and original ID `MT-446-1`.

- **Migrated from**: v4.13#AR-67 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-67 needs technical and nontechnical human readers and a final human visual review.

- **Migrated from**: v4.14.0#AR-25 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-10 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-24: The five-person Training workshop remains unperformed

**Carry-forward contract (v4.13.11)**:
- **Owner**: Guide owner and five participants
- **Severity**: low - cohort validation of training material; no product defect
- **Blocker**: user-deferred - AR-66 needs a five-person workshop cohort for the v4.2.2 and v4.2.3 origins.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Guide owner and five participants. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.2.2#DF-2`**: Run the eight-step Training walkthrough with a cohort of five and record stalls and comprehension results.

**Partial disposition**: Both source patch entries represent the same inherited workshop obligation; preserve both origins. Rendered QA, keyboard, contrast and reduced motion do not satisfy cohort evidence.

**Current residual from `v4.2.3#DF-2`**: Run the eight-step Training walkthrough with a cohort of five and record stalls and comprehension results.

**Partial disposition**: Both source patch entries represent the same inherited workshop obligation; preserve both origins. Rendered QA, keyboard, contrast and reduced motion do not satisfy cohort evidence.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.2#DF-2-v422 (reason: user-deferred); original `v4.2.2#DF-2`, section `v4.2.2 - guide-cinematic-rebuild`.

#### Original source: DF-2-v422 - The five-person workshop validation was not run

- **Source phase**: Phase 7 - Architecture refactor, known-gaps, CI/CD
- **Plan reference**: `docs/archives/v4/v4.2/plans/v4.2.2-guide-cinematic-rebuild.md` T027
- **Reason**: Inherited from v4.2.1 DF-1. No cohort of five participants exists to run a workshop against. Rendered QA, WCAG AA contrast, keyboard, and reduced-motion checks were all run and are recorded; the workshop specifically was not, and is not claimed.
- **Suggested next step**: When a cohort is available, run the eight-step Training walkthrough with five people and record where they stall. Until then this stays open rather than being marked satisfied by proxy evidence.

**Original source identity**: `v4.2.2#DF-2` in `v4.2.2 - guide-cinematic-rebuild`; normalized stable ID `DF-2-v422` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-66`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.2.2`, section `v4.2.2 - guide-cinematic-rebuild`, and original ID `DF-2`.

- **Migrated from**: v4.2#DF-2-v423 (reason: user-deferred); original `v4.2.3#DF-2`, section `v4.2.3 - guide-refinement`.

#### Original source: DF-2-v423 - The five-person workshop validation was not run

- **Source phase**: carried from v4.2.2 DF-2
- **Plan reference**: `docs/archives/v4/v4.2/plans/v4.2.3-guide-refinement.md` T031
- **Reason**: no cohort of five participants exists. Rendered QA, WCAG AA contrast, keyboard, and reduced-motion checks were all run and recorded; the workshop specifically was not, and is not claimed.
- **Suggested next step**: when a cohort is available, run the eight-step Training walkthrough with five people and record where they stall.

**Original source identity**: `v4.2.3#DF-2` in `v4.2.3 - guide-refinement`; normalized stable ID `DF-2-v423` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-66`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.2.3`, section `v4.2.3 - guide-refinement`, and original ID `DF-2`.

- **Migrated from**: v4.13#AR-66 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-66 needs a five-person workshop cohort for the v4.2.2 and v4.2.3 origins.

- **Migrated from**: v4.14.0#AR-24 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-11 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-23: Optional scanner presets lack live none, some, and all-tool receipts

**Carry-forward contract (v4.13.11)**:
- **Owner**: Security-audit owner
- **Severity**: low - fixture tests cover the presets; only live binary execution is unrecorded
- **Blocker**: user-deferred - AR-65 all-tools leg needs a host provisioned with semgrep, gitleaks, osv-scanner, trivy, checkov and pip-audit together.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Security-audit owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.1.1#DF-1`**: On an already provisioned host execute security-audit with some, none and all applicable optional scanners, retaining UNAVAILABLE states and receipts. Cover Semgrep, gitleaks, OSV-Scanner, npm audit, pip-audit, Trivy and Checkov when applicable.

**Partial disposition**: Fixture tests are narrower than live binary execution. The source plan prohibits adding real scanner execution to repository CI.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.1#DF-1-v411 (reason: user-deferred); original `v4.1.1#DF-1`, section `v4.1.1`.

#### Original source: DF-1-v411 - Live optional scanners were not executed on the implementation host

- **Source phase**: Phase 5 - Architecture Refactor, Known-Gaps Reconciliation, and CI/CD
- **Plan reference**: `docs/archives/v4/v4.1/plans/v4.1.1-adoption-openworker-security-refinement.md` T025 / T032
- **Evidence**: Fixture-driven closure-gate tests pass without invoking Semgrep, gitleaks, OSV-Scanner, npm audit, pip-audit, Trivy, or Checkov. Phase 4 history records that those binaries were not present or not executed.
- **Reason deferred**: The plan forbids adding real scanner execution to Nexus-Hub CI. Host-local binaries are optional; missing tools must remain visible as `UNAVAILABLE`.
- **Next action**: On a machine that already has the optional tools, run the `security-audit` preset once with some, none, and all applicable scanners and keep the receipts.

**Original source identity**: `v4.1.1#DF-1` in `v4.1.1`; normalized stable ID `DF-1-v411` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-65`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.1.1`, section `v4.1.1`, and original ID `DF-1`.

- **Migrated from**: v4.13#AR-65 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-65 all-tools leg needs a host provisioned with semgrep, gitleaks, osv-scanner, trivy, checkov and pip-audit together.

- **Migrated from**: v4.14.0#AR-23 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-12 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-22: Live prompting roster completeness and CLI model qualification remain unproved

**Carry-forward contract (v4.13.11)**:
- **Owner**: Prompting-profile owner
- **Severity**: low - profile and roster completeness is advisory; no install or runtime path depends on it
- **Blocker**: user-credential - AR-64 needs account-backed CLI and model enumeration to complete the canonical roster, the Codex picker entry and profiles.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: Prompting-profile owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v4.1.0#DF-1`**: Requalify prompting profiles against a complete then-current canonical model-ID roster, preserving platform/provider separation. Determine whether the old GPT-5.6 profile deficit is now fully closed by later profile publication and retain only current roster/profile mismatches.

**Partial disposition**: Group with v4.7 DF-2 and v4.9 MT-1, retaining distinct profile, CLI-picker and roster-completeness clauses. Later 16-model schema/profile qualification is not a complete account roster.

**Current residual from `v4.7.0#DF-2`**: Verify current Codex CLI/account picker availability and canonical identity of gpt-6-astra independently of the provider API catalog and profile presence.

**Partial disposition**: September24 picker still omitted it; API-profile correctness did not establish CLI availability. Group with model-roster owner without assuming the old account state remains current.

**Current residual from `v4.9#MT-1`**: Obtain a supported complete canonical-ID account roster and qualify current profiles with the deterministic writer before changing roster hashes or last_verified.

**Partial disposition**: Retain Haiku and GPT-5.6-family later profile publication closures (PR314/PR316) and 16/16 profile schema qualification. Account-backed Opus5.5 display-name picker visibility did not prove canonical ID or complete roster; helper models=[] stayed incomplete.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v4.1#DF-1-v410 (reason: user-credential); original `v4.1.0#DF-1`, section `v4.1.0`.

#### Original source: DF-1-v410 - Prompting profile layer does not match the live Codex roster

- **Source phase**: v4.1.0 release preparation
- **Evidence**: On 2026-08-31, `python scripts/check_model_prompting_freshness.py --advisory gpt-5.6-sol gpt-5.6-terra gpt-5.6-luna` reported `DRIFTED`: the three supplied live Codex model IDs are unprofiled and the four recorded Claude entries are absent from that host roster. The current v4.4 model map independently lists those three Codex IDs.
- **Reason deferred**: The advisory is intentionally not a release or CI gate, and a conformant refresh requires the separate calibrated `/tune-prompting` research and adversarial-verification workflow rather than a release-time hand edit.
- **Next action**: Run `/tune-prompting` in a separately scoped plan, calibrate on one live model before widening, and retain any unverified models as explicit gaps.

**Original source identity**: `v4.1.0#DF-1` in `v4.1.0`; normalized stable ID `DF-1-v410` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-64`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.1.0`, section `v4.1.0`, and original ID `DF-1`.

- **Migrated from**: v4.7#DF-2 (reason: user-credential); original `v4.7.0#DF-2`, section `v4.7.0 - model-behavior-and-distribution-integrity (with the gpt-6-astra-prompting amendments folded in)`.

#### Original source: DF-2 - The Codex CLI does not yet list `gpt-6-astra`, so the codex profile entry reads DRIFTED

- **Source phase**: Amendment Phase 3 - the first OpenAI prompting profile (T049).
- **Plan reference**: `v4.7.0-adoption-gpt-6-astra-prompting.md` sub-task 3.3.
- **Reason**: `enumerate-models.sh codex` (`codex debug models`) on 2026-09-05 returned six models (`codex-auto-review`, `gpt-5.2`, `gpt-5.3-codex`, `gpt-5.4`, `gpt-5.4-mini`, `gpt-5.5`) and not `gpt-6-astra`, which the vendor's API catalog lists as generally available. The layer's invariant (the index never claims a model it has no roster entry for) widens the codex entry's roster to include the profiled model, so `check_model_prompting_freshness.py --platform codex <live ids>` reports DRIFTED with `gpt-6-astra` as "recorded but no longer live". The profile itself is correct for the API surface the vendor documents; the drift is between the CLI's picker and the API catalog.
- **Suggested next step**: Re-run `enumerate-models.sh codex` at the next release; when the CLI lists `gpt-6-astra`, re-stamp the codex entry through the writer and this item closes. If the CLI never lists it, re-home the profile under an API-platform id in a later schema decision.

**2026-09-24 recheck**: The installed Codex CLI picker still lists six models and omits `gpt-6-astra`; the [archived read-only result](../../../archives/v4/v4.7/development/model-map-followup/verification.md) keeps API availability separate from CLI availability. DF-2 remains open and no profile was re-stamped.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-64`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.7.0`, section `v4.7.0 - model-behavior-and-distribution-integrity (with the gpt-6-astra-prompting amendments folded in)`, and original ID `DF-2`.

- **Migrated from**: v4.9#MT-1 (reason: user-credential); original `v4.9#MT-1`, section `Follow-up Items - found 2026-09-08 during post-v4.8.0 follow-up`.

#### Original source: MT-1 - Incomplete prompting-profile coverage and roster freshness

- **Source**: the post-v4.8.0 `/tune-prompting` full roster sweep.
- **What was observed on 2026-09-08**: 12 of 16 rostered models were profiled. Four were not, each for a sourced reason rather than for lack of effort:
    - **`claude-haiku-4-5`**: Anthropic's model-specific guidance table lists dedicated prompting pages for Fable 5.1, Fable 5, Sonnet 5, Opus 5, and Opus 4.8 only. Haiku 4.5 is covered by the general best-practices reference, which is model-agnostic across current Claude models and therefore yields no model-SPECIFIC claim.
    - **`gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna`**: OpenAI's prompt-engineering guide documents `gpt-6-astra` (already profiled) and reasoning-versus-GPT guidance generally. It names no member of the 5.6 family, so there is nothing model-specific to record.
- **Why this is the correct outcome, not a shortfall**: the runbook is explicit that no primary source found means zero claims rather than a guess, because an unsourced claim in the layer is indistinguishable from a hallucinated one and every later phase treats recorded claims as verified input. All four are reported UNVERIFIED by `verify_model_prompting_profiles.py`, which treats that as tracked rather than as a gate failure.
- **Suggested next step**: re-check at the next `/tune-prompting` run. A vendor publishing a per-model page is the trigger; nothing else changes the answer. Do not fill these from the general guidance, which would silently convert model-agnostic advice into a model-specific claim.

**Source recheck, 2026-09-23**: The original observation above remains the record of the 2026-09-08 sweep, but its statement that OpenAI names no GPT-5.6 member is no longer current. [OpenAI's GPT-5.6 guide](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-5.6) now names Sol, Terra, and Luna and differentiates their workload and cost positioning; its prompting advice is framed for the GPT-5.6 family, not as distinct instructions for each member. [Anthropic's prompting reference](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices) still has no dedicated Haiku 4.5 prompting page, although it names Haiku in a shared context-awareness subsection. No per-model profile was written or re-stamped in this source-only recheck. MT-1 remains open for a qualified `/tune-prompting` pass rather than treating family guidance or model-selection advice as a verified per-model prompting difference.

**Source recheck, 2026-09-25**: [Anthropic's advisor-tool reference](https://platform.claude.com/docs/en/agents-and-tools/tool-use/advisor-tool) contains an alternative Haiku 4.5 system prompt for predominantly coding or write-task executors using the optional `advisor` tool. Advisor calls forward the executor's full transcript to a separate server-side inference and are billed at the advisor model's rates; Anthropic also reports a browse-comprehension regression for the alternative block. This conditional tool configuration is not a generally applicable Haiku prompting profile and does not authorize transcript forwarding or extra spend in Nexus-Hub. [Anthropic's general prompting reference](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices) still lists no dedicated Haiku prompting page, while [OpenAI's GPT-5.6 guide](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-5.6) names Sol, Terra, and Luna for model selection but frames its prompting advice at family scope. No profile or freshness stamp changed in this source-only pass; MT-1 remains open.

**Haiku calibration, 2026-09-25**: [Anthropic's Haiku 4.5 migration guide](https://platform.claude.com/docs/en/models/haiku-4-5/migration-guide) specifically recommends considering `thinking: {type: "enabled", budget_tokens: N}` for coding and reasoning tasks; its [extended-thinking reference](https://platform.claude.com/docs/en/build-with-claude/extended-thinking) confirms that Haiku 4.5 supports this manual mode, while newer adaptive-mode guidance must not be copied to it. Independent source, currency, and actionability reviews found the recommendation usable as one conditional, model-specific profile claim after correcting the quoted API value. The installed Claude Code picker includes Haiku 4.5, but the enumeration helper returns only a picker sentinel, not a complete model-ID roster; the index's 2026-09-08 config roster cannot be re-stamped as live evidence. No profile or freshness marker was written. Capture the complete current Claude roster, run the deterministic one-model planner and writer, and verify the generated layer before closing the Haiku portion of MT-1; the three GPT-5.6 entries remain separate. The [archived calibration receipt](../../../archives/v4/v4.9/development/haiku-profile-calibration-2026-09-25/verification.md) preserves the bounded evidence.

**Claim-only qualification, 2026-09-25**: The deterministic writer now accepts a sourced claim for an already-rostered model without refreshing the roster date, provenance, or hash, and rejects unknown models and malformed roster refreshes. The qualified Haiku 4.5 claim was written through that path; the structural validator reports 13 of 16 profiled models and still dates the roster to 2026-09-08. This local qualification does not establish a complete live Claude roster, and the three GPT-5.6 entries remain unprofiled. At this local stage, MT-1 remained open for protected publication and those separate evidence gates. See the [bounded verification](../../../archives/v4/v4.9/development/haiku-profile-claim-only-2026-09-25/verification.md).

**Publication, 2026-09-25**: [PR #314](https://github.com/bendourthe/Nexus-Hub/pull/314) merged the claim-only writer and Haiku profile after 21 hosted checks passed with one intentional skip; [post-merge run 36137890656](https://github.com/bendourthe/Nexus-Hub/actions/runs/36137890656) passed smoke and provenance. The complete live Claude roster and the three GPT-5.6 profiles remain separate MT-1 gates.

**GPT-5.6 family qualification, 2026-09-25**: [OpenAI's current GPT-5.6 guide](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-5.6) supports one family-scoped migration-effort comparison for Sol, Terra, and Luna; their official model pages confirm the available effort settings. Three independent refutation lenses per candidate qualified a claim that excludes prior effort `none` and promises no quality equivalence. The claim-only writer generated all three per-model mirrors with an explicit family-scope note, and the structural gate reports 16 of 16 models in the recorded roster profiled without changing its 2026-09-08 date. The focused set passed 123 tests after removing a shipped-seed test that incorrectly required the roster to remain incomplete; a fixture still covers the unprofiled path. Claude Code 2.1.282 still returns a picker sentinel, and its account-backed `/model` view exposes display names rather than a complete canonical ID roster. MT-1 remains open for complete live roster evidence and protected publication. See the [bounded verification](../../../archives/v4/v4.9/development/gpt56-family-profiles-2026-09-25/verification.md).

**GPT-5.6 publication, 2026-09-25**: [PR #316](https://github.com/bendourthe/Nexus-Hub/pull/316) merged the three family-scoped profiles at `65baca12`; its hosted required checks passed, and [post-merge run 36162158349](https://github.com/bendourthe/Nexus-Hub/actions/runs/36162158349) passed smoke and provenance at that merge commit. The recorded roster still dates to 2026-09-08, and neither the merged profiles nor the post-merge jobs prove a complete live Claude model-ID roster. MT-1 remains open only for that roster-freshness gate.

**Public-catalog recheck, 2026-09-27**: [Anthropic's September 24 release notes](https://platform.claude.com/docs/en/release-notes/overview) and [current models overview](https://platform.claude.com/docs/en/models/overview) name `claude-opus-5-5`, which is absent from the recorded 2026-09-08 config roster. This proves that the recorded roster is stale against the public Claude API catalog, not that this model is available in the user's Claude Code account. The local Claude Code enumeration helper still returns `{"source":"picker","models":[]}`; no complete canonical picker/API roster was available. The profile schema passes with 16 of 16 recorded models, but that result is not current-roster completeness. No profile, roster hash, or `last_verified` value changed. MT-1 remains open: obtain a complete live roster before adding a new model through the deterministic writer or refreshing the roster date.

**Account-picker recheck, 2026-09-27**: Installed Claude Code 2.1.282 opened the account-backed `/model` picker in the already trusted checkout, with Opus 5.5 selected on the Claude Team account; the picker also showed other model display names but offered no complete canonical model-ID enumeration. The session exited without selecting another model or sending an inference prompt. This establishes account picker availability of Opus 5.5, narrowing the public-catalog note above, but it does not establish the canonical ID or a complete live roster. No profile, roster hash, or `last_verified` value changed; MT-1 remains open for a supported complete-ID read path and deterministic profile qualification.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-64`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.9`, section `Follow-up Items - found 2026-09-08 during post-v4.8.0 follow-up`, and original ID `MT-1`.

- **Migrated from**: v4.13#AR-64 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: AR-64 needs account-backed CLI and model enumeration to complete the canonical roster, the Codex picker entry and profiles.

- **Migrated from**: v4.14.0#AR-22 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-13 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-21: The four MCP scaffolders lack real generation and server-start receipts

**Carry-forward contract (v4.13.11)**:
- **Owner**: MCP scaffolder owner
- **Severity**: low - an unproved scaffolder start affects only users of the four mcp-builder scaffolders
- **Blocker**: user-deferred - AR-63 needs the scaffold, compile and stdio handshake legs on Linux and macOS; Linux can run in a local Docker container (Docker 29.2.1) but was not run in v4.13.11, and macOS needs a macOS host.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Owner**: MCP scaffolder owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v1.1#DF-007`**: Execute all four Bash/PowerShell FastMCP and TypeScript scaffolders on clean supported hosts. Check successful generation, compile/type-check and a real startup or stdio handshake against the generated server for both stacks.

**Partial disposition**: Static syntax, recursive delivery and unrelated installer smoke do not prove a scaffolded server starts.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v1.1#DF-007 (reason: user-deferred); original `v1.1#DF-007`, section `Open Items`.

#### Original source: DF-007 -- Phase 6 mcp-builder bundled scaffolders not exercised end-to-end

**Source phase**: Phase 6, sub-task 6.3 (cross-platform installer verification).
**Plan reference**: [docs/archives/v1/v1.1/plans/adoption-skills.md](../../../archives/v1/v1.1/plans/adoption-skills.md) lines 445-451 (sub-task 6.3) and the cross-cutting constraint at lines 535-543.
**Reason**: Phase 6 added two new skills (`brand-styling` in specialized-domains, `mcp-builder` in ai-development) and four bundled scaffolding scripts under `mcp-builder/scripts/`: `init-mcp-fastmcp.sh`, `init-mcp-fastmcp.ps1`, `init-mcp-ts.sh`, `init-mcp-ts.ps1`. Static validation was performed and is clean: `bash -n` clean on both `.sh` files; ShellCheck (`--severity=warning`) clean on both; PowerShell parser (`[System.Management.Automation.Language.Parser]::ParseFile`) clean on both `.ps1` files. The existing recursive-copy primitives (`safe_folder_copy` / `Safe-Folder-Copy`) auto-distribute the bundled subdirs without an installer edit (the same machinery validated in Phase 3 / WN-001). However, end-to-end execution of the four scaffolders against a real Python 3.10+ / Node 20+ host -- actually running `init-mcp-fastmcp.sh hello-server` to scaffold a working FastMCP server, then `mcp dev server.py` to confirm the inspector loads, and the equivalent for the TS path -- was NOT performed in this session. The work-environment constraint (Windows 11 + PowerShell + this conversation's tool surface) does not include a way to spin up Python venvs and full Node installs to verify a complete scaffold-and-launch cycle for both stacks.
**Resolution applied in Phase 6**: None -- intentionally deferred. The scaffolders are syntactically valid and follow the same shape as the validated Phase 4 `init-artifact.{sh,ps1}` precedent. The risk surface is "the scaffolded server actually starts under `mcp dev` / `npm run dev`", which is not catchable by static syntax validation.
**Suggested next step**: Add a CI matrix step (or a manual release-readiness smoke task before the v1.1.5 -> v1.2.0 bump) that, on a Linux runner with Python 3.10+ and Node 20+ installed, executes each of the four scaffolders against a clean fixture directory and verifies: (a) the scaffold step exits 0; (b) the resulting `server.py` (FastMCP) or `src/server.ts` (TS SDK) file exists with the expected shape; (c) `python -m py_compile server.py` (FastMCP) or `tsc --noEmit` (TS SDK) returns 0; (d) optionally, `mcp dev server.py` / `npm run dev` starts and responds to a stdio handshake from a test client. This gap rolls up into the cumulative DF-003 / DF-005 / DF-006 cross-OS verification queue scheduled for Phase 7's `/update-version` step.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-63`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v1.1`, section `Open Items`, and original ID `DF-007`.

- **Migrated from**: v4.13#AR-63 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-63 needs the scaffold, compile and stdio handshake legs on Linux and macOS; Linux can run in a local Docker container (Docker 29.2.1) but was not run in v4.13.11, and macOS needs a macOS host.

- **Migrated from**: v4.14.0#AR-21 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-14 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-20: Exact installed helper delivery remains unproved across supported operating systems

**Carry-forward contract (v4.13.11)**:
- **Owner**: Installer-smoke test owner
- **Severity**: low - the exact helper expectation is qualified locally; only Linux and macOS installer receipts remain
- **Blocker**: user-deferred - AR-62 keeps the Linux and macOS workspace-installer receipts for v1.1 DF-006 and DF-008; the Linux leg can run in a local Docker container on this host (Docker 29.2.1) but was not run in v4.13.11, and the macOS leg needs a macOS host.
- **Acceptance**: Record an evidence-backed disposition for every current residual clause in this entry; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.
- **Proving command**: manual: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.
- **Future plan**: v4.14 follow-up plan that the named owner supplies or selects (per this entry's Future plan ownership field)

**Partial implementation, 2026-10-10 (v4.13.11 T013)**: EXPECTED_SCRIPTS now names package_skill.py, aggregate_benchmark.py, skill_eval_viewer.py, optimize_skill_description.py and generate_report.py, which both unchanged installers already distribute. Nine actual checker invocations against faithful disposable Windows copies include success and refusal for every missing helper. This closes the exact-expectation clause; actual Linux and macOS workspace-installer receipts for DF-006/DF-008 remain open. Evidence: [Phase 3 checkpoint](../../../archives/v4/v4.13/development/v4.13.11-phase-3-checkpoint.json).

**Owner**: Installer-smoke test owner. **Status**: open; PLAN except the explicitly admitted installed-helper delivery candidate.

**Future plan ownership**: The named owner must supply or select a v4.14 follow-up plan for clauses remaining after this sweep; the existing push-size-guard plan is not assigned unrelated work.

**Current residual from `v1.1#DF-006`**: Capture actual Linux and macOS workspace-installer receipts proving `aggregate_benchmark.py`, `skill_eval_viewer.py` and `optimize_skill_description.py` reach the installed scripts path, together with the retained source cumulative Phase 2, Phase 4 and Phase 5 delivery obligations. The exact `EXPECTED_SCRIPTS` additions are qualified locally by Phase 3 T013; faithful Windows copies do not prove real installer delivery.

**Partial disposition**: Existing generic recursive-copy and syntax tests do not by themselves prove these exact outputs. AR26 covers a different live macOS curl bootstrap boundary.

**Current residual from `v1.1#DF-008`**: Capture actual Linux and macOS workspace-installer receipts proving `package_skill.py` reaches the installed scripts path and covering the retained source cumulative Phase 2, Phase 4, Phase 5, Phase 6 and Phase 7 bundle/helper delivery obligations. The exact `EXPECTED_SCRIPTS` addition is qualified locally; real installer delivery remains open.

**Partial disposition**: Group with DF-006 without replacing its exact helper list. The package round-trip tests are narrower than installer delivery.

**Acceptance**: Record an evidence-backed disposition for every current residual clause above; retain unproved or account/host/human-bound clauses as PLAN. Complete original source obligations remain individually traceable below.

**Proving action**: Follow each original source's retained command or manual protocol and record its actual output, host and scope. If the required host/account/person is unavailable, do not mark this owner resolved.

- **Migrated from**: v1.1#DF-006 (reason: user-deferred); original `v1.1#DF-006`, section `Open Items`.

#### Original source: DF-006 -- Phase 5 cross-OS installer dry-run deferred (extends DF-003 / DF-005)

**Source phase**: Phase 5, sub-task 5.6 (cross-platform installer verification).
**Plan reference**: [docs/archives/v1/v1.1/plans/adoption-skills.md](../../../archives/v1/v1.1/plans/adoption-skills.md) lines 387-392 (sub-task 5.6) and the cross-cutting constraint at lines 535-543.
**Reason**: Phase 5 added three repo-level Python scripts (`scripts/aggregate_benchmark.py`, `scripts/skill_eval_viewer.py`, `scripts/optimize_skill_description.py`) and registered all three in BOTH `scripts/installer.sh` and `scripts/installer.ps1` per the AGENTS.md "Installer-Aware Changes" rule. Verification on Windows + Git Bash was performed: `bash -n scripts/installer.sh` clean; PowerShell parser (`[System.Management.Automation.Language.Parser]::ParseFile`) clean on `installer.ps1`; ShellCheck clean on `installer.sh` and `install.sh`; the three scripts compile clean (`python -m py_compile`); the new pytest module (`catalog/hooks/tests/test_eval_loop.py`) passes 14/14; the dry-run mode of `optimize_skill_description.py` is exercised under three pytest cases (schema, determinism under fixed seed, no-CLI-invocation under empty PATH). Real `bash scripts/installer.sh` execution into a throwaway directory on a real macOS or Linux host was not run.
**Resolution applied in Phase 5**: None - intentionally deferred per the same rationale as DF-003 / DF-005 (the work-environment constraint is Windows 11 + PowerShell). Both installers' `safe_copy` / `Safe-Copy` primitives are already exercised by every prior installer block in the same file, so the new copy lines exercise no new code path - they are textual additions that piggyback on already-validated machinery.
**Suggested next step**: Same as DF-003 / DF-005. The cumulative cross-OS smoke run for v1.1.5 (which now covers Phase 2 doc-coauthoring SKILL.md, Phase 4 four bundled skill folders + two scaffolder scripts, AND Phase 5 three eval-loop scripts) should happen before the v1.1.5 -> v1.2.0 version bump in Phase 7's `/update-version` step. CI matrix coverage (Linux + macOS GitHub Actions runners performing a real `bash scripts/installer.sh` workspace install) is the durable fix.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-62`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v1.1`, section `Open Items`, and original ID `DF-006`.

- **Migrated from**: v1.1#DF-008 (reason: user-deferred); original `v1.1#DF-008`, section `Open Items`.

#### Original source: DF-008 -- Phase 7 packager installer registration not exercised on macOS / Linux

**Source phase**: Phase 7, sub-task 7.1 (`scripts/package_skill.py` + installer registration) and 7.2 (cross-platform installer verification).
**Plan reference**: [docs/archives/v1/v1.1/plans/adoption-skills.md](../../../archives/v1/v1.1/plans/adoption-skills.md) lines 487-501 (sub-tasks 7.1 and 7.2) and the cross-cutting constraint at lines 535-543.
**Reason**: Phase 7 added one new repo-level Python script (`scripts/package_skill.py`) and registered it in BOTH `scripts/installer.sh` (after the eval-loop dispatcher block) and `scripts/installer.ps1` (matching `Safe-Copy` block at the same logical position) per the AGENTS.md "Installer-Aware Changes" rule. Verification on Windows + Git Bash was performed: `python -m py_compile scripts/package_skill.py` clean; `bash -n scripts/installer.sh` clean; ShellCheck (`--severity=warning`) clean on `scripts/installer.sh` and `install.sh`; PowerShell parser (`[System.Management.Automation.Language.Parser]::ParseFile`) clean on `installer.ps1`; the new pytest module (`catalog/hooks/tests/test_package_skill.py`) passes 14/14; round-trip pack-and-extract works against a real Phase 5 skill bundle (`catalog/skills/workflow/skill-eval-loop/`, 8 files preserved at original relative paths). Real `bash scripts/installer.sh` execution into a throwaway directory on a real macOS or Linux host to confirm the new copy line lands `package_skill.py` at `~/.devai-hub/scripts/package_skill.py` was not run.
**Resolution applied in Phase 7**: None - intentionally deferred per the same rationale as DF-003 / DF-005 / DF-006 / DF-007 (the work-environment constraint is Windows 11 + PowerShell). The new copy line piggybacks on the same already-validated `safe_copy` / `Safe-Copy` primitives used for the four prior repo-level scripts in the same block (`generate_report.py`, `aggregate_benchmark.py`, `skill_eval_viewer.py`, `optimize_skill_description.py`). The packager itself is stdlib-only Python so the runtime risk surface is minimal once the file lands at the right path.
**Suggested next step**: Roll into the cumulative cross-OS smoke run scheduled for the v1.1.5 -> v1.2.0 bump in `/wrap-up-session` -> `/update-version`. The smoke task should now cover: Phase 2 (`doc-coauthoring` SKILL.md), Phase 4 (four bundled skill folders + two scaffolder scripts), Phase 5 (three eval-loop dispatcher scripts), Phase 6 (two skill folders + four bundled scaffolders), and Phase 7 (one packager script). CI matrix coverage (Linux + macOS GitHub Actions runners performing a real `bash scripts/installer.sh` workspace install) remains the durable fix.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-62`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v1.1`, section `Open Items`, and original ID `DF-008`.

- **Migrated from**: v4.13#AR-62 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-62 keeps the Linux and macOS workspace-installer receipts for v1.1 DF-006 and DF-008; the Linux leg can run in a local Docker container on this host (Docker 29.2.1) but was not run in v4.13.11, and the macOS leg needs a macOS host.

- **Migrated from**: v4.14.0#AR-20 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-15 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-19: The official Claude plugin directory submission was never made

**Carry-forward contract (v4.13.11)**:
- **Owner**: maintainer (manual form)
- **Severity**: low - distribution listing only; no product defect
- **Blocker**: user-credential - AR-39 is a manual Claude plugin-directory form submission on the maintainer's Anthropic account; README still says if Anthropic later lists.
- **Acceptance**: The Claude plugin directory form is submitted and, after listing, the `@claude-plugins-official` install line is added to the README
- **Proving command**: manual: confirm the submission was made and the README carries the `@claude-plugins-official` install line in place of "If Anthropic later lists..."
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: README still says "If Anthropic later lists..."; the submission draft is `docs/archives/v3/v3.20/development/claude-marketplace-submission.md`.
- **Owner and next step**: maintainer (manual form); submit, then add the install line to the README.
- **Historical transfer note**: v3.20.3#DF-2 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.20#DF-2-v3203 (reason: user-deferred); original `v3.20.3#DF-2`, section `v3.20.3`.

#### Original source: DF-2-v3203 - Official Claude plugin directory listing not submitted - MIGRATED to v4.13 (AR-39)

- **Source phase**: Phase 5 - Official Claude plugin marketplace listing
- **Plan reference**: `docs/v3/v3.20/plans/v3.20.3-skills-craft-and-prime-agent.md` (sub-task 5.1)
- **Reason**: The phase prepares the package and the maintainer packet. Live Anthropic process (fetched 2026-08-24) is the [plugin directory submission form](https://clau.de/plugin-directory-submission), not a PR to `anthropics/claude-plugins-official`. Opening either from the implement loop is out of scope.
- **Suggested next step**: Maintainer submits the form using `docs/v3/v3.20/development/claude-marketplace-submission.md`. After listing, add the `@claude-plugins-official` install line to README.

**Original source identity**: `v3.20.3#DF-2` in `v3.20.3`; normalized stable ID `DF-2-v3203` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-39`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.20.3`, section `v3.20.3`, and original ID `DF-2`.

- **Migrated from**: v4.13#AR-39 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: AR-39 is a manual Claude plugin-directory form submission on the maintainer's Anthropic account; README still says if Anthropic later lists.

- **Migrated from**: v4.14.0#AR-19 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-16 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-18: The Windows notification linger was never measured

**Carry-forward contract (v4.13.11)**:
- **Owner**: maintainer on a live Windows 10/11 desktop
- **Severity**: low - the 5500 ms default works; only a shorter safe value is unmeasured
- **Blocker**: user-deferred - AR-46 Windows toast linger needs a person watching a rendered notification to choose a value below the 5500 ms default.
- **Acceptance**: The shortest safe `NEXUS_NOTIFY_LINGER_MS` is measured on a live Windows desktop and set in `catalog/hooks/_notify_common.sh` and its `.ps1` sibling
- **Proving command**: manual: on a live Windows 10/11 desktop, watch rendered notifications at decreasing `NEXUS_NOTIFY_LINGER_MS` values and record the shortest safe value
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: the default is still 5500 ms in `catalog/hooks/_notify_common.sh` and its `.ps1` sibling.
- **Owner and next step**: maintainer on a live Windows 10/11 desktop; measure the shortest safe `NEXUS_NOTIFY_LINGER_MS`.
- **Historical transfer note**: v3.15.10#DF-16 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.15#DF-16 (reason: user-deferred); original `v3.15.10#DF-16`, section `v3.15.10 - end-of-task-agent-behavior`.

#### Original source: DF-16 - Windows notification linger remains unmeasured

- **DF-16 - Windows notification linger not shortened.** The 5.5-second post-`ShowBalloonTip` sleep keeps a `powershell.exe` alive per notification. Disposing a `NotifyIcon` early can cancel a queued toast on Windows 10/11, and the shortest safe value requires observing a rendered toast on a live desktop, which no test here can do. Exposed as `NEXUS_NOTIFY_LINGER_MS` to be measured rather than guessed. - MIGRATED to v4.13 (AR-46)

**Normalization, 2026-10-09 (v4.13.11 T006)**: Converted the authoritative bullet to a supported gap heading. The complete original source paragraph is retained above. The residual belongs to AR-46; the canonical copy must be verified before a parsed forward-migration marker is added.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-46`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.10`, section `v3.15.10 - end-of-task-agent-behavior`, and original ID `DF-16`.

- **Migrated from**: v4.13#AR-46 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-46 Windows toast linger needs a person watching a rendered notification to choose a value below the 5500 ms default.

- **Migrated from**: v4.14.0#AR-18 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-17 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-17: The Cursor usage-monitor live visual smoke was never run

**Carry-forward contract (v4.13.11)**:
- **Owner**: maintainer on a live Cursor host
- **Severity**: low - visual smoke of an extension UI; no functional defect is recorded
- **Blocker**: user-deferred - AR-44 needs a live Cursor host for the widened visual smoke; no Cursor session was available.
- **Acceptance**: The status bar, three bars and three themes are observed on a live Cursor host and the result is recorded in `cursor-usage-live-smoke.md`
- **Proving command**: manual: on a live Cursor host check the status bar, three bars and three themes and record the result in `cursor-usage-live-smoke.md`
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: `cursor-usage-live-smoke.md` has no recorded result.
- **Owner and next step**: maintainer on a live Cursor host; run status bar, three bars, and three themes and record the result.
- **Historical transfer note**: v3.15.9#QG-5 and v3.15.12#QG-4 (Cursor half) on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.15#QG-v31512-5 (reason: user-deferred); original `v3.15.12#QG-v31512-5`, section `v3.15.12 - cursor live transport and github billing monitor`.

#### Original source: QG-v31512-5 - Cursor on-demand bar extends the outstanding live visual smoke

| **QG-4 / QG-5 / MT-5** - MIGRATED to v4.13 (AR-44) | Maintainer-only interactive smokes. **Scope widened this version**: QG-4/QG-5 now also cover the Cursor on-demand bar (currency labels, shared-scope note, over-limit clamp, dropped-bar fallback), and MT-5 now also covers the renamed GitHub surfaces and the new Authorization panel section |

**Normalization, 2026-10-09 (v4.13.11 T006)**: The table adds a real Cursor residual: currency labels, the shared-scope note, the over-limit clamp, and the dropped-bar fallback. The original `v3.15.12#QG-4`, `v3.15.12#QG-5`, and `v3.15.12#MT-5` references and all GitHub clauses are retained in the source row above; this structural heading uses a distinct ID to preserve that widened source without colliding with v3.15.9 QG-5. GitHub-only renamed surfaces and Authorization-panel checks were superseded by withdrawal of that monitor in v3.18.2; the Cursor smoke remains open under AR-44 until its canonical copy preserves the widened scope.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-44`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.12`, section `v3.15.12 - cursor live transport and github billing monitor`, and original ID `QG-v31512-5`.

- **Migrated from**: v3.15#QG-5 (reason: user-deferred); original `v3.15.9#QG-5`, section `v3.15.9 - cross-provider-routing-and-cursor-usage-monitor`.

#### Original source: QG-5 - Cursor live visual smoke remains unobserved

**QG-5 (NEW, open at release): the Cursor live smoke was NOT executed for v3.15.9.** The checklist at `docs/v3/v3.15/development/cursor-usage-live-smoke.md` requires a human driving a real Cursor instance to confirm the status bar, meters, dashboard, threshold warning, and theme rendering; it cannot be performed by an automated agent and no local Cursor host ran it before the tag. The maintainer authorized the release to proceed without it (2026-08-04). What IS proven for the Cursor monitor is the automated surface: 132 extension tests green with coverage thresholds held, packaging verified in CI, and installer host isolation asserted by test. What is NOT proven is the rendered visual result on a live Cursor host. Close QG-5 by running the checklist post-release and recording the outcome here; treat any finding as a v3.15.10 fix candidate. This entry exists so the release record does not imply a verification that never happened. - MIGRATED to v4.13 (AR-44)

**Normalization, 2026-10-09 (v4.13.11 T006)**: Converted the authoritative prose record to a supported heading. Keep the full live-host checklist obligation open under AR-44 until its canonical source copy is verified.


**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-44`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.9`, section `v3.15.9 - cross-provider-routing-and-cursor-usage-monitor`, and original ID `QG-5`.

- **Migrated from**: v4.13#AR-44 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-44 needs a live Cursor host for the widened visual smoke; no Cursor session was available.

- **Migrated from**: v4.14.0#AR-17 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-18 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-16: Usage-monitor extension test coverage

**Carry-forward contract (v4.13.11)**:
- **Owner**: extensions owner
- **Severity**: low - origin entries state it is not a release blocker
- **Blocker**: user-deferred - AR-32 keeps the legacy-module coverage threshold, the extension-host modules that need a live VS Code host, and the original Codex icon artwork, none available locally.
- **Acceptance**: The legacy Claude monitor modules are tested to the 80 percent line and statement floor, the extension-host modules are checked through the installed-VSIX method, and the Codex icon is swapped or accepted
- **Proving command**: `npm --prefix extensions/claude-usage-monitor run test:coverage`
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: `extensions/claude-usage-monitor/test/recommendations.test.ts` adds 28 pure Vitest cases for the urgency and recommendation helpers (86 of 86 extension tests pass; four source mutants each fail the file). Residuals (user-deferred): the coverage threshold for the legacy modules, the modules that need a live VS Code extension host, and the original Codex icon artwork.

- **Current state**: Claude `recommendations.ts`, `warningView`, and `extension.ts` lack tests; `claude-usage-monitor` has no coverage threshold while the Codex and Cursor monitors do; no live render check of the theme icon; the Codex `icon.png` is still the reconstructed 512x512 asset.
- **Owner and next step**: extensions owner; add the tests and threshold, reuse the installed-VSIX method that closed v4.10 MT-2, and swap or accept the icon.
- **Historical transfer note**: v3.14.0#MT-1, v3.14.4#MT-1, v3.14.4#DF-1, v3.14.5#MT-1, and v3.17.0#MT-1 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.14#MT-1-v3145 (reason: user-deferred); original `v3.14.5#MT-1`, section `v3.14.5`.

#### Original source: MT-1-v3145 - Usage-monitor extensions' UI orchestration remains partially host-only - MIGRATED to v4.13 (AR-32)

- **Source phase**: v3.14.5 Phases 4-5 (carries the v3.14.4 MT-1)
- **Plan reference**: Phase 7.2
- **Reason**: Phases 4-5 ADDED Vitest coverage to both extensions - Codex 38 tests (the `wham/usage` window-alias mapper, the actionable empty-state banner, the status-bar priority constants + compact label) and Claude 5 (priority constants + compact label) - closing the largest prior gaps. What remains host-only (not unit-testable without a live VS Code extension host): the actual webview rendering (dashboard HTML, the theme-adaptive tab icon), the manual-entry input-box flow end to end, and the live status-bar left-to-right ordering. These are covered by the HO-1 manual smoke checklist below.
- **Suggested next step**: a `@vscode/test-electron` integration harness if UI-render regressions ever recur; today the unit tests plus the manual smoke checklist are proportionate.

**Original source identity**: `v3.14.5#MT-1` in `v3.14.5`; normalized stable ID `MT-1-v3145` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-32`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.14.5`, section `v3.14.5`, and original ID `MT-1`.

- **Migrated from**: v3.14#DF-1-v3144 (reason: user-deferred); original `v3.14.4#DF-1`, section `v3.14.4`.

#### Original source: DF-1-v3144 - Codex extension `icon.png` reconstructed from `codex-white.png`, not the user's `codex-2048x2048.png` - MIGRATED to v4.13 (AR-32)

- **Source phase**: v3.14.4 Phase 2
- **Plan reference**: Phase 2 sub-task 2.2 ("Save the two provided images")
- **Reason**: The user referenced two brand assets: `codex-white.png` (found in the user's Downloads, 640x640 white cloud silhouette with the `>_` knocked out) and `codex-2048x2048.png` (the full-color Marketplace icon). Only `codex-white.png` was on disk; `codex-2048x2048.png` could not be located anywhere on the machine, and no SVG rasterizer (ImageMagick / rsvg / cairosvg / inkscape) was available to synthesize one. `icon.png` (512x512) was therefore reconstructed with Pillow from `codex-white.png`'s exact silhouette: the cloud body filled with a periwinkle->`#5244BB` vertical gradient and the `>_` knockout painted black. The result is a faithful match to the described design, but it is a reconstruction rather than the user's original file.
- **Suggested next step**: If the user has the exact `codex-2048x2048.png`, drop it in as `extensions/codex-usage-monitor/icon.png` (a one-file swap; the manifest already points at `icon.png`, so no code change). By-design acceptable otherwise - the reconstructed icon is on-brand and functional.

**Original source identity**: `v3.14.4#DF-1` in `v3.14.4`; normalized stable ID `DF-1-v3144` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-32`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.14.4`, section `v3.14.4`, and original ID `DF-1`.

- **Migrated from**: v3.14#MT-1-v3144 (reason: user-deferred); original `v3.14.4#MT-1`, section `v3.14.4`.

#### Original source: MT-1-v3144 - Claude extension UI orchestration remains unit-test-light - MIGRATED to v4.13 (AR-32)

- **Source phase**: v3.14.4 Phase 1
- **Plan reference**: Phase 1 sub-task 1.4 (Testing and Stabilization)
- **Reason**: Removing the Codex provider dropped the Vitest suite from 35 tests to 3; the survivors cover `describeProviderError` and provider identity. The UI orchestration files (`statusBarManager`, `dashboardPanel`, `settingsPanel`, `warningView`, `extension`) and the `recommendations` engine have no direct unit tests. This is a pre-existing gap for a VS Code extension whose bulk is webview/status-bar UI (hard to unit-test without a VS Code host), not a regression introduced by the de-Codex work - the removed tests exercised Codex code that moves to the new extension in Phase 2.
- **Suggested next step**: In Phase 2, port the recommendations/mapping-style tests to the new Codex extension and consider adding pure-function unit tests for the shared `recommendations.ts` Claude branches (they are host-independent). Not a release blocker.

**Original source identity**: `v3.14.4#MT-1` in `v3.14.4`; normalized stable ID `MT-1-v3144` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-32`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.14.4`, section `v3.14.4`, and original ID `MT-1`.

- **Migrated from**: v3.14#MT-1-v3140 (reason: user-deferred); original `v3.14.0#MT-1`, section `v3.14.0`.

#### Original source: MT-1-v3140 - Extension UI modules have no automated tests - MIGRATED to v4.13 (AR-32)

- **Source phase**: Phase 1 (1.4)
- **Plan reference**: Phase 1 stability gate scoped automated tests to "provider unit tests"
- **Reason**: `statusBarManager.ts`, `dashboardPanel.ts`, `warningView.ts`, `settingsPanel.ts`, and `extension.ts` render VS Code UI and require the extension host, so they are validated by `tsc` compile and manual run only. The provider data layer, the Codex payload mapper, the error resolver, the provider factory, and the Codex recommendation branches ARE unit-tested (35 Vitest tests). This matches the pre-existing state (the extension had no tests before this phase).
- **Suggested next step**: Add a VS Code integration test harness (`@vscode/test-electron`) if the UI surface grows, or extract more pure logic behind the vscode boundary; not warranted for the current thin UI branches.

**Original source identity**: `v3.14.0#MT-1` in `v3.14.0`; normalized stable ID `MT-1-v3140` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-32`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.14.0`, section `v3.14.0`, and original ID `MT-1`.

- **Migrated from**: v3.17#MT-1-v3170 (reason: user-deferred); original `v3.17.0#MT-1`, section `v3.17.0 - agent-autonomy-toggle`.

#### Original source: MT-1-v3170 - OPEN (pre-existing coverage debt): Claude Usage Monitor lacks an extension-wide coverage baseline - MIGRATED to v4.13 (AR-32)

- **Target file**: `extensions/claude-usage-monitor/src/`, `extensions/claude-usage-monitor/vitest.config.ts`
- **Source phase**: v3.17.0 Phase 5, sub-tasks 5.2 and 5.4
- **Plan reference**: 5.4 requires extension coverage of at least 80 percent.
- **Reason it is open**: the new autonomy state machine reaches 91.66 percent line coverage and is enforced at that explicit feature boundary, but enabling coverage over every imported Claude monitor module measured only 14.07 percent lines because the pre-existing provider, store, recommendation, type, and status-bar modules have little or no test coverage. Expanding those legacy tests is unrelated to the autonomy surface and would materially widen Phase 5.
- **Suggested next step**: add tests for the legacy Claude monitor modules in risk order, then remove the `coverage.include` feature boundary once the whole extension clears the same 80 percent line and statement floor that the Codex monitor already meets.

**Original source identity**: `v3.17.0#MT-1` in `v3.17.0 - agent-autonomy-toggle`; normalized stable ID `MT-1-v3170` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-32`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.17.0`, section `v3.17.0 - agent-autonomy-toggle`, and original ID `MT-1`.

- **Migrated from**: v4.13#AR-32 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-32 keeps the legacy-module coverage threshold, the extension-host modules that need a live VS Code host, and the original Codex icon artwork, none available locally.

- **Migrated from**: v4.14.0#AR-16 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-19 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-15: Presentify verification residuals

**Carry-forward contract (v4.13.11)**:
- **Owner**: presentify owner
- **Severity**: low - origin entries state the residuals are non-blocking and degrade cleanly
- **Blocker**: user-deferred - AR-19 keeps live Wikimedia and Pexels source paths (Pexels needs an API key), GPU Tier-3 generation, agent-vision grading and the unimplemented composition probes; headless rendering works on this host, so only the v3.13 sample visual QA clause is locally runnable and it was not run in v4.13.11.
- **Acceptance**: The sample-deck scorer smoke runs in the render job, and each remaining checker (live fetch smoke, agent-vision grading, Gates A, B and E, composition probes) is accepted or built
- **Proving command**: `python -m pytest tests/skills/test_presentify_content_intent_and_accent.py -q`
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: `visual_qa_score.py` adds `content-intent` and `standalone-phrasing` findings and a `contrast-runtime-accent` check for `data-*accent*` values, with fixture tests in `tests/skills/test_presentify_content_intent_and_accent.py` (red before); the render job's sample smoke still exits 0. Residual (user-deferred): WN-1, MT-2, v4.9 MT-3, agent-vision grading and NI-3.

- **Current state**: no rendered QA of the v3.13 samples is recorded; no live or scheduled media-fetch smoke; a sample-deck scorer smoke in the render job is unconfirmed; the scorer cannot see runtime-injected palettes; Gates A, B, and E and the composition probes have no checker or helper.
- **Owner and next step**: presentify owner; add the smoke to the render job and accept or build each checker.
- **Historical transfer note**: v3.13#WN-1, v3.13#MT-2, v3.15.4#MT-3, v3.16.5#WN-2, v3.16.7#NI-2, and v3.16.7#NI-3 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

**Current residual from `v4.9.0#MT-3`**: Resolve real-deck fragment budgets: slides2/6 declare9/16 versus maximum8. Implement or verify a runtime structural inspection path for the three legacy static-stage checks currently UNCHECKED. Establish a verified reading-figure-to-slide model mapping and prove actual re-layout plus tick/legend fidelity. Qualify uncovered SVG marks, arrowheads and animation frames separately from settled connector/chart-line pixel proof.

**Partial disposition**: Retain the pinned 15-slide,73-fragment,four-viewport,352-state follow-ups, the stage-relative floor correction, flow-order and chart-line partial closures. Bounded settled probes do not constitute full deck qualification.

- **Migrated from**: v3.13#WN-1 (reason: user-deferred); original `v3.13.0#WN-1`, section `v3.13.0`.

#### Original source: WN-1 - Full-repo validators and browser visual-QA unavailable on the Windows dev host - MIGRATED to v4.13 (AR-19)

- **Source phase**: Phases 1-5
- **Reason**: `validate_unicode_safety.py` / `validate_no_personal_paths.py` (full-repo scans) and the compression eval time out on the dev host, and no headless browser is installed, so the rendered visual-QA loop (screenshots) and the per-aspect / hero-vs-gallery rendered demonstrations could not run locally. Change-relevant validators were run directly (bundle audit, JSON integrity, version-sync, ASCII, ruff); edited files are ASCII-verified. The imagery-and-interactivity Phase 1 Tier-1 sample (`development/worked-example/tier1-imagery-sample.html`) was likewise reviewed statically (offline-refs grep clean, tag-balance and ASCII checked), not browser-rendered.
- **Suggested next step**: Rely on CI for the full validator chain; run the rendered visual-QA of the Tier-1 sample and the universal-ingestion worked example in a browser-capable session.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-19`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.13.0`, section `v3.13.0`, and original ID `WN-1`.

- **Migrated from**: v3.13#MT-2 (reason: user-deferred); original `v3.13.0#MT-2`, section `v3.13.0`.

#### Original source: MT-2 - Live Tier-2 fetch paths and Tier-3 generation not exercised in CI (residual) - MIGRATED to v4.13 (AR-19)

- **Source phase**: Phase 2 (2.1-2.3), Phase 3 (3.1-3.2), Phase 5 (5.3)
- **Status**: the committed automated verifier is DELIVERED - `docs/v3/v3.13/development/fixtures/verify_imagery.py` (34 offline checks: license filter incl. nc/nd rejection, CC-BY attribution builder, `accept_candidate`, the credits-manifest / asset shape via a stubbed download, the consent-default-offline invariant via a stubbed transport, and the Tier-3 model-license registry / `parse_size` / degrade / no-network-import invariants), wired into `presentify-extractor.yml`. It runs on a plain ubuntu runner with no extra dependency, network, or GPU.
- **Residual gap**: only the LIVE network / GPU paths remain un-CI'd - the Wikimedia and Pexels source paths were not live-exercised (Openverse was, returning verified CC-BY assets; Pexels needs a key), and the Tier-3 diffusers generation path needs a local GPU runtime + weights absent from the dev host and CI.
- **Suggested next step**: Optionally gate a live Openverse smoke test behind a manual / scheduled CI job; keep the Tier-3 GPU generation a documented manual step on a GPU-capable host. Neither blocks release (both degrade cleanly and the pure-function logic is CI-covered).

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-19`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.13.0`, section `v3.13.0`, and original ID `MT-2`.

- **Migrated from**: v4.9#MT-3 (reason: user-deferred); original `v4.9.0#MT-3`, section `v4.9.0 - adoption-visa-vulnerability-agentic-harness`.

#### Original source: MT-3 - Pre-rule handbook does not exercise the slide-specific checks

- **Source phase**: v4.9.2 Task 6, real-artifact proof.
- **Plan reference**: [v4.9.2 Task 6 Step 1](../../../archives/v4/v4.9/plans/v4.9.2-slide-build-contract-and-projection-floors.md#7-task-6-prove-it-on-a-real-artifact).
- **Reason**: the previously missing real-artifact run is now recorded in the [2026-09-27 verification](../../../archives/v4/v4.9/development/real-deck-score-2026-09-27/verification.md). The historical `lvedp-algorithm.html` blob fails `presentation-declared` at high severity and reports `slide-mode: n/a`, so none of the three structural slide checks runs on that artifact. The rendered stage-type floor was not measured on that artifact. The existing compliant two-slide fixture passes the structural report, and the stage floor has separate fixture controls; those are narrower than real-deck coverage.
- **Status**: open coverage gap, not an implementation failure attributed to the scorer.
- **Suggested next step**: use a preserved real deck that exposes actual `.slide-stage` sections, or define and verify a separate runtime-deck inspection path, then run the structural scorer and rendered stage-floor probe with artifact hashes. Merely adding a slide declaration to the historical deck does not supply stages. Keep the original undeclared-deck failure as separate evidence; do not claim that a clean synthetic fixture proves a real deck passes.

**Fail-closed follow-up, 2026-09-27**: An in-memory copy of the same historical blob added only `data-nav="slides"` to `<body>`. It still contains zero static `.slide-stage` sections; before this repair, `slide-fragments`, `slide-type-variety`, and `slide-figure-scaled` each reported `pass` without inspecting a slide. Those three checks now report `unchecked`, while `slide-structure` remains a high-severity failure and `page_pass` remains false. A clean two-slide control still reports `pass` for all three checks. The [archived verification](../../../archives/v4/v4.9/development/empty-slide-stage-coverage-2026-09-27/verification.md) retains both deck hashes and the red/green result. MT-3 remains open for real-deck structural and rendered coverage.

**Runtime render follow-up, 2026-09-27**: Chromium opened the unchanged historical blob, reached all 15 `.dkslide` articles, and measured visible text nodes at four viewports. The 2%-of-viewport stage floor failed on slides 4 and 6 at 1366x768 and on all slides at 390x844; slide 4 also exceeded four rendered sizes. The [archived runtime evidence](../../../archives/v4/v4.9/development/runtime-deck-render-2026-09-27/verification.md) records the hash, method, counts, and limits. This is one settled state per slide, not a runtime structural scorer or full build-state qualification. MT-3 remains open; the three legacy static-stage checks remain `unchecked` on this deck.

**Stage-floor correction, 2026-09-27**: The preceding viewport-relative floor verdict was wrong for the deck's scaled 900-unit stage. Fresh browser stage measurements and the preserved text-node minima show that all four sampled viewport states pass the correct 2%-of-rendered-stage floor. An in-memory undersized-text control fails that comparison. The [append-only correction](../../../archives/v4/v4.9/development/runtime-deck-stage-floor-correction-2026-09-27/verification.md) preserves the original report and its error; slide 4's excessive size variety and MT-3's missing build-state and structural coverage remain open.

**Build-state probe, 2026-09-27**: A [read-only Chromium probe](../../../archives/v4/v4.9/development/runtime-deck-build-state-2026-09-27/verification.md) reached all 15 slides at desktop and mobile sizes and sampled declared fragment completions. Slides 2 and 6 declare 9 and 16 distinct fragments, exceeding the eight-fragment contract; a zero-index in-memory control is rejected. The probe does not establish semantic build order, all-state rendered typography, or figure re-layout, and the legacy static-stage checks remain `unchecked`. MT-3 stays open; this is a real-artifact finding and bounded coverage, not full qualification.

**Four-viewport follow-up, 2026-09-27**: The same pinned blob and [probe](../../../archives/v4/v4.9/development/runtime-deck-four-viewport-build-state-2026-09-27/verification.md) were exercised at 1366x768, 1024x768, 768x1024, and 390x844. All 15 slides and 73 declared fragment completions were reached at each size, for 292 sampled completions. Slides 2 and 6 remain over the eight-fragment budget; every sample has one active slide, no network request occurs, and the zero-index control is rejected. MT-3 remains open because semantic order, SVG stroke visibility, all-state typography, and figure re-layout were not qualified.

**All-state text and SVG-box follow-up, 2026-09-27**: A separate [runtime probe](../../../archives/v4/v4.9/development/runtime-deck-all-state-2026-09-27/verification.md) used ArrowRight navigation on the same pinned blob at four viewports. Three runs each sampled 352 initial-or-fragment states; 8,527-8,584 text-node instances passed the corrected 2%-of-rendered-stage floor and 456-461 visible outer SVG-box instances stayed inside the viewport. Counts vary with timed animation sampling; font-size and figure-shift negative controls both failed as intended in every run. A first dot-click run that reported 61 mobile SVG-box failures was rejected after proving that Playwright had scrolled the deck overlay horizontally. MT-3 remains open for semantic order, internal SVG rendering, true figure re-layout, and the static-stage checks, which are still `unchecked` on this deck.

**Semantic flow-order follow-up, 2026-09-27**: A [pinned Chromium probe](../../../archives/v4/v4.9/development/runtime-deck-all-state-2026-09-27/semantic-order-verification.md) matched the source and target node of all 13 connectors across the three authored flow slides at four viewports. All 14 nodes followed the written content-order manifests, each connector arrived with its target after its source, all settled elements revealed, and early-arrow and detached-endpoint mutations were rejected at every size. This qualifies those flow diagrams only, not every deck build. MT-3 remains open for the known fragment-budget failures on slides 2 and 6, internal SVG stroke visibility, figure re-layout, and the three static-stage checks that remain `unchecked`.

**Chart-layout boundary, 2026-09-27**: A [pinned browser probe](../../../archives/v4/v4.9/development/runtime-deck-all-state-2026-09-27/figure-layout-verification.md) inspected 14 model-backed slide charts at four viewports. Each used authored 21-unit chart text and had no extra SVG scale beyond the stage; an in-memory half-scale mutation was rejected every time. The pinned reading page has zero `figure.fig[id]` chart instances and no verified mapping from its separately authored `.drawn` SVGs to the slide models, so this does not prove source-to-slide re-layout, tick or legend fidelity, or internal paint. MT-3 remains open alongside the fragment-budget failures and `unchecked` static checks.

**Flow-connector paint boundary, 2026-09-27**: A [pinned rendered-pixel probe](../../../archives/v4/v4.9/development/runtime-deck-all-state-2026-09-27/flow-paint-verification.md) checked all 13 connector bodies on the three authored flow slides at four viewports. All 52 connector-view observations changed 19-70 midpoint-window pixels when hidden; 12 fully invisible controls changed zero pixels, with no external requests or page errors. This qualifies settled connector-body paint only, not every SVG path, chart stroke, arrowhead, animation frame, or reading-figure-to-slide re-layout. MT-3 remains open for those boundaries, the known fragment-budget failures, and three `unchecked` static checks.

**Chart-line paint boundary, 2026-09-27**: A [pinned rendered-pixel probe](../../../archives/v4/v4.9/development/runtime-deck-all-state-2026-09-27/chart-line-paint-verification.md) checked all 31 `path.c-line` elements across 14 model-backed charts at four viewports. All 124 line-viewport observations changed pixels when hidden, all 124 invisible-line controls changed zero pixels, and a forced null stroke was rejected at every viewport. Other SVG marks and animation frames are not covered. MT-3 remains open for those boundaries, the fragment-budget failures, the absent reading-figure map, and the three static checks still `unchecked` on this deck.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-19`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.9.0`, section `v4.9.0 - adoption-visa-vulnerability-agentic-harness`, and original ID `MT-3`.

- **Migrated from**: v3.15#MT-3-v3154 (reason: user-deferred); original `v3.15.4#MT-3`, section `v3.15.4 - presentify-visual-fidelity`.

#### Original source: MT-3-v3154 - the visual-QA loop's agent-vision grading, fan-out, and end-to-end sample-deck smoke are behavioral (the structural scorer is the unit-tested backbone) - MIGRATED to v4.13 (AR-19)

- **Source phase**: v3.15.4 Phase 5.5.
- **Plan reference**: Phase 5.5 ("a test that the workflow template degrades ... an end-to-end smoke test on the sample board deck fixture asserting the loop reaches the pass bar").
- **Reason**: the deterministic STRUCTURAL scorer (`scripts/visual_qa_score.py`) is fully unit-tested (per-criterion defect flagging, clean pass, CLI exit codes). The AGENT-VISION grading (crop, dead space, annotation placement vs source, imagery relevance, contrast), the Dynamic-Workflow fan-out, and the full render -> grade -> fix -> re-render loop are LLM-native + runtime + browser behavior, not deterministically unit-testable; the workflow template is an adapt-me artifact asserted structurally (it carries the three mandatory rules), not executed. There is no committed "sample board deck" fixture, and the loop is agent-driven, so the e2e smoke is a browser-gated / release-time verification (the Phase 7 exit checklist verifies the four observed defects on the sample deck), not a CI unit test.
- **Suggested next step**: when a headless-browser CI job is added (gated to merges/schedule, per the plan), wire an e2e smoke that runs the scorer against a built sample-deck fixture; the agent-vision grading stays a behavioral (non-unit) check. Non-blocking.

**Original source identity**: `v3.15.4#MT-3` in `v3.15.4 - presentify-visual-fidelity`; normalized stable ID `MT-3-v3154` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-19`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.4`, section `v3.15.4 - presentify-visual-fidelity`, and original ID `MT-3`.

- **Migrated from**: v3.16#WN-2-v3165 (reason: user-deferred); original `v3.16.5#WN-2`, section `v3.16.5 - presentify-visual-overhaul`.

#### Original source: WN-2-v3165 - OPEN: the scorer cannot see runtime-injected palette values - MIGRATED to v4.13 (AR-19)

- **Target file**: `catalog/skills/specialized-domains/document-to-interactive-html/scripts/visual_qa_score.py` (`check_contrast`)
- **Source phase**: v3.16.5 Phase 2 (the checker gap behind BG-1)
- **Reason it is open**: `check_contrast` grades declared CSS custom properties. A page that assigns `--accent` from a `data-*` attribute in script, or paints canvas text with a literal, can pass the check and still render sub-AA text - which is exactly what BG-1 was. Statically resolving what a script assigns at runtime is not a job for a markup heuristic.
- **Suggested next step**: Phase 3 closes this by construction rather than by more parsing. A real screenshot shows the rendered color, so the AGENT-VISION half of rubric criterion 7 grades what the page actually paints. Do NOT attempt to interpret the script statically. A cheap partial guard is possible if it proves useful: collect hex literals from `data-accent`-style attributes and grade them alongside the declared tokens.

**Original source identity**: `v3.16.5#WN-2` in `v3.16.5 - presentify-visual-overhaul`; normalized stable ID `WN-2-v3165` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-19`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.16.5`, section `v3.16.5 - presentify-visual-overhaul`, and original ID `WN-2`.

- **Migrated from**: v3.16#NI-2-v3167 (reason: user-deferred); original `v3.16.7#NI-2`, section `v3.16.7 - presentify-first-shot-hardening`.

#### Original source: NI-2-v3167 - OPEN: Gates A, B, and E are agent behavior with no deterministic checker - MIGRATED to v4.13 (AR-19)

- **Target file**: `catalog/skills/specialized-domains/document-to-interactive-html/references/visual-qa-rubric.md`, `references/content-intent.md`
- **Source phase**: v3.16.7 Phase 3 (sub-tasks 3.1, 3.3, 3.6)
- **Reason it is open**: `scripts/visual_qa_score.py` can check a `content_intent` block's PRESENCE and shape, but not whether a `scope_class` is the right one, whether an assumption was genuinely accepted, or whether a visual explains its section. Those are judgments, and the same reasoning the maintainer applied to rubric criterion 10 in v3.16.5 applies here: a crude deterministic proxy produces false positives and trains the agent to satisfy the proxy. Enforcement is therefore record plus rubric, exactly as criterion 10 is.
- **Suggested next step**: consider a NARROW structural check for the mechanically-decidable half only, namely the `content_intent` block's presence and field completeness, and the `standalone` banned-phrase scan (a literal string search over visible text, which is decidable). Leave the judgments to the rubric. Do not attempt to score decision coverage.

**Original source identity**: `v3.16.7#NI-2` in `v3.16.7 - presentify-first-shot-hardening`; normalized stable ID `NI-2-v3167` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-19`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.16.7`, section `v3.16.7 - presentify-first-shot-hardening`, and original ID `NI-2`.

- **Migrated from**: v3.16#NI-3-v3167 (reason: user-deferred); original `v3.16.7#NI-3`, section `v3.16.7 - presentify-first-shot-hardening`.

#### Original source: NI-3-v3167 - OPEN: the composition probes are specified but not implemented in a helper - MIGRATED to v4.13 (AR-19)

- **Target file**: `catalog/skills/specialized-domains/document-to-interactive-html/SKILL.md` Step 9
- **Source phase**: v3.16.7 Phase 3 (sub-task 3.5)
- **Reason it is open**: line count, width utilization, one-word orphan detection, rectangle intersection, and per-section density deltas are specified as `page.evaluate()` probes the grading agent writes inline, matching how the existing probes (root size, per-role smallest size, band fraction, `scrollWidth`, painted-canvas) are already specified. No bundled script computes them. That is consistent rather than a shortfall, and the `AGENTS.md` scope-fit gate declines a helper with no call site, but it does mean the probes are as reliable as the agent that writes them each run.
- **Suggested next step**: if a future session finds the probes being skipped or written inconsistently, extract all of them (existing and new) into one bundled `scripts/render_probes.js` the loop injects verbatim. Do that as ONE extraction covering the whole probe set, not a second partial layer.

**Original source identity**: `v3.16.7#NI-3` in `v3.16.7 - presentify-first-shot-hardening`; normalized stable ID `NI-3-v3167` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-19`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.16.7`, section `v3.16.7 - presentify-first-shot-hardening`, and original ID `NI-3`.

- **Migrated from**: v4.13#AR-19 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-19 keeps live Wikimedia and Pexels source paths (Pexels needs an API key), GPU Tier-3 generation, agent-vision grading and the unimplemented composition probes; headless rendering works on this host, so only the v3.13 sample visual QA clause is locally runnable and it was not run in v4.13.11.

- **Migrated from**: v4.14.0#AR-15 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-20 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-14: No repository-wide Ruff baseline

**Carry-forward contract (v4.13.11)**:
- **Owner**: CI owner
- **Severity**: low - pre-existing tooling debt; the reported graph/affected.py findings are fixed
- **Blocker**: user-deferred - AR-34 measures 214 Ruff findings in scripts/lib/integrations and 1619 repo-wide on 2026-10-10, needing a dedicated baseline-and-batches lint cycle.
- **Acceptance**: A repository-wide Ruff baseline is set, the small findings are fixed in reviewable batches, and new findings are gated
- **Proving command**: `python -m ruff check scripts/lib/integrations`
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T011)**: The inherited `v3.15.1#WN-2` clause is fixed by removing only the unused EdgeKind import and frontier assignment. Ruff F401/F841 passes; affected graph, CLI and server tests pass and a tiny actual CLI graph returns exactly tests/test_utils.py. AR-34 remains open for its broader repository-wide baseline and unrelated findings. Evidence: [Phase 3 checkpoint](../../../archives/v4/v4.13/development/v4.13.11-phase-3-checkpoint.json).

- **Current state**: The two reported F401/F841 findings in graph/affected.py are fixed. Repository-wide baseline, unrelated findings in scripts/lib/integrations/ and broader Ruff gating remain open.
- **Owner and next step**: CI owner; set a baseline, fix the small findings, and gate new ones.
- **Historical transfer note**: v3.15.1#WN-2, v3.15.10 (Ruff advisory), and v3.17.0#WN-2 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.17#WN-2 (reason: user-deferred); original `v3.17.0#WN-2`, section `v3.17.0 - agent-autonomy-toggle`.

#### Original source: WN-2 - OPEN (pre-existing tooling debt): integration framework has no clean repository-wide Ruff baseline - MIGRATED to v4.13 (AR-34)

- **Target file**: `scripts/lib/integrations/`
- **Source phase**: v3.17.0 Phase 2, sub-task 2.4 (lint verification)
- **Reason it is open**: an exploratory `python -m ruff check scripts/lib/integrations tests/integrations/test_autonomy_descriptors.py` reported 180 existing modernization, import-order, mutable-class-config, and unused-code findings across the integration framework. The Phase 2 test file passes focused Ruff validation, and Phase 2 did not suppress or introduce a new lint rule; cleaning the framework would be an unrelated broad refactor.
- **Suggested next step**: establish a deliberate Ruff baseline or scoped rule set in a dedicated lint-maintenance cycle, then reduce the existing findings in reviewable batches rather than mixing them into a release architecture phase.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-34`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.17.0`, section `v3.17.0 - agent-autonomy-toggle`, and original ID `WN-2`.

- **Migrated from**: v3.15#WN-2 (reason: user-deferred); original `v3.15.1#WN-2`, section `v3.15.1 - adoption-codesight`.

#### Original source: WN-2 - Pre-existing ruff findings in graph/affected.py - MIGRATED to v4.13 (AR-34)

- **Source phase**: v3.15.1 adoption-codesight Phase 4 (4.1)
- **Reason**: ruff flags an unused `EdgeKind` import (F401) and an unused `frontier` local (F841) in `graph/affected.py`. Both are PRE-EXISTING; Phase 4 only ADDED `most_imported_files` (ruff-clean). The extension `src/` is not ruff-gated in this repo's CI. Left untouched per the no-out-of-scope-cleanup rule.
- **Suggested next step**: remove both in a dedicated extension lint pass.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-34`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.1`, section `v3.15.1 - adoption-codesight`, and original ID `WN-2`.

- **Migrated from**: v4.13#AR-34 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-34 measures 214 Ruff findings in scripts/lib/integrations and 1619 repo-wide on 2026-10-10, needing a dedicated baseline-and-batches lint cycle.

- **Migrated from**: v4.14.0#AR-14 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-21 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-13: Subprocess-driven validator tests have no coverage measurement

**Carry-forward contract (v4.13.11)**:
- **Owner**: CI/test infrastructure owner
- **Severity**: low - stated non-blocking; behavioral coverage is strong
- **Blocker**: user-deferred - AR-33 has no subprocess coverage plumbing; adding it with a measured threshold for tests/validators is CI infrastructure deferred to its own version.
- **Acceptance**: Subprocess coverage plumbing (`COVERAGE_PROCESS_START`) is added once for `tests/validators` in `conftest.py` and CI, with a measured threshold
- **Proving command**: `grep -rn COVERAGE_PROCESS_START tests/validators/conftest.py .github/workflows`
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: no coverage configuration or `COVERAGE_PROCESS_START` anywhere.
- **Owner and next step**: CI/test infrastructure owner; add subprocess coverage plumbing and a threshold.
- **Historical transfer note**: v3.15.5#MT-2 and v3.17.6#MT-2 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.17#MT-2-v3176 (reason: user-deferred); original `v3.17.6#MT-2`, section `v3.17.6 - ci-gate-and-branch-hygiene`.

#### Original source: MT-2-v3176 - DEFERRED to its own version (2026-08-21): the repository has no coverage instrumentation - MIGRATED to v4.13 (AR-33)

- **Target files**: `tests/validators/conftest.py`
- **What it is**: every validator test invokes its script as a subprocess, deliberately, so the test exercises the CLI a maintainer runs. `coverage` therefore records nothing without `--parallel-mode` plus a `COVERAGE_PROCESS_START` shim, and the repository defines no threshold, `[tool.coverage]` section, or `--cov` flag anywhere.
- **How the gate was satisfied**: 90% on `check_required_check_coverage.py`, measured with a one-off out-of-tree in-process probe replaying the suite's own fixtures. The probe is scratch tooling and deliberately NOT committed, since committing it would create a second, divergent way to exercise the same code.
- **Suggested next step**: if a future version wants an enforced number, the change belongs in `conftest.py` and CI once, for all validators, not per phase.

**Original source identity**: `v3.17.6#MT-2` in `v3.17.6 - ci-gate-and-branch-hygiene`; normalized stable ID `MT-2-v3176` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-33`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.17.6`, section `v3.17.6 - ci-gate-and-branch-hygiene`, and original ID `MT-2`.

- **Migrated from**: v3.15#MT-2-v3155 (reason: user-deferred); original `v3.15.5#MT-2`, section `v3.15.5 - model-prompting-research`.

#### Original source: MT-2-v3155 - subprocess-invoked validator tests need explicit coverage plumbing, so coverage is not measured in CI - MIGRATED to v4.13 (AR-33)

- **Source phase**: v3.15.5 Phase 1.5.
- **Plan reference**: Phase 1.5 (stabilization) and the implement-phase coverage gate.
- **Reason**: `tests/validators/conftest.py` runs each validator as a SUBPROCESS (deliberately, so the tests exercise the real CLI surface end users run), so a plain `pytest --cov` collects nothing from the scripts under test. Coverage for this phase was measured out-of-band with `COVERAGE_PROCESS_START` plus `coverage combine` (94% validator, 97% freshness checker, 97% combined, branch coverage on), but CI does not run coverage for `tests/validators` at all, so the number is enforced nowhere. This affects the entire pre-existing `tests/validators` suite, not only the two new scripts.
- **Suggested next step**: if coverage enforcement is wanted for this suite, add the `COVERAGE_PROCESS_START` plumbing to the CI `tests` job once, for the whole `tests/validators` tree. Non-blocking; behavioral coverage is strong, since every documented structural rule has a dedicated failing-case test.

**Original source identity**: `v3.15.5#MT-2` in `v3.15.5 - model-prompting-research`; normalized stable ID `MT-2-v3155` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-33`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.5`, section `v3.15.5 - model-prompting-research`, and original ID `MT-2`.

- **Migrated from**: v4.13#AR-33 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-33 has no subprocess coverage plumbing; adding it with a measured threshold for tests/validators is CI infrastructure deferred to its own version.

- **Migrated from**: v4.14.0#AR-13 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-22 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-12: Retired slash-command names remain in skill bodies

**Carry-forward contract (v4.13.11)**:
- **Owner**: catalog maintainer
- **Severity**: low - stated Low in origin DF-v32cmd-1 (prose-only staleness; menu noise resolved, hard breakages fixed)
- **Blocker**: user-deferred - AR-28 still has about 134 retired slash-command mentions across about 25 skills (90 found for a 10-name sample), a multi-hour context-sensitive sweep.
- **Acceptance**: No catalog skill body or style guide names a removed slash command; each old `/name` maps to its consolidated form
- **Proving command**: `grep -rn "/generate-plan\|/refactor-project\|/analyze-spec\|/run-penetration-test" catalog`
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: 134 mentions such as `/generate-plan` and `/tasks-to-issues`.
- **Owner and next step**: catalog maintainer; one modernization sweep.
- **Historical transfer note**: v3.2#DF-v32cmd-1 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.2#DF-v32cmd-1 (reason: user-deferred); original `v3.2#DF-v32cmd-1`, section `Open Items`.

#### Original source: DF-v32cmd-1 - MIGRATED to v4.13 (AR-28)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: DF-v32cmd-1 - MIGRATED to v4.13 (AR-28)

**Category**: DF

**Source phase**: v3.2.0 deprecated-command removal

**Plan reference**: shim cull (post-Phase-7)

**Reason**: After deleting the 40 deprecated command shims, the hard breakages were all fixed (the installer smoke test, every dangling `catalog/commands/<old>.md` file/link reference, the installer/base.py/new-feature old-command MENTIONS, and the `using-nexus-hub` onboarding command table). A residual remains: ~134 old-command slash *mentions* in ~25 catalog skill bodies + style-guides still name removed commands (e.g. `implementation-plan`, `known-gaps-tracker`, `project-refactor`, `spec-driven-development`, `cross-artifact-analyzer`, `tasks-to-issues`, `project-constitution`, `pr-description-writer`, `deep-research-compilation`, `idea-refine`, `business-logic-abuse`, `advanced-attack-patterns`, `test-strategy-doc`, `cross-project-comparison`, `docx-generation`, `mcp-builder`, `docs-layout-refactor`, plus the `commands-cheatsheet` / `markdown` style-guides and the `tasks-to-issues` helper scripts -- naming `/generate-plan`, `/refactor-project`, `/analyze-spec`, `/run-penetration-test`, etc.). These are stale prose, not broken commands: no test, slash menu, or file link is affected (all fixed), and many sit in the retained skills the consolidated commands delegate to. The slash-menu noise that motivated the removal is fully resolved.

**Suggested next step**: Run a dedicated command-reference modernization sweep mapping each old `/name` to its consolidated form per `docs/v3/v3.0/command-migration.md`, handling retained-skill self-references and step-number pointers with care; ship as a non-breaking v3.2.1 patch or a develop commit.

**Severity**: Low (prose-only staleness; menu noise resolved, hard breakages fixed)


**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-28`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.2`, section `Open Items`, and original ID `DF-v32cmd-1`.

- **Migrated from**: v4.13#AR-28 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-28 still has about 134 retired slash-command mentions across about 25 skills (90 found for a 10-name sample), a multi-hour context-sensitive sweep.

- **Migrated from**: v4.14.0#AR-12 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-23 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-11: v3.11 spec-kit items S5, S6, and S8 carry no status claim

**Carry-forward contract (v4.13.11)**:
- **Owner**: not stated in source; maintainer to set
- **Severity**: low - S5, S6 and S8 already carry recorded per-item verdicts; only the upstream re-check remains
- **Blocker**: user-deferred - AR-15 upstream delta verification needs a fresh repository comparison against github/spec-kit, which this offline audit cannot perform.
- **Acceptance**: A repository-delta comparison against `github/spec-kit` re-verifies S5, S6 and S8 and records a verdict per item
- **Proving command**: manual: the next spec-kit repository-delta comparison report records an explicit verdict for S5, S6 and S8
- **Future plan**: next spec-kit repository-delta comparison pass

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: Per-item verdicts are recorded in the archived v3.11.0 spec-kit comparison: S5 delivered (`label-gated-agent-pipelines`), S6 delivered (`agent-presets`, `loop-engineering`, `agent-orchestration-primitives`), S8 delivered for `nexus-hub init --target` via AR-01 (the suggested install-docs monorepo note was not shipped). Residual (user-deferred): the upstream repository-delta re-check needs a fresh comparison against the upstream project.

- **Current state**: no later record states their status; S8's functional half is AR-01.
- **Owner and next step**: next spec-kit delta pass; re-verify and record.
- **Historical transfer note**: v3.16#TR-2 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.16#TR-2 (reason: user-deferred); original `v3.16#TR-2`, section `Transferred in from v3.15.14 (spec-driven-development cycle)`.

#### Original source: TR-2 - OPEN: v3.11.0 spec-kit items S5, S6, and S8 carry no status claim - MIGRATED to v4.13 (AR-15)

- **Target**: the v3.11.0 spec-kit adoption ledger
- **Reason it is open**: the v3.15.14 comparison was article-scoped, not a repository-delta pass against `github/spec-kit`, so S5, S6, and S8 were never re-examined. The honest position is that they carry **no status claim** from this cycle rather than an implied "still open" or "now closed".
- **Suggested next step**: a future repository-delta comparison against `github/spec-kit` should re-verify all three explicitly and record a verdict per item. Do not infer their state from the v3.15.14 cycle, which did not look.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-15`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.16`, section `Transferred in from v3.15.14 (spec-driven-development cycle)`, and original ID `TR-2`.

- **Migrated from**: v4.13#AR-15 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-15 upstream delta verification needs a fresh repository comparison against github/spec-kit, which this offline audit cannot perform.

- **Migrated from**: v4.14.0#AR-11 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-24 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-10: The skill-description eval harness builds CLI flags that do not exist

**Carry-forward contract (v4.13.11)**:
- **Owner**: eval-pipeline owner
- **Severity**: medium - stated Medium on origin BG-v30-1; the live-confirmation origins DF-v30-6 and DF-v30-7 are stated Low
- **Blocker**: user-credential - AR-04 live trigger-rate and technique checks require paid model calls under a bounded spend cap, blocked with BG-7.
- **Acceptance**: Live trigger and technique checks run under a bounded spend cap confirm 1.0 positive / 0.0 fenced-negative per listed skill and the three eval-harness techniques
- **Proving command**: manual: a capped live run of `scripts/optimize_skill_description.py` records per-skill trigger results; flag validity is covered by `python -m pytest tests/validators/test_eval_harness_cli_flags.py -q`
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: The description optimizer now builds only flags the installed CLIs accept (Claude Code 2.1.283, codex-cli 0.136.0), staging the skill in a throwaway project and reusing the trigger pilot's invocation; `tests/validators/test_eval_harness_cli_flags.py` checks every emitted flag against captured help fixtures offline and fails on the previous builder, which emitted `--skill` and `--prompt`. Residual (user-credential): the live trigger and technique checks need paid model calls under a bounded spend cap, blocked with BG-7.

- **Current state**: `scripts/optimize_skill_description.py` still adds `--skill` and `--prompt` (verified 2026-09-29), so live trigger runs and technique checks cannot run through it. `scripts/run_trigger_pilot.py` has a working `stream-json` path.
- **Owner and next step**: eval-pipeline owner; port the pilot's invocation, then run the recorded live checks.
- **Historical transfer note**: v3.0#BG-v30-1, v3.0#DF-v30-6, and v3.0#DF-v30-7 on 2026-09-29 (reason: live defect, still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.0#DF-v30-6 (reason: user-deferred); original `v3.0#DF-v30-6`, section `Open Items`.

#### Original source: DF-v30-6 - MIGRATED to v4.13 (AR-04)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: DF-v30-6 - MIGRATED to v4.13 (AR-04)

**Category**: DF

**Source phase**: Phase 10

**Plan reference**: T045 (live skill-eval-loop)

**Reason**: Re-deferred. A model CLI IS on PATH this version (`claude` + `codex`), so the prior "no CLI" reason no longer holds -- but a faithful with-skill-vs-baseline trigger run is still not achievable: the bundled harness (`scripts/optimize_skill_description.py`) builds `claude -p ... --skill <path>` / `codex exec ... --prompt <path>`, and both flags are rejected by the shipped CLIs (`error: unknown option '--skill'`; `codex exec` has no `--prompt`). After patching detection to the real CLI surface (install the skill into a temp `.claude/skills/`, run headless `claude -p --output-format stream-json`, parse the stream for a `Skill` tool_use), 3 live runs (haiku positive, sonnet positive, sonnet fenced-negative) for `agent-orchestration-primitives` showed the skill is discoverable and the `Skill` tool is available, yet neither model invoked it on a dead-on-topic prompt -- because in a Nexus-Hub environment the real trigger path is the `search_skills` MCP (per the global skill-discovery instruction), not the bare `Skill` tool, and a capable model answers an advisory prompt directly. Carries DF-v24-8 (subsumes DF-v24-1/2/3/4/6, carries DF-v23-7) for: `agent-orchestration-primitives`, `skill-security-scan`, `verification-before-completion`, `receiving-code-review`, `using-git-worktrees`, `solution-knowledge-base`, `solution-refresh`, `multi-agent-code-review`, `plan-review`, `product-strategy`, `session-query`, `product-pulse`, `demo-capture`. Static trigger-surface checks (verbatim trigger phrases + SKIP clauses + cross-fencing) already done at authoring for all.

**Suggested next step**: A faithful live eval requires replicating the `search_skills` MCP discovery path: wire `nexus-skill-server` into each nested run (no `--strict-mcp-config`) and detect trigger via the `search_skills` call plus the subsequent `Skill` load -- tracked by BG-v30-1. Pick up once BG-v30-1 fixes the harness; author a minimal `evals.json` per skill and confirm 1.0 positive / 0.0 fenced-negative.

**Severity**: Low (static surface verified; live confirmation blocked on BG-v30-1)

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-04`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.0`, section `Open Items`, and original ID `DF-v30-6`.

- **Migrated from**: v3.0#DF-v30-7 (reason: user-deferred); original `v3.0#DF-v30-7`, section `Open Items`.

#### Original source: DF-v30-7 - MIGRATED to v4.13 (AR-04)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: DF-v30-7 - MIGRATED to v4.13 (AR-04)

**Category**: DF

**Source phase**: Phase 10

**Plan reference**: T045 (eval-harness trigger techniques)

**Reason**: Re-deferred for the same root cause as DF-v30-6. The three eval-harness trigger techniques (premature-action detection, multi-turn replay, cheap-model fragility) in `scripts/optimize_skill_description.py` cannot be exercised live because the harness's `build_cli_command` targets the non-existent `--skill` / `--prompt` flags. They remain validated at v2.3.0 via dry-run + pure-logic + fixture-stream tests (+23 pytest cases in `catalog/hooks/tests/test_eval_loop.py`, still green). The one live observation this phase: cheap-model fragility is real -- haiku did not load the skill on the positive prompt (consistent with what technique 3 is designed to surface). Carries DF-v24-9 (carries DF-v23-8).

**Suggested next step**: Fold into the same live-eval pass as DF-v30-6 once BG-v30-1 fixes the harness invocation: confirm `premature_action` flips on a planted pre-`Skill` tool use, a multi-turn eval triggers at its `trigger_turn`, and a description's trigger rate is compared across default and a cheaper `--model`.

**Severity**: Low (logic-tested; live confirmation blocked on BG-v30-1)

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-04`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.0`, section `Open Items`, and original ID `DF-v30-7`.

- **Migrated from**: v3.0#BG-v30-1 (reason: user-deferred); original `v3.0#BG-v30-1`, section `Open Items`.

#### Original source: BG-v30-1 - MIGRATED to v4.13 (AR-04)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: BG-v30-1 - MIGRATED to v4.13 (AR-04)

**Category**: BG

**Source phase**: Phase 10

**Plan reference**: T045 (live evals; harness defect found)

**Reason**: Shipped catalog tooling constructs a CLI command the shipped CLI rejects. `scripts/optimize_skill_description.py::build_cli_command` builds `claude -p <prompt> --skill <path>`, `codex exec <prompt> --prompt <path>`, `gemini --workflow <prompt> --skill-file <path>`, and `opencode run <prompt> --skill <path>` -- but the installed Claude Code CLI returns `error: unknown option '--skill'` and `codex exec` has no `--prompt` flag (verified 2026-06-04). The harness was authored against an aspirational future "skill-load flag" surface (its own docstring says "Real CLIs will eventually surface a structured `skill_loaded` flag; until then this heuristic..."). The parity test (`catalog/hooks/tests/test_eval_loop.py::TestEvalLoopCLIAdapter`) only asserts no cross-CLI binary bleed, so it never caught that the flags do not exist. Discovered while running T045 live.

**Suggested next step**: Patch `build_cli_command` (and `_detect_trigger`) to the real per-CLI surface: for `claude`, drop `--skill`, install the target skill into a temp project `.claude/skills/<name>/`, run from that cwd with `--output-format stream-json --verbose`, optionally wire `nexus-skill-server` via `--mcp-config` (no `--strict-mcp-config`) to exercise the real `search_skills` discovery path, and detect trigger from a `search_skills`/`Skill` tool_use in the stream rather than the description-phrase-echo heuristic. Update the parity test to assert each branch uses a flag the CLI actually accepts. Then DF-v30-6/-7 become runnable.

**Severity**: Medium (the bundled eval harness cannot perform a live run against any shipped CLI as written)

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-04`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.0`, section `Open Items`, and original ID `BG-v30-1`.

**Tracking alias retained**: `v4.13.9#WN-24`; the following complete historical source has the same current obligation and is not a separate future task.

##### Tracking source: v4.13.9#WN-24 (v4.13.9): The skill-eval-loop Claude adapter command no longer matches the installed CLI

- **Source phase**: Phase 5. **Plan reference**: `v4.13.8-adoption-sonnet-5-5-profile-and-first-principles-test.md`, T319 and T321.
- **Reason**: `catalog/skills/workflow/skill-eval-loop/references/cli-adapter.md` documents the Claude runner as `claude -p "<prompt>" --setting-sources "" --model <model> --skill <path/to/SKILL.md>` (verified 2026-09-21), and `scripts/optimize_skill_description.py` builds that command. Claude Code 2.1.283's `--help` (checked 2026-09-30) documents no `--skill` option. The pilot used `--append-system-prompt-file` instead, without changing the shared adapter. The same CLI also reports `claude-sonnet-5-5` as an unrecognized model (see DF-4).
- **Suggested next step**: owner `skill-eval-loop`. Re-verify the Claude runner against the current official Claude Code CLI reference. If `--skill` is gone, choose and document the replacement (for example `--bare` with `--append-system-prompt-file`, or `--add-dir` with skill resolution), update the adapter and the optimizer's command builder together, and keep `TestEvalLoopCLIAdapter` parity green.

- **Carried from**: v4.13.8#WN-4 on 2026-10-02

- **Migrated from**: v4.13#AR-04 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: AR-04 live trigger-rate and technique checks require paid model calls under a bounded spend cap, blocked with BG-7.

- **Migrated from**: v4.14.0#AR-10 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-25 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-9: Agent and hook delivery never observed on real Codex, Gemini CLI, Qwen, and Kimi installs

**Carry-forward contract (v4.13.11)**:
- **Owner**: maintainer on a host with those tools
- **Severity**: low - the written artifacts are test-proven; only live loading is unobserved and a wrong Windows shell degrades to a warning
- **Blocker**: user-credential - AR-57 needs authenticated Codex, Gemini CLI, Qwen and Kimi installs to observe agent loading, hook firing and the Windows dispatch shell.
- **Acceptance**: One live pass records agent loading, hook firing and the observed Windows dispatch shell for Codex, Gemini CLI, Qwen and Kimi in the read-contract verification block
- **Proving command**: manual: on a host with each CLI installed, confirm the emitted agents are listed and a project-scope hook fires, and record the observed shell in the read-contract verification block
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: the v3.15.8 consolidated live pass has no recorded result.
- **Owner and next step**: maintainer on a host with those tools; one live pass recorded in the read-contract verification block.
- **Historical transfer note**: v3.15.8#MT-6, v3.15.8#MT-7, and v3.15.8#MT-8 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.15#MT-6 (reason: user-deferred); original `v3.15.8#MT-6`, section `v3.15.8`.

#### Original source: MT-6 - Codex agent and hook delivery is not observed against a real Codex install - MIGRATED to v4.13 (AR-57)

- **Source phase**: v3.15.8 Phase 5.3 - Testing and Stabilization.
- **Plan reference**: `docs/v3/v3.15/plans/v3.15.8-platform-parity-and-github-usage-monitor.md` (sub-task 5.3).
- **Reason**: the suite proves the TOML schema, the merge algebra, ownership, idempotence, cross-shell parity, and teardown against a temporary filesystem, and the read contract asserts the surfaces exist after an install. What no test can prove from here is that a running Codex build loads the emitted TOML as an agent and fires the merged hooks, because that needs an authorized Codex session on a host that has the product installed.
- **Suggested next step**: fold a manual Codex load check into the same release-readiness pass that owns the other live verifications, then record the observed result in the read-contract verification block.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-57`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.8`, section `v3.15.8`, and original ID `MT-6`.

- **Migrated from**: v3.15#MT-7 (reason: user-deferred); original `v3.15.8#MT-7`, section `v3.15.8`.

#### Original source: MT-7 - Windows shell dispatch for these two platforms is asserted, not observed - MIGRATED to v4.13 (AR-57)

- **Source phase**: v3.15.8 Phase 6.3 - Testing and Stabilization.
- **Plan reference**: `docs/v3/v3.15/plans/v3.15.8-platform-parity-and-github-usage-monitor.md` (sub-task 6.3).
- **Reason**: the host-aware branch is fully tested in both directions, and CI runs the suite on a Windows runner, so what gets *written* on Windows is proven. What is not proven is which shell each CLI actually launches the command with. The workspace-scope command references `$env:GEMINI_PROJECT_DIR` / `$env:QWEN_PROJECT_DIR` in PowerShell syntax; if a Windows build dispatches through `cmd.exe` instead, the variable stays literal and the hook fails to find its script. Neither platform's documentation states the Windows shell, and the failure mode is bounded: Gemini CLI's exit-code contract makes any non-zero exit other than 2 a warning that lets the interaction proceed, so a wrong guess degrades to a warning rather than a block.
- **Suggested next step**: during release readiness, run one project-scope hook on a Windows host with each CLI installed and record the observed shell in the read contract; if it is `cmd.exe`, switch the workspace reference to `%VAR%` form behind the same host check.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-57`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.8`, section `v3.15.8`, and original ID `MT-7`.

- **Migrated from**: v3.15#MT-8 (reason: user-deferred); original `v3.15.8#MT-8`, section `v3.15.8`.

#### Original source: MT-8 - Kimi agent and hook delivery is not observed against a real Kimi install - MIGRATED to v4.13 (AR-57)

- **Source phase**: v3.15.8 Phase 7.3 - Testing and Stabilization.
- **Plan reference**: `docs/v3/v3.15/plans/v3.15.8-platform-parity-and-github-usage-monitor.md` (sub-task 7.3).
- **Reason**: the suite proves the verbatim copy, the four-field schema, comment and table preservation, rollback, duplicate suppression, host-selected commands, and teardown against a temporary filesystem, and CI runs it on Windows. What no test here can prove is that a running Kimi build lists the copied agents alongside its built-ins and fires the spliced hooks. This is the same boundary as MT-6 for Codex and MT-7 for the Gemini-CLI-class platforms.
- **Suggested next step**: fold a Kimi load check into the same release-readiness pass that owns MT-6 and MT-7, confirming `/hooks` lists the block's entries and the agents appear in Kimi's agent list.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-57`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.8`, section `v3.15.8`, and original ID `MT-8`.

- **Migrated from**: v4.13#AR-57 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: AR-57 needs authenticated Codex, Gemini CLI, Qwen and Kimi installs to observe agent loading, hook firing and the Windows dispatch shell.

- **Migrated from**: v4.14.0#AR-9 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-26 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-8: Upstream-blocked hook surfaces

**Carry-forward contract (v4.13.11)**:
- **Owner**: platform-contract owner
- **Severity**: low - global hooks still apply; users lose only per-project hook scoping
- **Blocker**: vendor-feature - AR-56 DF-12 needs Gemini CLI to document directly-written extension hook directories as loaded.
- **Acceptance**: Gemini CLI documents that a directly written extension hook directory is loaded (global hooks then move there), and Kimi documents a project-scoped hook path (workspace hooks then ship through the marker-block merge)
- **Proving command**: manual: re-check the Gemini CLI extension reference and the Kimi configuration reference at the next contract pass and record the result
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: the Gemini CLI extension-packaged hook path is unused, and Kimi has no project-scoped hook path.
- **Owner and next step**: platform-contract owner; re-check vendor docs at the next pass.
- **Historical transfer note**: v3.15.8#DF-12 and v3.15.8#DF-13 on 2026-09-29 (reason: vendor-dependent, still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.15#DF-12 (reason: user-deferred); original `v3.15.8#DF-12`, section `v3.15.8`.

#### Original source: DF-12 - Gemini CLI extension-packaged hooks are a cleaner write path left unused - MIGRATED to v4.13 (AR-56)

- **Source phase**: v3.15.8 Phase 6.1 - Map Gemini CLI Hooks.
- **Plan reference**: `docs/v3/v3.15/plans/v3.15.8-platform-parity-and-github-usage-monitor.md` (sub-task 6.1).
- **Reason**: the [extension reference](https://github.com/google-gemini/gemini-cli/blob/main/docs/extensions/reference.md) documents extensions as a fourth hook-precedence layer, reading `~/.gemini/extensions/<name>/hooks/hooks.json` with `${extensionPath}` and `${/}` substitution. That would give Nexus-Hub a fully-owned directory instead of a merge into the user's main config, and would solve the absolute-path and path-separator problems outright. It is not used because the reference documents only `gemini extensions install` for populating that directory, so writing it directly would be an inferred write path of exactly the kind sub-task 6.1 says to record rather than ship; it also has no project scope, where half of this phase's delivery lives. The maintainer chose settings.json now with this recorded as a follow-on.
- **Suggested next step**: if a later release can verify that a directly-written extension directory is loaded (or can shell out to `gemini extensions install` against a local path), migrate global-scope hooks there and keep the settings.json merge for workspace scope.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-56`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.8`, section `v3.15.8`, and original ID `DF-12`.

- **Migrated from**: v3.15#DF-13 (reason: user-deferred); original `v3.15.8#DF-13`, section `v3.15.8`.

#### Original source: DF-13 - Kimi has no project-scoped hook path, so workspace hooks are undeliverable - MIGRATED to v4.13 (AR-56)

- **Source phase**: v3.15.8 Phase 7.2 - Merge Kimi TOML Hooks.
- **Plan reference**: `docs/v3/v3.15/plans/v3.15.8-platform-parity-and-github-usage-monitor.md` (sub-task 7.2).
- **Reason**: the matrix assumed a project `.kimi-code/config.toml`. That file does not exist -- Kimi's project-local configuration is `.kimi-code/local.toml`, which the [configuration reference](https://www.kimi.com/code/docs/en/kimi-code-cli/configuration/config-files) documents as holding only a `[workspace]` table with `additional_dir`, and `[[hooks]]` is documented exclusively in the user-level `~/.kimi-code/config.toml`. Sub-task 7.2 says to reject undocumented paths, so the workspace hook row stays finding-only with the reason recorded in the row itself rather than shipping an invented destination. The practical impact is bounded: hooks installed at global scope apply to every project, so a user loses per-project hook scoping, not the guardrails.
- **Suggested next step**: if Kimi later documents project-scoped hooks (in `local.toml` or elsewhere), deliver them through the same marker-block merge, which is scope-agnostic already.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-56`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.8`, section `v3.15.8`, and original ID `DF-13`.

- **Migrated from**: v4.13#AR-56 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: AR-56 DF-12 needs Gemini CLI to document directly-written extension hook directories as loaded.

- **Migrated from**: v4.14.0#AR-8 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-27 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-7: The legacy Cursor global commands write is unverified and redundant

**Carry-forward contract (v4.13.11)**:
- **Owner**: installer maintainer
- **Severity**: low - stated not blocking; writing a directory Cursor ignores is harmless
- **Blocker**: vendor-feature - AR-47 needs first-party Cursor documentation or a live read-back confirming ~/.cursor/commands is unread before the redundant write is removed.
- **Acceptance**: First-party Cursor documentation or a live read-back confirms `~/.cursor/commands` is unread, and the redundant global write is removed with a test
- **Proving command**: `python -m pytest tests/integrations/test_cursor.py -q`
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: `scripts/lib/integrations/cursor.py` still writes both command directories and labels the global one UNVERIFIED.
- **Owner and next step**: installer maintainer; confirm at the next Cursor contract pass, then remove the redundant write with a test.
- **Historical transfer note**: v3.15.0#DF-1(a) and v3.15.10#DF-17 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.15#DF-17 (reason: user-deferred); original `v3.15.10#DF-17`, section `v3.15.10 - end-of-task-agent-behavior`.

#### Original source: DF-17 - Legacy Cursor global commands write remains unverified

- **DF-17 - DF-1 commands residual.** The global `~/.cursor/commands` write is now documented as redundant (Cursor no longer documents a commands directory, Cursor 2.4 migrates commands into skills, and Nexus-Hub already ships each command as a command-skill). Retained deliberately because the risk is asymmetric: writing a directory Cursor ignores is harmless, removing one it does read silently drops coverage. Remove deliberately in a later release. - MIGRATED to v4.13 (AR-47)

**Normalization, 2026-10-09 (v4.13.11 T006)**: Converted the authoritative bullet to a supported gap heading. The complete original source paragraph is retained above. The residual belongs to AR-47; the canonical copy must be verified before a parsed forward-migration marker is added.


**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-47`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.10`, section `v3.15.10 - end-of-task-agent-behavior`, and original ID `DF-17`.

- **Migrated from**: v3.15#DF-1-v3150 (reason: user-deferred); original `v3.15.0#DF-1`, section `v3.15.0 - platform-parity-all-gaps`.

#### Original source: DF-1-v3150 - Cursor global commands path UNVERIFIED (residual; hooks.json schema RESOLVED in Phase 2) - MIGRATED to v4.13 (AR-47)

- **Source phase**: v3.15.0 Phase 1.2; actioned in Phase 2 (2026-07-21)
- **Plan reference**: Phase 2 (Cursor parity - skills, hooks.json, agents, project commands)
- **Status**: PARTIALLY RESOLVED. **DF-1(b) hooks.json schema - RESOLVED**: [cursor.com/docs/hooks](https://cursor.com/docs/hooks) confirms `{version:1, hooks:{<event>:[{...}]}}` with the optional fields defaulted, so the integration's minimal `beforeShellExecution -> {command}` writer is schema-valid as-is (no code change). **DF-1(a) global `~/.cursor/commands/` - RESIDUAL (still UNVERIFIED)**: project `.cursor/commands/<name>.md` is officially documented (Cursor 1.6+) and confirmed, but the user-global `~/.cursor/commands/` dir has no reachable official doc and [forum.cursor.com](https://forum.cursor.com/t/personal-custom-slash-commands/133386) reports it as an open feature-request.
- **Decision**: the global write is RETAINED per plan sub-task 2.3 and the contract's negative-only-evidence caution; it is harmless if unread.
- **Suggested next step**: a future cycle with a reachable Cursor commands doc (or an empirical test) should confirm or drop the global `~/.cursor/commands/` write. Not blocking - the confirmed project `.cursor/commands/` surface is the load-bearing path.

**Original source identity**: `v3.15.0#DF-1` in `v3.15.0 - platform-parity-all-gaps`; normalized stable ID `DF-1-v3150` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-47`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.15.0`, section `v3.15.0 - platform-parity-all-gaps`, and original ID `DF-1`.

- **Migrated from**: v4.13#AR-47 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: AR-47 needs first-party Cursor documentation or a live read-back confirming ~/.cursor/commands is unread before the redundant write is removed.

- **Migrated from**: v4.14.0#AR-7 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-28 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-6: Invocation-policy support remains incomplete across five platforms

**Carry-forward contract (v4.13.11)**:
- **Owner**: platform-contract owner
- **Severity**: low - incomplete native invocation support stays explicitly recorded for the retained platform clauses
- **Blocker**: vendor-feature - The 2026-10-12 primary-source review qualifies Kimi's compatible model-invocation alias and documents OpenCode native metadata, whose mapper remains unimplemented. Antigravity and Hermes document no matching per-skill toggle; the inspected Nexus-AI reader does not qualify invocation enforcement.
- **Acceptance**: All five platform clauses have a first-party invocation contract and matching delivery qualification recorded in `docs/policy/skill-invocation-policy-levers.md`; Kimi's compatible alias is already qualified, while OpenCode needs its documented metadata mapper and the remaining contracts stay unqualified.
- **Proving command**: manual: re-check each vendor's documentation at the release pass and record the dated result in `docs/policy/skill-invocation-policy-levers.md`
- **Future plan**: v4.14 known-gaps sweep

- **Current state (2026-10-12)**: [The invocation survey](../../../policy/skill-invocation-policy-levers.md) qualifies Kimi's existing generic alias, supersedes OpenCode's historical none-documented claim with native keys and an unimplemented mapper, and preserves the Antigravity, Hermes and Nexus-AI limitations. Authenticated host enforcement and whole-code absence are not claimed.
- **Owner and next step**: platform-contract owner; implement and prove the documented OpenCode mapper, re-check the remaining first-party contracts each release, and close only when every retained clause is qualified.
- **Historical transfer note**: v3.20.3#DF-1 on 2026-09-29 (reason: vendor-dependent, still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.20#DF-1-v3203 (reason: user-deferred); original `v3.20.3#DF-1`, section `v3.20.3`.

#### Original source: DF-1-v3203 - No native invocation mapping for platforms with no vendor lever - MIGRATED to v4.13 (AR-38)

- **Source phase**: Phase 4 - Invocation-policy metadata
- **Plan reference**: `docs/v3/v3.20/plans/v3.20.3-skills-craft-and-prime-agent.md` (sub-task 4.1)
- **Reason**: Antigravity, OpenCode, Kimi, Hermes, and Nexus-AI document no per-skill invocation-policy field. Generated command-skills still carry `disable-model-invocation: true` in SKILL.md; those hosts ignore the unknown key. Inventing a sidecar would repeat the v3.15.0 fabricated-companion failure.
- **Suggested next step**: Revisit when a first-party vendor document names a lever. Until then keep the honest gap note in `docs/policy/skill-invocation-policy-levers.md`.

**Original source identity**: `v3.20.3#DF-1` in `v3.20.3`; normalized stable ID `DF-1-v3203` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-38`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.20.3`, section `v3.20.3`, and original ID `DF-1`.

- **Migrated from**: v4.13#AR-38 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: AR-38 remains open after the 2026-10-12 primary-source review: Kimi compatible aliases are qualified; OpenCode documents native policy fields but Nexus-Hub has not mapped them; Antigravity and Hermes lack a documented matching per-skill lever; Nexus-AI reader evidence does not establish invocation control. See docs/policy/skill-invocation-policy-levers.md and the dated carry-forward contract in docs/archives/v4/v4.13/known-gaps.md.

- **Migrated from**: v4.14.0#AR-6 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-29 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-5: Unverified platform read-path residuals

**Carry-forward contract (v4.13.11)**:
- **Owner**: platform-contract owner
- **Severity**: low - stated Low in the origin entries DF-v3121-agy-cli-workflows and DF-v3121-gemini-ide-skill-dir
- **Blocker**: user-credential - AR-36 needs authenticated Antigravity CLI and Cursor UI read-backs, Gemini Code Assist IDE observation and Nexus-AI private-repo access; the 2026-09-27 host was not signed in.
- **Acceptance**: Authenticated Antigravity CLI and Cursor UI read-backs, Gemini Code Assist IDE observation and the Nexus-AI project-mirror read path are recorded in `docs/policy/platform-read-contracts.md`, and the maintainer decides whether `antigravity2` stops writing the retired workflow paths after October 19
- **Proving command**: manual: with a signed-in Antigravity CLI and Cursor, read back a documented agent and a global command and record each result in `docs/policy/platform-read-contracts.md`
- **Future plan**: v4.14 known-gaps sweep

**Local clause qualification, 2026-10-10 (v4.13.11 T028)**: `platform-read-contracts.md` carries a dated Antigravity legacy-workflow retirement clause; a re-fetch of the vendor migration guide on 2026-10-10 gives October 19, 2026, earlier than the November 1 date in the archived recheck, and `check_platform_contract_freshness.py` passes. Residuals: authenticated Antigravity CLI, Cursor UI, Gemini Code Assist and Nexus-AI read-backs (user-credential), and whether the `antigravity2` adapter stops writing the retired workflow paths after October 19 (user-deferred maintainer decision).

- **Current state**: Antigravity CLI agent/workflow directories, Cursor global commands, and the Gemini Code Assist skill directory are still residuals in `docs/policy/platform-read-contracts.md`. The Antigravity part is also tracked as v4.3 WN-3 and v4.12 DF-1 above.
- **Owner and next step**: platform-contract owner; resolve at the next authenticated read-back.
- **Historical transfer note**: v3.11#DF-1 (D5, D7), v3.12.1#DF-v3121-agy-cli-workflows, and v3.12.1#DF-v3121-gemini-ide-skill-dir on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

**Current residual from `v4.3.0#WN-3`**: Obtain authenticated Antigravity CLI custom-agent/workflow and Cursor command read-backs. Qualify Gemini Code Assist IDE surfaces beyond GEMINI.md. Resolve Nexus-AI project mirrors and remaining optional mirrors independently of the already source-qualified global skill reader. Retain a separate dated retirement clause/link for Antigravity legacy workflows rather than implying immediate deletion.

**Partial disposition**: Keep 2026-09-24 shared Antigravity global/workspace hook reference and Nexus-AI global-reader source qualification as historical partial closures. The 2026-09-27 unauthenticated Antigravity empty roster was inconclusive; Cursor 3.21.18 lacked the required command UI read-back.

- **Migrated from**: v3.11#DF-1 (reason: user-deferred); original `v3.11.0#DF-1`, section `v3.11.0`.

#### Original source: DF-1 - Residual live-verification gaps (external platform contracts) - MIGRATED to v4.13 (AR-01)

- **Source phase**: Phase 7 (7.1 audit, residual gaps D1-D7)
- **Plan reference**: `docs/v3/v3.11/platform-read-contracts.md` (Residual live-verification gaps)
- **Reason**: These contracts depend on the current external platform's behavior and cannot be confirmed from the repo alone. The 7.4 `verify` and 7.5 CI smoke now REPORT/CATCH the resulting surfacing gaps, but the underlying external contracts still want a live probe.
- **Suggested next step**: Live-probe per platform: Codex prompt read path + format (D1) and skills discovery (D2); Antigravity 2.0 root-vs-`.agents/` instruction file (D3), exact global subpath (D4), `subagents`/`rules` consumption (D5), `.agents` vs `.agent` (D6); Cursor/Copilot global slash surfaces (D7); and whether `nexus-hub init` (the launcher) passes the `init` subcommand through (the on-open hook calls it fail-open). Feed results back into codex.py / antigravity.py.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-36`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.11.0`, section `v3.11.0`, and original ID `DF-1`.

- **Migrated from**: v3.12#DF-v3121-agy-cli-workflows (reason: user-deferred); original `v3.12.1#DF-v3121-agy-cli-workflows`, section `v3.12.1`.

#### Original source: DF-v3121-agy-cli-workflows - MIGRATED to v4.13 (AR-36)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: DF-v3121-agy-cli-workflows - MIGRATED to v4.13 (AR-36)

**Source**: Phase 3 (Antigravity)

**Reason**: The `agy` CLI global SKILLS path is confirmed (`~/.gemini/antigravity-cli/skills/`); the CLI global WORKFLOW dir is undocumented and written best-effort. IDE global slash works via `~/.gemini/config/global_workflows/`.

**Severity**: Low

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-36`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.12.1`, section `v3.12.1`, and original ID `DF-v3121-agy-cli-workflows`.

- **Migrated from**: v3.12#DF-v3121-gemini-ide-skill-dir (reason: user-deferred); original `v3.12.1#DF-v3121-gemini-ide-skill-dir`, section `v3.12.1`.

#### Original source: DF-v3121-gemini-ide-skill-dir - MIGRATED to v4.13 (AR-36)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: DF-v3121-gemini-ide-skill-dir - MIGRATED to v4.13 (AR-36)

**Source**: Phase 4 (sweep)

**Reason**: `~/.gemini/skills` flattening is confirmed for Gemini CLI; the Gemini IDE (Code Assist) skill dir is applied on weight-of-evidence. The SKILL_INDEX in GEMINI.md covers Code Assist regardless.

**Severity**: Low

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-36`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.12.1`, section `v3.12.1`, and original ID `DF-v3121-gemini-ide-skill-dir`.

- **Migrated from**: v4.3#WN-3 (reason: user-deferred); original `v4.3.0#WN-3`, section `v4.3.0 - agentic-verification-discipline`.

#### Original source: WN-3 - Optional platform surfaces remain unverified

- **Source phase**: Phase 5 platform-contract verification
- **Plan reference**: `docs/archives/v4/v4.3/plans/v4.3.0-agentic-verification-discipline.md` T021 / T023
- **Evidence**: The current official audit did not prove Antigravity CLI loose workflow or hook destinations, Cursor legacy command directories, Gemini IDE surfaces beyond `GEMINI.md`, or Nexus AI read paths. The coupled bundle removes or avoids those claims instead of guessing.
- **Impact**: Verified platform destinations continue to install, while these optional surfaces are deliberately absent or marked `UNVERIFIED`; users do not receive a false discovery guarantee.
- **Owner**: Platform integration maintainer.
- **Next step**: Recheck each surface against dated official documentation or a live-host artifact before adding a destination, default, or verification gate.

**Targeted source recheck, 2026-09-24**: [Google's current hook reference](https://antigravity.google/docs/hooks?tab=cli) confirms that Antigravity CLI reads the shared global `~/.gemini/config/hooks.json` and workspace `.agents/hooks.json`; the existing adapter already emits both, and a global-install dry-run assertion now protects that path. [Nexus-AI source at `198ff9c8`](https://github.com/bendourthe/Nexus-AI/blob/198ff9c877f258c775092761e3c67a6bed56b1d2/desktop/sidecar/src/skills/hubSkillReader.ts) qualifies its global `~/.nexus-ai/catalog/skills` reader. The [archived bounded recheck](../../../archives/v4/v4.3/development/optional-platform-surface-recheck.md) keeps CLI loose workflows and agents, Cursor legacy command directories, Gemini Code Assist IDE add-on surfaces, and Nexus-AI's project-local mirror and other mirrored surfaces unverified. WN-3 remains open; no live Antigravity or Nexus-AI host behavior was claimed.

**Targeted source recheck, 2026-09-26**: [Current Google CLI and migration documentation](../../../archives/v4/v4.3/development/optional-platform-surface-recheck-2026-09-26.md) now source-qualifies the shared Antigravity custom-agent and legacy-workflow destinations already emitted by the adapter, but the latter retires on November 1, 2026. Cursor's global command path has a vendor-reported discovery bug, Gemini Code Assist's IDE custom commands and rules use IDE settings rather than a documented CLI-file mirror, and Nexus-AI's project-local mirror still lacks a read-path proof. WN-3 remains open for those live-host and project-local questions; this addendum does not convert source evidence into a runtime pass.

**Local host read-back attempt, 2026-09-27**: Installed Antigravity CLI 1.2.12 exposes `agy agents`, but it printed no agents from either this checkout or a disposable workspace containing a documented `.agents/agents/nexus-probe/agent.md`; the empty list is inconclusive without an authenticated interactive read-back. The interactive CLI reported that this host was not signed in and rejected the existing `agentMode: "default"` setting before opening an agent session; no settings were changed. Installed Cursor 3.21.18 exposes no agent-discovery list in `cursor --help`, and its UI read-back was not exercised. WN-3 remains open for authenticated Antigravity and Cursor observations, the dated workflow-retirement decision, Gemini Code Assist IDE behavior, and Nexus-AI's project-local mirror. The disposable agent fixture was removed after the test.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-36`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v4.3.0`, section `v4.3.0 - agentic-verification-discipline`, and original ID `WN-3`.

- **Migrated from**: v4.13#AR-36 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: AR-36 needs authenticated Antigravity CLI and Cursor UI read-backs, Gemini Code Assist IDE observation and Nexus-AI private-repo access; the 2026-09-27 host was not signed in.

- **Migrated from**: v4.14.0#AR-5 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-30 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-4: Permission distribution covers few platforms and scopes

**Carry-forward contract (v4.13.11)**:
- **Owner**: installer maintainer
- **Severity**: low - platforms without a researched target skip with a note rather than receiving a guessed path
- **Blocker**: vendor-feature - AR-17 DF-2 needs Gemini and Codex to document a project-scoped permission path; none was documented well enough to write.
- **Acceptance**: Gemini and Codex project-scoped permission paths are researched, the Copilot `.vscode/settings.json` decision is recorded, and install / uninstall / repair is exposed through the `nexus-hub` CLI
- **Proving command**: `python scripts/nexus_hub_cli.py --help`
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: only Claude is wired at workspace scope; `Install-Nexus-Hub-Permissions.ps1` has no cross-platform equivalent; `configs/permissions/` covers 4 of 16 integrations.
- **Owner and next step**: installer maintainer; research Gemini and Codex project paths, decide Copilot `.vscode/settings.json`, and add a `nexus-hub` permissions command.
- **Historical transfer note**: v3.17.0#DF-2, v3.17.0#DF-3, and v3.17.0#DF-5 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.17#DF-2-v3170 (reason: user-deferred); original `v3.17.0#DF-2`, section `v3.17.0 - agent-autonomy-toggle`.

#### Original source: DF-2-v3170 - OPEN: three of four platforms have no project-scoped permission target - MIGRATED to v4.13 (AR-17)

- **Target file**: `scripts/installer.sh` and `scripts/installer.ps1` (`install_permissions` / `Install-Permissions`, workspace branch)
- **Source phase**: v3.17.0 Phase 1, sub-task 1.2
- **Reason it is open**: workspace scope is now wired and load-bearing, but only Claude Code has a confirmed target (`.claude/settings.local.json`). The other three skip WITH A NOTE, each for a stated reason: **Gemini** and **Codex** have no project-scoped permission path documented well enough to write, and a guessed path is worse than none because it reads as configured; **Copilot**'s only surface is `.vscode/settings.json`, which is commit-visible and therefore forbidden here without an explicit maintainer decision (the same reasoning that made the v3.11.0 Copilot `.github/skills/` surface opt-in).
- **Suggested next step**: run a permission-path-specific contract sweep for Gemini and Codex; the Phase 2 autonomy sweep answered a different question. The Copilot half needs a maintainer decision about writing to a commit-visible file, not more research.

**Original source identity**: `v3.17.0#DF-2` in `v3.17.0 - agent-autonomy-toggle`; normalized stable ID `DF-2-v3170` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-17`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.17.0`, section `v3.17.0 - agent-autonomy-toggle`, and original ID `DF-2`.

- **Migrated from**: v3.17#DF-3-v3170 (reason: user-deferred); original `v3.17.0#DF-3`, section `v3.17.0 - agent-autonomy-toggle`.

#### Original source: DF-3-v3170 - OPEN: `Install-Nexus-Hub-Permissions.ps1` still has no cross-platform equivalent - MIGRATED to v4.13 (AR-17)

- **Target file**: `scripts/Install-Nexus-Hub-Permissions.ps1`, `scripts/nexus_hub_cli.py`
- **Source phase**: v3.17.0 Phase 1, sub-task 1.2 (deferred by that sub-task's own instruction)
- **Reason it is open**: that helper provides install, uninstall, and backup-repair paths for all four platforms and has no bash sibling, so POSIX users have no equivalent repair route. Sub-task 1.2 forbids porting it to bash, and correctly: a second shell script would recreate exactly the dual-implementation drift this phase removed.
- **Suggested next step**: expose install / uninstall / repair through the cross-platform `nexus-hub` CLI, whose `scripts/nexus_hub_cli.py` now includes the Phase 5 `autonomy` subcommand. One implementation, three operating systems. Phase 5 shipped autonomy only, so this separate lifecycle gap carries forward.

**Original source identity**: `v3.17.0#DF-3` in `v3.17.0 - agent-autonomy-toggle`; normalized stable ID `DF-3-v3170` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-17`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.17.0`, section `v3.17.0 - agent-autonomy-toggle`, and original ID `DF-3`.

- **Migrated from**: v3.17#DF-5 (reason: user-deferred); original `v3.17.0#DF-5`, section `v3.17.0 - agent-autonomy-toggle`.

#### Original source: DF-5 - OPEN by design: the read-only baseline covers only four of 16 integrations - MIGRATED to v4.13 (AR-17)

- **Target files**: `configs/permissions/`, `scripts/installer.sh`, `scripts/installer.ps1`, `docs/permissions-research.md`
- **Source phase**: v3.17.0 Phase 6 reconciliation of the Phase 1 and Phase 2 coverage boundaries
- **Disposition**: deliberate non-delivery. Claude Code, Codex, Gemini, and Copilot receive the existing baseline. Aider, Antigravity 1.0, Antigravity 2.0, Cursor, Gemini CLI, Hermes, Kimi, Nexus-AI, OpenClaw, OpenCode, Qwen, and Windsurf receive no Nexus-Hub read-only baseline.
- **Why it remains open**: autonomy coverage and read-only allowlist coverage are independent. This release widened the former and deliberately did not invent permission matchers for platforms whose safe read-only contracts were not researched.
- **Suggested next step**: handle one platform at a time through a permission-contract research and validator cycle. Do not infer baseline safety from the existence of an autonomy descriptor.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-17`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.17.0`, section `v3.17.0 - agent-autonomy-toggle`, and original ID `DF-5`.

- **Migrated from**: v4.13#AR-17 on 2026-10-13 (reason: vendor-feature)
- **Migration evidence**: AR-17 DF-2 needs Gemini and Codex to document a project-scoped permission path; none was documented well enough to write.

- **Migrated from**: v4.14.0#AR-4 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-31 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-3: Permission-matcher behaviors remain unprobed

**Carry-forward contract (v4.13.11)**:
- **Owner**: `platform-contract-verification` owner
- **Severity**: medium - if the matcher admits redirects under allow rules, every trailing-wildcard baseline pattern is a file-truncation primitive
- **Blocker**: user-credential - AR-16 NI-1 needs an interactive Claude Code session on the user's account to observe whether `echo x > file` prompts under a `Bash(echo *)` allow rule.
- **Acceptance**: The Claude Code redirect probe and the Gemini compound-command probe each record a MATCH, DRIFT, or UNVERIFIED verdict, and the Gemini PowerShell / `cmd.exe` read-only set is decided after the Gemini splitting verdict
- **Proving command**: manual: in a throwaway project with one `Bash(echo *)` allow rule on a current Claude Code build, observe whether `echo x > /tmp/probe` prompts, and record the verdict beside the permission findings
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: output redirection under an explicit allow rule, whether Gemini splits compound commands, and a Gemini PowerShell / `cmd.exe` read-only set are all still UNVERIFIED in the v3.17 `development/permission-matcher-findings.md` and `configs/permissions/gemini-permissions.json`.
- **Owner and next step**: `platform-contract-verification` owner; run the recorded probes against current builds.
- **Historical transfer note**: v3.17.0#NI-1, v3.17.0#NI-2, and v3.17.0#DF-1 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.17#NI-1-v3170 (reason: user-deferred); original `v3.17.0#NI-1`, section `v3.17.0 - agent-autonomy-toggle`.

#### Original source: NI-1-v3170 - OPEN: output redirection under an explicit allow rule is UNVERIFIED - MIGRATED to v4.13 (AR-16)

- **Target file**: [development/permission-matcher-findings.md](../../../archives/v3/v3.17/development/permission-matcher-findings.md) (Finding 2), `scripts/validate_permission_baseline.py` (the `redirect` rule)
- **Source phase**: v3.17.0 Phase 1, sub-task 1.1
- **Plan reference**: 1.1 required determining empirically "whether Claude Code's matcher treats a redirected command as matching the bare pattern"
- **Reason it is open**: the official permissions documentation demonstrably models redirects, but states it only for the BUILT-IN read-only command set, never for explicit `allow` rules. Redirection operators are also absent from the enumerated command-separator list, so a redirected command is one subcommand rather than two, and a wildcard "matches any sequence of characters including spaces". Per this plan's evidence discipline, absence of a statement is recorded as UNVERIFIED rather than as absence of the behavior.
- **Why it is load-bearing**: `> file` truncates its target regardless of what the command emits (`Write-Host x > f` writes nothing to the file and still truncates it). If the native matcher admits redirects under allow rules, then EVERY baseline pattern carrying a trailing wildcard is a file-destruction primitive, and no per-entry rescoping repairs that. This is a global property of the matcher, not a defect of any individual entry, which is why Phase 1.1 did not attempt to fix it per-entry.
- **Suggested next step**: run the empirical probe named in Finding 2 against a throwaway project and a current Claude Code build: add one `Bash(echo *)` allow rule and observe whether `echo x > /tmp/probe` prompts. Phase 4 verified hook independence but did not execute this separate native-matcher probe, so the evidence remains UNVERIFIED.

**Original source identity**: `v3.17.0#NI-1` in `v3.17.0 - agent-autonomy-toggle`; normalized stable ID `NI-1-v3170` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-16`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.17.0`, section `v3.17.0 - agent-autonomy-toggle`, and original ID `NI-1`.

- **Migrated from**: v3.17#NI-2-v3170 (reason: user-deferred); original `v3.17.0#NI-2`, section `v3.17.0 - agent-autonomy-toggle`.

#### Original source: NI-2-v3170 - OPEN: whether Gemini's matcher splits compound commands at all - MIGRATED to v4.13 (AR-16)

- **Target file**: `configs/permissions/gemini-permissions.json`, [development/permission-matcher-findings.md](../../../archives/v3/v3.17/development/permission-matcher-findings.md) (Finding 1)
- **Source phase**: v3.17.0 Phase 1, sub-task 1.1
- **Reason it is open**: Finding 1 VERIFIED compound-command splitting for Claude Code, quoted from its documentation, for both the Bash and the PowerShell matcher. No equivalent statement was located for Gemini's `run_shell_command`, and the file's own shipped comment records the opposite direction ("piped commands bypass allowlists (upstream issue)"). Gemini entries are therefore treated as PREFIX matches with no separator awareness, which is the conservative reading and is what `validate_permission_baseline.py` implements via its `prefix` match mode.
- **Why it matters**: under prefix semantics with no splitting, `run_shell_command(git status)` would admit `git status; rm -rf .`. The validator's conservative mode does not make that safe; it only stops Nexus-Hub from shipping patterns that depend on splitting.
- **Suggested next step**: run a dedicated Gemini CLI matcher probe and record a MATCH, DRIFT, or UNVERIFIED verdict beside the permission findings. Phase 2 verified autonomy levers, not compound-command matcher semantics. If splitting is absent, harden the Gemini baseline under prefix-without-splitting assumptions before expanding its Windows-shell coverage.

**Original source identity**: `v3.17.0#NI-2` in `v3.17.0 - agent-autonomy-toggle`; normalized stable ID `NI-2-v3170` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-16`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.17.0`, section `v3.17.0 - agent-autonomy-toggle`, and original ID `NI-2`.

- **Migrated from**: v3.17#DF-1-v3170 (reason: user-deferred); original `v3.17.0#DF-1`, section `v3.17.0 - agent-autonomy-toggle`.

#### Original source: DF-1-v3170 - OPEN: `gemini-permissions.json` ships no PowerShell or `cmd.exe` read-only set - MIGRATED to v4.13 (AR-16)

- **Target file**: `configs/permissions/gemini-permissions.json`, `docs/permissions-research.md`
- **Source phase**: v3.17.0 Phase 1, sub-task 1.1 (observation only, by instruction)
- **Plan reference**: 1.1 explicitly forbids adding one ("this sub-task rescopes existing entries and deliberately does not expand coverage") and hands the observation to sub-task 5.3
- **Reason it is open**: a Windows Gemini user receives a POSIX-shaped allowlist plus a bare `run_shell_command(dir)`, so their real shell is effectively uncovered. Expanding coverage is a different risk decision from rescoping and belongs with the platform-coverage work.
- **Suggested next step**: `docs/permissions-research.md` now documents the gap. Resolve NI-2 before designing a PowerShell or general `cmd.exe` baseline, because the safe pattern shape depends on whether the matcher splits compound commands.

**Original source identity**: `v3.17.0#DF-1` in `v3.17.0 - agent-autonomy-toggle`; normalized stable ID `DF-1-v3170` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-16`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.17.0`, section `v3.17.0 - agent-autonomy-toggle`, and original ID `DF-1`.

- **Migrated from**: v4.13#AR-16 on 2026-10-13 (reason: user-credential)
- **Migration evidence**: AR-16 NI-1 needs an interactive Claude Code session on the user's account to observe whether `echo x > file` prompts under a `Bash(echo *)` allow rule.

- **Migrated from**: v4.14.0#AR-3 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-32 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-2: Two installer tests fail intermittently in long local runs

**Carry-forward contract (v4.13.11)**:
- **Owner**: installer/test maintainer
- **Severity**: low - environment-only OneDrive contention; both tests pass in isolation and in CI, not a release blocker
- **Blocker**: user-deferred - AR-40 can only close on hosted-CI evidence plus repeated clean full installer runs, since a single green local run cannot disprove a non-deterministic OneDrive flake.
- **Acceptance**: v4.13.1 BG-2 is verified in hosted CI and a full local installer run is clean; if either test fails in CI it is treated as a real defect
- **Proving command**: `python -m pytest tests/installer -q`
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: possibly the real-home leak that v4.13.1 BG-2 fixed for `test_selection_parity.py` (commit `ad768ca9`); unproven, and `test_org_cli.py` is not covered by that fix.
- **Owner and next step**: installer/test maintainer; close after v4.13.1 BG-2 is verified in hosted CI and a full local installer run is clean.
- **Historical transfer note**: v3.18.2#BG-2 on 2026-09-29 (reason: still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.18#BG-2-v3182 (reason: user-deferred); original `v3.18.2#BG-2`, section `v3.18.2 - github-usage-monitor-withdrawal`.

#### Original source: BG-2-v3182 - OPEN, environment-only: two installer tests fail non-deterministically in long local runs on OneDrive - MIGRATED to v4.13 (AR-40)

- **Observed**: 2026-08-22, post-release, on this Windows working tree (an OneDrive-synced folder). Two separate long local runs each failed **one** test, and **a different one each time**: `tests/installer/test_org_cli.py::test_disconnect_requires_confirmation_and_yes_removes_state_and_cache` (1 failed / 3888 passed, full suite, 60 min) and `tests/installer/test_selection_parity.py::test_powershell_filtered_install_matches_bash` (1 failed / 417 passed, `tests/installer` only, 5 min).
- **Both pass in isolation** (5.1s and 7.1s respectively) and **both pass in CI**: `tests (ubuntu-latest)`, `installer-smoke` on ubuntu / macos / **windows**, and `install-smoke` were all green on the v3.18.2 PRs.
- **Assessment: environment, not product.** The failing assertion in the first is `org connect <git-uri>` returning exit 2 instead of 0 - a shell-out to `git` against a bare-repo fixture. This session independently hit `fatal: unable to write new index file` from `git checkout -b` in this same tree, which is the documented OneDrive file-locking hazard. A different test failing on each run is the signature of contention, not of a deterministic defect.
- **Explicitly NOT evidence of a regression in the v3.18.2 withdrawal.** `test_selection_parity` compares the PowerShell and bash installers, which the withdrawal edited on both sides, so it was the first candidate checked. It passes in isolation and `installer-smoke (windows-latest)` passed in CI, which is the job that exercises the retirement guard on the affected platform.
- **Disposition**: not a release blocker and not tracked as product flakiness. Recorded so the next person who sees a lone installer failure on a OneDrive tree does not spend the investigation again. **A local full-suite run on this tree is not a trustworthy signal**; CI on a clean checkout is. If either test ever fails **in CI**, treat it as a real defect and delete this entry.
- **Related process failure**: the first of these was reported to the user as a passing suite, because the run was piped (`pytest ... | tail`) and the pipeline's exit code is `tail`'s, not `pytest`'s. Never read `$?` through a pipe to judge a test run; capture the exit code directly or use `PIPESTATUS`.
- **New data point 2026-08-22 (v3.18.3 Phase 5), which does NOT close this item**: a full `tests/installer` run on this same OneDrive tree was clean (418 passed, 17 skipped, 0 failed), as was `tests/integrations` (661 passed, 1 skipped). A non-deterministic flake cannot be disproved by one green run, so the entry stays open on its stated terms. Recorded because the absence of a failure is still evidence about frequency, and because the next person needs to know a clean local run has happened rather than assuming the tests always fail here.

**Original source identity**: `v3.18.2#BG-2` in `v3.18.2 - github-usage-monitor-withdrawal`; normalized stable ID `BG-2-v3182` distinguishes this obligation from repeated IDs in other patch sections.

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-40`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.18.2`, section `v3.18.2 - github-usage-monitor-withdrawal`, and original ID `BG-2`.

- **Migrated from**: v4.13#AR-40 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-40 can only close on hosted-CI evidence plus repeated clean full installer runs, since a single green local run cannot disprove a non-deterministic OneDrive flake.

- **Migrated from**: v4.14.0#AR-2 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-33 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### AR-1: No live macOS installer smoke has been recorded

**Carry-forward contract (v4.13.11)**:
- **Owner**: installation owner on a macOS host
- **Severity**: low - stated Low in the origin entries (macOS bash path auto-verified in CI; only the live-network one-liner is manual)
- **Blocker**: user-deferred - AR-26 needs the macOS smoke checklist and a live --branch install on a real macOS host; the v4.13.11 host is Windows only and CI covers only the local tarball bootstrap.
- **Acceptance**: The macOS smoke checklist and a live `--branch` install are run on a real macOS host and their results recorded
- **Proving command**: manual: on a macOS host run `curl | bash` and a `--branch` install and record each step's result in the mac-smoke-test checklist
- **Future plan**: v4.14 known-gaps sweep

- **Current state**: every step in the v3.7 `development/mac-smoke-test.md` is still pending; CI covers the tarball bootstrap only.
- **Owner and next step**: installation owner on a macOS host; run `curl | bash` and a `--branch` install and record results. Related to v4.4 HT-2 in the inventory above.
- **Historical transfer note**: v3.0#DF-v30-8 and v3.7, v3.8, v3.9#WN-v37-1 on 2026-09-29 (reason: one obligation recorded four times, still open).

**Transfer review, 2026-10-09 (v4.13.11 T007)**: The blocks below preserve complete historical obligations and their later partial dispositions. Current remaining clauses are assessed independently; historical fixed clauses do not reopen.

- **Migrated from**: v3.0#DF-v30-8 (reason: user-deferred); original `v3.0#DF-v30-8`, section `Open Items`.

#### Original source: DF-v30-8 - MIGRATED to v4.13 (AR-26)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: DF-v30-8 - MIGRATED to v4.13 (AR-26)

**Category**: DF

**Source phase**: Phase 10

**Plan reference**: T046 (cross-OS installer smoke + live --branch)

**Reason**: Re-deferred. The implementation host is Windows-only (no macOS / Linux host available, verified 2026-06-04), so the full macOS 14 installer smoke (sub-steps 1a-1l of `docs/archive/v2/v2.3/installer-smoke-post.txt`) and the Ubuntu installer-probe + `make eval` could not be run, and the live `--branch <pushed-branch>` clone+install (bash + PowerShell) was not exercised end-to-end. Windows is empirically green this version (full pytest 1160 passed / 4 skipped / 0 failed; ShellCheck 0.11.0 clean on installer.sh / install.sh; all validators + scan + version-sync green) and the Linux Python suite is green via CI (`.github/workflows/ci.yml` on ubuntu-latest). Carries DF-v24-10 (subsumes DF-v24-5; carries DF-v23-6).

**Suggested next step**: Before any packaged-binary release, run sub-steps 1a-1l on a macOS 14 host and the installer-probe/eval portion on an Ubuntu host (record in `docs/<version>/installer-smoke.txt`); while on those hosts, run the live `--branch` clone+install into a throwaway target and confirm the cache dir populates, the re-exec carries `NEXUS_HUB_BRANCH_RESOLVED=1` without re-cloning, the install completes from the cache, and the working copy is untouched.

**Severity**: Low (Windows empirically green; Linux green via CI; deferral acceptable for a source release)

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-26`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.0`, section `Open Items`, and original ID `DF-v30-8`.

- **Migrated from**: v3.7#WN-v37-1 (reason: user-deferred); original `v3.7#WN-v37-1`, section `Open Items`.

#### Original source: WN-v37-1 - MIGRATED to v4.13 (AR-26)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: WN-v37-1 - MIGRATED to v4.13 (AR-26)

**Category**: WN

**Source phase**: install-ux-overhaul Phase 5

**Plan reference**: 5.1

**Reason**: The real `curl \| bash` one-liner against live GitHub cannot be exercised in CI (CI drives the bootstrap from a local `git archive` tarball with zero network) and cannot be run on the Windows dev host (WN-v36-1). A manual Mac smoke-test checklist is recorded at `docs/v3/v3.7/development/mac-smoke-test.md` with results marked `pending`. Steps 1-3 (install + `nexus-hub --version` + `nexus-hub upgrade` "up to date") also require the v3.7.0 tag to be live on `main` before they exercise the documented one-liner verbatim.

**Suggested next step**: After the v3.7.0 tag is pushed to `main`, run the checklist on a real Mac and record the results table; the new `macos-latest` CI bootstrap job covers the local-tarball path in the meantime.

**Severity**: Low (macOS bash path is auto-verified in CI; only the live-network one-liner is manual, and the bootstrap fetch logic is identical to the tarball path)

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-26`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.7`, section `Open Items`, and original ID `WN-v37-1`.

- **Migrated from**: v3.8#WN-v37-1 (reason: user-deferred); original `v3.8#WN-v37-1`, section `Open Items`.

#### Original source: WN-v37-1 - MIGRATED to v4.13 (AR-26)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: WN-v37-1 - MIGRATED to v4.13 (AR-26)

**Category**: WN

**Source**: carried from v3.7.0

**Reason**: The live `curl \| bash` one-liner against GitHub cannot be exercised in CI or on the Windows dev host. The v3.7.0 tag is now live on `main`, so the documented one-liner can finally be exercised verbatim on a real Mac.

**Suggested next step**: Run the recorded macOS smoke-test checklist ([docs/archives/v3/v3.7/development/mac-smoke-test.md](../../../archives/v3/v3.7/development/mac-smoke-test.md)) on a real Mac and record the results.

**Severity**: Low (the macOS bash path is auto-verified in CI; only the live-network one-liner is manual).

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-26`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.8`, section `Open Items`, and original ID `WN-v37-1`.

- **Migrated from**: v3.9#WN-v37-1 (reason: user-deferred); original `v3.9#WN-v37-1`, section `Open Items`.

#### Original source: WN-v37-1 - MIGRATED to v4.13 (AR-26)

**v4.13.11 structural audit, 2026-10-09**: This heading preserves the historical table obligation and every original field below. Existing historical dispositions remain as written; an unsupported transfer marker is not a verified migration.

**ID**: WN-v37-1 - MIGRATED to v4.13 (AR-26)

**Category**: WN

**Source**: carried from v3.7.0 / v3.8.0

**Reason**: The live `curl \| bash` one-liner against GitHub cannot be exercised in CI or on the Windows dev host. v3.9.0 made no installer change, so the v3.7.0 smoke-test checklist remains the verification path.

**Suggested next step**: Run the recorded macOS smoke-test checklist ([docs/archives/v3/v3.7/development/mac-smoke-test.md](../../../archives/v3/v3.7/development/mac-smoke-test.md)) on a real Mac if not yet done.

**Severity**: Low (the macOS bash path is auto-verified in CI; only the live-network one-liner is manual; unaffected by v3.9.0).

**Canonical transfer, 2026-10-09 (v4.13.11 T007)**: The complete source title and body are preserved under `v4.13.0#AR-26`. This tracking-origin migration does not claim the remaining work is implemented. The destination retains the source patch `v3.9`, section `Open Items`, and original ID `WN-v37-1`.

- **Migrated from**: v4.13#AR-26 on 2026-10-13 (reason: user-deferred)
- **Migration evidence**: AR-26 needs the macOS smoke checklist and a live --branch install on a real macOS host; the v4.13.11 host is Windows only and CI covers only the local tarball bootstrap.

- **Migrated from**: v4.14.0#AR-1 on 2026-11-04 (reason: user-deferred)
- **Migration evidence**: left open by v4.14.8, the last plan of v4.14

- **Migrated from**: v4.15#AR-34 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)

### Resolved

| ID | Title | Resolved in | Notes |
|---|---|---|---|

#### DF-254: Effort and Fast for the agents built into Cursor and Antigravity IDE

**Source phase**: owner check of v4.16.15 (2026-12-28)

**Reason**: the owner asked whether effort and Fast are really impossible in Cursor and Antigravity IDE. A research round repeated the tests in isolated copies of the owner's versions, Cursor 3.33.23 and Antigravity IDE 1.107.0, with no message to a model.

- **Cursor:** its documented `sessionStart` hook reports a new chat's model, effort and Fast, and setting them through the model command was right 10 of 10, but only while Cursor's Default Model setting is "Last Used". With the factory setting, "Grok Build Default", a new chat switches to Grok 4.7 High while the hook and Cursor's records keep the old model (wrong 8 of 8). No command changes that setting, and keyboard focus can jump back to the chat in its first 0.4 seconds. No new path was found for open chats. Cursor's documentation says the Plus plan fixes effort at medium with Fast off.
- **Antigravity IDE:** a list of valid model ids can be read from a short-lived private backend, but the level Antigravity draws cannot be read back, and two code paths can override a stored default. A started chat keeps its own model. Personal accounts have no Fast setting; "Fast" is a tag on Flash models. The private backend signed in with the person's Google account by itself, so such a probe needs the owner's go-ahead first.
- **Resolved in**: v4.16 retirement (2026-12-28). The owner chose to keep both controls hidden. [Decision record](../../../decisions/implemented/policy/2026-12-28-editor-effort-and-fast-stay-hidden.md).

#### MT-37: A held command in a new Antigravity chat on Manual is not proven

**Source phase**: v4.16.15 editor agent approvals (2026-12-23)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md), "Open Before Release"

**Reason**: Antigravity Manual held a terminal command in an open chat, but in a new chat only the label "Request Review" had been checked.

- **Resolved in**: v4.16.15 (2026-12-27). In an isolated copy of Antigravity IDE, Manual was chosen by a click in the panel and one real message in a new chat asked for a harmless command. Antigravity showed "Waiting for user input.." and still waited 75 seconds later, and the command's file was not created. The remaining cases are MT-38.

#### DF-249: Two settings record files are checked and then read in separate steps

**Source phase**: v4.16.15 integration, CodeQL on pull request #974 (2026-12-27)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: `readPicks` and the status reader in `extensions/nexus-hub-settings/src/liveEffort.ts` checked a file by name and then opened it by name. CodeQL reported the first as `js/file-system-race`, rated high. The security review rated the risk low.

- **Resolved in**: v4.16.15 (2026-12-27), by the owner's choice to fix it before the release. Both files are read through `readRegularFileSync`, which opens the file once and checks that open file. The unused import, two test listeners without an origin check and an empty error handler in a test were fixed with it. No new test covers a pick record that is a link or too large; `safeRead.test.ts` covers both for the shared reader.

#### DF-110: v4.15.8 Codex Fast reader assumption is unverified

**Source phase**: v4.15.8 Phase 2

**Plan reference**: [v4.15.8 plan](../v4.15/plans/v4.15.8-extension-delivery.md)

**Reason**: initialization reads Codex Fast from a top-level `service_tier` of `fast` or `priority`; this was not verified against vendor documentation or a real profile in this run.

**Suggested next step**: verify on a real Codex profile and adjust the reader if the key differs (maintainer step).

- **Migrated from**: v4.15#DF-91 on 2026-12-08 (reason: vendor-feature)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: open-not-performable; carried under the recorded v4.15 migration grant (vendor-feature)
- **Resolved in**: v4.16.7 (2026-12-18). The OpenAI config reference (fetched 2026-12-18) documents `service_tier = "fast"`, sent as `priority`. The reader treats `fast` and `priority` as on, and the catalog row `codex.service_tier` writes only `fast`; see `development/v4.16.7/fast-decisions.md`.

#### DF-175: Codex 26.1201 and later are not qualified for the Nexus Hub tab, Refresh, Restart and live effort

**Source phase**: v4.15.26 Phase 4, 2026-12-09 (moved to v4.15.27 by owner decision "Split: Codex in v4.15.27").

**Plan reference**: [v4.15.26 plan](../v4.15/plans/v4.15.26-approval-loop-click-and-codex-build.md), Phase 4.

**Reason**: Codex 26.1201 removed the desktop bridge whose warning ended `activate`, changed `initializeWebview` to take the panel object, and changed the webview model-settings hook. `vendor_qualify.py` refuses every build from 26.1201.41126 (issue #806), so the settings extension changes no Codex file and turns off the Codex tab, single-tab Refresh, Codex-only Restart and live effort. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: v4.15.27: add the `chatgpt.resetNuxState` end-of-activation anchor (prototype resolves on 26.1204.51411), redesign `patchCodexRecovery` for the one-argument `initializeWebview`, re-find the model-settings hook, qualify 26.1204.51411 and check it live.

- **Resolved in**: v4.15.27 (2026-12-10). Codex 26.1204.51411 and 26.1209.21055 are qualified: `vendor_qualify.py` resolves the nux-reset activation end, the panel-object `initializeWebview`, and rspack webview builds, and proves with TypeScript's checker that every bridge name resolves. Owner check on 26.1209.21055: a reopened conversation loads, the title-bar button opens a tab, and a restart needs no reload.

#### BG-29: The vendor canary cannot open its qualification pull requests

**Source phase**: v4.15.26 Phase 4 investigation, 2026-12-09.

**Plan reference**: [v4.15.26 plan](../v4.15/plans/v4.15.26-approval-loop-click-and-codex-build.md), task T019.

**Reason**: The scheduled `vendor-canary.yml` run fails daily. Its propose job pushed `qualify/claude-2.1.339` and then stopped on "GitHub Actions is not permitted to create or approve pull requests (createPullRequest)", so qualified Claude Code builds never reach a pull request. **Owner**: repository owner (a repository setting this project never changes on its own).

**Owner action taken**: on 2026-12-09 the owner enabled "Allow GitHub Actions to create and approve pull requests"; the repository now reports `can_approve_pull_request_reviews: true`.

- **Resolved in**: v4.15.26 (2026-12-09). After the setting change the vendor canary opened [PR #859](https://github.com/bendourthe/Nexus-Hub/pull/859) ("feat(settings): qualify claude 2.1.340", by `app/github-actions`).

#### DF-164: The turn-end hook blocks every turn while a minor resume waits for the user

**Source phase**: v4.15.13 minor close session, 2026-12-06

**Plan reference**: [v4.15.24 plan](../v4.15/plans/v4.15.24-later-gap-carry.md)

**Reason**: With a pending `record render --minor v4.15 --action resume` round, the `implementation-state` turn-end hook blocked every turn end with `pre-create native context unavailable; render a replacement review page`. The pre-create context check in `scripts/check_plan_completion.py` reads a pending `resume` round as a one-plan resume and requires `render_context.descriptor`, which a minor resume does not carry, so re-rendering never satisfies it and the hook loops until the user replies. **Owner**: Nexus-Hub maintainer.

**Suggested next step**: Treat a pending minor `resume` round as an evidenced wait for the user in the pre-create context resolver, with a test that renders a minor resume and runs the turn-end adapter.

- **Migrated from**: v4.15#DF-133 on 2026-12-08 (reason: user-deferred)
- **Migration evidence**: v4.15.13 reconciliation re-check 2026-12-06/07: not in the reconciliation table; carried under the recorded v4.15 migration grant (user-deferred)
- **Resolved in**: v4.15.26 (2026-12-09). `precreate_minor_round` resolves a pending whole-minor create or resume round, the turn-end hook reports it once as a wait for the owner, and every unverifiable pre-create state refuses the stop once per fingerprint. Test: `tests/validators/test_minor_round_stop_loop.py` (10 turn ends, at most one block).

#### BG-22: A planned follow-on cannot verify once a history rewrite moves its anchor off the target branch

**Source phase**: 2026-12-01 re-check of the Nexus-AI v2.16 minor record after the BG-20 fix (observed downstream).

**Plan reference**: none; found while closing a consumer project's minor record after BG-19.

**Reason**: `scripts/completion_minor.py::legacy_planned_followon` requires its completion anchor to be an ancestor of the target branch. Nexus-AI rewrote `develop`, so the signed merge `b82b9747` is no longer on `origin/develop`; its faithful twin there is `ea60ee52`. BG-17 and BG-18 already accept that twin in `conditional_request` and `minor.close-pr`, but this ancestry test never received the rule, so DF-151 still read `created-during-run`.

**Owner**: catalog maintainer. **Severity**: medium - a consumer's history rewrite strands a planned follow-on of a finished minor; the check guards a signed approval, so the fix reuses an existing rule only. **Status**: resolved.

**Suggested next step**: when the anchor-to-target ancestry test reads `unmet`, accept the anchor's single faithful twin on the target branch, exactly as BG-18 applies it in `minor.close-pr`.

**Acceptance**: the Nexus-AI v2.16 follow-on DF-151 verifies through the twin of `b82b9747`; no twin, or several, still refuses.

**Resolution**: the owner chose to reuse the BG-18 rule. The anchor-to-target pair in `legacy_planned_followon` now accepts `_faithful_twin` on `unmet`; the start-to-anchor pair and every later read still use the signed anchor itself.

**Proving command**: `python -m pytest -q tests/validators/test_legacy_gap_provenance.py -k faithful_twin`

#### BG-21: A branch with no shared history makes the minor gap scope undecidable

**Source phase**: 2026-12-01 re-check of the Nexus-AI v2.16 minor record (observed downstream).

**Plan reference**: none; found while closing a consumer project's minor record after BG-19.

**Reason**: `scripts/completion_minor.py::unmerged_changes` lists each unmerged branch's changes with `git diff <integration>...<tip>` and returns None when any diff fails. After the consumer's history rewrite, 13 local branches (backups, old agent branches and a stale local `main`) share no history with `origin/develop`, so the diff failed with `no merge base`, `excluded_ledgers` returned None, and `gaps.minor` read `cannot-verify` with `scope undecidable`. The function's own rule says a stale unmerged branch excludes nothing, but it diffed before it asked whether a branch is live.

**Owner**: catalog maintainer. **Severity**: medium - abandoned branches left by a history rewrite block every later minor close in that repository. **Status**: resolved.

**Suggested next step**: when the diff fails, ask `git merge-base` whether the branch shares any history; record such a branch as having unknown changes, skip it when no live work owns it, and keep the scope undecidable when it is live.

**Acceptance**: a stale branch with no shared history excludes nothing; the same branch checked out in a worktree still leaves the scope undecidable; any other git failure still returns None.

**Resolution**: `unmerged_changes` maps a branch with no merge base to None (changes unknown), and `excluded_ledgers` skips it unless `live_branches` names it or cannot be read. On the Nexus-AI repository the scan now completes; the scope stays undecidable only because one such branch, `codex/v216-release-completion`, is still checked out in a kept agent worktree, which is the intended fail-closed result.

**Proving command**: `python -m pytest -q tests/validators/test_gap_migration_and_archive.py -k no_shared_history`

#### BG-20: A planned follow-on and the gap check's decline proof cannot verify once the plan is marked superseded

**Source phase**: 2026-12-01 re-check of the Nexus-AI v2.16 minor record after the BG-19 fix (observed downstream).

**Plan reference**: none; found while closing a consumer project's minor record after BG-19.

**Reason**: BG-19 taught `conditional_request` and `completion_anchor` to accept a frozen plan later marked superseded, but two more checks still compared the plan hash exactly. `scripts/completion_minor.py::legacy_planned_followon` returned `unmet` at once when the plan hash differed from the signed `plan_sha256`, so the v2.16 planned follow-on DF-151 (recorded by task T003 and carried to v2.17 as DF-264) read `created-during-run`. `scripts/check_plan_completion.py::evaluate` built the gap check's decline proof with the current plan hash, which `completion_anchor` then refused because it differs from the signed hash.

**Owner**: catalog maintainer. **Severity**: medium - a routine superseded mark strands a finished minor's planned follow-on; the check guards a signed approval, so the fix reuses the BG-19 rule only. **Status**: resolved.

**Suggested next step**: apply `frozen_plan_holds` in both places, and read the plan's tasks from the frozen text committed under the signed hash rather than from the superseded current text.

**Acceptance**: the Nexus-AI v2.16 `gaps.version` item verifies; a plan with any other edit still refuses DF-151.

**Resolution**: the owner chose to extend the BG-19 rule. `legacy_planned_followon` now requires `frozen_plan_holds` and, when the plan was only marked superseded, reads the frozen text found by `approved_plan_text`; `evaluate` gives the decline proof the signed hash when `frozen_plan_holds` passes and the current hash otherwise. With BG-21 and BG-22, every Nexus-AI v2.16.0 item except the task checks now reads `met`.

**Proving command**: `python -m pytest -q tests/validators/test_legacy_gap_provenance.py -k superseded_mark` and `python -m pytest -q tests/validators/test_conditional_decline.py -k native_capture_archive`

#### BG-19: A conditional outcome cannot verify once its plan is marked superseded

**Source phase**: 2026-11-30 re-check of the Nexus-AI v2.16 minor record after the BG-18 fix, run with the `develop` scripts and a raised time budget (observed downstream).

**Plan reference**: none; found while closing a consumer project's minor record after BG-17 and BG-18.

**Reason**: `scripts/check_plan_completion.py::conditional_request` requires `request["plan_sha256"]` and the record's `plan_sha256` to equal `ctx.plan_hash()` exactly. Nexus-AI commit `c63d448a` (2026-11-21) marked the archived v2.16.0 plan superseded by v2.16.1 after it was frozen, so the frozen hash `92b407b1` (the plan text just before that commit) no longer matches the current hash `34565c08`, and the check fails with `conditional outcome differs from the frozen plan` before it reaches the merge-ancestry step. BG-13 already accepts exactly this superseded-only edit for member identity (`superseded_only_change` and `member_identity_verified` in `scripts/completion_minor.py`), but `conditional_request` never received that rule. The same run confirmed the BG-18 fix on the real history: the faithful twin of the signed merge `b82b9747` on Nexus-AI `develop` is `ea60ee52`. Because this step is unchanged since 4.15.14, the BG-18 report's merge-ancestry failure was most likely observed under different conditions.

**Owner**: catalog maintainer. **Severity**: medium - a routine superseded mark on a frozen plan strands a finished minor; the check guards a signed approval, so any fix must stay narrow. **Status**: resolved.

**Suggested next step**: in `conditional_request`, accept a current plan whose approved text, found by its frozen hash in the plan's git history, differs from it only by the BG-13 superseded-only change (with the archive path mapping that `plan_hash_matches` already applies); keep every other edit refused. Needs owner approval because it changes a signed-authority check.

**Acceptance**: the Nexus-AI v2.16 record verifies its conditional outcome on the archived, superseded plan; a plan with any other edit, a superseded mark not in the header, or an unknown frozen hash is still refused.

**Resolution**: the owner chose the BG-13 rule. A new `frozen_plan_holds` in `scripts/check_plan_completion.py` accepts the plan when its hash is the frozen hash, or when the text committed at the plan's current path under that frozen hash differs from the current text only by `superseded_only_change`. `conditional_request` now requires the request and record hashes to agree and `frozen_plan_holds` to accept them, and `completion_anchor` in `scripts/completion_minor.py` uses the same rule instead of its exact hash comparison. Any other edit, a frozen hash with no committed text, or a record hash that differs from the request is still refused. Known limit: like BG-13, the approved text is searched only in the history of the plan's current path, so the archive path mapping from `plan_hash_matches` is not applied; a plan whose archive move changed its hash and that was then marked superseded is not covered. Tests: `test_superseded_plan_keeps_its_conditional_outcome`, the three `test_superseded_plan_with_any_other_difference_is_refused` cases, and a superseded and then edited archived plan at the end of `test_native_capture_archive_and_recheck`, all in `tests/validators/test_conditional_decline.py`.

**Proving command**: `python -m pytest -q tests/validators/test_conditional_decline.py -k "superseded or native_capture_archive"`

#### BG-18: The faithful-twin rule rejects a rewritten merge whose message gained a trailing newline

**Source phase**: 2026-11-29 attempt to close the Nexus-AI v2.16 minor record on Nexus-Hub 4.15.14 (observed downstream).

**Plan reference**: none; found while closing a consumer project's minor record after the BG-17 fix.

**Reason**: `scripts/check_plan_completion.py::_commit_identity`, added for BG-17, compares the commit message byte for byte. The consumer's history rewrite kept the tree, author, committer and parent trees of the signed merge `b82b9747` (PR #138), but its rewritten copy `ea60ee52` has one extra trailing newline (182 characters against 181). `_faithful_twin` returns None, so `conditional_request` fails with `conditional outcome merge ancestry cannot be verified`. A related observation with the same root cause: the `minor.close-pr` predicate has no twin rule, so a closing-PR merge lost in a rewrite fails with `merge is not on the target branch after the last release`.

**Owner**: catalog maintainer. **Severity**: medium - a whitespace-only difference from a consumer's history rewrite still strands a finished minor. **Status**: resolved.

**Suggested next step**: compare messages after stripping trailing newlines only, because git normalizes trailing whitespace in commit messages; consider applying the same faithful-twin rule to `minor.close-pr`.

**Acceptance**: a rewritten twin that differs only by trailing newlines is accepted; any other message change is still refused.

**Resolution**: `_commit_identity` compares the message with its trailing newlines stripped (`\n` only), so a twin that gained or lost trailing newlines matches and any other message change, including a trailing space, is still refused. `close_pr_status` in `scripts/completion_minor.py` now applies the same faithful-twin rule: when the closing merge is not an ancestor of the target branch, its single faithful twin on that branch counts as landed; the start-head, last-release and carried-content checks still read the original merge. Tests: the trailing-newline accept and refuse cases in `tests/validators/test_conditional_decline.py`, and the two rewritten close-merge cases in `tests/validators/test_completion_minor_verdict.py`.

**Proving command**: `python -m pytest -q tests/validators/test_conditional_decline.py tests/validators/test_completion_minor_verdict.py -k "twin or rewritten"`
#### BG-17: A conditional outcome cannot verify after the consumer rewrites its integration history

**Source phase**: 2026-11-28 attempt to close the Nexus-AI v2.16 minor record (observed downstream, not fixed).

**Plan reference**: none; found while closing a consumer project's minor record after BG-15 and BG-16.

**Reason**: `scripts/check_plan_completion.py::conditional_request` requires the signed `merge` commit to be an ancestor of the remote target tip. Nexus-AI rewrote `develop` after the v2.16.0 merge (same trees and dates, new hashes), so the PR #140 merge `42a4406d` is now `79d06f3e` and is no longer on `develop`. The check fails with `conditional outcome merge ancestry cannot be verified`, and the record reads `INCOMPLETE` although the merged content is unchanged.

**Owner**: catalog maintainer. **Severity**: medium - a consumer's history rewrite permanently strands a finished minor. **Status**: resolved.

**Suggested next step**: the owner-approved design. When the signed merge is not an ancestor of the target tip, `conditional_request` accepts its faithful twin: exactly one commit reachable from the tip with the same tree, author and committer (names, emails and dates), full message and ordered parent trees. Zero or several matches still fail, and the twin becomes the baseline for later approved merges.

**Known limit**: the protected-input and evidence checks still read the signed start, head and merge objects, so a clone that never fetched the pre-rewrite commits still fails. GitHub keeps them reachable under the pull-request refs.

**Acceptance**: the Nexus-AI v2.16 record verifies its conditional outcome on rewritten `develop`; a twin with an edited message or swapped parents, a twin off the target branch, and two matching twins are all refused.

**Proving command**: `python -m pytest -q tests/validators/test_conditional_decline.py -k "twin or rewritten"`

#### BG-16: A completed minor record cannot be written once its controller worktree is removed

**Source phase**: 2026-11-28 attempt to answer the Nexus-AI v2.16 minor record's blocker with v4.15.12 (observed downstream, not fixed).

**Plan reference**: none; found while closing a consumer project's minor record after BG-15.

**Reason**: BG-14 lets a completed minor record verify from any checkout that shares its git directory once its controller worktree is removed, but only on the read path. The record-write lock, `scripts/check_plan_completion.py::minor_lease`, still calls `require_controller` with no exception, so every write to such a record is refused with `BLOCKED: controller-mismatch`. With BG-15 the Nexus-AI v2.16 blocker can be rendered from another session, but `record answer` stops at this lock, because cleanup removed the `Nexus-AI-controller` worktree after the release.

**Owner**: catalog maintainer. **Severity**: medium - a finished minor whose controller was cleaned up stays blocked, and no command can close the blocker. **Status**: resolved.

**Suggested next step**: apply the BG-14 retired-controller rule in `minor_lease` for a completed record, keeping the command's own signature check as the authority.

**Acceptance**: from the main checkout, a completed record's blocker can be answered after its controller worktree is removed; a live record still refuses writes, and a `completed` stamp added without the key is still refused with no write.

**Proving command**: `python -m pytest -q tests/validators/test_controller_handoff.py -k controller_worktree_is_removed`

**Resolution**: `minor_lease` accepts `controller-mismatch` when `_retired_controller_ok` holds (the record is completed, shares the git directory, and its controller path no longer exists). The lock is only a first gate: `completed` is a signed minor field, so each command's `_verified` still refuses a forged stamp. Tests in `tests/validators/test_controller_handoff.py`: `test_completed_record_blocker_is_answerable_after_its_controller_worktree_is_removed` (failed with `BLOCKED: controller-mismatch` before the change), `test_live_record_write_lock_still_refuses_after_its_controller_worktree_is_removed` and `test_forged_completion_stamp_does_not_release_a_removed_controller`.

#### BG-15: A blocker on a completed minor record cannot be closed once its owning session is gone

**Source phase**: 2026-11-27 attempt to close the Nexus-AI v2.16 minor record (observed downstream, not fixed).

**Plan reference**: none; found while closing a consumer project's minor record.

**Reason**: `record block` deliberately accepts a completed minor record, and the turn-end gate used that to add a `no-progress` blocker to the Nexus-AI v2.16 record 36 minutes after its signed completion. Every way to close a blocker (`record answer`, `record resolve`) requires the record's owning session, and the only way to change the owner, `record resume`, refuses a completed record (`minor run record already complete ignored`). Once the owning session is gone, `check-minor` reads `BLOCKED: no-progress` and no command can change it.

**Owner**: catalog maintainer. **Severity**: medium - a finished minor is stuck behind a blocker nobody can answer, and the only way out is a hand edit of the record. **Status**: resolved.

**Suggested next step**: let a completed minor record's blocker be answered from any session, keeping the genuine capture in the answering session.

**Acceptance**: a session that does not own a completed minor record can render and answer its blocker with its own captured paste, without changing the owner, completion or approvals; a live record still refuses.

**Proving command**: `python -m pytest -q tests/validators/test_completion_minor_record.py -k answer`

**Resolution**: `_record_for_action` in `scripts/completion_minor.py` returns another session's record for an answer when that record is completed, and `cmd_record_answer` drops the owner-session requirement for a completed record. The round stays bound to the session it was rendered for, and the paste must be captured there; the owner, `completed`, approvals and signature are unchanged. Tests: `test_minor_answer_from_another_session_clears_a_completed_record_blocker` and `test_minor_answer_for_a_completed_record_still_needs_the_answering_sessions_own_paste`; the existing `test_minor_answer_refuses_an_exact_paste_from_another_session` keeps a live record refusing. Checked on a copy of the Nexus-AI v2.16 record: a non-owner session rendered and answered blocker 8. That record still reads `INCOMPLETE` afterwards for a separate reason: Nexus-AI `develop` was rewritten after the v2.16.0 merge (same trees and dates, new hashes), so the v2.16.0 conditional outcome's merge commit is no longer on `develop`, and the checker correctly refuses that ancestry.

#### BG-14: A minor record's controller failure is reported as `record-tampered`

**Source phase**: 2026-11-22 investigation of the Nexus-AI v2.16 minor record (observed downstream, not fixed).

**Plan reference**: none; found while investigating a consumer project's `check-minor` verdict.

**Reason**: `scripts/completion_minor.py::_verified` returns False when `require_controller` raises `controller-mismatch`, and `load_minor` turns every False into `BLOCKED: record-tampered`. Run from the main checkout, the Nexus-AI v2.16 record reads as tampered although its HMAC verifies, because its `implementation_controller.repo_root` names the separate `Nexus-AI-controller` worktree. The real cause is therefore hidden, and once that controller worktree is removed (which cleanup is meant to do) the record cannot verify from any checkout. This is the minor-record counterpart of BG-11.

**Owner**: catalog maintainer. **Severity**: medium - the verdict names the wrong cause, and cleanup makes a finished minor unverifiable. **Status**: resolved.

**Suggested next step**: report the controller refusal by its own name (`controller-mismatch` naming the expected worktree), and resolve a completed minor record from the main checkout when the recorded controller worktree no longer exists, as `record rekey` does for plan records.

**Acceptance**: `check-minor` from the main checkout names the controller problem instead of `record-tampered`, and a completed minor whose controller worktree was removed still verifies.

**Proving command**: manual: run `check_plan_completion.py check-minor v2.16` from the Nexus-AI main checkout and read the verdict

**Resolution**: `load_minor` reports `BLOCKED: controller-mismatch (<controller worktree>)` when the signature verifies but the checkout is not the controller, and `_verified` accepts a completed record whose controller worktree no longer exists from any checkout that shares the recorded git directory; a record that is not completed still refuses. Tests: the three BG-14 cases in `tests/validators/test_controller_handoff.py`, on a record created in the main checkout and handed to a controller worktree. Checked against the Nexus-AI v2.16 record: `check-minor v2.16` from the main checkout now names `Nexus-AI-controller`. The removed-worktree case is covered by the tests only, because the controller path is signed.

#### BG-13: A frozen minor member cannot be marked superseded without reading as tampered

**Source phase**: 2026-11-22 investigation of the Nexus-AI v2.16 minor record (observed downstream, not fixed).

**Plan reference**: none; found while investigating a consumer project's `check-minor` verdict.

**Reason**: `scripts/completion_minor.py::member_identity_ok` accepts a member plan only when its text hashes to the frozen `plan_sha256` or to the signed `archived` copy. Nexus-AI v2.16.0 was never tagged and its work shipped in v2.16.1, so after the minor archive the plan was marked `**Status**: superseded` with a `**Superseded by**` line (Nexus-AI commit `11608045`). The frozen hash matches the archived plan at Nexus-AI `1d31132a`; that two-line edit is the only later change, and it makes `_verified` fail, so `check-minor v2.16` reads `BLOCKED: record-tampered`. There is no signed way to record that a member was superseded.

**Owner**: catalog maintainer. **Severity**: medium - a legitimate status update to a closed member blocks the minor verdict permanently. **Status**: resolved.

**Suggested next step**: add a signed member disposition (for example `superseded_by` with the post-edit hash, written by a `record` action), or exclude the plan header's `Status` and `Superseded by` lines from the member hash; keep every other edit `record-tampered`.

**Acceptance**: a minor whose member plan is marked superseded through the supported path verifies; any other edit to that plan still reads as `record-tampered`.

**Proving command**: manual: run `check_plan_completion.py check-minor v2.16` from the Nexus-AI controller worktree after moving it to current `develop`

**Resolution**: `member_identity_verified` in `scripts/completion_minor.py` accepts a member plan whose approved text, found by its frozen hash in the git history of the plan's current path (`approved_plan_text`, shared with the BG-11 lookup), differs from it only in that the header `**Status**:` line became `**Status**: superseded` and at most one `**Superseded by**:` line was inserted directly after it (`superseded_only_change`). It is used where a record is verified (`_verified`) and where a merged member's verdict is read; write paths stay strict. Tests: `test_superseded_only_change` (8 cases), `test_superseded_only_change_ignores_status_lines_after_the_header`, `test_superseded_member_plan_keeps_its_record_verified`. Checked against the Nexus-AI v2.16.0 member: it verifies, and an extra edit or an unknown hash is refused.

#### BG-12: The 20-second plan-check budget runs out before a large minor's migration proof finishes

**Source phase**: 2026-11-22 Nexus-AI v2.16 re-check after the BG-10 and BG-11 fixes (observed downstream, not fixed).

**Plan reference**: none; found while re-checking a consumer project's archived minor.

**Reason**: `scripts/check_plan_completion.py` gives every plan check a fixed `BUDGET_SECONDS = 20.0` with no override. On the archived Nexus-AI v2.16.2 plan the `gaps.carried` proof over 248 migrated items alone takes 20.7 seconds, so the check reports `INCOMPLETE: gaps.carried archive.minor`, both as `cannot-verify`. Run with a 900-second budget, `gaps.carried` is met in 20.7 seconds and `archive.minor` in 0.4 seconds, with no failing git call. The verdict is honest (unproven, not failed) but can never become `PLAN COMPLETE` for a minor of this size.

**Owner**: catalog maintainer. **Severity**: medium - a correct, fully closed minor cannot reach its completion verdict. **Status**: resolved.

**Suggested next step**: make the migration proof cheaper (for example, read each ledger at `start_head` once instead of once per item), or scale the budget with the number of migrated items; keep `cannot-verify` when the budget is still exceeded.

**Acceptance**: `check <plan>` on a plan whose minor migrated about 250 items reports `gaps.carried` and `archive.minor` met within the budget.

**Proving command**: manual: run `check_plan_completion.py check <archived v2.16.2 plan>` from the Nexus-AI main checkout and read the two conditions

**Resolution**: `plan_migration_met` takes an optional `proof_cache`, and every caller (`gaps_carried_status`, `reconciled_v414_carry`, `_plan_migration_met` and `minor_close.register_refusals`) passes the run's existing `migration_proof_lines`, so each ledger body is parsed once per check instead of once per item. The budget is unchanged. Test: `test_plan_migration_met_shares_one_proof_cache`. Checked against the Nexus-AI v2.16 ledger: the 248-item proof falls from 30.1 s to 3.8 s under the profiler with 248 of 248 met, and `check` on the archived v2.16.2 plan (against a copy of its record) reports `PLAN COMPLETE` in 17.3 s.

#### BG-11: A run record cannot be found after its worktree is removed

**Source phase**: 2026-11-21 Nexus-AI v2.16 minor close (observed downstream, not fixed).

**Plan reference**: none; found while closing a consumer project's minor.

**Reason**: `scripts/check_plan_completion.py` locates the run record from the repository top level of the starting directory. Once the plan's worktree is removed (which the cleanup step requires), the record is no longer found, so `approval.remote` and `archive.minor` cannot be verified, and the checker has no option to name a record directly.

**Further finding, 2026-11-21**: the record key is a hash of the repository root, the repository and the plan path, and the archive changes two of them (the worktree root and `docs/releases/` to `docs/archives/`). Neither `repo_root` nor `plan` is in the signed payload, so a re-key needs no new signature. The archive's link repair also rewrites relative links inside the plan, so the frozen, signed `plan_sha256` no longer matches: on the Nexus-AI v2.16.2 plan the pre-archive text matches and the archived text (18 bytes longer) does not. Re-keying alone would therefore turn `approval.remote cannot-verify` into `record-tampered`. A fix must also define when an archived plan counts as unchanged, for example by reversing the archive's own link rewrite before hashing.

**Owner**: catalog maintainer. **Severity**: medium - completing cleanup prevents the completion verdict it is meant to enable. **Status**: resolved.

**Suggested next step**: resolve the record through the main worktree or the plan path when the recorded worktree is gone, or add a signed re-key action; keep `record-tampered` detection intact.

**Acceptance**: after `cleanup_merged.py --apply` removes the plan worktree, `check <plan>` from the main checkout finds the same record.

**Proving command**: manual: remove a finished plan's worktree, then run `check_plan_completion.py check <plan>` from the main checkout

**Resolution**: `plan_hash_matches` accepts an archived plan whose approved text, found by the frozen hash in the history of its former active-tree path, differs only in relative links and tree mentions that resolve to the same targets; any other edit still reads as `record-tampered`. `check_plan_completion.py record rekey <archived plan> --session <id> [--apply]` moves the record to the plan's current key, changing only the unsigned `repo_root` and `plan`. Tests: the four `test_rekey_*` cases in `tests/validators/test_check_plan_completion.py`. Checked against the Nexus-AI v2.16.2 record: the archived plan matches its frozen hash, an edited copy does not, and the dry run names the record.

#### BG-10: Per-plan migration check rejects the minor-scoped label the minor-close tool writes

**Source phase**: 2026-11-21 Nexus-AI v2.16 minor close (observed downstream, not fixed).

**Plan reference**: none; found while closing a consumer project's minor.

**Reason**: `scripts/minor_close.py` writes `**Migrated from**: <minor>#<id>` (for example `v2.16#DF-1`), but `scripts/completion_minor.py::plan_migration_met` builds the label from the patch section (`v2.16.0#DF-1`). Every item migrated by a minor close therefore reads `migration-target-missing`, and `gaps.carried` can never pass for that minor's plans. Nexus-AI v2.16 shows 248 such items.

**Owner**: catalog maintainer. **Severity**: medium - a correct minor close cannot reach `PLAN COMPLETE`. **Status**: resolved.

**Suggested next step**: accept both the patch-scoped and the minor-scoped label when the minor-scoped one names the item's minor and the item id is unique in that minor; add a test that runs a minor close and then the plan check.

**Acceptance**: a plan whose gaps were migrated by `minor_close.py` reports `gaps.carried` met.

**Proving command**: `python -B -m pytest tests/validators/test_gap_migration_and_archive.py -q`

**Resolution**: `plan_migration_met` in `scripts/completion_minor.py` falls back to the minor form when the patch form is missing and exactly one migrated item in the source ledger carries the id; two migrated items with one id still need the patch form. Test: `test_plan_check_accepts_minor_close_label_only_for_one_migrated_id`. Checked against the Nexus-AI v2.16 ledger: 248 of 248 migrated items met, `gaps.carried met`.

#### DF-209: Whether the real Codex client replays its own old effort or tier on `turn/start` is unproven

**Source phase**: v4.16.9 Phase 1

**Plan reference**: [v4.16.9 plan](plans/v4.16.9-control-hub-live-fixes-after-owner-test.md), sub-task 1.1

**Reason**: the owner's v4.16.8 test showed Codex approval mode and Fast doing nothing. The cause found was relays still running v4.16.7 code, fixed by the relay generation field. A worker run with the real Codex 0.179 app-server and a client that follows the relay's changes showed the new values reaching the next model request. Whether the real VS Code Codex client replays its own older effort or service tier on `turn/start` was not observed, because no real Codex turn has run on the owner's machine since the upgrade.

**Owner**: maintainer, with a recorded spend decision for any billed prompt (MT-36). **Suggested next step**: after installing 0.10.1 and reloading every window twice, change effort and Fast in the panel, send one Codex message, and record the request fields with `hub-probe.js`; if the client replays its own values, overlay them in the relay like the approval fields. **Status**: resolved.

**Resolved in v4.16.10 (2026-12-20)**: the real-client gate (`npm run test:real-clients`) ran the real Codex extension in a portable VS Code against a local fake model server. The vendor client sends `serviceTier: null` on every `thread/start`, `thread/resume` and `turn/start`, so Fast never applied. The relay now overlays `serviceTier` on those requests under the existing grant rule; after Fast on, an open chat and a new chat send `serviceTier: "priority"` and the model request carries `service_tier: "priority"`. The first Codex request follows the panel effort and later panel changes reach the same chat. Evidence: `development/v4.16.10-last-phase-evidence.md`.

### Open Items (continued)

Entries added after the resolved list above. They are open unless they say otherwise.

#### DF-53: Historical ledgers incompatible with fail-closed parsing

**Carried from**: v4.15 ledger, section v4.15.4 (id preserved, text unchanged).

**Source phase**: v4.15.4 plan, consumer handoff 1

**Plan reference**: [v4.15.4 plan](../v4.15/plans/v4.15.4-checker-evidence-and-diagnostics.md), Scope and Dispositions; [last-phase evidence](../v4.15/development/v4.15.4-last-phase-evidence.md)

**Reason**: changing how older ledgers are parsed is a policy change. This plan allowed no cutoff date and no exemption for finalized ledgers.

**Suggested next step**: design a structured historical-ledger contract before changing the parsing.

#### DF-54: Test failures recorded in prose

**Carried from**: v4.15 ledger, section v4.15.4 (id preserved, text unchanged).

**Source phase**: v4.15.4 plan, consumer handoff 2

**Plan reference**: [v4.15.4 plan](../v4.15/plans/v4.15.4-checker-evidence-and-diagnostics.md), Scope and Dispositions

**Reason**: accepting a prose record of known failures changes evidence policy. The `tests.evidence` predicate stays unchanged in this plan.

**Suggested next step**: design a structured baseline and CI evidence record.

#### DF-55: Run record recreation and renumbering

**Carried from**: v4.15 ledger, section v4.15.4 (id preserved, text unchanged).

**Source phase**: v4.15.4 plan, consumer handoff 4

**Plan reference**: [v4.15.4 plan](../v4.15/plans/v4.15.4-checker-evidence-and-diagnostics.md), Scope and Dispositions

**Reason**: the plan allowed no `start_head` inheritance and no re-signing of an existing record.

**Suggested next step**: write a separate design for migrating approval identity to a recreated record.

#### DF-56: Recently active and detached worktree cleanup

**Carried from**: v4.15 ledger, section v4.15.4 (id preserved, text unchanged).

**Source phase**: v4.15.4 plan, consumer handoff 5

**Plan reference**: [v4.15.4 plan](../v4.15/plans/v4.15.4-checker-evidence-and-diagnostics.md), Scope and Dispositions

**Reason**: the cleanup idle thresholds and the protection for detached worktrees were kept as they are.

**Suggested next step**: decide whether any idle threshold should be configurable.

#### DF-57: Missing prompt capture

**Carried from**: v4.15 ledger, section v4.15.4 (id preserved, text unchanged).

**Source phase**: v4.15.4 plan, consumer handoff 7

**Plan reference**: [v4.15.4 plan](../v4.15/plans/v4.15.4-checker-evidence-and-diagnostics.md), Scope and Dispositions

**Reason**: not confirmed. The cited prompt line began with `Continue`, not with a slash command.

**Suggested next step**: reproduce with a real capture before any redesign.

#### DF-58: Record mutation from a sibling-worktree controller

**Carried from**: v4.15 ledger, section v4.15.4 (id preserved, text unchanged).

**Source phase**: v4.15.4 plan, consumer handoff 9

**Plan reference**: [v4.15.4 plan](../v4.15/plans/v4.15.4-checker-evidence-and-diagnostics.md), Scope and Dispositions

**Reason**: only the diagnostic shipped in this plan.

**Suggested next step**: design rekeying of the record by the common git directory, if wanted.

#### WN-41: Repository description says 21 commands, README says 22

**Carried from**: v4.15 ledger, section v4.15.4 (id preserved, text unchanged).

**Source phase**: v4.15.4 Phase 5, git-tree hygiene

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.4-last-phase-evidence.md), Git-tree hygiene

**Reason**: `check_release_preconditions.py --repo-settings` reports the mismatch. The GitHub repository description is a repository setting outside the files this plan can change.

**Suggested next step**: update the description to 22 commands with `gh repo edit --description` at the next release, under the maintainer's approval.

#### DF-59: Unused-tool report

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 plan grill (T005)

**Plan reference**: [v4.15.5 plan](../v4.15/plans/v4.15.5-adoption-token-economizer-and-agent-scripts.md), comparison item B

**Reason**: Claude Code's MCP documentation (https://code.claude.com/docs/en/mcp, "Scale with MCP tool search") states that tool search is on by default and that "Only tool names and server instructions load at session start", so an unused-tool report saves little on current Claude Code.

**Suggested next step**: revisit in v4.16.4 after v4.16.3's context attribution, for setups without tool search (`ENABLE_TOOL_SEARCH=false`, Microsoft Foundry on Azure, models earlier than Opus 4 and Sonnet 4). Scope it at server level.

#### DF-60: No live Claude Code payload capture

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 Phase 2 (T007)

**Plan reference**: [implementation decisions](../v4.15/development/v4.15.5-implementation-decisions.md), T007

**Reason**: a live `claude -p` capture is a paid call and the lane's spend cap was USD 0. The maintainer accepted the documented payload format on 2026-11-18.

**Suggested next step**: capture redacted payloads once, when a run already holds spend authority, and compare them with the documented fields.

#### DF-61: Default-on measurement of the stuck-turn notice

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 Phase 2 (T018)

**Plan reference**: [implementation decisions](../v4.15/development/v4.15.5-implementation-decisions.md), T018

**Reason**: deciding a default needs consent to read at least 30 real sessions across 3 projects and a maintainer spot-check of 5 labels. The maintainer chose to ship opt-in on 2026-11-18.

**Suggested next step**: with consent, run `python catalog/hooks/_turn_ledger.py replay-transcripts <dir>` over real sessions and decide the default in a later minor.

#### DF-63: Ledger retention below the size cap and fact-store bounds

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 Tier 3 deep pass (adversarial review, 2026-11-18)

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.5-last-phase-evidence.md), Tier 3 deep pass

**Reason**: the 30-day filter runs only when the ledger exceeds 256 KiB, a long single session never rotates, and `env-facts.json` has no entry cap or expiry.

**Suggested next step**: prune by age at session-start rotation regardless of size, and cap fact entries by `last_seen`.

#### WN-42: Windows PowerShell 5.1 wrapper latency above budget

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 Phase 2 (T013)

**Plan reference**: [implementation decisions](../v4.15/development/v4.15.5-implementation-decisions.md), T013

**Reason**: on a loaded host the `ps1` wrapper p95 was 856 ms to 1082 ms against a 500 ms budget, mostly PowerShell's own start-up. Accepted while the notice is opt-in (maintainer decision, 2026-11-18).

**Suggested next step**: re-measure on a quiet host; if it still misses, prefer the `.sh` wrapper where Git Bash exists.

#### WN-43: Kimi hook matcher does not match Kimi tool names

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 Phase 2 (predates this plan)

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.5-last-phase-evidence.md)

**Reason**: the derived Kimi matcher is `^(Bash|Edit|Write)$`, while Kimi's tools are named `Shell`, `WriteFile` and `StrReplaceFile`, so no Kimi tool hook fires.

**Suggested next step**: map Kimi tool names in the Kimi settings derivation and add a test.

#### WN-49: Stuck-turn failure signal misses Windows Qwen installs and Copilot

**Carried from**: v4.15 ledger, section v4.15.5 (recorded at release; the remainder of WN-44).

**Source phase**: v4.15.5 T015 (derivation fix, pull request #705)

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.5-last-phase-evidence.md)

**Reason**: Qwen now receives `PostToolUseFailure` on a POSIX install, but the settings.json derivation registers only the installing host's shell flavor, and the catalog failure matcher is `Bash` alone, so a Windows Qwen install drops it. The Copilot derivation still drops `postToolUseFailure`.

**Suggested next step**: register the failure entry on `Bash|PowerShell` in `catalog/hooks/settings.json` (checking Claude Code's PowerShell tool payload first), and map Copilot's `postToolUseFailure` in `scripts/lib/integrations/copilot.py` once its payload is verified.

#### WN-45: Lifespan audit flags every v4.15 member edit after the v4.15.0 tag

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 Phase 4

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.5-last-phase-evidence.md), Architecture refactor

**Reason**: `audit-docs.py lifespan-contradictions` reports 48 findings, 5 of them on this plan's files, because it compares member edits with the first tag of the minor.

**Suggested next step**: compare against each member's own release tag instead of the minor's first tag.

#### WN-46: Ledger appends are not atomic across processes on Windows

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 Tier 3 deep pass

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.5-last-phase-evidence.md), Tier 3 deep pass

**Reason**: the C runtime implements append as seek-then-write, so parallel tool calls can overwrite a ledger line, and a parallel call can name the wrong command in a notice. Both stay within the documented worst case of a missed or duplicate notice.

**Suggested next step**: document the limitation in the helper, or append through a Windows handle opened with append-only access; echo a command only when it matches the signal key.

#### WN-47: State directory trust and key creation

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 Tier 3 deep pass

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.5-last-phase-evidence.md), Tier 3 deep pass

**Reason**: the helper does not check the owner or mode of `~/.nexus-hub/state/`, opens files by name after a symlink check, and an interrupted key creation leaves an empty `ledger.key` that silently disables the feature. Exploiting the first two needs another local principal with write access to the state directory.

**Suggested next step**: on POSIX open with `O_NOFOLLOW` and refuse group- or world-writable or foreign-owned directories; write the key through a temporary file and rename.

#### WN-48: Bash wrapper stdin handling

**Carried from**: v4.15 ledger, section v4.15.5 (id preserved, text unchanged).

**Source phase**: v4.15.5 Tier 3 deep pass

**Plan reference**: [last-phase evidence](../v4.15/development/v4.15.5-last-phase-evidence.md), Tier 3 deep pass

**Reason**: `stuck-turn-notice.sh` reads stdin one byte at a time (about 2 s for a 900 KB payload on Git Bash), and payloads over 1 MiB are dropped silently, so large writes never count toward edit churn.

**Suggested next step**: pipe stdin straight to the first available interpreter and buffer only when a fallback is needed.

#### DF-182: Approval replies in languages other than English and French stay undecided

**Source phase**: v4.15.30 Phase 1 (recorded here because the v4.16 run reconciles the next gaps)

**Plan reference**: [v4.15.30 plan](../v4.15/plans/v4.15.30-approval-by-meaning.md), Scope Cut-Lines, Deferrable

**Reason**: `approval_binding.classify_reply` judges approval phrases in English and French only. A plain yes in another language ("si", "ja, mach weiter") reads as undecided, so the round stays open and the user has to answer again in English or French.

**Suggested next step**: add the approval and decline cores of the languages the owner uses, with corpus cases in `tests/fixtures/approval_replies.json`.

#### DF-183: No model judge for approval replies the classifier leaves undecided

**Source phase**: v4.15.30 Phase 1 (recorded here because the v4.16 run reconciles the next gaps)

**Plan reference**: [v4.15.30 plan](../v4.15/plans/v4.15.30-approval-by-meaning.md), Scope Cut-Lines, Deferrable

**Reason**: an approving reply phrased outside the deterministic grammar (an idiom, a long courteous sentence) keeps the round open. A host-model judge was rejected for v4.15.30 because the capture hook cannot rely on a network call or a host model feature on every platform, and a model verdict cannot be pinned by a test.

**Suggested next step**: on hosts with a verified prompt-hook model feature, ask it only about undecided replies, never let it override a refusal, and log every verdict for review.

#### QG-27: Completion checks report cannot-verify when the machine is loaded

**Source phase**: v4.15.30 Phase 4 full gate (the cause predates v4.15.30; no file it touches changed)

**Plan reference**: [v4.15.30 plan](../v4.15/plans/v4.15.30-approval-by-meaning.md), T025

**Reason**: `scripts/repo_host.py` gives each host call a 10-second budget (`DEFAULT_TIMEOUT_SECONDS`). Under parallel test load, the e2e harness's stand-in `gh` (a Python script) can take longer to start, and the checker then reports `release.tag`, `release.github`, `release.main`, `cleanup.*`, `gaps.carried` and `archive.*` as `cannot-verify`. Measured on 2026-12-15: `tests/e2e/implement_full/test_harness.py` passed 2 of 2 runs on an idle machine and failed 1 of 3 beside a running shard; the direct harness passed 8 of 8 idle runs on both the branch and `origin/develop`, and failed 1 of 3 under load with `runner_exit 0` and a final check of `INCOMPLETE ... cannot-verify`. `test_untracked_record_inside_a_home_git_tree_is_accepted` fails the same way under load and passes alone.

**Suggested next step**: let the harness and these tests raise the host-call budget through an environment variable read by `repo_host.py`, or have the stand-in `gh` start without a new interpreter, then rerun the governance shards under the full gate.

#### DF-184: Pinned rules not yet observed across a live /compact

**Source phase**: v4.16.0 Phase 2

**Plan reference**: [v4.16.0 plan](plans/v4.16.0-adoption-pinned-rules-and-prune-compaction.md), 2.4 (T010)

**Reason**: a non-interactive worker cannot run a live Claude Code session, so the pin-then-/compact restore and Claude Code passing a prompt that starts with # to UserPromptSubmit unchanged are tested only through the hook harness.

**Suggested next step**: follow docs/releases/v4/v4.16/development/v4.16.0-phase-2-live-check.md once for manual and once for automatic compaction.

#### DF-185: Behavioral effect of the v4.16.0 compression prose is unmeasured

**Source phase**: v4.16.0 Phase 3

**Plan reference**: [v4.16.0 plan](plans/v4.16.0-adoption-pinned-rules-and-prune-compaction.md), Non-Goals

**Reason**: measuring the pin guidance, Approach D and the omission ledger needs a paid evaluation, which is out of scope.

**Suggested next step**: measure only if a later plan funds an evaluation.

#### DF-186: Function-type compaction hook deferred

**Source phase**: v4.16.0 Phase 1

**Plan reference**: [v4.16.0 plan](plans/v4.16.0-adoption-pinned-rules-and-prune-compaction.md), T005

**Reason**: the official Claude Code hooks reference lists no function hook type.

**Suggested next step**: recheck through platform-contract-verification at each release.

#### DF-187: v4.16.0 citations wait on v4.16.1 and v4.16.2

**Source phase**: v4.16.0 Phases 5 and 6

**Plan reference**: [v4.16.0 plan](plans/v4.16.0-adoption-pinned-rules-and-prune-compaction.md), 5.1 and 6.2

**Reason**: the model-routing caution (v4.16.2) and the logged-in-session gap (v4.16.2) had not landed when v4.16.0 was written.

**Suggested next step**: add the citations when v4.16.1 and v4.16.2 merge.

#### WN-98: Hosts other than Claude Code get pinned rules as guidance only

**Source phase**: v4.16.0 Phase 3

**Plan reference**: [v4.16.0 plan](plans/v4.16.0-adoption-pinned-rules-and-prune-compaction.md), DoD 8

**Reason**: only Claude Code runs the pinned-rules hook; other hosts with a Nexus-Hub instruction surface receive the prose, and hosts with neither receive nothing.

**Suggested next step**: none planned; revisit if another host gains a compaction hook.

#### MT-28: pinned-rules.sh jq branch untested

**Source phase**: v4.16.0 review fixes

**Plan reference**: [v4.16.0 plan](plans/v4.16.0-adoption-pinned-rules-and-prune-compaction.md), T008

**Reason**: jq is not installed on the development host, so every local run used the Python fallback.

**Suggested next step**: run catalog/hooks/tests/test_pinned_rules.py on a host with jq (the Linux CI legs have it) and confirm parity.

#### QG-28: v4.16 members rely on the CI full profile instead of a local full run

**Source phase**: v4.16 coordinator

**Plan reference**: [v4.16.0 plan](plans/v4.16.0-adoption-pinned-rules-and-prune-compaction.md), T036

**Reason**: one local full profile run takes over ten hours on the development host and flakes under load (QG-27); each member's local gate is the fast profile, tests/ci and its focused suites, and the full profile runs on its integration pull request.

**Suggested next step**: after QG-27 is fixed, restore the local full run per member.

#### DF-188: Memory reminder hook deferred to the v4.15.1 context-injection decision

**Source phase**: v4.16.1 Phase 5

**Plan reference**: [v4.16.1 plan](plans/v4.16.1-adoption-proactive-memory-intervention.md), T015

**Reason**: a deterministic, model-free reminder hook is feasible, but it injects context, and v4.15.1 owns that decision; feasibility is not authority.

**Suggested next step**: revisit after v4.15.1 reports.

#### DF-189: Memory-intervention eval delta unmeasured

**Source phase**: v4.16.1 Phases 1 and 2

**Plan reference**: [v4.16.1 plan](plans/v4.16.1-adoption-proactive-memory-intervention.md), T003 and T006

**Reason**: the shared evaluator ships no isolation backend and a live run needs paid model calls; the four fixtures and the grading criterion are frozen in `catalog/skills/orchestration/context-degradation/evals/reactivate-before-restart.json`, with no score invented.

**Suggested next step**: run the frozen fixtures live before and after the change once an isolation backend and spend authorization exist (Definition of Done item 2).

#### DF-190: Advisory-calibration clause not started

**Source phase**: v4.16.1 Phase 4

**Plan reference**: [v4.16.1 plan](plans/v4.16.1-adoption-proactive-memory-intervention.md), T012 and T013

**Reason**: `catalog/style-guides/report-output-contract.md`, the clause's named location, does not exist yet; the T002 placement record stays in `proposed/`.

**Suggested next step**: run Phase 4 once v4.20.1 lands the report output contract.

#### DF-191: Logged-in-session verification gap in browser testing

**Source phase**: v4.16.2 Phase 5

**Plan reference**: [v4.16.2 plan](plans/v4.16.2-adoption-agent-experience-and-harness-economics.md), T020 (5.1)

**Reason**: verifying flows behind a login is only partly covered by `browser-testing-with-devtools`; a safe design needs its own pass.

**Suggested next step**: a separate design pass; the local start is a separate browser profile driven by an existing automation library.

#### DF-192: Third-party skill-directory precedence undecided

**Source phase**: v4.16.2 Phase 5

**Plan reference**: [v4.16.2 plan](plans/v4.16.2-adoption-agent-experience-and-harness-economics.md), T020 (5.1)

**Reason**: the plan raised which skill directory wins when a third-party directory and Nexus-Hub ship the same skill, but deciding it was out of scope.

**Suggested next step**: decide in a later plan.

#### DF-193: Advisory-role routing finding stated inline until the report contract exists

**Source phase**: v4.16.2 Phase 1

**Plan reference**: [v4.16.2 plan](plans/v4.16.2-adoption-agent-experience-and-harness-economics.md), T033

**Reason**: `catalog/style-guides/report-output-contract.md` does not exist, so `model-routing` states the advisory finding itself.

**Suggested next step**: convert it to a citation when the report output contract lands (v4.20.1).

#### DF-194: DISC-0001 release-note line still owed

**Source phase**: v4.16.2 Phase 3

**Plan reference**: [v4.16.2 plan](plans/v4.16.2-adoption-agent-experience-and-harness-economics.md), T011 and T013

**Reason**: the v4.15.1 changelog entry does not name the profile claim that DISC-0001 contradicts.

**Suggested next step**: add the release-note line in the next release that touches the v4.15.1 profile layer.

#### WN-99: Queue holds stale status contradictions and legacy free-text statuses

**Source phase**: v4.16.2 Phase 4

**Plan reference**: [v4.16.2 plan](plans/v4.16.2-adoption-agent-experience-and-harness-economics.md), T015

**Reason**: `enumerate_plan_queue.py` now flags 18 older plans with a CONTRADICTION finding (measured at publication on 2026-12-16), most of them carrying legacy free-text Status values; none was changed.

**Suggested next step**: normalize them in a later plan.

#### DF-195: Cost per merged pull request has no local spend source

**Source phase**: v4.16.2 Phase 5

**Plan reference**: [v4.16.2 plan](plans/v4.16.2-adoption-agent-experience-and-harness-economics.md), T021

**Reason**: `pulse_throughput.py` reports cost per merged pull request only when spend is supplied; this repository has no local spend record.

**Suggested next step**: not scheduled; supply `--spend` when a spend source exists.

#### MT-29: Learning ledger lock untested on POSIX

**Source phase**: v4.16.2 review fixes

**Plan reference**: [v4.16.2 plan](plans/v4.16.2-adoption-agent-experience-and-harness-economics.md), T005 to T010

**Reason**: the inter-session lock uses `msvcrt.locking` on Windows and `fcntl.flock` elsewhere; only the Windows path ran locally.

**Suggested next step**: run `tests/skills/test_persistent_knowledge.py` on a POSIX host (the Linux CI legs cover it once collected).

#### DF-196: Intent-filtered retrieval over stored tool output

**Source phase**: v4.16.3 Phase 7

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T025

**Reason**: needs an index and a query surface, outside this plan (candidate F of the seeding comparison).

**Suggested next step**: scope it in v4.19.0.

#### DF-197: Context report supports Claude Code transcripts only

**Source phase**: v4.16.3 Phase 2

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T002 decision (5)

**Reason**: Codex, Cursor, Copilot and other hosts write different transcript shapes and no verified shape was available; `/usage context` exits 2 there.

**Suggested next step**: one reader adapter per platform, each with a fixture and the same canary tests.

#### DF-198: Context report rows carry no command preview

**Source phase**: v4.16.3 Phase 7

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T025

**Reason**: rows are traced by timestamp and ordinal; `_redact.py` now makes a redacted preview feasible.

**Suggested next step**: an opt-in `--preview` using `_redact.redact` with a length cap and its own leak test.

#### DF-199: Compute-don't-read eval not run

**Source phase**: v4.16.3 Phase 3

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T012

**Reason**: no proven isolation backend and no provider-enforced spend limit; six fixtures are frozen in the skill's `evals/evals.json`, so there is no measurement rather than a null delta.

**Suggested next step**: run the staged fixtures through `scripts/evaluate_harness_pairings.py` in metered-live mode once a backend and a spend limit exist.

#### DF-200: PreToolUse additionalContext without a permission decision not observed live

**Source phase**: v4.16.3 Phase 5

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T003 and T017

**Reason**: the Claude Code hooks page does not state outright that the field works alone, so the raw-fetch advisory is unobserved in a real session.

**Suggested next step**: run `curl https://example.com` in a real Claude Code session and confirm the one-line advisory appears.

#### WN-100: Raw-fetch advisory silent for curl -o - output

**Source phase**: v4.16.3 Phase 5

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T017

**Reason**: `curl -o -` and `--output=-` are classed as file output, so the advisory stays silent (the safe direction).

**Suggested next step**: treat a literal `-` operand as stdout if the miss matters.

#### WN-101: Compressor ledger can lose a line on simultaneous Windows appends

**Source phase**: v4.16.3 Phase 4

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T014

**Reason**: the Windows C runtime emulates append by seeking, so two processes appending at the same instant can lose one line (never interleave one).

**Suggested next step**: add a lock file or `msvcrt.locking` if a loss is observed.

#### MT-30: Digest without git tested only through a shim

**Source phase**: v4.16.3 Phase 6

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T023

**Reason**: Git for Windows bash cannot run without git, so the no-git case uses a shim that exits 128.

**Suggested next step**: add a Linux-only test leg that removes git from PATH.

#### WN-102: Dogfooded mirrors lack the /usage context scope until reinstall

**Source phase**: v4.16.3 Phase 2

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T009

**Reason**: `.agents/` and `.cursor/commands/usage.md` are installer-written copies, not hand-edited.

**Suggested next step**: reinstall from develop after the merge.

#### WN-103: Ticked v4.16.3 tasks name placeholder or moved paths

**Source phase**: v4.16.3 Phase 7

**Plan reference**: [v4.16.3 plan](plans/v4.16.3-adoption-tool-output-containment-and-context-attribution.md), T002, T003, T004 and T019

**Reason**: the plan text was frozen for the minor run, so four ticked task lines end in a path that no longer exists.

**Suggested next step**: amend the four task lines after the run.

#### QG-29: Workflow analysis not captured on a real host stream

**Source phase**: v4.16.4 Phase 3

**Plan reference**: [v4.16.4 plan](plans/v4.16.4-adoption-business-workflow-analysis.md), T011 (criterion 5)

**Reason**: the three installed-skill cases ran as fresh subagent investigators with self-reported file reads; a headless `claude -p` capture may bill, which was out of the worker's authority. The outputs agree with the oracle, but criterion 5 is recorded as not met.

**Suggested next step**: rerun the three installed cases with `claude -p --output-format stream-json` in a session the maintainer approves.

#### WN-104: Healthy-control case drew P2 findings in one run

**Source phase**: v4.16.4 Phase 3

**Plan reference**: [v4.16.4 plan](plans/v4.16.4-adoption-business-workflow-analysis.md), T011 (criterion 4)

**Reason**: case b (a healthy checkout) produced six findings, three of them P2, from a single run.

**Suggested next step**: tune only if a repeated run shows the same over-admission.

#### MT-31: Workflow-analysis cases ran once each

**Source phase**: v4.16.4 Phase 3

**Plan reference**: [v4.16.4 plan](plans/v4.16.4-adoption-business-workflow-analysis.md), T011

**Reason**: each case ran once, and baseline cases a and c ran on an earlier fixture hash.

**Suggested next step**: repeat only under a separately approved evaluation.

#### MT-32: Bash installer not run into a throwaway home for v4.16.4

**Source phase**: v4.16.4 Phase 2

**Plan reference**: [v4.16.4 plan](plans/v4.16.4-adoption-business-workflow-analysis.md), T007

**Reason**: only the PowerShell installer was run into a throwaway home on the Windows host.

**Suggested next step**: run `installer.sh` on a POSIX host, or rely on the integration matrix.

#### DF-201: Unused-tool report (DF-59) not covered by the workflow slice

**Source phase**: v4.16.4 Phase 4

**Plan reference**: [v4.16.4 plan](plans/v4.16.4-adoption-business-workflow-analysis.md), Scope

**Reason**: the v4.16.4 slot named the unused-tool report from DF-59, which the workflow-analysis slice does not implement.

**Suggested next step**: keep DF-59 open and schedule it with the next analysis plan.

#### DF-202: 55 skill descriptions still carry escalator phrasing

**Source phase**: v4.16.5 Phase 3

**Plan reference**: [v4.16.5 plan](plans/v4.16.5-adoption-context-longrun-prompting-simplification.md), Phase 3

**Reason**: the maintainer declined editing existing descriptions on 2026-12-15 because no routing measurement exists; `detect_prose_cliches.py --descriptions catalog/skills` lists the 55 (`docs/releases/v4/v4.16/development/v4.16.5/escalators.md`).

**Suggested next step**: the next plan that adds a routing check edits them under the calm description rule with before and after routing evidence.

#### DF-203: AGENTS.md trim below 48,272 bytes not done

**Source phase**: v4.16.5 Phase 1

**Plan reference**: [v4.16.5 plan](plans/v4.16.5-adoption-context-longrun-prompting-simplification.md), Overview item 5

**Reason**: the plan records the AGENTS.md trim target (at least 30% below 68,960 bytes) as a coordinator delta; the proposed lines are in `docs/releases/v4/v4.16/development/v4.16.5/agents-md-delta.md`.

**Suggested next step**: a dedicated plan trims AGENTS.md with the delta and its own review.

#### DF-204: Promise checks failing since 2026-12-04 and canary proposal cleanup

**Source phase**: v4.16.6 Phase 5

**Plan reference**: [v4.16.6 plan](plans/v4.16.6-control-hub-truthful-state-and-tab-buttons.md), Scope table

**Reason**: excluded from this plan; the README promise checks have failed since 2026-12-04 and old canary proposal branches remain.

**Suggested next step**: its own plan.

#### MT-33: Host apply_flag_settings pick not observed live

**Source phase**: v4.16.6 Phase 3

**Plan reference**: [v4.16.6 plan](plans/v4.16.6-control-hub-truthful-state-and-tab-buttons.md), 3.1

**Reason**: the recorded Claude Code transcript contains no such request; the host path has a synthetic fixture and the periodic read is the fallback.

**Suggested next step**: human check 3 in the evidence file's manual list, with `hub-probe.js`.

#### MT-34: Nexus tab-button icons not seen rendered

**Source phase**: v4.16.6 Phase 2

**Plan reference**: [v4.16.6 plan](plans/v4.16.6-control-hub-truthful-state-and-tab-buttons.md), 2.2 and 2.4

**Reason**: no screenshot tool in the run; the codicons `multiple-windows`, `layout-sidebar-right-off` and `layout-sidebar-right` were not seen drawn.

**Suggested next step**: human checks 5 and 6 in the evidence file's manual list.

#### WN-105: Hiding the vendor Codex title-bar button is unconfirmed

**Source phase**: v4.16.6 Phase 1

**Plan reference**: [v4.16.6 plan](plans/v4.16.6-control-hub-truthful-state-and-tab-buttons.md), 2.3

**Reason**: the VS Code page documents Hide for view and panel tool bars only, so the panel says "where it offers Hide".

**Suggested next step**: confirm in a live editor, then state it plainly or remove the hint.

#### WN-106: No feature lines when the Nexus engine is absent

**Source phase**: v4.16.6 Phase 5

**Plan reference**: [v4.16.6 plan](plans/v4.16.6-control-hub-truthful-state-and-tab-buttons.md), 3.3

**Reason**: with no engine the panel shows only the error card, although the tab buttons still work.

**Suggested next step**: draw the feature lines under the error card if wanted.

#### MT-35: hub-probe.js paths unverified on macOS, Linux and the Antigravity IDE

**Source phase**: v4.16.6 Phase 1

**Plan reference**: [v4.16.6 plan](plans/v4.16.6-control-hub-truthful-state-and-tab-buttons.md), Phase 1

**Reason**: the settings paths for macOS and Linux and `~/.antigravity/extensions` were not checked on those hosts.

**Suggested next step**: a second-machine check together with DF-49.

#### BG-30: compress-output returns allow for every Bash command when compression is on

**Source phase**: v4.16.7 Phase 3 security review

**Plan reference**: [v4.16.7 plan](plans/v4.16.7-control-hub-fast-mode-gemini-monitor-and-approval-rows.md), sub-task 3.1

**Reason**: `catalog/hooks/compress-output.sh` answers `permissionDecision: "allow"` for every Bash command once `NEXUS_CONTEXT_COMPRESS=1`, whatever the approval mode, which contradicts the v4.16.7 decision that no Nexus hook answers allow.

**Suggested next step**: narrow it to commands that already match an allow rule (or drop the decision field), with the `.ps1` sibling and parity tests.

#### WN-107: A direct edit of a vendor Fast setting is outside the guard

**Source phase**: v4.16.7 Phase 1

**Plan reference**: [v4.16.7 plan](plans/v4.16.7-control-hub-fast-mode-gemini-monitor-and-approval-rows.md), Goal 2 limit

**Reason**: the guard runs on Claude Code only and cannot see a script that writes `~/.claude/settings.json`, `~/.codex/config.toml` or `preferences.json`; the panel then shows the vendor value as set outside Nexus Hub.

**Suggested next step**: none beyond the documented limit, unless the owner wants an ownership check on `default_fast`.

#### MT-36: Fast, Codex Custom mode and the Gemini monitor in VS Code are not observed live

**Source phase**: v4.16.7 Phases 1 to 3

**Plan reference**: [v4.16.7 plan](plans/v4.16.7-control-hub-fast-mode-gemini-monitor-and-approval-rows.md), Phase 4 human checks

**Reason**: no spend approval was recorded, so both Fast vendor rows read "documented, not yet observed"; the Gemini monitor numbers were not compared with the Antigravity panel; whether Codex reads `config.toml` under Custom (config.toml) in an open chat is unobserved; `live-check.js` has no approval script in its scratch home, so the approval rows were checked from real engine output only.

**Suggested next step**: the five human checks in `development/v4.16.7-last-phase-evidence.md`; Fast check 1 sends paid requests and needs a recorded spend decision first.

**Extended in v4.16.8 (2026-12-18)**: no model request was sent, so these remain human checks: the Fast read-back and billed speed in open Claude Code and Codex chats, a changed approval mode reaching a live Codex `turn/start`, the swap of the `:read-only`, `:workspace` and `:danger-full-access` profiles on that request, and the vendor's own effort label after a change. The seven human checks are in `development/v4.16.8-last-phase-evidence.md` under `## Human testing suggestions`; a check that sends a turn is billed and needs a recorded spend decision, and without one the read-back-only variant applies. The packaged 0.10.0 VSIX installed into an isolated VS Code profile, but the isolated launch was refused while a VS Code update held the setup mutex ("Code is currently being updated"), so the panel was not rendered in a real editor in this run; the panel view model is covered by `panel.test.ts` and `viewModel.test.ts`.

**Extended in v4.16.9 (2026-12-19)**: owner checks after installing 0.10.1: reload each VS Code window (twice for a window that still runs the old relays, until the panel no longer asks for a reload); confirm the purple Codex tab button sits before the Codex history and refresh buttons; confirm a looser approval mode and Fast on in the panel card; then one billed Codex message to observe effort, Fast speed and the approval mode on a real `turn/start` (DF-209). Claude Code: the next request after a live change carries the new effort and `speed: "fast"`, but the Claude Code effort label does not redraw from outside (the Fast icon does).

**Extended in v4.16.10 (2026-12-20)**: after installing 0.10.2, reload each VS Code window (twice where the panel still asks for a reload), click the effort stops quickly and confirm each click shows and the last one stays, turn Fast on and confirm the card sits under the Fast switch, then one billed Codex message to read effort, `service_tier` and the approval mode on a real `turn/start` with the owner's own login (the fake-server run in `development/v4.16.10-last-phase-evidence.md` cannot show the server-side clamp).

**Extended in v4.16.11 (2026-12-21)**: after installing 0.10.3 and reloading each VS Code window once, check by hand what the owner acceptance gate checked on a fake model server: the warning card opens at the click and nothing says "Applying" before you approve; a spinner shows at the click; Cancel puts the radio back; one confirmation applies in a second open window; Codex Auto shows "Approve for me" and Claude Code shows Fast in a chat that is already open. The checks that need your own logins and one billed Codex message (effort, `service_tier` and approval mode on a real `turn/start`) stay as in v4.16.10.

**Extended in v4.16.12 (2026-12-22)**: after installing 0.10.4 and reloading each VS Code window once, check by hand what the gate checked on a fake model server: a Claude Code tab with no message follows an effort change in the panel; Fast on and off in Claude Code run `/fast on` and `/fast off` and print the vendor line. The `/fast` check on the owner's own subscription needs usage credits and the switch to Opus 5.5 and was run only in the rig with the documented `CLAUDE_CODE_SKIP_FAST_MODE_*` variables; if the account refuses it, the row shows the vendor sentence.

#### DF-251: The stored model map and prompting profiles are behind the vendors' current models

**Source phase**: v4.16.15 release review (2026-12-27)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: the vendors' model pages were read on 2026-12-27. The map in `catalog/skills/ai-development/model-routing/references/last-known-model-map.json` dates from 2026-10-29.

- **OpenAI:** the page lists `gpt-6.3-astra`, `gpt-6.2-sol`, `gpt-6.1-terra` and `gpt-6-luna`. The map still names `gpt-6-astra`, `gpt-6.1-sol` and `gpt-5.6-sol`.
- **Google:** `gemini-4-argon`, the map's frontier entry, is deprecated in favor of `gemini-4-carbon`.
- **Anthropic:** the map is current, but `claude-opus-5-6` and `claude-sonnet-5-6` have no prompting profile.
- **Cursor:** its model page now redirects to docs.grok.com and was not read.

**Owner**: catalog maintainer. **Severity**: low. **Status**: open. **Suggested next step**: run `/tune-prompting` and refresh the map, with a stated reason for each tier placement.

#### DF-252: A pick can be lost when its record is replaced while the extension reads it on Windows

**Source phase**: security review pass 32 (2026-12-27, commit 2d950b38e)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: Windows refuses to rename a file over one that is open. `recordPick` in `extensions/nexus-hub-settings/src/liveEffortProxy.ts` ignores that error and does not try again, so an older record can stay when the person picks a mode twice in the same chat. The older record normally still keeps the chat out of a looser grant, and the running relay remembers the pick itself. The case is older than v4.16.15's file check fix.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: let `recordPick` try again for a short time, as the status writer does.

#### DF-253: The minor close tool cannot close v4.16

**Source phase**: v4.16 close (2026-12-28)

**Plan reference**: none; this is the minor close.

**Reason**: the close stopped on four limits of the close tooling.

- `minor_close.py` and the minor run record refuse v4.16 with "duplicate version v4.16.15": `scan_plans` in `scripts/completion_minor.py` allows one plan per version, and the two v4.16.15 plans share one.
- The archive's reference check took 57 to 116 seconds on this computer, inside a 180-second budget for the whole command, so the archive can stop with "archive reference inventory unavailable".
- Three live files point into the v4.16 folder, one of them `docs/handbooks/_sources/distribution/evidence.json`.
- The v4.15 run record was never retired, so a close skips the v4.15 list, and the v4.15 folder is still active.

**Owner**: completion tooling maintainer. **Severity**: low. **Status**: open. **Suggested next step**: let the scanner accept sibling plans that link each other, give the reference check its own budget, retire the v4.15 record, then archive v4.15 and v4.16 with the close tool.

#### MT-38: Antigravity and Cursor approval modes are proven for terminal commands only

**Source phase**: v4.16.15 editor agent approvals (2026-12-27)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: Antigravity Manual held a terminal command in a chat that was already open and in a new chat, one command each. MCP tools, project-level rules, team settings and a chat after an editor restart were not tested with real messages. Edits to files inside the project are not asked about on Manual, in Cursor or in Antigravity.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: when the owner next approves real messages, ask for one MCP tool call on Manual in each editor.

#### QG-30: Four full-installer PowerShell tests and one CI test cannot run on the maintainer host

**Source phase**: v4.16.7 Phase 2

**Plan reference**: [v4.16.7 plan](plans/v4.16.7-control-hub-fast-mode-gemini-monitor-and-approval-rows.md), Phase 4

**Reason**: `test_existing_settings_lose_the_completion_gate_stop_entry`, `test_existing_settings_receive_each_managed_hook_once`, `test_powershell_filtered_install_matches_bash` and `test_powershell_workspace_install_groups_undetected_platforms` stop on "WindowsApps\python.exe is not recognized" before any extension step, and `tests/ci/test_ci_audit_adapters.py` cannot import `tests.fixtures.gh_stub` there, although the fixture exists on develop. CI on the integration pull request runs them.

**Suggested next step**: give the host a real Python on PATH ahead of the Store alias, then rerun both locally.

#### DF-206: An open Codex chat is not changed when the client did not enable the experimental API

**Source phase**: v4.16.8 Phase 1 (admission outcome BLK-codex-experimental)

**Plan reference**: [v4.16.8 plan](plans/v4.16.8-control-hub-live-fast-approvals-and-codex-icon.md), sub-task 1.1 (T001)

**Reason**: `thread/settings/update` is marked experimental and the app-server refuses it with "thread/settings/update requires experimentalApi capability" unless the client's `initialize` enabled the capability. The relay records what the client's own `initialize` said and does not rewrite it (negotiating the capability would widen the relay contract). When the client did not enable it, the relay sends no `thread/settings/update`, the panel row names the reason, and a change reaches that chat only through the overlay of the client's next `thread/start`, `thread/resume` or `turn/start`. A change to an already-open Codex chat can therefore wait for that chat's next turn.

**Owner**: settings extension maintainer. **Suggested next step**: measure, in the human checks, whether the installed Codex client enables the capability; if it does not, decide whether to negotiate it at `initialize` as a recorded relay-contract widening with its own security review.

#### DF-207: No live Codex turn was observed and the profile swap is unobserved

**Source phase**: v4.16.8 Phase 3 (sub-task 3.3)

**Plan reference**: [v4.16.8 plan](plans/v4.16.8-control-hub-live-fast-approvals-and-codex-icon.md), sub-task 3.3 (T014)

**Reason**: the field set of each preset's `turn/start` was read from the installed client's code and the stable schema, not from a captured turn, because a turn needs a model request and no phase may send one. The overlay swaps a built-in profile (`:read-only`, `:workspace`, `:danger-full-access`) for the profile that matches the Nexus sandbox in the same field, using the three ids the client itself sends. An id the app-server refuses would show as a refused turn, never as a loosened chat. Evidence: `development/v4.16.8/codex-approval-route.md`.

**Owner**: maintainer, with a recorded spend decision for any billed prompt (MT-36). **Suggested next step**: human check 6 in the final-phase evidence, then record the captured `turn/start` fields in `codex-approval-route.md`.

**Narrowed in v4.16.9 (2026-12-19)**: a worker run with the real Codex 0.179 app-server and a client that follows `thread/settings/updated` observed the overlay: that client carried effort high, `service_tier` priority, approval `never` and sandbox `danger-full-access` into its next model request, and the permissions-profile overlay was seen, which closes the profile-swap half of this gap. Still open: no real Codex VS Code turn has been observed (see DF-209). Evidence: `development/v4.16.9-last-phase-evidence.md`.

#### DF-208: The approval guard matches text and runs on Claude Code only

**Source phase**: v4.16.8 Phases 2 and 3 security reviews

**Plan reference**: [v4.16.8 plan](plans/v4.16.8-control-hub-live-fast-approvals-and-codex-icon.md), sub-task 2.3 (T007)

**Reason**: the guard blocks a Claude Code tool call that writes the window's public key, the grants folder, the relay config and launcher folders, the installed relay runtime and script, the engine catalog and the editor launch settings. It reads command text and write-tool paths. Accepted residual risk, listed in the decision record `2026-12-18-live-relay-for-fast-and-approvals.md`: a path built in pieces, a script that writes it, an agent running inside Codex (no guard runs there), a process outside a guarded tool call, and a link target the PowerShell sibling does not resolve. Whoever can write the public-key file can sign grants.

**Owner**: security owner. **Suggested next step**: none beyond the documented limit unless an authenticated, host-issued confirmation signal appears (see DF-19); re-run the independent security review before any widening of the relay contract.

#### WN-108: The relay forgets a Codex grant per provider, and an approval can read "in effect" from a mixed source

**Source phase**: v4.16.8 Phase 4 independent review

**Plan reference**: [v4.16.8 plan](plans/v4.16.8-control-hub-live-fast-approvals-and-codex-icon.md), sub-task 4.7 (T024)

**Reason**: (a) when one Codex thread is tightened by the relay, `tightened("codex")` drops the held grant that the other threads need on every `turn/start`, so they fall back to the client's stricter values until the person confirms again; when the experimental API is off, `overlayApproval` tightens requests without calling `tightened`, which differs from the `GrantReader` comment. Both fail in the safe direction (a stricter value, never a looser one). (b) `approval.effective` can combine a read-back sandbox with a policy taken from a request the vendor accepted but did not echo. Neither loosens anything; both can make the panel show a looser or stricter state than a fresh read-back would.

**Owner**: settings extension maintainer. **Suggested next step**: forget the grant when the published target becomes stricter than the granted pair, or on a pick in the chat, not per thread; set "in effect" only when both the policy and the sandbox come from a vendor answer.

#### DF-210: Limits of the real-client gate after v4.16.10

**Source phase**: v4.16.10 Phase 1

**Plan reference**: [v4.16.10 plan](plans/v4.16.10-control-hub-real-client-fixes.md), sub-task 1.3

**Reason**: the gate proves the panel and the relay against real Claude Code and Codex extensions in one portable VS Code with a fake model server. Not covered: (a) the Claude Code Fast icon redraws only with the next reply, because the vendor webview draws it from `fast_mode_state` on the `init` and `result` messages that `claude.exe` emits and no message the relay may add redraws it earlier; (b) a Codex composer pick before the first message looks the same as the vendor default, so the first turn carries the panel effort; (c) the owner's real logins (server-side clamp), chats restored from history after a restart and Claude `max` and `ultra` request values were not tested (Cursor and Antigravity were run in v4.16.11, see DF-213 and DF-214); (d) a chat started before the window loaded the new relay keeps the old relay until reopened (the panel names it in its reload line); (e) the claude, codex and pinned scenarios were not rerun after the last rig-only edits; (f) the rig branch `rig/settings-real-client` was left behind.

**Owner**: settings extension maintainer. **Severity**: low - none of these changes a value silently; the panel says what it cannot do. **Status**: open. **Suggested next step**: rerun the whole gate on the next panel or relay change, delete the rig branch, and add a restored-chat scenario.

**Narrowed in v4.16.11 (2026-12-21)**: item (a) is resolved (Claude Code shows Fast in an open chat within 1 second through one quiet `result` line, relay generation 3), item (e) is resolved (the whole gate ran on the 0.10.3 build), and the Cursor and Antigravity part of (c) moved to DF-213 and DF-214. The rest stays open.

#### DF-211: A new chat in an already-open Claude "New Session" view or Codex side-bar view keeps its old effort, Fast and mode labels

**Source phase**: v4.16.11 Phase 1

**Plan reference**: [v4.16.11 plan](plans/v4.16.11-control-hub-owner-acceptance-fixes.md), sub-task 1.2

**Reason**: the values a new chat uses are right from its first message (the relay overlays them on `thread/start` and the launch), but the label a view draws before that message is cached by the vendor webview. Claude Code: the label is `claudeSettings.applied.effort ?? settings.effortLevel`, seeded once per new session (`webview/index.js` offset 984305 in 2.1.353); `cachedClaudeSettings` is written only when a Claude process starts or probes (`extension.js` offsets 2804966, 2868854, 2869874) and cleared only by `invalidateConfigCache` (offset 2862679), whose callers are sign-in or sign-out, a trust change, a telemetry change and a `claudeProcessWrapper` set or clear. A watched `claudeCode.*` setting change pushes `update_state` and still left the label unchanged (`owner-exp`, `exp.b.afterPush`). Codex: the composer reads `["user-saved-config", host, cwd]` and `["config","effective"]` from a per-webview cache with a five-minute `staleTime`; the only invalidation is the `codex-app-server-initialized` host message (offsets 982300 to 985000), sent after the app-server starts again, and the host accepts the `initialize` response once (`extension.js` offset 1876600), so a relay cannot fake it. The one real trigger, `restartNativeProvider("codex")`, needs the vendor patch "native-recovery-anchor", which does not exist for Codex 26.1215.41732 (not in `qualified-builds.json`, 0 hook markers). A reload of every webview was built, measured and removed: it fixes both labels, but a Codex editor tab loses its conversation and its unsent draft (`REFRESH-ATTEMPT`, `shots/exp2-after-reload.png`), because the tab is a plain webview panel with no serializer. In the gate these are 13 failing checks in `owner-clean` (new chat in an open view: effort, Fast, mode, for both vendors) and 5 in each reload of `owner-upgrade`. A brand-new Claude tab and a new Codex tab show every value.

**Owner**: settings extension maintainer. **Severity**: low - the label is wrong for up to five minutes or until a new tab, and the chat itself uses the right values. **Status**: open. **Suggested next step**: (1) a person-triggered "Refresh chat views" button with a plain warning, or (2) a vendor-patch recipe for Codex 26.1215.41732 (qualification plus the recovery hook), which gives one app-server restart at window start and a provider-only Restart path.

**Updated in v4.16.14 (2026-12-23)**: reproduced with Codex 26.1218.51550 (`owner-saved`). The side-bar view with no message keeps its effort and mode labels after a panel change, also after its own New chat button and after more than five minutes; a window reload draws the current values. Its first message sends the panel's effort and Fast, and the panel's mode when that is equal to or stricter than the label. No notification the client handles was found that refetches `config/read`, so the item stays open.

**Updated in v4.16.15 (2026-12-23)**: the limit holds only for a view that was already open. A new Codex tab opened with a unique address shows the current effort and Fast before the first message (rig, Codex 26.1218.51550: 11 of 11 and 9 of 9), and the command `Nexus Hub: New Codex Agent` now opens one. The already-open blank view stays old because it draws a cached config read, which only its own write, another webview's cache broadcast or `codex-app-server-initialized` (sent once) clears.

**Corrected on 2026-12-25**: the statement above that the first message sends the panel's Fast was wrong for Fast off. Measured on build 26.1215.41732 with the relay of 152b63b9f: a blank view opened while Fast was on stated `fast` on its start and first turn after the panel turned Fast off, the relay took it for a pick, and both messages ran on the fast tier. The relay now sends the panel's speed on a new chat's start, and on the first accepted turn after a start, resume or fork, while the last speed it saw in Codex's settings agrees with the panel and nobody picked otherwise since. Codex writes a pick from its own menu to its settings at once (measured on build 26.1215.41732). In the real editor with b74e09691, a blank chat ran three messages at the panel's speed after Fast off (twice) and after Fast on. The same run found that Standard picked in Codex's menu was overridden while the panel had Fast on, because the client then names no speed. The relay now takes that write, and the client's own speed update in a running chat (read in the webview code of build 26.1218.51550, not yet observed), as the person's pick. Covered by tests; the repeat in the real editor is still to run. Known limits: a chat in which the person chose another speed can run its messages at the panel's speed after a resume or fork until the first one is accepted; the last value seen counts for all folders of a window, so a project with its own speed can start at the panel's; after a pick in Codex's menu, new chats in that window use it until the next panel choice, while other windows and a reloaded window use the panel's speed for a new chat that names none; a client update that only repeats a speed other than the panel's would count as a pick; a speed the client writes for a profile not in use counts as a pick until the next panel choice; a pick made in the half second before the relay reads a new panel choice is dropped; more than 64 chats with their own pick end the Fast confirmation; a view that still states the old speed on its second turn is taken for a pick; and so is one that states it after a resume when the answer to a turn sent before the resume arrives late. What stays: such a view can still show the old speed, so choosing the speed it already shows writes nothing and the chat runs the panel's speed. The effort label also stayed old until after the first message, while both messages ran the panel's effort.

**Added on 2026-12-25 (change of model)**: Codex remembers the last speed picked for each model (`composer-speed-by-model-v1`, in the webview code of builds 26.1215.41732 and 26.1218.51550) and sends it with a change of model in a running chat. The relay counted that as the person's pick, so a chat could run on the fast tier with Fast off in the panel. The relay now always takes out the speed sent with a change of model once the panel has a choice, so the chat keeps the speed it has, from the panel or from a pick in the chat. Covered by tests; not yet run in the real editor. Known limits: a speed picked within about a third of a second after another model, or while Codex still checks the speed, is sent as one update with the model, is not kept and must be picked again (with Fast on in the panel, a Standard pick lost this way costs Fast usage until then); an effort picked before Codex confirms a new model can repeat the remembered speed, which then counts as a pick until the next panel choice; after a window reload, a speed picked in a chat earlier can go back to the panel's with a change of model; a chat that stayed fast because Codex refused the panel's Fast off is no longer set to standard by a change of model; a message that itself repeats the remembered Fast in a chat set to Standard, which was not seen, would run fast while the panel has Fast on; the answer of Codex to a chat that keeps Fast on a model without it is not checked; and a change of model sent only on a message, which was not found in the client, would still carry its speed.

**Narrowed on 2026-12-26 (open Codex view: effort and Fast)**: the view reads `configRequirements/read` again whenever it gets the focus and every five minutes, unlike its settings. The relay now states the panel's effort and speed there as `requirements.models.newThread`. That field is meant for a company's own defaults: a value the server states is never replaced, no model is named, and Fast is stated only under a held confirmation. Measured on build 26.1218.51550 with a prototype and a stand-in model server: the labels were right 139 to 257 ms after a click into the view and after New Chat, for six combinations of effort and Fast. The build of f8b60bcca repeated this in the real editor on 2026-12-26 with a stand-in model server: for three panel settings the labels matched, and both messages ran at that effort and speed. A blank view that nobody clicked into still showed Fast after the panel turned Fast off, and its message ran at standard speed. What stays:

- A view that nobody clicks into can show the old effort and Fast for up to five minutes.
- The mode label of an open blank view still does not follow the panel. The matching permissions field reached the view and changed nothing, so it is not used.
- A ChatGPT workspace that sends its own defaults takes precedence in the view (read in the webview code, not measured).

The view can repeat the speed the relay told it earlier. A new chat's start and first turn that state Fast this way run at standard speed once the confirmation ended, the panel turned Fast off or has no choice, or the person picked Standard in Codex's menu. After that, a person's own Fast in Codex's settings file counts only after a new pick in Codex's menu or a window reload, whenever the panel does not hold a confirmed Fast. Known limits, all low (security review passes 27 and 28):

- Only the start and the first turn are corrected. A chat that began under a real confirmation and keeps stating Fast can run later turns on the fast tier after the confirmation ended, as before this change.
- A helper chat marked `ephemeral` is not corrected.
- A relay that starts again does not know what the earlier one told the view.
- With the panel off, Fast picked inside a started chat without a save to Codex's settings can run its first message at standard speed.
- A chat that follows a confirmed Fast can run one message at standard speed when it is resumed after Standard was picked in Codex's menu.
- A new chat that states another tier, such as `flex`, can run Fast when the relay told the view Standard before and Fast is confirmed now.

**Added on 2026-12-26 (effort picked in Codex's menu before the first message)**: the label showed the pick, but every message of that chat ran at the panel's effort. Recorded before the relay on build 26.1218.51550: the view saves the pick to Codex's settings at once and states it on `thread/start` and on each `turn/start`, and the relay replaced it. A new chat of the composer that states an effort saved from the menu since the panel's last choice now keeps it; another chat states the panel's effort and follows the panel. Covered by tests, and run in the real editor on 2026-12-26 with the build of f8b60bcca and a stand-in model server: Medium picked in a blank tab and in a blank side bar chat ran both messages at Medium, while a tab opened before the pick and new chats opened after it ran at the panel's level. Not run there: another model picked in a blank chat. Known limits: the save names no chat, so a second blank view that still shows the same old level counts as picked; a save that Codex refused, or one the view makes by itself for a new default model, counts too. In each case the chat runs at the level its label shows until the next panel choice.

**Measured on 2026-12-27 (whole gate on c1198cf8b, Claude Code 2.1.358, Codex 26.1218.51550, stand-in model server)**:

- **Claude Code:** in `owner-clean` a new chat opened with Fast on, in the open view and in a new tab, showed its Fast sign 0.7 to 2.9 seconds later, before any message. The relay sends `/fast on` once for this.
- **Codex in a new editor tab:** effort, Fast and mode followed the panel in `owner-newtab`, and the mode did in `owner-kept`.
- **Codex side bar chat with no message:** without a click it kept its old effort and Fast (4 of 4 changes in `owner-saved`). Its mode label stayed old also with Manual in the panel, where it still read "Full access" in `owner-clean`, `owner-saved` and `owner-upgrade`. The relay decides the mode a message runs with, not this label.

**Checked again on 2026-12-28 (owner's request, Codex 26.1218.51550)**: a research round read the webview and host code for four paths not tried before. None works.

- **Cache broadcast:** only Codex's own views send it; the relay cannot cause one.
- **Server notifications:** none invalidates the configuration the composer reads. An earlier round sent all 57 once and none changed the label.
- **Initialization signal:** the host ignores a second one unless the server process ends, which shows "ChatGPT hit a snag" in every Codex view.
- **Contributed commands:** they move keyboard focus or wipe saved choices.

No new editor run was made: the approval-mode guard blocks reading the rig's relay files, and the round stopped there. The owner chose to keep this a known limit.

#### DF-212: A person's saved Codex mode is not changed by the panel

**Source phase**: v4.16.11 Phase 1

**Plan reference**: [v4.16.11 plan](plans/v4.16.11-control-hub-owner-acceptance-fixes.md), sub-task 1.3

**Reason**: a person who once picked a mode in the Codex chat's own permission dropdown has it saved in the vendor's `globalState` entry `persisted-atom-state` (key `agent-mode-by-host-id`, `extension.js` offset 3543844), written only by the webview message `persisted-atom-update`. A memento belongs to one extension id, and no command or setting edits it. Two `owner-pin` checks fail for this reason; the other three pass. Overwriting it would also undo a choice the person made on purpose.

**Owner**: settings extension maintainer. **Severity**: low - the person's own pick wins, which is the vendor's design. **Status**: open. **Suggested next step**: none unless the owner wants a vendor-patch recipe; it is not recommended.

**Updated in v4.16.14 (2026-12-23)**: the gate's earlier view of this item was too narrow. Open chats do follow the panel with a saved "Full access" pick (`owner-saved`); a view with no message shows the saved pick. A restricted `configRequirements/read` answer overrides the pick after a reload (sometimes after a new chat), but Codex's menu then shows the mode as "Disabled by requirements.toml", lifting the restriction brings the saved pick back, and it cannot force a looser mode, so it is not used without the owner's decision. The relay now never replaces a mode the client states with a looser one, so a turn is never looser than its chip. The two `owner-pin` checks still fail.

**Updated in v4.16.15 (2026-12-23)**: in a new tab the mode chip still shows Codex's own saved pick when there is one. A named default permissions profile in `config.toml` replaced it in the rig and deleted nothing saved; it is the candidate for the next patch. The real Manual, Auto and Fully automated profiles are not yet tested.

**Measured on 2026-12-27 (c1198cf8b)**: one `owner-pin` check still fails, 7 of 8 pass. With Manual in the panel, a chat where the person picked "Ask for approval" shows "Nexus Manual". Both ask before they act.

#### DF-213: Cursor's own agent on 3.33.23 and the Antigravity agent are not controlled by the panel

**Source phase**: v4.16.11 Phase 1

**Plan reference**: [v4.16.11 plan](plans/v4.16.11-control-hub-owner-acceptance-fixes.md), sub-task 1.3

**Reason**: Nexus Hub controls the Cursor Agent only through an exact-build workbench adapter, and `qualified-builds.json` lists Cursor 3.29.9 only; on 3.33.23 ("Grok Build") the adapter is pending, so nothing in Cursor's own agent changes. Claude Code and Codex inside Cursor and Antigravity are controlled by the relay and pass the owner gate (see the host table in `development/v4.16.11-last-phase-evidence.md`). The Antigravity agent itself is not controlled: effort is manual there. The gate does not drive either agent.

**Owner**: settings extension maintainer. **Severity**: low. **Status**: open. **Suggested next step**: qualify the Cursor adapter for the current build through the vendor canary, and decide whether the Antigravity agent should be driven at all.

#### DF-214: Multi-window behavior is proven in VS Code only

**Source phase**: v4.16.11 Phase 1

**Plan reference**: [v4.16.11 plan](plans/v4.16.11-control-hub-owner-acceptance-fixes.md), sub-task 1.3

**Reason**: `owner-multiwindow` (two windows of one editor, a change in window A read in window B's chats and panel within 5 seconds) passed 50 of 50 in VS Code. It was not run in Cursor or Antigravity, whose own windows hand over a second launch differently. Window B's panel took 2.5 to 3.8 seconds to follow window A, so the margin to the 5 second limit is thin on a busy machine.

**Owner**: settings extension maintainer. **Severity**: low. **Status**: open. **Suggested next step**: run `owner-multiwindow` through the host launcher for Cursor and Antigravity, and shorten the panel's re-read after a file change.

#### DF-215: An unexplained Cursor miss at the Low effort step

**Source phase**: v4.16.12 Phase 1

**Plan reference**: [v4.16.12 plan](plans/v4.16.12-control-hub-robust-live-settings.md), sub-task 1.3

**Reason**: in one pre-release run in Cursor 3.33.23 the effort Low step stayed on Medium for 25 seconds in `effort.open.low.claude`, `effort.open.low.codex`, `effort.new.low.claude` and `effort.newTab.low.claude`, while Medium, High, Extra high and Max passed in the same run. A second Cursor run stopped in the warm launch (a slow editor start in the rig) and the run on the final commit passed every effort step. The cause is not found and the miss was not reproduced. The `owner-clicks` scenario records every panel click, flags a click that took no effect, repeats it once and keeps the relay records on a miss, so the next occurrence names its cause.

**Owner**: settings extension maintainer. **Severity**: low. **Status**: open. **Suggested next step**: run `owner-clicks` through the host launcher in Cursor after the next panel change, and close the item after three clean runs or on the first recorded cause.

#### DF-216: An unexplained page.screenshot timeout in owner-clean under heavy machine load

**Source phase**: v4.16.12 Phase 1

**Plan reference**: [v4.16.12 plan](plans/v4.16.12-control-hub-robust-live-settings.md), sub-task 1.3

**Reason**: in one latest-build run (Claude Code 2.1.355, Codex 26.1218.42203) `owner-clean` stopped after 7 checks with `page.screenshot: Timeout 20000ms exceeded` while the machine was at about 90% CPU with 3.5 GB free, mostly the owner's own programs (an Android emulator, WSL, Docker, java). It did not recur in any later scenario run, which started only with CPU below 60% and 6 GB free. The cause is not found; the gate now records CPU and memory at the start of each scenario and at every failure, so the next occurrence carries its load figures. The same run's light-theme card failures were the late-card defect fixed in this release.

**Owner**: settings extension maintainer. **Severity**: low (gate only). **Status**: open. **Suggested next step**: if it recurs under the start conditions, read the recorded load and the window state at the failure, and decide whether the screenshot limit needs a retry.

#### DF-217: The installer does not say when it holds back effort entries for new Claude models

**Source phase**: v4.16.13 Phase 2

**Plan reference**: [v4.16.13 plan](plans/v4.16.13-adoption-opus-5-6-guidance.md), sub-task 1.3

**Reason**: a person with a general `xhigh` or `low`, or with a different or cleared level for one model, gets no new per-model entry on upgrade. Claude Code ignores the general level for current models, so those models run at the vendor default, `medium`. The installer keeps the choice but prints nothing.

**Owner**: installer maintainer. **Severity**: low. **Status**: open. **Suggested next step**: print one line that names `/effort` when new entries are held back.

#### DF-218: A per-model `maxEffortLevel` is not treated as an effort choice

**Source phase**: v4.16.13 Phase 2

**Plan reference**: [v4.16.13 plan](plans/v4.16.13-adoption-opus-5-6-guidance.md), sub-task 2.4

**Reason**: the upgrade rule compares `effortLevel` only. A person who set only a cap for one model still receives High for the new models.

**Owner**: installer maintainer. **Severity**: low. **Status**: open. **Suggested next step**: decide whether a cap below the declared level should hold back new entries.

#### DF-219: `nexus-hub init` writes High for every listed Claude model without reading the user's own levels

**Source phase**: v4.16.13 Phase 2

**Plan reference**: [v4.16.13 plan](plans/v4.16.13-adoption-opus-5-6-guidance.md), sub-task 2.4

**Reason**: a new project settings file carries `modelSettings` for every listed model, and the user's own levels are not read first. Which file wins in a running client is not confirmed.

**Owner**: Claude integration maintainer. **Severity**: medium. **Status**: open. **Suggested next step**: test the precedence in the client, then decide whether the project file should carry `modelSettings`.

#### DF-220: An invalid saved effort level holds back new entries without a warning

**Source phase**: v4.16.13 Phase 2

**Plan reference**: [v4.16.13 plan](plans/v4.16.13-adoption-opus-5-6-guidance.md), sub-task 2.4

**Reason**: a value such as `null` counts as a different choice, so an upgrade adds nothing for the new models and does not say why. Holding back is the plan's stated rule.

**Owner**: installer maintainer. **Severity**: low. **Status**: open. **Suggested next step**: add a warning that names the invalid entry.

#### DF-221: The installer and the settings extension start Claude effort at different levels

**Source phase**: v4.16.13 Phase 2

**Plan reference**: [v4.16.13 plan](plans/v4.16.13-adoption-opus-5-6-guidance.md), sub-task 1.1

**Reason**: the installer declares High, and the settings extension starts at Medium.

**Owner**: v4.18.0 T018. **Severity**: low. **Status**: open. **Suggested next step**: choose one starting value in v4.18.0.

#### DF-222: The settings proof tool names older Claude models as current

**Source phase**: v4.16.13 Phase 2

**Plan reference**: [v4.16.13 plan](plans/v4.16.13-adoption-opus-5-6-guidance.md), sub-task 2.5

**Reason**: `scripts/dev/settings_proof_spike.py` has its own model list, and `claude_effort()` cannot read `auto (currently ...)`.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: read the IDs from `claude_model_ids.json` and return the full text.

#### DF-223: The fallback model map was refreshed for one vendor only

**Source phase**: v4.16.13 Phase 2

**Plan reference**: [v4.16.13 plan](plans/v4.16.13-adoption-opus-5-6-guidance.md), sub-task 1.2

**Reason**: the Anthropic column was read on 2026-12-22, but `verified_as_of` stays 2026-10-29 because the other three vendors were not read again. The Cursor model IDs in the plan's routing table are not confirmed either.

**Owner**: model-routing maintainer. **Severity**: low. **Status**: open. **Suggested next step**: refresh all four vendors together and confirm the Cursor IDs.

#### DF-224: A reply that approves a branch deletion and adds a request can still be misread

**Source phase**: v4.16.14 Phase 2

**Plan reference**: [v4.16.14 plan](plans/v4.16.14-git-guard-late-and-combined-approvals.md), sub-task 2.2

**Reason**: the rule accepts a listed verb, up to three describing words, and a listed noun, and it refuses words that could speak about the branches. A short phrase outside those lists could still mean the deletion. The owner accepted this risk on 2026-12-24. The guard compares the commit of every branch before it deletes, so no newer work is lost.

**Owner**: hooks maintainer. **Severity**: low. **Status**: open. **Suggested next step**: add the exact reply to the refused cases in `catalog/hooks/tests/test_git_guard_approve_once.py` when a misreading is reported.

#### DF-225: One-time approval of a blocked git command works only in Claude Code

**Source phase**: v4.16.14 Phase 2

**Plan reference**: [v4.16.14 plan](plans/v4.16.14-git-guard-late-and-combined-approvals.md), sub-task 2.2

**Reason**: the guard blocks on every host, but only Claude Code is verified to show the block message and to deliver the reply and the closing message to a hook. A process of the same user outside a guarded tool call can still forge an entry, which is the boundary recorded as DF-19 in v4.15.

**Owner**: hooks maintainer. **Severity**: low. **Status**: open. **Suggested next step**: verify the same three facts on one more host before enabling it there.

#### DF-226: A yes within 15 minutes can approve a blocked command that the closing message did not mention

**Source phase**: v4.16.14 Phase 2

**Plan reference**: [v4.16.14 plan](plans/v4.16.14-git-guard-late-and-combined-approvals.md), sub-task 1.2

**Reason**: when only one command is waiting and the agent asks about something else, a plain yes in the first 15 minutes still approves the command. This is the behavior since v4.15.28, and the plan kept it, because closing it would refuse approvals that work today. The confirmation names the command, and a new message cancels the approval until it is used.

**Owner**: hooks maintainer. **Severity**: medium. **Status**: open. **Suggested next step**: decide whether a closing message that asks another question should first show the command again.

#### DF-227: A user who always answers after 15 minutes is asked again each time

**Source phase**: v4.16.14 Phase 2

**Plan reference**: [v4.16.14 plan](plans/v4.16.14-git-guard-late-and-combined-approvals.md), sub-task 1.2

**Reason**: for commands other than a branch deletion, a late yes approves nothing and shows the command again. A second late yes does the same. The guard says so every time, but it does not learn that this user answers slowly.

**Owner**: hooks maintainer. **Severity**: low. **Status**: open. **Suggested next step**: decide whether the second approval of the same shown command may have a longer limit.

#### DF-228: Two git commands blocked at the same moment can hide the approval hint of one

**Source phase**: v4.16.14 Phase 2

**Plan reference**: [v4.16.14 plan](plans/v4.16.14-git-guard-late-and-combined-approvals.md), sub-task 2.6

**Reason**: `_write_private` in `scripts/approval_binding.py` uses one fixed temporary file name for each entry. When several calls write the same entry at the same moment, one can fail with a missing file. The guard then keeps that command blocked, but it does not say how to approve it. The next attempt works. The file belongs to approval rounds and was outside this plan.

**Owner**: hooks maintainer. **Severity**: low. **Status**: open. **Suggested next step**: use a unique temporary file name for every write.

#### DF-229: The approval note says "valid 15 minutes" without saying what the time covers

**Source phase**: v4.16.14, found in use after the release on 2026-12-25

**Plan reference**: [v4.16.14 plan](plans/v4.16.14-git-guard-late-and-combined-approvals.md), Definition of Done items 1 and 5

**Reason**: after an approval, `_reply` in `scripts/git_guard_grant.py` answers "You approved this exact git command once (valid 15 minutes)". That is the time the agent has to run the command. The block message in both guard scripts gives a different time: a branch deletion that was shown can be approved for 24 hours. Both statements are correct, but side by side they read as a contradiction, and the first real branch deletion approved with v4.16.14 was reported as a possible fault. The limits themselves work: the installed file equals the release, and 16 timing tests passed on 2026-12-25.

**Owner**: hooks maintainer. **Severity**: low. **Status**: open. **Suggested next step**: with the next guard change, replace "valid 15 minutes" with words that name the limit, such as "the agent must run it within 15 minutes", and check the new words in `catalog/hooks/tests/test_git_guard_approve_once.py`.

#### BG-31: The Windows installer stops when more than one Python is on the PATH

**Source phase**: v4.16.14 Phase 2

**Plan reference**: [v4.16.14 plan](plans/v4.16.14-git-guard-late-and-combined-approvals.md), sub-task 2.9

**Reason**: `scripts/installer.ps1` keeps every match of `Get-Command` when it chooses the launcher for the `psutil` check. With no `py` launcher and two or more `python.exe` files on the PATH, for example in an active virtual environment, the paths become one string, and the installer ends with `is not recognized as the name of a cmdlet`. The code has shipped since v4.15.16. The full gate found it on 2026-12-24 in five installer tests, which pass with one Python on the PATH. QG-30 lists four of these tests as a limit of the maintainer PC; this entry names the cause. This plan did not change the installer, so the repair was left out.

**Owner**: installer maintainer. **Severity**: medium. **Status**: open. **Suggested next step**: keep only the first match (`Select-Object -First 1`) and add a test with two Python folders on the PATH.

#### BG-32: The local gate runner can stop while it prints a failure on Windows

**Source phase**: v4.16.14 Phase 2

**Plan reference**: [v4.16.14 plan](plans/v4.16.14-git-guard-late-and-combined-approvals.md), sub-task 2.9

**Reason**: `scripts/ci/run.py` prints the output of a failed step with the console encoding. When its own output goes to a file, Windows uses cp1252, and one character outside that set raises `UnicodeEncodeError`. The remaining steps do not run, and the name of the failed test is lost. The hosted jobs are not known to be affected.

**Owner**: CI maintainer. **Severity**: low. **Status**: open. **Suggested next step**: print with `errors="backslashreplace"` and add a test with a cp1252 output file.

#### QG-31: One Windows test needs Python 3.12, while CI and the local gate use 3.11

**Source phase**: v4.16.14 Phase 2

**Plan reference**: [v4.16.14 plan](plans/v4.16.14-git-guard-late-and-combined-approvals.md), sub-task 2.9

**Reason**: `test_source_and_windows_junction_resolve_source_native_helpers[junction]` in `tests/test_reporting_runtime_delivery.py` calls `Path.is_junction`, which exists only since Python 3.12. With Python 3.11 on Windows it ends with an `AttributeError` before it checks anything. All 13 tests of the file pass with Python 3.12. This plan did not change the file.

**Owner**: CI maintainer. **Severity**: low. **Status**: open. **Suggested next step**: detect the junction with a helper that also works on Python 3.11, such as `_is_junction` used by `tests/integrations/test_copilot_hermes_native.py`.

#### DF-243: The stored confirmation is no barrier against a process of the same user

**Source phase**: v4.16.15 security review

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-codex-follows-panel.md)

**Reason**: a process running as the same Windows user can read and write the editor's secret storage and so add a confirmation of Fast or a looser approval mode, which the next window signs. The guard hooks do not block that access. Decision record: [one confirmation kept](../../../decisions/proposed/policy/2026-12-23-one-confirmation-kept-until-the-value-changes.md).

**Owner**: settings maintainer. **Severity**: medium. **Status**: open. **Suggested next step**: decide whether to accept this, or to keep the confirmation in extension host memory only (a second confirmation after an editor restart).

#### DF-244: A mode chosen in Codex's menu before a chat's first turn is recorded only in part

**Source phase**: v4.16.14 second security review (item E); changed by the blank-chat pick rule (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-codex-follows-panel.md)

**Reason**: a `thread/start` without a mode name that states built-in values stricter than the panel is recorded as that chat's pick, with or without a name shown (rig runs on bec3edd2f and 0583c1149, build 26.1215.41732, and a stand-in; the recording itself was not run in the editor, and build 26.1218.51550 is not measured). The webview's own request was not seen directly: that it states the name when the menu is not used is inferred. What is left:

- A pick looser than the panel on `thread/start` is held to the panel, because internal threads and a composer without a loaded default can state values too. A looser pick takes effect only when made after the first message.
- If the composer sends an older saved Ask, or a stricter value from `config.toml`, without a name, that new chat stays on it until the next panel choice, although the person did not use the menu. The chip says what runs. The rig saw this only with a stricter value in `config.toml`; after a window reload or editor restart, 0 of 11 new chats stated a saved Ask.
- A window that keeps an old config answer, read during a change to a stricter mode, can later start chats on the stricter values until the next panel choice. This errs only on the strict side, and the chip shows it.
- A chat started under an older "Nexus Manual" runs its first message as Manual. A pick of Ask made before that message states the same values and cannot be told apart, so it is not recorded and the chat follows the panel. The same holds for an older "Nexus Auto" that started as Ask, for a pick made between the start and the first turn.
- When the panel changes while a `thread/start` is unanswered, a stricter saved value stated on that chat's first turn is stored as a pick.
- A helper thread is left out when it is `ephemeral` or states a thread source other than `user` (read from build 26.1215.41732, not run). A helper with neither mark that states stricter values would store a pick for a chat nobody opens. A menu pick made in a composer that sends another thread source is not recorded.

**Owner**: settings maintainer. **Severity**: medium. **Status**: open. **Suggested next step**: run the blank-chat pick in the rig on this change, and measure build 26.1218.51550.

#### DF-245: A removed editor whose data folder remains still receives a looser approval mode

**Source phase**: v4.16.15

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: the engine treats Cursor or Antigravity IDE as installed when its user-data folder exists, and an uninstall usually keeps that folder. A looser mode written then waits for a reinstall. No cheap sign of the program itself holds everywhere: it can be installed per user, per machine, to a chosen folder, from a portable archive or AppImage, so a path check would miss real installs and skip a stricter or confirmed change. A stricter write there is harmless, and a looser one still needs the card click.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: decide whether a per-platform program check is worth it for looser values only.

#### DF-246: A rule the person deletes and adds again is still treated as Nexus Hub's

**Source phase**: v4.16.15 security review

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: the record says Nexus Hub added `command(*)` to Antigravity's ask list. If the person removes it and later adds the same text, nothing in the file tells the two apart, so leaving Manual removes it. A file time or hash would also change for unrelated edits. A pick that writes after the removal ends the claim.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: none unless Antigravity adds an owner field to rules.

#### DF-247: On a managed machine a saved read-only pick can lose to the "Nexus Manual" label

**Source phase**: Codex mode name and pick review (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: the Codex menu (webview builds 26.1215.41732 and 26.1218.51550, read from the code) drops read-only whenever an automatic mode is allowed. Where managed requirements rule those modes out, read-only stays in the menu and can be picked. In a new tab, a pick held in the older per-host map is ignored when the default permissions profile is a custom one such as "Nexus Manual", so the label can win over it. The managed limits themselves still apply.

**Narrowed**: the label is no longer added once the server's profile list reports its base profile as not allowed. What remains: a config read answered before the first profile list still names the label until the next read, and a requirement that limits only the approval policy or the reviewer, not the profile, is not seen, because the label code does not read managed requirements.

**Unverified**: no managed machine was run; that such a machine reports the profile with `allowed: false` in the list was not observed; which of the two stored keys the current menu writes was not traced.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: check on a managed machine that offers read-only, then decide whether the label should read the managed requirements.

#### DF-248: Another chat's mode chip can read looser than what that chat runs

**Source phase**: Codex mode name and pick review (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: the Codex webview applies a pick made in one chat to the next turn of every open chat. The relay holds each other chat to the value it chose itself, or else to the panel's, so that chat runs the stricter value while its chip can still show the looser one. The relay changes requests only and does not rewrite the chip.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: revisit if the client keeps a pick per chat; confirm the chip's behavior in the real-client rig.

#### DF-230: A spread pick takes the place of a chat's own custom permissions profile

**Source phase**: Codex mode name and pick security review (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: chat B picks the person's own custom profile from Codex's menu, then a Full access pick made in chat A reaches B's next turn. B loses its profile. Under a Manual panel the turn is sent with `:workspace` only if the server does not report B as `readOnly`; if it does, B is held to read-only. Under a Fully automated panel B can run with full access unless the server reports a stricter value. The relay holds a chat only to values of known strictness, and a custom profile has none. Released versions let the spread value through as well (read from the v4.16.13 relay code, which leaves a chat alone once its turn value changes).

**Not built**: putting the raw profile name back would overwrite a stated value with one of unknown strictness, so a stricter spread value such as `:read-only` could be loosened. Guarding that needs its own exception to the rule, plus clearing and lowering for the stored name.

**Narrowed**: a profile selection in the webview states only `permissions`, no approval policy. B's own settings update with a custom profile therefore ends only B's sandbox pick: at once where that pick is looser than the panel's, also when the answers arrive in reverse order, and otherwise once the server accepts the update. A policy pick stays. After Full access and then a custom profile in B, a Full access pick spread from A to a Manual panel runs B with `never` and `:workspace`, or with read-only where the server reports that. A turn alone that states a custom profile changes no recorded pick.

**Owner**: settings maintainer. **Severity**: medium. **Status**: open. **Suggested next step**: confirm the sequence in the real-client rig, then decide how a chat on a custom profile should be held.

#### DF-231: A fork of a read-only chat becomes Manual

**Source phase**: Codex mode name and pick security review (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: a fork gets a new chat id, and the values the source chat chose are not carried to it, so the fork itself starts as Manual: the client states no permissions on the fork request and the relay does not adjust forks. Carrying the chosen values over would fix only later turns. Recorded as reported by the review; the client's fork request was not observed here. If the client does state a reviewer on a fork, the relay does not correct it, so a fork that states "Approve for me" under a confirmed "Fully automated" panel would keep that reviewer; under Manual the person reviews (security review of 152b63b9f, low).

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: decide whether the relay should set the permissions of the fork request itself; carrying the chosen values over with the pick record covers later turns only.

#### DF-232: A refused retry can leave a chat's server setting looser than the panel

**Source phase**: Codex approval security review (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: when a chat is reported looser than the panel, the relay retries once per chat and panel choice; the limit starts again when the chat is resumed or the relay reconnects. If that retry is refused, the chat's server setting can stay looser than the panel, and the panel does not count the chat as set. The same result follows when the retry is accepted and the server then reports the looser value again. A turn is still tightened, whether it states its values or omits them, where the chat's value is on record. It is not tightened for a chat the relay has no record of, for a custom (granular or external) value, or for a value a person picked in the chat. A turn that states nothing and carries a mode field the relay does not know is not tightened either.

Two answer orders can also leave a wrong record. Neither has been seen with the real client.

- A client turn that states Ask is sent, then the relay's update to Full; Full is answered first and the turn second. The record says Ask while the server holds Full, so after a move to Manual a turn that states nothing is not tightened until the server next reports the chat.
- A turn that states only one of policy and sandbox lets a relay answer that arrives later overwrite both. With a relay update to Manual and a menu pick that states only a looser policy, the record says Manual while the server is looser. A turn that states no reviewer also drops the relay's reviewer from the record.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: observe in the real-client rig whether the server ever refuses such an update. For the two orders, the smallest fixes: when the relay's update is accepted, delete the fields it states from the client requests still unanswered; and when a turn is accepted, remove from an earlier relay update only the fields that turn stated.

#### DF-233: A Nexus mode name can stay in Codex's stored automation permissions

**Source phase**: Codex mode name on open chats (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: the webview's `heartbeat-thread-permissions-by-id` store copies a chat's `activePermissionProfile`, so it can hold "Nexus Manual", "Nexus Auto" or "Nexus Fully automated" (read from build 26.1215.41732, not run). With the relay running, a replayed name is turned into Codex's own values and never runs looser than the panel. After Nexus is removed, the server would receive a profile name it does not know; the automation is expected to fail, which was not observed. The relay goes on translating a name it has shown, also when a profile of that name is then written to config.toml: until the relay restarts, the person's profile of that name is not used, a request that selects it runs read-only (it may allow less than the panel), and a config write through the relay that defines it is dropped.

A profile of the person's own with exactly a Nexus name, defined after that name was shown, starts a new chat read-only, but the relay then treats the chat as following the panel and sends the panel's mode, never more than the panel and its grant (security review of d666f6792, low).

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: in the real-client rig, store an automation from a named chat and replay it with and without the relay.

#### DF-234: What the mode name on an open chat does not cover

**Source phase**: Codex mode name on open chats (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: read from the webview code and a stand-in, none of it run in the editor.

- A chat whose settings do not equal the panel's mode keeps Codex's own label and stays subject to the saved pick.
- A name is taken off a chat opened by a start, resume or fork answer with a settings message that carries no collaboration mode. That the webview accepts such a message was not observed.
- A second turn that still states the saved pick after a new panel choice is not sent the panel's value again.
- A name stays on a chat while the chat runs that mode, also after the panel moved to another mode or the grant ended; with no panel mode it is taken off. A turn that carries it runs the stricter of that mode and the panel's, under the panel mode's grant, and Manual without one, so until the server reports the new values the chip can read looser than that turn. A saved pick stated on a later turn counts as a pick in that chat only where it differs from the values the chat last stated.
- An empty chat that was open during a change to a looser mode runs its first message in the stricter of the two modes and follows the panel from then on. After a change from Auto to "Fully automated" that first message can run as "Ask for approval", because the client reads the new reviewer on send but keeps the old name (measured on build 26.1215.41732). Its label is the old one until that first message is sent.
- A chat that shows "Nexus Manual" keeps that label while the relay's update to a looser mode is unanswered, so for that round trip the label can be stricter than what the server holds.
- A `thread/settings/update` that carries a mode name still records a pick, and so does the Nexus entry in Codex's own menu, which the client sends as such an update (measured on build 26.1215.41732). The chat then runs the right mode, but its label says "Approve for me" under Auto and "Full access" under "Fully automated" until the next panel choice. After a change to Manual the old label stayed for 0.78 seconds, with no message running in that time. A pick can today be cleared only by a panel choice.
- A server that applies an update of the relay's but never answers it can leave a label stricter than what runs until its next report.
- Under a confirmed "Fully automated" the relay leaves the reviewer a chat states, or holds, as it is, since nothing is asked. "Approve for me" picked there runs as such. A chat where Ask was picked keeps the person reviewing. The cost is on the strict side: a resume after a reload that states "Approve for me" before the relay has a record of the chat gets the person as reviewer.
- A turn that states nothing keeps what the server holds, so after a grant ends it still runs the old mode.
- A fork does not inherit the name its source chat shows from an earlier panel mode.
- A panel choice clears a chat's pick. A chat that already has the new values is then named at once, with a settings message of the relay's own; a chat whose pick is newer than the choice, or whose update from the relay is unanswered, gets no name this way, though a later server report can still name it "Nexus Manual" when its values are Manual's.
- A turn or a resume of a chat the relay has no record of is filled with nothing, so it runs what the server holds, also when the panel is stricter.
- A client without the experimental API gets no update from the relay, so its open chats are never loosened.
- `thread/startAeon` is read as `thread/start` and `turn/addUserMessage` as `turn/start` (request shapes read from builds 26.1215.41732 and 26.1218.51550, neither run). A user message answered `steered` or `duplicate` records nothing.
- A name states the approval policy, the reviewer and the kind of sandbox, not the folders that can be written. A chat with further writable folders (a window with two or more folders, or the person's configuration) is named like any other, as Codex's own label "Ask for approval" does not mention them either. A named chat no longer keeps extra writable roots from its saved permissions at resume when the server reports no profile, and a turn does not refresh its workspace roots from the editor's environment unless an additional root is missing.
- Network access from the person's configuration is not compared: the name says nothing about it.

**Owner**: settings maintainer. **Severity**: medium. **Status**: open. **Suggested next step**: run the saved-pick cases, a window reload and an added workspace folder in the real-client rig.

#### DF-235: Short redraws of the permission chip in a new chat

**Source phase**: Codex mode name on open chats (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: seen in the real-client rig on bec3edd2f, before the change that keeps a name while the chat runs its mode (52ac1aedb); the cause was not established.

- "Ask for approval" for 31 to 75 ms in new chats during the first send.
- "Full access" for 27 to 63 ms in new chats during the first send (60 to 188 ms in an earlier batch).
- "Custom" for at least 212 ms in the first chat after an editor start.

Measured again on 2026-12-27 (c1198cf8b) in five of the 16 gate groups: "Ask for approval" for 32 to 77 ms in four chats where nobody picked it, "Full access" for 34 to 224 ms, and an empty chip for 25 to 237 ms. The turns behind the four "Ask for approval" redraws ran in the mode the panel had set.

Measured once more on 2026-12-27 (2d950b38e): "Ask for approval" for 33 to 181 ms in four chats where nobody picked it. The 181 ms redraw was in a new chat that ran with full access, the mode set in the panel. One run does not show whether the change or the computer's load made it longer.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: record the messages the webview gets during a first send and match them to the redraws.

#### DF-236: Two later simplifications of the Codex relay's chat record

**Source phase**: Codex mode name on open chats (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: left for later to keep the release change small. Keeping the two records apart can leave one of them wrong: see the answer orders in DF-232.

- A chat's values are recorded twice (policy, sandbox and reviewer, and the settings view), and each path that changes one must change the other. They could become one record.
- The `again` flag, which sends the panel's value once more after a turn that carried a saved pick, is its own path beside the other ways an update is retried. It could be folded into them.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: simplify after this release, with the current tests unchanged.

#### DF-237: Further time cuts between a panel choice and the open chats

**Source phase**: timing of a panel approval choice (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: two small cuts ship now (the panel skips the version read-back, and the relay watches the published choice). The larger ones change reviewed behavior and need their own review. All sizes are estimates; no time was measured.

- A stricter choice is already published to open chats before the settings are written. If that write then fails, open chats stay on the strict side while the panel shows the saved value.
- Publishing Manual at the confirmation of a looser choice: about 15 to 25 product lines, security-sensitive. It has a queue risk: a publish made outside the job queue can be overwritten by an earlier, slower, looser job until the Manual job runs, so it needs a guard. A failed write would also need the error text to add "Open chats were set to Manual; the saved setting was not changed", which does not exist today.
- A signal from the engine once the choice is sealed, so the panel need not wait for the process to end: about 30 to 40 product lines. It changes the reviewed rule that a grant is signed only after the write succeeded.
- An engine process that stays running, to avoid starting Python for each call: a large change.
- No automated test proves the 150 ms watch in a running relay: a safety hook refused the test that writes the published target. The real-editor gate measures the effect.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: log five points in the real-editor gate (preview finished, confirmation, engine exit, choice published, chat updated), then decide from the measurements.

**Added on 2026-12-27 (security review pass 31, commit 2774c170c)**: `Nexus Hub: New Codex Agent` no longer waits for a settings read, like the title bar button. A chat opened right after a stricter choice can start before the relay has that choice, and a message sent in that gap runs in the mode confirmed before, never in a looser one. The relay then applies the stricter mode to the open chat. Found by reading the code; the length of the gap was not measured.

#### DF-238: A failed publish of a stricter approval mode leaves open chats on the looser one

**Source phase**: review of the timing change (2026-12-24)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: on Windows the rename over the published target can fail while another process has the file open. Partly fixed in v4.16.14; the behavior is older (v4.16.12 and v4.16.13 publish the same way). It was found by reading the code and has not been observed.

- Fixed: the rename is tried five times over 100 ms, on the spot, so no retry is left pending. If all five fail, the revoke of a stricter choice still runs, the settings are still written, and the panel says "Open chats could not be updated and keep their earlier mode." A looser choice that cannot be published loosens nothing.
- Still open: a revoke does not make an open chat stricter. The published target still names the looser mode, the chat matches it, and the relay sends nothing, so a chat on full access stays there, through its next message too, with no time limit. Choosing the stricter mode again publishes again.
- Still open: if the settings write also fails after the publish failed, the panel shows only the write error. The grant was already revoked by then, so new chats no longer get the looser mode, while open chats keep it.
- Still open: a publish that fails in the background check of confirmations (`src/liveEffort.ts`) is not reported and not tried again.
- Not tried: the on-the-spot wait (`Atomics.wait`) in a real editor's extension host.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: decide whether the relay should tighten a chat when its grant is revoked.

#### DF-239: Codex keeps one approval choice for all chats on a computer

**Source phase**: real-editor check of the final code (2026-12-24, build 26.1215.41732, 152b63b9f)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: Codex saves the choice made in its own menu once per host, not once per chat (key `agent-mode-by-host-id`, read from the webview code). The latest choice made in any chat therefore reaches the others. Measured with the panel on "Fully automated":

- Ask chosen in unsent chat A, then "Approve for me" chosen in unsent chat B: A shows and runs "Approve for me". The first choice in A is lost before its first message, so the relay has nothing to keep.
- Ask chosen in chat A and a message sent, then "Approve for me" chosen in chat B: A still asks the person on its next message, also after a window reload, but its label says "Approve for me".
- Ask chosen in a single unsent chat holds for both messages sent, with the right label.

The same comparison without Nexus Hub was run on 2026-12-25 and settled nothing: in four runs, with no message sent, a pick in Codex's menu changed no label, not even in the chat it was made in. Both views showed "Finish Windows setup to continue", which may be the reason. So that Codex alone behaves this way rests on the code reading. Related: DF-244 (choices made before the first message) and DF-248 (another chat's label).

**Owner**: settings maintainer. **Severity**: medium. **Status**: open. **Suggested next step**: finish the comparison without Nexus Hub, and revisit when Codex keeps a choice per chat.

#### DF-240: Two small keyboard-focus leftovers in the settings panel

**Source phase**: security review of the panel focus fix (2026-12-25, pass 26, commit 9648250a3)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: Both only affect where the keyboard is when a person returns to the panel. Neither can approve a card or loosen a mode.

- A card closes while the person is elsewhere: on return, focus is on the page body instead of the control that opened the card.
- The person returns through another control: an older remembered control stays stored and can get focus on a later return.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: with the next change to `media/panel.js`, remember the opening control when a card closes unseen, and clear the remembered control on every return.

#### DF-241: Uninstalling the settings extension leaves Fast mode, effort and approval mode in the tools' settings

**Source phase**: security review pass 29 and the measurement that followed (2026-12-26)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: the panel saves each choice in the tool's own settings so that new sessions follow it, and the uninstall script does not undo them. Fast mode was measured with Claude Code 2.1.358 in the test profile with a stand-in model server, one run each:

- Fast on in the panel writes `fastMode: true` to Claude Code's `settings.json` about 0.7 seconds after the click. `/fast on` writes it too, and `/fast off` removes it.
- After an uninstall with Fast on, a new chat still sent its message at Fast speed 4 minutes later and more than 15 minutes later, which is past the lifetime of a confirmation.
- A Claude Code process started without the relay also runs Fast when the file says so.

Codex keeps Fast as well. Measured on 2026-12-26 in the test profile with the build of f8b60bcca and a stand-in model server, one run: after an uninstall with Fast on, `config.toml` still held `service_tier = "fast"`, and the next message was sent on the `priority` tier. Each tool can still turn it off: clearing Fast in the model menu of a Codex chat removed the entry and the next message ran at standard speed, and so did the message after `/fast off` in Claude Code.

The same run found the other choices still in the files after the uninstall: the effort values in Claude Code's `settings.json`, and `model_reasoning_effort` and `approvals_reviewer` in Codex's `config.toml`. Whether "Nexus-Hub: Undo vendor changes" resets any of the three was not checked.

**Owner**: settings maintainer. **Severity**: medium - Fast mode costs more, and a looser approval mode stays in force. The values are the person's own choices, and the README names them. **Status**: open. **Suggested next step**: let the planned "Remove Nexus changes" action put back the values from before Nexus Hub, and offer it before an uninstall.

#### DF-242: Rare timing cases around `/fast on` in a new Claude Code chat

**Source phase**: security review passes 29 and 30 (2026-12-26, commits a84f67d62 and 771161440)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: since v4.16.15 a new chat opened with Fast on gets `/fast on` once, so that it shows its Fast sign. The review found four cases by reading the code. None was reproduced.

- **Fast off during `/fast on`:** when the person turns Fast off while the command runs and closes that chat before the relay sends `/fast off`, Claude Code's settings file can keep Fast on. Chats through the relay normally still start at standard speed; terminal sessions, and chats that run without the relay, would run Fast.
- **A message written while `/fast` runs:** if Claude Code never ends that message with a result of its own, a later Fast off waits for the next result, so one more turn can run at Fast speed.
- **An answer later than 9 seconds:** a late `/fast` answer can end the relay's record of a running turn, so `/fast off` can be sent into that turn.
- **Fast off outside the panel:** when the panel says on and the person runs `/fast off` in a terminal, the next new chat in VS Code saves Fast on again.

**Owner**: settings maintainer. **Severity**: low. **Status**: open. **Suggested next step**: a few seconds after Fast off, let the extension read Claude Code's settings file again and write off if it still says on; measure whether Claude Code can answer `/fast` and a message together.

#### DF-250: The daily vendor canary on main has failed every day since at least 2026-12-13

**Source phase**: v4.16.15 integration, review of the scheduled runs (2026-12-27)

**Plan reference**: [v4.16.15 plan](plans/v4.16.15-settings-editor-agent-approvals.md)

**Reason**: every one of the 15 newest scheduled runs failed, from 2026-12-13 to 2026-12-27, so a real vendor break would not stand out. In [run 52104653072](https://github.com/bendourthe/Nexus-Hub/actions/runs/52104653072) three causes are visible:

- **README counts:** the `catalog-counts` promise fails on Linux and Windows. The promise registry already lists a count difference between the two READMEs as its known gap.
- **One settings test on Windows:** `codexHistory.test.ts` builds a relative `CODEX_HOME` with `path.relative`. The runner keeps temporary files on drive C and the checkout on drive D, so the result is an absolute path and the test fails. The product code is not at fault.
- **Codex command line on Windows:** the protocol check of Codex 0.180.0 fails there and passes on Linux. The cause is not known. The install and platform rows are marked failed as a result, because each needs every tool check to pass.

**Owner**: canary maintainer. **Severity**: medium. **Status**: open. **Suggested next step**: make the test use a fixed relative path, correct the README counts, and record the error text of the Codex check so that its cause can be read.
