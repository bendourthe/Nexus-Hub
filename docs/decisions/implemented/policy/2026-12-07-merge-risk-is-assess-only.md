# Decision: Merge Risk Is Assess-Only

Status: implemented - the merge-risk rating is advice in the pull-request body and review output, and never merges, approves, or blocks

## Problem

`pr-description-writer` asked the author for a risk level and gave no method for choosing one, so the level varied between runs and a small permission change read as medium in 3 of 3 baseline runs. Reviewers need a level that rests on the changed paths and on evidence they can open. A level that could act on its own would change who decides what reaches a protected branch.

## Decision

The merge-risk assessment is advisory text. `pr-description-writer` writes it into the pull-request body, `/review changes` reports it, and the final phase of `/implement` records it before the full local gate and copies it into the integration pull request. It never merges, approves, or blocks a pull request, and it grants no authority that the completion contract does not already grant. A high rating triggers one bounded mitigation pass (a rollback note, a cited evidence link, or one proof test), after which the change continues whatever the second rating is. Required checks and branch protection stay the only gates.

The rules live in `catalog/skills/workflow/pr-description-writer/references/merge-risk-rubric.md`. The source of the idea and its evaluation are in the [agent security workflows and merge risk comparison](../../../releases/v4/v4.17/comparisons/v4.17.3-comparison-agent-security-workflows-and-merge-risk.md).

## Alternatives considered

- **Merge low-risk pull requests automatically.** Rejected: it conflicts with the protected `main` and `develop` branches and with owner-approved merges. The source essay keeps the final merge with its team.
- **Block a pull request that rates high.** Rejected by the maintainer on 2026-12-07: a rating built from paths and judgment is not reliable enough to be a gate, and a blocking rating invites arguing the rating down instead of reducing the risk.
- **Keep the free-form level.** Rejected: the baseline rated a permission widening medium in 3 of 3 runs and gave no comparable level for a documentation change.

## Consequences

- A rating has no enforcement value. A reader who treats "low" as permission to skip the diff gets no protection from it, so the rating cites artifacts and names its gaps.
- The floor for sensitive paths limits wrong low ratings for the listed areas only. Distributed skill and command prose is not a listed area, although it changes what installed agents do.
- To keep high ratings at 30 percent of recent pull requests or fewer, two narrowings apply: a release preparation that changes only the project's own version, counts, and checksums does not match, and a test case or test data file does not match on its own. Over the last 20 merged `develop` pull requests, 6 rate high.
- Each caller links the rubric and does not restate it, so a rule changes in one place.
