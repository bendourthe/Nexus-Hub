# Decision: ai-agent-governance carries the agent-behavior disclosure process

Status: implemented - the disclosure process lives as a reference of ai-agent-governance with a register at docs/disclosures/register.md and no new skill

## Problem

Nexus-Hub had no reachable process for reporting agent behavior that contradicts its own distributed guidance. The motivating case is real: the `v4.15.1` profile layer carried nine of seventy-two committed claims with imperative harness-altering language, including "so REMOVE explicit verification instructions and legacy harness verification scaffolding", which contradicts `verification-before-completion`. A plan review caught it by chance, and no surface existed to file, deadline, or publish it.

`docs/decisions/rejected/` was checked first and holds no record on a disclosure surface.

## Decision

The process is a reference of `catalog/skills/compliance/ai-agent-governance/` (`references/agent-behavior-disclosure.md`), with a one-section pointer in its `SKILL.md`, trigger phrases in its `description`, a register at `docs/disclosures/register.md`, and an audit script (`scripts/audit_disclosure_register.py`). Skill-count delta: `+0 skills`.

- Qualification: a new mechanism, a meaningful change in known behavior, or behavior contradicting a published claim. One instance qualifies.
- Three lanes (`ready` 6, `minor` 12, `larger` 30 working days). A deadline expires into publish-or-record-why, never into silence.
- External-party notification is a rule inside the `larger` lane; the lane stays about depth.
- Ambiguity between an ordinary bug and a disclosure resolves toward disclosure, and qualifying findings in already-distributed content always produce a release-note entry.
- It is a project practice, not a regulatory obligation.

## Alternatives considered

- **Extend `incident-postmortem`.** Rejected on the decisive mismatch: its "When NOT to use" excludes status-page authoring because that is customer-facing, and a disclosure needs an external-notification lane that exclusion already rules out. Extending it means deleting the exclusion or hosting a lane its own list contradicts. Second strain: its value is a binary checklist keyed to operational artifacts (timeline anchors, severity, quantified customer scope, a business-day review), and the motivating case fails most of them, so extension makes the checklist conditional and dissolves what makes the skill worth having.
- **Mint a new `agent-behavior-disclosure` skill.** Rejected on cost, not merit. Beyond three registry files it adds near-collision risk in `run_trigger_evals.py --gate` against `incident-postmortem` and `known-gaps-tracker` (both named in its out-of-scope list), a likely allowlist entry, conformance and registry checks that only the full profile runs, and a catalog count change across many surfaces. The gate passes today for the folded version.
- **Fold into `ai-agent-governance` (chosen).** The skill already governs agent behavior and carries the reward-hacking failure signature; the disclosure process is the same subject viewed from the maintainer side.
- **A policy document only.** Rejected: with no skill description carrying trigger phrases the process is unreachable, which is the undertriggering problem `AGENTS.md` warns about.

## Consequences

- `ai-agent-governance`'s description grew and now overlaps `incident-postmortem` in vocabulary at the SKIP clause only; `run_trigger_evals.py --gate` reports no un-allowlisted collision.
- `data/skills.json` carries the new description; no count or index row changes.
- A new living root, `docs/disclosures/`, holds the register. It changes after any release closes, so it is a living document.
- The process is advisory. The audit script catches expiry into silence but cannot decide whether a finding qualifies; that stays a judgment, resolved toward disclosure when unclear.
- If disclosure volume grows, the skill can be split out later; the reference is self-contained for that move.
