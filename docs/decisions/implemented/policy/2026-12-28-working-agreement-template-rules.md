# Decision: admit the working-agreement rules as always-loaded text

Status: implemented - five rules added to every instruction template and two evidence checks plus a delegation split added to skills

## Problem

An operator agreement compared in the `v4.17` comparison named behaviors no Nexus-Hub file stated: reading a dictated prompt by intent, checking finished work against every correction, completing an obvious missing step, and what a delegating agent must keep. Three later plans would each have added always-loaded text to the same templates in separate releases. Each addition raises the same budget, parity, and fingerprint work, and each is paid in every session on every platform.

## Decision

One plan (`v4.17.2`) admits new standing template rules and measures them together. On all 14 substantive templates:

- `## Communication Contract`: read a dictated prompt for the intended outcome, and say when batch clarifying questions come first.
- `## Writing Discipline`: the Keyword Style rule replaces the older headings line.
- `## Autonomous Operation`: complete a missing step the work is unusable without and no step that only improves it; do not offer to continue, end on non-blocking decisions, or stop at a milestone.
- `## Construction Discipline`: discard and regenerate output that missed the intent; patch output that is only imperfect; keep what the user asked to keep.
- `## Testing Discipline` and `## Run and Verify`: see the [Testing Discipline decision](2026-12-28-testing-discipline-invariant-block.md).

The rules that only matter when a specific skill runs stay in skill bodies: the behavioral post-condition and request reconciliation in `verification-before-completion`, and the responsibility split in `agent-orchestration-primitives`.

The five budgeted templates grew by 209 words. Their ceilings rose by exactly the amount needed. The coordinator approved the budget under the owner's full-auto setting, and it is reversible.

## Alternatives considered

- **A skill body for every rule.** Declined for the template rules: each one acts while the agent reads a prompt, names a heading, or patches bad output, and no skill is loaded at those moments.
- **A separate section for the anticipate rule.** Declined: it and the stop rule describe one boundary. Two sections would give two answers about scope.
- **Raise the 260-word limit of the autonomy block.** Declined: condensing five sentences made room.
- **`architecture-design` for generation scrap.** Declined: it is not loaded while a bad generation is being repaired. Design scrap stays there.
- **Admit the operator identity placeholders and selection over generation.** Declined for now: the first changes no behavior and has no filling step, and the second has no consumer.
- **Do nothing.** Declined: the gaps stay, and the three later plans would each pay the template cost again.

## Consequences

- `v4.19.0` T018 cites the boundary sentence in `## Autonomous Operation` and does not restate it.
- No paired live evaluation has run; the evaluator has no proven isolation backend. The rules stand without measured behavior evidence until it does. See `docs/releases/v4/v4.17/development/v4.17.2-rule-evaluation.md`.
- Removing a rule later means reverting its template hunks, lowering the ceiling, and regenerating the legacy fingerprints.
