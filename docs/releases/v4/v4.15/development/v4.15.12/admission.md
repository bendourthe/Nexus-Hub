# v4.15.12 Admission and Baseline

Summary: ownership, dependency and baseline record for the v4.15.12 implementation. Read this before Phase 2 or Phase 4 to see exactly which tree and which guidance bytes the plan started from. Covers base SHA, source hashes, claims, active writers and the prerequisite status.

## Base

- Worktree: the dedicated `v4.15.12` worktree under the maintainer's `.worktrees/nexus-hub` folder
- Branch: `feat/v4.15.12-adoption-harness-safety-and-maintenance`
- Base SHA: `4d6316cc0dda88ee96e2b3a237f0b9f5b864ae64` (merge of PR 680 into develop)
- Admission: native run record `3efdd64379be2ff8802a4cdaca14bac2f53f48cc43e2f9991d99fb75e607d83d`, message "IMPLEMENTING v4.15.12 base_head=4d6316cc0".

## Baseline guidance and input hashes

Each row gives the SHA-256 of the file bytes and the Git blob object at the base SHA. A byte-exact baseline for any row is recoverable with `git show 4d6316cc0:<path>`.

| File | SHA-256 | Git blob |
|---|---|---|
| catalog/skills/ai-development/ai-agent-development/references/lifecycle-hooks.md | ec4a1221180363691765c443ab12ef5c0f3e4a0d7528fc4bed736e08973e68c7 | d6f51b7088787a57c481412847ae7115db2035e1 |
| catalog/skills/workflow/loop-engineering/SKILL.md | 60c100196c9b4d6dca467bf2695f362c47a02c2b9750f043bf7e34fff97fb637 | 760dd257418b8c3ecc2d5b6004815952c6ad794c |
| catalog/skills/workflow/loop-engineering/references/loop-schema.md | 685e6e0309824dc44d1be6a90c665248ebd0e46093f947731c186a8cdf7a15b6 | abd050bbf5f688dc4f2c6222c06cec76c375cb4c |
| catalog/skills/workflow/agent-memory/SKILL.md | 4038c729d892cc3a8e41af8d24aeeef94fddda9888d2b785b3dcee6b44390638 | 16a4cd3c72a2532efdaf61de35d2ba326067edfa |
| catalog/skills/business-product/product-pulse/SKILL.md | 7ff8c2b6b11b1525b6dc4cab92939fcdab53a9613601171474fb6152ef487333 | 0fa7304dd350b2a2783c201f226a89aedfa88514 |
| catalog/skills/workflow/implement-phase/references/completion-contract.md | 6c029bc5f559311059c2945c205b1e543e2e774d66b9c06e203aabb2f0afcb76 | b26f5842d5d94f28487738dfcbde08f855c6288e |
| docs/releases/v4/v4.15/comparisons/v4.15.12-comparison-harness-safety-and-maintenance.md | c5663b8864a2896062157395c23f249d9ca73ba028d975baf655d9ed382c4080 | 9d347107da02b0437596eadc3be4c449f07f20f9 |
| scripts/evaluate_harness_pairings.py | 2f9e773b5fd2dbef4f3b073b10d85c1eee7d29b90b2ba009c3206761af3b7a41 | 3f80e0737b1cb5e1c273471382e1b1b2dc04e101 |
| guides/reference/HARNESS_PAIRING_EVALUATION.md | 32aac997c9bc7a3f3a7fca96cb5e1b657c00de0ebd60ccf05b7b9336c95dc3cf | 95d12485a121993c20f3f0deeb04ad683c384f8d |

Deviation: the plan asks for byte-exact baseline copies in this evidence directory. The admitted write claims are exact files and name no copy paths, so no copies were written. The blob identities above pin the same bytes at the base SHA, and Phase 4 reads the baseline arm with `git show`. A coordinator may admit copy paths if a physical copy is wanted.

## Claims

The admitted claim is the lane file `v4.15.12-claims.json`: 22 read paths, 24 exact write paths, `depends_on: ["v4.15.2"]`. `loop-engineering/SKILL.md`, `HARNESS_PAIRING_EVALUATION.md`, `skill-eval-loop/references/schemas.md`, `completion-contract.md`, `scripts/ci/run.py` and `validate_unicode_safety.py` are not claimed because active members write them. Their baseline hashes above are informational only.

## Active writers at admission (non-merged members)

- v4.15.3: code-review skills and security-review projection; no overlap.
- v4.15.4: completion-contract.md, checker scripts; no overlap.
- v4.15.5: loop-engineering/SKILL.md, hooks, HARNESS_PAIRING_EVALUATION.md; the loop-engineering link in T010 is a coordinator delta.
- v4.15.7: CI latency tooling, `scripts/ci/run.py`; no overlap.
- v4.15.11: skill-eval-loop `references/schemas.md`; the Phase 4 read waits for its merge.
- v4.15.9: drafting; not yet in the run record.

## Prerequisites

- Merged v4.15.2 evaluator: present at the base. `scripts/evaluate_harness_pairings.py` last changed in commit `c76edae2b` (feature commit `72d4b4043`), both ancestors of the base SHA. Phase 4 status: evaluator merged; adapter version, fake-tool adapter fit, host access and an enforceable run bound are still unresolved and are checked in T015.
- Queue: `python scripts/enumerate_plan_queue.py --root . --json` reported 44 plans, none unreadable. v4.15.0 and v4.15.1 have no parseable status (treated as unknown, not delivered); v4.15.2 to v4.15.13 are queued or awaiting approval per their Status lines. This enumeration does not prove v4.15.2 delivery; the Git ancestry above does.
- Plan-delta at entry: no drift found against Phase 1 and Phase 2 target files (lifecycle-hooks.md is unchanged since the plan was written).
