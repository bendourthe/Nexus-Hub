# v4.16.2 Phase 2: persistent knowledge and the rejection ledger

Plan: [`v4.16.2-adoption-agent-experience-and-harness-economics.md`](../../../plans/v4.16.2-adoption-agent-experience-and-harness-economics.md).

## Done

- T005 (2.1a verdict): `v4.13.0` has landed. Its plan is archived under `docs/archives/v4/v4.13/plans/` with 34 of 34 task lines ticked, and `continuous-learning` ships `references/verified-improvement-loop.md` with `rollback_ref` hashes and a byte-exact restore. The STOP path is not taken: DoD item 2 stays in the release and the Goal is unchanged. The verdict is recorded here and in the T006 decision record because `docs/releases/v4/v4.16/known-gaps.md` is coordinator-owned.
- T006 (2.1b): decision record `docs/decisions/implemented/policy/2026-12-16-persistent-learned-knowledge-ownership.md` (`validate_decision_records.py`: 156 OK). Owner is `continuous-learning`; the five-skill ownership table is in its new `references/durable-knowledge-and-ledger.md`, with prune split by scope so each concern has one owner. The archive-never-delete option was priced and kept only as the minimum for instincts. Skill-count delta: `+0 skills`.
- T007: durable knowledge layer (`.nexus/knowledge/`), the trigger-scoped invariant, `schema` discriminators with skip-on-unknown, redaction before write with the secret-deletion exception, `.nexus/` gitignore instruction, and a confirmed-prune rule. The step 3.1 "or delete that file" wording is replaced by archive-never-delete.
- T008: ledger (`.nexus/ledger/`) with the `validated-worse` and `environment-failure` taxonomy, supersede entries, staleness after two minor releases, and a compact rejected-approaches index so the pre-proposal read is a lookup. An absent or partial index reports `unverified`.
- T009: `tests/skills/test_persistent_knowledge.py` (12 tests) drives `scripts/learning_ledger.py` in-process.
- The script is new under a skill `scripts/` directory, so no installer edit is needed (both installers copy skill trees recursively).

## Verification

- `python -m pytest tests/skills/test_persistent_knowledge.py -q`: 12 passed (with `test_skill_contracts.py`: 22 passed).
- The behavioral test found a real defect before commit: the approach key was derived from unredacted text, so a secret leaked into the index. `approach_key` now redacts first.
- Verification Expectation: a scratch `.nexus/` tree in a temporary directory, real CLI: propose, edit, reject. The target returned to its prior bytes, `.nexus/knowledge/C1.json` and the ledger line remained, and `check` exited 3 (blocked). The scratch tree was removed afterwards.
- `validate_skills.py --bundles-only`: PASS. Strict Unicode check on every changed Markdown and Python file: clean. `ruff check` and `ruff format` clean.

## CI impact

No workflow edits, no new dependencies (stdlib only). New test file is under `tests/skills/`, collected by directory by `repo-tests-skills`.

## Plan delta

No delta. Consequence for remaining phases: Phase 3 hands incident-to-solution promotion to `solution-knowledge-base` per the Phase 2 ownership table.
