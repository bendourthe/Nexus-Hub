# Workflow Path Coverage

Summary: a table that records, for one traced workflow, which paths were inspected, which have tests, which tests ran, and what was observed at runtime, so partial inspection never reads as proof. Read this after a workflow record exists for the selected critical path and before findings are written.

## When to use

- A review or context analysis selected one critical path and produced a workflow record (see `analyze-codebase` references/workflow-record.md).
- Skip it when no workflow was selected. It adds no scenario quota and no test generator.

## Path table

Write one table per workflow, keyed by the record's report-local ID and one path ID per row (`WF-1/P1`, `WF-1/P2`, and so on). Cover each category below that applies. A category that does not apply gets a row that says `not applicable` with the reason.

| Category | Question |
|---|---|
| normal | Does the intended successful flow reach its outcome? |
| denied | What happens to a caller without authority or with invalid input? |
| duplicate or replay | What happens when the same request arrives twice or is retried? |
| concurrent | What happens when two requests overlap on the same state? |
| timeout or unknown effect | What happens when a dependency does not answer and the effect is unknown? |
| partial failure | What state remains when a later step fails after an earlier step succeeded? |
| recovery | How is a wrong or unknown state corrected or reconciled? |

Columns, all required:

| Path ID | Category | Code evidence | Requirement | Source inspected | Test present | Test executed | Runtime observed | Unknowns |
|---|---|---|---|---|---|---|---|---|

Cell values for the four state columns are `yes`, `no`, `not examined` or `not applicable (reason)`. Rules:

- Code evidence is a revision-bound repository-relative file and symbol or line. Requirement is the requirement ID and its provenance, or `none supplied`.
- The four states stay separate. Reading code is not a test; a test that exists is not a test that ran; a test that ran is not runtime observation of the workflow.
- Missing, malformed or contradictory evidence becomes `not examined` or an unresolved row with both observations kept, never `yes`.
- An unreachable dependency leaves the effect `unknown`. Do not turn a gap into a pass or into zero risk.
- A passing check is reported as exactly that check, not as safety of the workflow.

## Unknown effects

For a lost or timed-out response, record that the effect is unknown and what would settle it (the dependency's documented behavior, a reconcile read, an idempotency key). Never infer that a retry is safe. Reuse the accepted Unknown Effect recovery guidance instead of writing a competing policy.

## Delegations

- Test construction and boundary inputs: `edge-case-generator`.
- Abuse of workflow rules, invariants and race analysis: `business-logic-abuse`.
- Observing behavior by running it: `functional-verification`.

Do not copy their methods here. Name the path and hand the construction to them.

## Output placement

Put the table in the context report under Key Components, directly after the workflow record, and carry its path IDs into the findings. Findings admitted by the review phases keep their own severity and confidence; the table only informs where evidence exists.
