# v4.16.2 Phase 5: hardening case study and throughput metrics

Plan: [`v4.16.2-adoption-agent-experience-and-harness-economics.md`](../../../plans/v4.16.2-adoption-agent-experience-and-harness-economics.md).

## Done

- T020: `agentic-endpoint-hardening` gains `## Case Study: A Repository That Instructs the Reading Agent to Install`. It is generic (no project, product, or organization named), the quoted instruction is fenced as data on the reserved `example.invalid` host and written in the past tense, the pattern is characterized fairly as a documented install experience, what was and was not inspected is stated (README text only; the remote file was never fetched), and the defensive rule hands off to `[[prompt-injection-defense]]` instead of restating it. One Verification item added.
- T021: `product-pulse` gains an optional section 5.1, a reference `references/agentic-throughput-metrics.md` defining cost per merged pull request, cycle time, and automation percent (definition, local source, computation, unavailable path), a Related Skills link to `[[ai-billing-safeguards]]`, and a Verification item. `scripts/pulse_throughput.py` (stdlib, local git only, no console window) computes them.
- T022: `tests/skills/test_product_pulse_metrics.py` (19 tests) with synthetic git repositories and rejecting controls: a named endpoint, a live raw-host URL outside a data block, and a named external product are each detected by a checker that the shipped text passes.

## Verification

- `python -m pytest tests/skills -q -k "hardening or pulse"`: 56 passed (19 of them new). `validate_skills.py --bundles-only`: PASS. `check_registry_entries.py --check --strict` and `run_trigger_evals.py --gate`: PASS (descriptions unchanged). Strict Unicode check on every changed file: clean.
- Verification Expectation (hard gate, a real number): `python catalog/skills/business-product/product-pulse/scripts/pulse_throughput.py --repo . --since 2026-11-15 --until 2026-12-15 --attribution-forbidden` against this repository returned 154 merge-commit pull requests and a median cycle time of 1.7 hours (`ok`, 154 samples). Cost per pull request: `unavailable` (no spend figure and unit supplied; the usage probe reports window percent, not spend). Automation percent: `unavailable` (this repository forbids AI attribution, so agent and human authorship cannot be separated; 0 of 154 pull requests were under a bot identity).

## Known gaps handed to Phase 6

- The logged-in-session verification gap in `[[browser-testing-with-devtools]]` (classified `re-partial`) and the third-party skill-directory precedence question, both deferred from 5.1 to the 6.2 reconciliation.
- Cost per pull request has no local spend source in this repository; a future plan could add a local spend export. Not scheduled here.

## CI impact

No workflow edits. The new test file is under `tests/skills/`, collected by directory. The metric tests start `git` subprocesses with `CREATE_NO_WINDOW` and take about 20 seconds.

## Plan delta

No delta. Consequence for remaining phases: none.
