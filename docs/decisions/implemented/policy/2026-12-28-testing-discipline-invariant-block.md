# Decision: a Testing Discipline block on every instruction template

Status: implemented - every substantive template says when a test is written and at what boundary

## Problem

No instruction template said when to write a test or what the test should drive. The only always-loaded testing text was coverage targets, which push an agent to write tests after the code so that a percentage rises. A test written that way restates the implementation and cannot fail when the behavior is wrong. The `v4.18.0` comparison (item T1) found that the rule has to be short and always loaded, because no trigger-gated skill is loaded at the moment an agent decides whether to add a test.

## Decision

Every substantive template in `templates/ai-instructions/` carries a `## Testing Discipline` block with three bullets:

- Write a test before the code it covers, or not at all. Characterization tests before a refactor and regression tests for a reproduced bug are the exceptions.
- Prefer tests that drive the real boundary a user reaches and leave a re-runnable artifact. `functional-verification` owns what counts as evidence.
- Before a unit that needs isolated tests, list how it can fail, turn the list into failing tests, then write the code.

The five guardrails-only templates omit the one clause that names a skill. `scripts/check_base_template_parity.py` requires the block on the five lockstep templates, and `tests/validators/test_testing_discipline_rule.py` covers all substantive templates.

The same change adds the existing `## Run and Verify` block to the eight templates that lacked it, so the two blocks reach the same platforms.

## Alternatives considered

- **Adopt the source wording verbatim.** Declined: the source says never to write unit tests after the code, with no exception for a characterization test before a refactor or a regression test for a reproduced bug. Both are needed here.
- **Put the rule in a skill only.** Declined: the testing skills trigger on a request for tests, and the decision to backfill a test is taken during unrelated implementation work.
- **Do nothing.** Declined: coverage targets then stay the only standing testing text.

## Consequences

- The block costs about 93 words on each budgeted template; the ceilings in `docs/policy/doc-budgets.json` rose to fit it.
- The coverage targets in `catalog/rules/*/testing.md` still ask for 80 percent. Softening them belongs to `v4.18.0`, and until then the two texts pull in different directions.
- `v4.18.0` names `test-driven-development` as the owner of the testing cluster. This block is that skill's always-loaded projection, not a second owner.
- `v4.18.0` Phase 8 measures whether the block changes behavior, against the baseline commit `4c601235bbfbeb412db07f7f3b7d251d80f9f0bc`.
