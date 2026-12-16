# Decision: Placement of the Advisory-Calibration Clause

Status: proposed - placement decided conditionally in v4.16.1 Phase 1; the implementing edit is Phase 4 and is gated on a contract artifact that does not exist yet.

Maintainers of the distributed report-output contract and the memory-intervention guidance use this record to find where the rule "silence is a valid output for an advisory surface" lives, how an advisory surface is identified, and which rule wins at the top severity band.

**Date**: 2026-12-16. **Source**: `docs/releases/v4/v4.16/plans/v4.16.1-adoption-proactive-memory-intervention.md`, sub-task 1.2.

## Problem

A reminder or companion surface emits advice, not an enumeration. The planned report-output contract (`catalog/style-guides/report-output-contract.md`, owned by v4.20.1) is built from four enumeration-shaped clauses: a finding cap, a considered-but-rejected list, a per-claim source, and one-event-one-entry. A reminder has no finding set to cap, no rejected-candidate list, no source artifact and no duplicate events, so none of the four binds it. The rule that emitting nothing is a valid output therefore has no owner. Phase 1 baseline T001(d) confirms that on 2026-12-16 the contract file does not exist in the repository, so any placement inside it is a decision about an artifact that cannot be read.

## Proposal

The decision is conditional on the contract existing when Phase 4 would start.

1. **Placement (conditional).** If the contract exists, add the rule as a third output kind under its clause-1 output-kind split (judgment-derived, deterministic enumeration, advisory), not as a fifth general clause. The existing split already varies by output kind, so a third kind fits the shape the artifact has.
2. **Identification.** An advisory surface is identified by the same roster mechanism the contract uses to bind a report-producing skill: a skill that emits advice rather than a finding set declares the advisory kind in its roster row. A clause that binds nothing the roster can name is unenforceable, so Phase 4 must read the roster mechanism first and, if it cannot name an advisory surface, record a known gap instead of writing the clause.
3. **Precedence against the no-suppression floor.** The contract states a cap governs ordering and volume, never suppression at the top severity band. The silence allowance applies only to the advisory output kind and only below that band; at the top severity band the floor wins. A surface that is both report-producing and advisory follows the floor for the report part and the silence allowance for the advice part.
4. **If the contract still does not exist, Phase 4 does not run.** This record stays in `proposed/` as an intentional carry-forward, and the item is recorded as a known gap.
5. **Ordering consequence.** Option (a) hard-gates Phase 4 on v4.20.1. Options (b) and (c) below are not chosen to remove the gate.

## Alternatives considered

1. **A third output kind under clause 1 of the report-output contract (chosen, conditional).** Fits the contract's existing split by output kind and reaches every consuming project through one artifact. Cost: it is gated on an artifact that does not exist yet.
2. **Place it in `context-degradation`, which owns the reactivation branch that emits reminders.** Rejected as the home of a general rule: it would bind one skill's reminders while every other advisory surface stays unbound, and it would make a style-level rule a skill-level one. The skill does state its own narrow fall-through (reactivate once, then restart), which is not the calibration rule.
3. **Place it in `loop-engineering`, on advisory cadence.** Rejected: that skill owns loop exit conditions and stall detection, not what an advisory output must contain.
4. **Do nothing.** Leaves the rule unowned; an advisory surface stays free to emit a low-value item to show activity. Accepted as the outcome only if the contract never lands, and then recorded as a known gap.

## Acceptance criteria

- Phase 4 does not start while `catalog/style-guides/report-output-contract.md` is absent; the absence is quoted in the phase evidence.
- If Phase 4 runs, the clause sits under clause 1 as a third output kind, states the roster identification, and states that the floor wins at the top severity band; the contract's owning validator covers it and this record is promoted to `implemented/` with the section set rewritten.
- The clause carries the evidence discipline: one unreplicated study, one harness, one domain where the ordering did not hold, no point estimates.

## Risks

- The decision is made against an unread artifact; the conditional wording and the roster-mechanism read in Phase 4 bound that.
- Two adjacent clauses pulling in opposite directions without a stated precedence would ship a contradiction; item 3 fixes the precedence in advance.
- The record can sit in `proposed/` indefinitely. The known-gaps entry for Phase 4 is the visible owner of that carry-forward.
