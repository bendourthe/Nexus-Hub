# Agentic Throughput Metrics

Summary: three throughput metrics for a pulse window, each computed from local git history and, for cost, a local figure the user supplies. It defines cost per merged pull request, cycle time, and automation percent, with the local source, the computation, and the unavailable path for each. Read it when a pulse should say how much merged work the window produced and what it cost. It adds no outbound call and no analytics service.

## Rules for every metric

- Local only: git history in this checkout, plus a spend figure the user copies from their own records. No metric is computed by sending data to a service.
- An uncomputable metric reports `unavailable` with the exact missing input. An empty window reports `no-data`. Neither is ever shown as zero, because a zero reads as a measurement.
- A metric is shown with its definition and its limit in the same line.

The helper `scripts/pulse_throughput.py` computes all three from a repository and a window:

```bash
python catalog/skills/business-product/product-pulse/scripts/pulse_throughput.py --repo . --since 2026-11-15 --until 2026-12-15 --attribution-forbidden
```

## Cost per merged pull request

| Field | Content |
|---|---|
| Definition | Spend in the window divided by merge-commit pull requests merged in the window |
| Local source | A spend figure and its unit that the user supplies from a local export or invoice (`--spend`, `--spend-unit`); merged pull requests from git |
| Computation | `spend / merged_prs`, reported in the supplied unit |
| Unavailable path | No spend figure supplied: `unavailable`, naming the missing figure and unit |

Locate the usage data before promising this metric. The shared usage probe (`/usage`) reports the percent of each limit window, not spend, so it cannot feed this metric. Token counts in a transcript are tokens, not currency, and need a price with a date the user supplies. If neither exists, say so in the report rather than estimating.

Spend caps are a different job: [[ai-billing-safeguards]] enforces a cap, and this skill measures throughput.

## Cycle time

| Field | Content |
|---|---|
| Definition | Median hours from the first commit on a pull request's branch to its merge commit |
| Local source | `git log --merges --first-parent` plus `git log --reverse <first-parent>..<second-parent>` |
| Computation | Median of (merge commit committer time minus first branch commit author time) over the window |
| Limit | A proxy: the pull request open time is not stored in git, so branch work started before opening is counted |
| Unavailable path | Shallow clone: `unavailable`. No merge-commit pull request in the window (squash and rebase merges leave none): `no-data` |

## Automation percent

| Field | Content |
|---|---|
| Definition | Share of merged pull requests whose merge subject or branch matches a bot identity pattern (default `dependabot`, `renovate`, `github-actions`) |
| Local source | The merge-commit subject, which carries the source branch |
| Computation | `identity_visible_prs / merged_prs`, in percent |
| Limit | It counts only work under a bot identity or branch name. Agent work committed under a human identity is not seen |
| Unavailable path | Where a repository forbids AI attribution lines and footers, git cannot separate agent work from human work: the metric is `unavailable` for that reason, and the identity-visible count is shown beside it, labeled as such |

The helper exits 2 with one line when `--spend` is negative or not finite, `--bot-pattern` is not a valid regular expression, or git fails (not a repository, or git missing). Git output is read as UTF-8, so a non-ASCII merge subject is safe.

A proxy shown without its limit is worse than no metric. This repository forbids AI attribution, so its automation percent is `unavailable`; pass `--attribution-forbidden` to record that.

## Worked result

A window from 2026-11-15 to 2026-12-15 on this repository: 154 merge-commit pull requests, median cycle time 1.7 hours, cost per pull request `unavailable` (no spend figure supplied), automation percent `unavailable` (attribution is forbidden; 0 of 154 pull requests were under a bot identity). Re-run the helper rather than quoting these numbers.

## Verification

- [ ] Each metric states its local source, computation, and unavailable path
- [ ] No metric names a hosted analytics endpoint
- [ ] An unavailable metric names exactly what was missing
- [ ] An empty window is `no-data`, not zero
- [ ] Automation percent states what it does not capture
