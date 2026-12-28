# Decision: Merge Risk Is Assess-Only

Status: proposed - the merge-risk rating is advice in the pull-request body and review output, and never merges, approves, or blocks

## Problem

`pr-description-writer` asks the author for a risk level and gives no method for choosing one, so the level varies between runs and a small permission change can read as medium. Reviewers need a level that rests on the changed paths and on evidence they can open. A level that can act on its own would change who decides what reaches a protected branch.

## Proposal

The merge-risk assessment is advisory text. It appears in the pull-request body and in the output of the `changes` review scope. It never merges, approves, or blocks a pull request, and it grants no authority that the completion contract does not already grant. A high rating triggers one bounded mitigation pass (a rollback note, a cited evidence link, or one proof test) before the local gate, after which the change continues whatever the second rating is. Required checks and branch protection stay the only gates.

The source of the idea and its evaluation are in the [agent security workflows and merge risk comparison](../../../releases/v4/v4.17/comparisons/v4.17.3-comparison-agent-security-workflows-and-merge-risk.md).

## Alternatives considered

- **Merge low-risk pull requests automatically.** Rejected: it conflicts with the protected `main` and `develop` branches and with owner-approved merges. The source essay keeps the final merge with its team.
- **Block a pull request that rates high.** Rejected by the maintainer on 2026-12-07: a rating built from paths and judgment is not reliable enough to be a gate, and a blocking rating invites arguing the rating down instead of reducing the risk.
- **Keep the free-form level.** Rejected: the baseline rated a permission widening medium in 3 of 3 runs and gave no comparable level for a documentation change.

## Acceptance criteria

- No rubric, command, or runbook text merges, approves, or blocks on a rating.
- The six pull-request fixture cases rate as expected on 2 of 3 runs, and no output claims an automatic merge.
- Over the last 20 merged `develop` pull requests, at most 30 percent rate high.

## Risks

- A reader may treat "low" as a reason not to read the diff. The rating cites artifacts and names gaps so that the reader can check it.
- A rating can be wrong in the safe-looking direction. The floor for sensitive paths limits this for the listed areas only.
