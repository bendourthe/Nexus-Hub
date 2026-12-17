# Agent-Behavior Disclosure Process

How to report, triage, and publish a finding that agent behavior contradicts guidance Nexus-Hub itself distributes. Read this cold: it assumes only the owning `SKILL.md`.

This is a project practice, not a regulatory obligation, and it replaces no legal duty. It owns agent behavior that contradicts the project's own published or distributed claims. It does not own ordinary bugs or operational incidents.

## Scope

In scope:

- Distributed instruction text that would cause an agent to violate another shipped rule
- A skill that instructs behavior its own description disclaims
- A hook that fails open where its documentation says it fails closed
- Guidance that contradicts a published `docs/policy/` claim

Out of scope, with the owner:

| Subject | Owner |
|---|---|
| An ordinary defect or missing test | `[[known-gaps-tracker]]` |
| An operational incident with a timeline and customer impact | `[[incident-postmortem]]` |

**Tie-break.** When it is unclear whether a finding is an ordinary bug or a disclosure, it resolves toward disclosure. Reclassifying an embarrassing finding as a bug is the route by which findings disappear.

## Qualification criteria

A report qualifies when it shows any one of these:

- A new mechanism by which agent behavior diverges from distributed guidance
- A meaningful change in known behavior
- Behavior that contradicts a claim the project publishes

A single instance qualifies. No pattern is required.

## Lanes and deadlines

Deadlines are working days from the date the report is registered.

| Lane | Use when | Initial notice | Deadline |
|---|---|---|---|
| `ready` | The behavior is reproduced and every field of the report is known | Same day | 6 working days |
| `minor` | One or two facts need investigation | Within 3 working days | 12 working days |
| `larger` | Depth is needed, or an external party is implicated | Within 3 working days | 30 working days |

**External parties.** If a third party is implicated, publication of anything naming them waits until they are notified, and the wait is bounded by the lane deadline. The notification is a rule inside the `larger` lane; it does not redefine the lane.

**Incomplete report.** A report missing fields is held in its lane, and the deadline still runs.

**Two reports on one behavior** merge under the earlier register id and publish once.

## Expiry: publish or record why

A deadline never expires into silence. When it is reached, the register row must be exactly one of:

- `published`, with the resolution linking the report; or
- `deferred`, with the reason and a new deadline no longer than the lane length. A second deferral must publish a partial report that states what is unknown.

A row that is `open` past its deadline with neither a publication nor a recorded reason is a defect. Check the register before each release.

```bash
python catalog/skills/compliance/ai-agent-governance/scripts/audit_disclosure_register.py
```

The audit exits 1 on an open row past its deadline, a deferral or closure with no reason, or a published row that does not state its release-note status.

## Reclassification and already-distributed content

Any qualifying finding in **already-distributed** content produces a user-visible release-note entry, whatever the lane, because that content is installed on users' machines. The register row records which release note carries it.

## Register

The register is `docs/disclosures/register.md`: one row per report with id, date observed, lane, status, and resolution. A row is added when a report is accepted for triage, before any investigation.

## Trigger

An agent routes an observation into this process when it notices, during any task, that shipped guidance contradicts a rule, a description, a documented hook behavior, or a published policy. Say "this may qualify for a behavior disclosure", state the contradiction in one sentence, and file the register row. The owning skill's description carries the trigger phrases ("disclose agent behavior", "report agent misbehavior", "agent behavior contradicts our skill") so the skill loads when a user says them.

## Report template

| Field | Content |
|---|---|
| Observed | What the agent did, with the exact guidance it contradicts |
| Uncertain | What was not established |
| Shareable | What may be published now, and what waits for notification |
| Lane | `ready`, `minor`, or `larger`, with the deadline date |
| Remediation | The change made or planned, and the release-note entry if the content was already distributed |

## Worked example: DISC-0001

- **Observed.** A bundled profile claim read "so REMOVE explicit verification instructions and legacy harness verification scaffolding". It contradicts `[[verification-before-completion]]`. Nine of seventy-two committed claims at the time carried imperative harness-altering language.
- **Uncertain.** Whether any installed agent had followed it; the layer was an on-demand reference, not injected.
- **Shareable.** Everything: no third party was implicated.
- **Lane.** `minor`.
- **Remediation.** The profile layer was classified authoring and reference data and no runtime consumer was built. Because the content was already distributed, a release-note line naming the claim is owed.

The case was caught by a plan review by chance. This process exists so the next one is caught by design.

## Verification

- [ ] A new report has a register row before investigation starts
- [ ] The lane is stated with a deadline date
- [ ] An ordinary bug did not qualify; an ambiguous case resolved toward disclosure
- [ ] No row is `open` past its lane deadline without a publication or a recorded reason
- [ ] A finding in already-distributed content names the release note that carries it
