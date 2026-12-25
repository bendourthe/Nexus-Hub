# v4.16.14 Phase 2 - Final Checks and Publication

**Summary:** What the final phase of v4.16.14 found in the git guard, what it changed, and how the result was checked. Key topics: independent reviews, stricter approval rules, gate results, plan delta.

**Date:** 2026-12-24
**Evidence:** [last-phase evidence](../v4.16.14-last-phase-evidence.md)
**Decision:** [2026-12-24-git-guard-approval-window.md](../../../../../decisions/implemented/tooling/2026-12-24-git-guard-approval-window.md)

## Final behavior

Two independent reviewers attacked the Phase 1 code. They reproduced replies that approved the wrong command, so several rules became stricter.

| Rule | After Phase 1 | Final |
|---|---|---|
| Later turn that does not show the command | A plain report kept the 24 hours | Every such turn ends them |
| Yes after 15 minutes | Any plain yes | Only a bare yes, such as `Approve` or `yes, run it` |
| Approval plus a request | Any shown command, free words after a listed verb | Only a branch deletion, with a listed noun and no word that appears in a branch name |
| Newer blocked command | Named in the next message | Also shown to the user before a yes can approve it |
| Approval that was not used | Valid for 15 minutes | Also ends with the user's next message, unless that message approves again |
| Branch comparison | Only for a late approval | For every approved branch deletion with a known repository |
| Two calls at the same moment | Both could use one approval on Windows | A marker file lets one call use it |
| File held by another program | The reply got no answer | The user is asked to reply again |

The block message now also tells the agent to repeat the command in every closing message while it waits.

## Reviews

- **Adversarial:** three rounds by two reviewers, 31 reproduced findings, 29 fixed. The other two are DF-227 and DF-228.
- **Goal review:** a third reviewer checked all eight Definition of Done items on the changed code. Four differences between text and code were fixed.

The [evidence file](../v4.16.14-last-phase-evidence.md) lists examples and dispositions.

## Checks

- **Guard tests:** 293 passed. Changed statements covered: 94%.
- **Replay:** both refused replies of 2026-12-24 now run the deletion once.
- **Real client:** a combined approval after 1000 seconds ran the deletion once, and the same command was blocked again afterwards.
- **Full Windows gate:** not green in one run. Every failure was explained and passed when repeated. The causes are the installer problem BG-31, the time limits of QG-27, and one test that needs Python 3.12 (QG-31).

The [evidence file](../v4.16.14-last-phase-evidence.md#full-suite-testing-and-stabilization) holds the table of results.

## Plan delta

**Wrong assumption, not blocking.** The plan allowed a combined reply for every shown command. The guard lets the command run before the request, so `Yes, commit the fix` would have let `git reset --hard` discard the fix. Combined replies now approve only branch deletions. The guard asks for a separate approval in every other case, as the plan requires for unclear replies.

## CI impact

No pipeline file, command, dependency, or test file was added.

## Known Gaps

DF-224 to DF-228, BG-31, BG-32, and QG-31 in the [v4.16 ledger](../../known-gaps.md).
