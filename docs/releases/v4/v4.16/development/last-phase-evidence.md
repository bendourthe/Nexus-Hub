# v4.16.2 Last-Phase Evidence

Plan: [`v4.16.2-adoption-agent-experience-and-harness-economics.md`](../plans/v4.16.2-adoption-agent-experience-and-harness-economics.md). Revision under review: the `feat/v4162-agent-experience` branch tip after Phase 6. Phase 1 to 5 session histories: `history/v4.16.2/phase-1.md` to `phase-5.md`.

## Architecture refactor

Scope: artifacts this plan touched. Detector output:

```text
$ python scripts/check_docs_retention.py
  docs retention: nothing due for archival (current v4.15, threshold 1 minors)
  closed-minor archival: nothing due (no qualified minor holds active plans/comparisons)
$ find <touched skill dirs> docs/disclosures docs/decisions -type d -empty
(no output: no empty directories)
$ python scripts/check_agentskills_conformance.py   -> RESULT: PASS (0 errors, 340 skills scanned)
```

Result: no change. No file was moved, merged, or deleted. The one structural addition is the new living root `docs/disclosures/`, which holds a single register and was accepted by `tests/skills/test_docs_lifespan.py` and `test_docs_lifespan_phase3.py` (10 passed).

## Known-gaps reconciliation

`docs/releases/v4/v4.16/known-gaps.md` is coordinator-owned in this run, so the entries below are handed to the coordinator in the worker report rather than written here. Disposition of each item the plan required:

| Item | Disposition |
|---|---|
| Logged-in-session verification gap in `browser-testing-with-devtools` (`re-partial`, deferred from 5.1) | Carried: owner catalog maintainer, next step a separate design pass; the local starting point is a separate browser profile driven by an already-present automation library, not a new daemon |
| Third-party skill-directory precedence question (deferred from 5.1) | Carried: owner catalog maintainer, next step to decide in a later plan |
| `v4.13.0` dependency recorded by 2.1a | Closed: `v4.13.0` landed (34 of 34 tasks, archived, with a byte-exact rollback in `continuous-learning`) |
| Struck DoD item 2 | Not applicable: Phase 2 ran, so DoD item 2 stays |
| `v4.16.1` aggregate test absent (`tests/skills/test_rule_ownership_and_distribution.py`) | Carried: the moved model-routing assertion lives in `tests/skills/test_skill_contracts.py`; the `v4.16.1` owner folds it into the aggregate test |
| `v4.16.1` calibration clause absent (`catalog/style-guides/report-output-contract.md`) | Carried: `model-routing` states the advisory finding once itself; a later calibration clause converts it to a citation |
| `DISC-0001` release-note line owed | Carried: the `v4.15.1` release note records the decision to build no runtime but does not name the contradicting profile claim; add one line under the already-distributed rule |
| 19 stale CONTRADICTION findings in the real queue (for example `queued` with every task checked) | Carried: owner plan-queue maintainer; the enumerator now surfaces them, nothing was changed |
| 19 legacy free-text status values reported as unrecognized | Carried: a later plan may normalize them; the enumerator warns and never coerces |
| Cost per merged pull request has no local spend source in this repository | Carried: a future plan could add a local spend export; not scheduled |

Other `docs/**/known-gaps.md` files were not edited (coordinator-owned).

## Living docs architecture

```text
$ python scripts/validate_decision_records.py
  157 decision record(s) OK
$ python catalog/skills/documentation/technical-documentation/scripts/check_handbooks.py --root .
  "errors": [], "status": "pass"
```

Both decision records are filed and pass the strict header and the four required sections: `docs/decisions/implemented/policy/2026-12-16-persistent-learned-knowledge-ownership.md` (2.1b) and `docs/decisions/implemented/policy/2026-12-16-agent-behavior-disclosure-ownership.md` (3.1). The handbook refresh procedure in `handbook-refresh.md` was followed: the freshness check reports no stale handbook and none of its inputs changed in this plan. No `docs/testing/` or `docs/validation/` was created.

## Git-tree hygiene

```text
$ python scripts/check_release_preconditions.py --branches --repo-settings
  0 item(s) would be removed by cleanup_merged.py --apply; the rest are kept
  Reporting only -- nothing was deleted.
  OK: delete_branch_on_merge is enabled
  NOTE: the repository description disagrees with README.md: hooks: description says 40, README.md declares 43
```

Report only; no branch was deleted. The repository-description note is a pre-existing, hand-maintained surface outside this plan.

## CI/CD coverage

`cicd-architect` existing-pipeline comparison, scoped to what this plan changed.

| Field | Observed |
|---|---|
| Provider | GitHub Actions; `.github/workflows/` untouched (`git diff --name-only <base> HEAD` lists no workflow) |
| Repository-native profiles | `scripts/ci/profiles.py` gained one test path, `tests/validators/test_plan_queue_status.py`; the partition guard tests (`tests/validators/test_ci_partition_proof.py`, `tests/ci`) pass (381 passed, 1 skipped) |
| Other tests | New files under `tests/skills/` are collected by the `repo-tests-skills` directory target |
| Event separation, runner selection, aggregate required check, permissions, action pinning, caching, concurrency, path scoping, artifact retention, reports, deployment boundaries, failure recovery | No change and no finding: no workflow, permission, secret, or required-check file was edited |

Installer cross-parity: justified no-op by direct inspection.

```text
$ git diff --name-only cf919a60a HEAD | grep -E "installer"
(no output)
```

Neither `scripts/installer.sh` nor `scripts/installer.ps1` was touched. New bundled scripts sit inside skill folders (`continuous-learning/scripts/learning_ledger.py`, `ai-agent-governance/scripts/audit_disclosure_register.py`, `product-pulse/scripts/pulse_throughput.py`), and both installers copy skill trees recursively. No new `scripts/<name>.py` was added.

## Tier 3 deep pass

### Tier 3 blast-radius verdict

- **Verdict**: run
- **Diff evidence**: distributed catalog skills changed (`model-routing`, `continuous-learning`, `ai-agent-governance`, `agentic-endpoint-hardening`, `product-pulse`, `implementation-plan`, `plan-queue-assessment`), new bundled scripts, a registry description in `data/skills.json`, and a repo script (`scripts/enumerate_plan_queue.py`)
- **Reason**: triggers 3 (distributed catalog content, registries) and 5 (skill contract changes) apply
- **Ambiguity check**: none

Inventory and results, exercised at the final revision with real entry points (driver output quoted):

| Feature | Source | Real boundary | Observed result |
|---|---|---|---|
| Advisory-role caution, no ratio table | Phase 1, T033, T004 | `model-routing/SKILL.md` and `model-map.py score` | `{"tier": "standard", "effort": "medium", "verification_effort": "medium"}`; unmeasured rule present; ratio table False; caution count 1 |
| Reject restores bytes, knowledge persists, block, confirmed prune | Phase 2, T007 to T009 | `learning_ledger.py` CLI | propose exit 0; reject exit 0; `bytes restored: True`, `knowledge kept: True`; check exit 3 `blocked`; unconfirmed prune exit 2 `refused: prune removes content and needs --confirm`; confirmed prune exit 0 |
| Disclosure register audit | Phase 3, T012, T013 | `audit_disclosure_register.py` | real register: exit 0 `register ok`; fixture with an open row past its deadline: exit 1 `FAIL: DISC-9: open past its ready deadline (2026-10-09) with no publication or recorded reason` |
| Status vocabulary and CONTRADICTION | Phase 4, T015 | `enumerate_plan_queue.py` on a fixture | exit 0; `CONTRADICTION v9.1.0 fixture: declared complete but 1 task line(s) are still open` |
| Cross-harness rule | Phase 4, T018 | `AGENTS.md`, `guides/reference/CROSS_HARNESS_AUTHORING.md` | author-test sentence present: True |
| Remote-install case study | Phase 5, T020 | `agentic-endpoint-hardening/SKILL.md` | live URLs outside a data block: `[]`; named products: `[]` |
| Throughput metrics | Phase 5, T021 | `pulse_throughput.py` on this repository | 154 merge-commit pull requests, cycle time median 1.7 hours (`ok`); cost `unavailable`; automation percent `unavailable` with the attribution reason |

Plan audit: no feature was left without a row. The test suites cover the same behaviors with rejecting controls (see Full-suite testing). Terminal result: clean, with the findings listed under Known-gaps reconciliation carried and none left unrecorded. Global iteration budget not consumed.

## Goal-vs-codebase review

Goal restated: Nexus-Hub reasons about harness cost as a named routing concern, keeps what it learns when a learned artifact is discarded, has a reachable process for reporting agent behavior that contradicts its own distributed guidance, and declares plan-queue membership rather than leaving it undeclared.

1. (DoD 1) The `model-routing` procedure, asked about an unmeasured model, returns the explicit result: step 2 of `### Harness cost concern` reads "return `unmeasured for this model; verify before assuming`". No `N.NN x` ratio exists in the body (driver: ratio table False). The harness concern, the benchmark-reading rule, and the cost-with-quality rule predate this plan (commit `a28fea345`) and were verified, not rewritten. The advisory-role caution is added once at Step 3.
2. (DoD 2) `v4.13.0` landed, so the reject-then-inspect sequence applies. Run on a scratch tree: bytes restored, knowledge entry and ledger line survive, the rejected approach is blocked. The STOP path did not run, so exactly one branch holds.
3. (DoD 3) The trigger is the `ai-agent-governance` description ("disclose agent behavior", "report agent misbehavior", "agent behavior contradicts our skill") plus the section "Agent-Behavior Disclosure". A lane deadline expires into publish-or-record-why: the audit exits 1 on an open row past its deadline (fixture above).
4. (DoD 4) The enumerator printed CONTRADICTION for a `complete` plan with an open task. `plan-queue-assessment` still says "Do not infer membership from counts." and now says a CONTRADICTION never decides membership. Declared status now reported for the untagged plans; two shipped plans (`v4.15.0`, `v4.15.1`) remain undeclared by design. The plan's 14-name list had drifted (see `history/v4.16.2/phase-4.md`) and its status vocabulary was replaced by the repository's existing one.
5. (DoD 5) `AGENTS.md` states the author test ("would this still be correct on a model without that problem?"), not only the prohibition.
6. (DoD 6) The hardening skill names no external organization or product and has no live remote-host URL outside a data block; the pulse metrics produced a real number (154 pull requests, 1.7 hours).
7. (DoD 7) This file carries every required section.

Result: the Goal landed. Deviations recorded, none blocking: the status vocabulary (existing set kept), the backfill list drift, and the `v4.16.1` dependencies absent in this worktree.

## Human testing

Checks only a human can judge:

- Read the Phase 1 harness guidance and judge whether it would change a real routing decision when most model-map cells are unmeasured.
- Read the Phase 3 process and judge whether the `v4.15.1` case would actually have been caught and filed by it, and whether the toward-disclosure tie-break feels right for ordinary bugs.
- Read the Phase 5 case study and judge whether it teaches the pattern without being identifiable.
- Read the Phase 2 ledger reference and judge whether an author would find it before re-proposing a rejected approach.

## Full-suite testing

Local gate after merging `origin/develop` into the branch: `python scripts/ci/run.py --profile fast` passed (20 of 20); `python -m pytest tests/ci -q` 362 passed; after the review fixes `tests/skills/test_persistent_knowledge.py` 25 passed, `tests/skills/test_product_pulse_metrics.py` 27 passed, `tests/skills/test_agent_behavior_disclosure.py` 13 passed, and `tests/validators/test_plan_queue_status.py` passed. The full profile runs on the integration pull request (QG-28).

Local gate run by this worker at the Phase 6 revision:

```text
$ python scripts/ci/run.py --profile fast
```

First run: 19 passed, 1 failed (`check_american_spelling`, the word "licence" in the new case study). Fixed, then re-run: `PASS: 20 passed, 0 failed, 0 skipped, 0 advisory in 29.9s`, exit 0.

Focused tests run by this worker:

| Command | Result |
|---|---|
| `python -m pytest tests/skills/test_skill_contracts.py tests/skills/test_persistent_knowledge.py tests/skills/test_agent_behavior_disclosure.py tests/skills/test_product_pulse_metrics.py` | 53 passed |
| `python -m pytest tests/validators/test_plan_queue_status.py tests/validators/test_enumerate_plan_queue.py tests/validators/test_plan_status.py` | 65 passed |
| `python -m pytest tests/validators/test_ci_partition_proof.py tests/ci` | 381 passed, 1 skipped |
| `python scripts/validate_skills.py --bundles-only`, `check_registry_entries.py --check --strict`, `run_trigger_evals.py --gate`, `check_agentskills_conformance.py`, `validate_decision_records.py`, `validate_doc_budgets.py`, `check_base_template_parity.py` | all pass |

CI impact: one test path added to `scripts/ci/profiles.py`; no workflow, dependency, secret, or permission change.

## Independent review

An independent review reproduced each finding below; each fix has a regression test.

| Finding | Fix | Test |
|---|---|---|
| P0-1 ledger `--id` joined into paths unchecked (traversal, absolute id) | argparse id pattern `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`; `Store.safe` asserts the resolved path is inside `.nexus/` before write or unlink | `test_traversal_and_absolute_ids_are_refused_and_nothing_outside_is_touched`, `test_store_safe_refuses_a_path_outside_the_base` |
| P0-2 `reject` restored regardless of later state | refuse reject after accepted or rejected; refuse propose while an open proposal targets the same file; pre-restore copy with recorded SHA-256 | `test_reject_after_accept_or_reject_is_refused`, `test_overlapping_open_proposal_is_refused`, `test_reject_keeps_a_pre_restore_copy_and_records_its_hash` |
| P1-1 relative `--target` resolved against CWD | targets stored relative to `--root`, resolved against it, refused outside it; `--root` defaults to git top-level (matches SKILL.md) | `test_relative_target_resolves_against_root_not_cwd`, `test_target_outside_root_is_refused` |
| P1-2 damaged index replaced, losing rejections | index rebuilt from ledger events; old file kept as `rejected-index.json.bak` | `test_damaged_index_is_rebuilt_from_the_ledger_not_replaced` (schema /2, truncated, wrong shape) |
| P2-1 non-atomic writes, no lock | temp file plus `os.replace`; exclusive lock file (`msvcrt` or `fcntl`) around mutating commands | `test_write_atomic_replaces_whole_file_and_cleans_up_on_failure`, `test_lock_is_exclusive_between_holders` |
| P2-2 wrong-shape JSON and non-UTF-8 crash | `isinstance(dict)` checks and `UnicodeDecodeError` handling; reported and skipped | `test_wrong_shape_and_non_utf8_state_is_reported_not_a_crash` |
| P1-3 pulse git output decoded as cp1252 | `encoding="utf-8", errors="replace"` | `test_non_ascii_merge_subject_does_not_crash` |
| P3-1 pulse `--spend`, `--bot-pattern`, git errors | argparse type functions; `CalledProcessError` and `FileNotFoundError` exit 2 with one line | `test_spend_must_be_finite_and_not_negative`, `test_bad_bot_pattern_is_an_argument_error`, `test_git_failure_exits_2_with_one_line` |
| P3-2 disclosure audit crashed on a bad date | reports `<rid>: unparseable date` | `test_unparseable_date_is_reported_not_a_crash` |

## Publication

Publication: one push of `feat/v4162-agent-experience` and one pull request to `develop`, merged on green required checks.

Known gaps recorded in the v4.16 ledger: DF-191 (Logged-in-session verification gap in browser testing), DF-192 (Third-party skill-directory precedence undecided), DF-193 (Advisory-role routing finding stated inline until the report contract exists), DF-194 (DISC-0001 release-note line still owed), WN-99 (Queue holds stale status contradictions and legacy free-text statuses), DF-195 (Cost per merged pull request has no local spend source), MT-29 (Learning ledger lock untested on POSIX).
