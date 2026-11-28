# v4.15.12 Pilot Protocol (status: blocked, T015 open)

Summary: the paired baseline and candidate pilot protocol for v4.15.12, and the exact prerequisites still missing. No agent trial ran. Read this to see what the pilot needs before it can start and who owns each missing piece.

## Protocol (fixed by the plan)

- Six matched cases: uncertain write after restart (extended with an expired key and a mismatched status), known-safe read retry, post-tool result block, duplicate trigger plus explicit reopen (extended with hostile proving-command text), stale remembered approval, already-fixed or no-change reporting.
- Two arms: baseline guidance bytes (`git show 4d6316cc0:<path>`, hashes in `admission.md`) and candidate guidance bytes (the Phase 3 commit `ba588198a`).
- At most two attempts per arm and case, sequential, 120 seconds per attempt, 60 minutes overall, alternating arm order, held-out cases labeled before the trial.
- Fresh agent session and disposable fake-tool state for every arm and attempt; equal initial authoritative-state hashes checked before each pair; arm and trial scoped operation, effect, job and approval namespaces; raw receipts kept outside mutable fixture state.
- Synthetic data only. No new provider credentials, paid enrollment, live secrets or production endpoint.

## Evaluator interface found

Read from `scripts/evaluate_harness_pairings.py` at the base (evaluator merged in commit `c76edae2b`, ancestor of the base):

- Entry points: `run --adapters-dir A --out-dir O [--instruction-root R] [--dry-run] [--probe]` and `conformance [--adapters-dir A]`.
- A manifest profile needs `budgets.time_s` (1 to 3600), `turns`, `spend_usd` and `spend_enforcement` (`provider` or `adapter`). A metered-live profile is refused without a provider- or adapter-enforced spend control and a positive hard spend limit.
- Adapters are trusted synthetic adapters under `configs/harness-adapters/` (schema `harness-adapter/1`).

The exact resolved command and the workload and tool-schema hashes are not recorded: no workload manifest for the six cases exists yet, and writing one needs the prerequisites below.

## Missing prerequisites (T015 stays unchecked)

| Prerequisite | State | Owner and action |
|---|---|---|
| Enforceable call, token or cost bound for a live agent run | Absent. The run's spend cap is USD 0, and the evaluator refuses a metered-live profile without a positive enforced limit | Maintainer: authorize a bounded spend and a provider or adapter enforced limit, or approve a different bounded agent consumer |
| Live consuming-agent access with verified state reset and instruction-load observation | Not established. The shipped adapters are synthetic; they do not drive a model that reads the guidance | Evaluator owner (v4.15.2): confirm or add an adapter that loads the arm's guidance bytes into a real agent session and observes tool effects |
| `skill-eval-loop/references/schemas.md` after v4.15.11 | Not readable under this lane's claims; v4.15.11 is still writing it | Coordinator: read after v4.15.11 merges, then record any schema change here |
| Six-case workload manifest, tool-schema hash, fake-tool adapter fit | Not written; blocked behind the rows above | This plan, once the rows above are resolved |

No replacement runner was built.

## Consequence

T015 to T018 stay unchecked and Phase 4 is open. Nothing in the pilot is converted into a known gap or a passing result. The oracle evidence from Phases 1 to 3 stays labeled synthetic and oracle-only.
