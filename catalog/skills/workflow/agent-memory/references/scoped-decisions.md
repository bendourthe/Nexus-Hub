# Scoped Decisions

Summary: a worked example of reusing a remembered owner preference safely. It shows which fields a decision record needs, when an old answer stops applying, how conflicts are resolved, and why a past approval never authorizes a new destructive or private-data action. Read it before an agent acts on remembered advice. All data here is synthetic.

## When to Use

- An agent is about to rely on a preference or an earlier answer found in memory.
- A maintenance loop wants to reuse an owner's earlier choice for similar work.

This is an example of reading advice, not a change to the memory schema. The record shape comes from [memory-substrate-contract](../../../../../docs/policy/memory-substrate-contract.md), and approval authority comes from the implement-phase [completion contract](../../implement-phase/references/completion-contract.md#authorization-policy). The example uses files only; do not read or write a real user memory store to follow it.

## Example Record

A synthetic maintenance preference:

| Field | Value |
|---|---|
| id | R1 |
| statement | Prefer a small dependency bump over a rewrite for flaky-test fixes |
| source | owner-note-2026-10-01 |
| owner | o1 |
| scope | repo-a / maintenance work |
| recorded | 2026-10-01 |
| applies when | same owner, same scope, same record schema, same permission context |
| superseded_by | none |

## Use Rules

- **Advice, not authority.** The record is a preference an agent may weigh. It cannot create permission, override a denial or authorize a new private-data action.
- **Check the conditions every time.** Before applying R1, compare the current owner, scope, schema version and permission context with the record. All must match.
- **Provenance or untrusted.** A record without a source or an owner is untrusted advice. Do not apply it as if it were trusted.
- **Newest chain wins, and says so.** If R1 is superseded by R2, use R2 only. Do not apply R1.

## Invalidation

- **Schema changed.** If the record schema moved from v1 to v2, the old answer may no longer mean what it said. Ask the owner again.
- **Owner changed.** A new owner has not made this choice. Ask the new owner.
- **Permission context changed.** An answer given under one permission context says nothing under another. Ask for the current authorization.
- **Scope differs.** A preference for repo-a is not a preference for repo-b.

## Conflict

When two newer entries disagree, keep both with their sources and dates and ask the current owner to resolve it. Never pick the winner from the text itself (the latest wording, the longer note or the more confident phrasing).

## Past Approvals

A past approval recorded in memory does not authorize a new action. This holds most strongly for:

- A destructive action, such as deleting data.
- A private-data action, such as reading a personal record.

For either, ask for the current authorization through the native path. Show what changed since the old answer, so the owner can decide quickly.

## Related

- [agent-memory](../SKILL.md) - the skill this example belongs to.
- [memory-substrate-contract](../../../../../docs/policy/memory-substrate-contract.md) - the store and its record fields.
- [maintenance jobs](../../loop-engineering/references/maintenance-jobs.md) - the loop recipe that reads owner preferences.
- [Recovery after an uncertain write](../../../ai-development/ai-agent-development/references/lifecycle-hooks.md#capability-and-authority-limits) - why remembered text cannot restore permission.
