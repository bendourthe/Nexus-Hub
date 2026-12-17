# v4.16.2 Phase 3: agent-behavior disclosure process

Plan: [`v4.16.2-adoption-agent-experience-and-harness-economics.md`](../../../plans/v4.16.2-adoption-agent-experience-and-harness-economics.md).

## Done

- T010 (3.1): decision record `docs/decisions/implemented/policy/2026-12-16-agent-behavior-disclosure-ownership.md` (`validate_decision_records.py`: 157 OK). Chosen surface: a reference of `ai-agent-governance`, `+0 skills`. The record weighs the decisive `incident-postmortem` mismatch (its customer-facing exclusion and its operational-artifact checklist), prices the new-skill branch including the trigger-eval collision gate, and cites the `v4.15.1` case.
- T011 (3.2): `catalog/skills/compliance/ai-agent-governance/references/agent-behavior-disclosure.md` with criteria, scope in and out, the toward-disclosure tie-break, three lanes (6, 12, 30 working days), expiry into publish-or-record-why, external-party notification as a rule inside the `larger` lane, the already-distributed release-note rule, a report template, and the `DISC-0001` worked example. `SKILL.md` gains a pointer section, trigger phrases in `description`, a rationalization row, a verification item, and two Related Skills entries. `data/skills.json` carries the matching description.
- T012: `docs/disclosures/register.md` with the header row and `DISC-0001`.
- T013: `tests/skills/test_agent_behavior_disclosure.py` (12 tests) and `scripts/audit_disclosure_register.py`, which gives the negative controls an executable surface.

## Verification

- `python -m pytest tests/skills/test_agent_behavior_disclosure.py -q`: 12 passed. `tests/skills/test_docs_lifespan.py` and `test_docs_lifespan_phase3.py`: 10 passed (the new `docs/disclosures/` root is accepted).
- `validate_skills.py --bundles-only`: PASS. `check_registry_entries.py --check --strict`: agrees. `run_trigger_evals.py --gate`: 0 un-allowlisted collisions. `check_agentskills_conformance.py`: PASS (340 skills). Strict Unicode check on changed Markdown: clean.
- Verification Expectation (real `v4.15.1` instance walked through the process): it qualifies (guidance contradicting a shipped rule, in content already distributed as a bundled asset); lane `minor`; register row `DISC-0001`; report skeleton in the reference. The walk-through found that the `v4.15.1` release note records the decision to build no runtime but does not name the contradicting claim, so a release-note line is still owed. That is recorded in the register row and reported to the coordinator as a known gap.
- Qualification itself is a judgment. The "ordinary bug must not qualify" control is structural (scope table names the sibling skills; the tie-break text is asserted), not automated.

## CI impact

No workflow edits. New tests are under `tests/skills/` (collected by directory). The skill-description change is covered by the full profile's trigger-eval and registry steps, which the coordinator runs.

## Plan delta

No delta. Consequence for remaining phases: Phase 6 known-gaps reconciliation must carry the owed `DISC-0001` release-note line.
