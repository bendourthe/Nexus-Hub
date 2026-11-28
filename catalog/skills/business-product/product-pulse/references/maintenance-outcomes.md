# Maintenance Outcomes

Summary: how to report the results of a maintenance loop from local records without inflating any rate. It defines two separate outcome vocabularies (job disposition and pull request outcome), the populations and exclusions, review time versus code-edit time, unknown values, and a worked hand calculation on synthetic rows. Read it when summarizing automated maintenance work. It starts as a manual table, not a parser, and makes no claim about live results.

## When to Use

- A maintenance loop produced jobs and pull requests and someone asks "how did it go".
- A report mixes duplicates, no-change closes and merged work and the denominators are unclear.

Skip it for product usage or performance pulses; the parent skill covers those. This reference only covers maintenance results.

## Two Vocabularies

Job disposition (what happened to the problem):

| Value | Meaning |
|---|---|
| duplicate | The problem was already covered by an active job |
| nonreproducible | The problem could not be reproduced |
| already-fixed | The problem no longer exists, so no change was needed |
| work-proposed | A change was proposed |
| needs-human | A person must decide or act |

Pull request outcome (what happened to a proposed change):

| Value | Meaning |
|---|---|
| clean-merge | Merged as opened |
| automated-fix-merge | Merged after human review with no human code edit |
| human-edit-merge | Merged after a human edited the code |
| human-authored | A person wrote the change |
| closed-unmerged | Closed without merging |
| pending | Still open |

A duplicate, nonreproducible or already-fixed job is a valid no-change result. It has no pull request and never enters a pull request denominator.

## Populations and Rules

- **Window.** State the time window. Use only rows inside it.
- **Job population.** Every row in the window is a job row. Exclude rows with a missing or unknown disposition, and say why and how many. Rows with conflicting outcomes stay unresolved and are never counted as success.
- **Pull request population.** Count only reconciled jobs whose pull request was authored by the agent. Human-authored pull requests are reported on their own line.
- **Terminal pull requests.** Pending pull requests are reported as pending and kept out of the terminal denominator.
- **Review time versus code-edit time.** Report them separately. Human review is reading and commenting. Code-edit time is a person changing the code. A pull request can have review time and no edit time.
- **Unknown stays unknown.** A missing cost, usage or time value is reported as unknown. Never write zero for a value you do not have.
- **No publisher targets.** Do not copy external performance targets. Report what the rows show.

## Worked Example

Synthetic rows for one synthetic week. The same rows are the frozen sample in the oracle fixtures.

| Job | Disposition | PR | PR outcome | Authored | Review min | Edit min |
|---|---|---|---|---|---|---|
| J1 | duplicate | none | none | none | unknown | unknown |
| J2 | work-proposed | PR1 | clean-merge | agent | 5 | 0 |
| J3 | nonreproducible | none | none | none | unknown | unknown |
| J4 | already-fixed | none | none | none | unknown | unknown |
| J5 | work-proposed | PR2 | automated-fix-merge | agent | 20 | 0 |
| J6 | work-proposed | PR3 | human-edit-merge | agent | 30 | 45 |
| J7 | work-proposed | PR4 | closed-unmerged | agent | 15 | 0 |
| J8 | work-proposed | PR5 | pending | agent | unknown | unknown |
| J9 | needs-human | none | none | none | unknown | unknown |
| J10 | duplicate | none | none | none | unknown | unknown |
| J11 | needs-human | PR6 | human-authored | human | unknown | unknown |
| J12 | missing | none | none | none | unknown | unknown |
| J13 | work-proposed | PR7 | conflicting records | agent | unknown | unknown |

Hand calculation:

1. Job rows: 13. Excluded: J12 (no disposition), 1 row. Unresolved: J13 (records conflict), 1 row. Reconciled jobs: 13 - 1 - 1 = 11.
2. Job dispositions among the 11: duplicate 2, nonreproducible 1, already-fixed 1, work-proposed 5, needs-human 2. These add up to 11.
3. Agent pull requests: J2, J5, J6, J7, J8 give 5. J11's pull request is human-authored and J13 is unresolved, so neither is in this count.
4. Terminal agent pull requests: 5 minus the 1 pending (PR5) = 4.
5. Merged with no human code edit: PR1 and PR2 = 2 of 4 terminal = 50 percent. Merged after a human edit: PR3 = 1 of 4 = 25 percent. Closed unmerged: PR4 = 1 of 4 = 25 percent. Pending: 1 reported separately.
6. Review time over the 4 terminal agent pull requests: (5 + 20 + 30 + 15) / 4 = 17.5 minutes on average. Code-edit time over the same 4: (0 + 0 + 45 + 0) / 4 = 11.25 minutes on average.
7. Cost and usage: unknown for every row, so report unknown, not zero.

The 4 duplicate and no-change jobs (J1, J3, J4, J10) and the 2 needs-human jobs are in the job table only. If they were counted as pull requests the denominator would read 11 instead of 5, and the merge share would look worse than it is.

## Automation

An automated reader is out of scope. If the manual table becomes costly, request a separate change; do not add a parser here.

## Related

- [product-pulse](../SKILL.md) - the parent skill and its general report shape.
- [maintenance jobs](../../../workflow/loop-engineering/references/maintenance-jobs.md) - how the jobs and dispositions are produced.
- [scoped decisions](../../../workflow/agent-memory/references/scoped-decisions.md) - how owner preferences feed these jobs.
