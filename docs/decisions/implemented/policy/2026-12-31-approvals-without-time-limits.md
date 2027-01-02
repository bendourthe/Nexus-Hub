# Decision: Approvals that wait for the owner have no time limit

Status: implemented - in v4.17.4, git guard approvals and plan or release approval rounds no longer expire; one reply approves one shown request, once, in its repository, turn and session

Supersedes in part: the time limits of [the 2026-12-11 decision](../tooling/2026-12-11-git-guard-approve-once.md) and [the 2026-12-24 decision](../tooling/2026-12-24-git-guard-approval-window.md), and the 30-minute window of [the 2026-12-11 display-check decision](2026-12-11-loosen-approval-display-check.md). Their other rules stand.

## Problem

On 2026-12-31 the owner approved one `git clean -fdX` command four times before the git guard let it run. The guard started its 15-minute window at the block, and the turn-end check that should have restarted it when the closing message showed the command recorded nothing. Each late reply only reset the window, and the next reply, 20 minutes later, was refused again with "Your approval came after the request had expired, so nothing was approved".

The owner's rule, recorded the same day: "There should be no timer on it. Approval should be accepted in any form of text that indicate approval, and at any time."

The git guard carried three limits in `scripts/git_guard_grant.py`: 15 minutes to approve a waiting command, 15 minutes to use a grant, and 24 hours for a shown deletion of named branches. Approval rounds for plans and releases in `scripts/approval_binding.py` accepted a reply only within 30 minutes of the display and only as the next message.

## Decision

No approval that waits for the owner expires on a clock. The owner's approving reply counts whenever it arrives, in their own words.

The timers did three safety jobs. Each has a replacement that never expires on its own:

| Job the timer did | Replacement |
|---|---|
| A late "yes" meant for something else | **Newest request wins.** One reply approves at most one request: the one shown most recently. If an approval round was rendered after the git command was blocked, or the agent's latest closing message did not show the command (it asked something else, or said something else), the reply answers that, and the git command is named as still waiting. The block message tells the agent to end every closing message with the waiting command, so this costs nothing when the agent follows it. When the closing text is unavailable, a reply after the first one since the block must contain an explicit approval word. |
| A command the owner never saw being approved | **Shown commands only.** Every distinct command blocked since the owner's last message is kept. With one waiting, an approving reply grants it. With several, a plain approval grants none and the reply lists them; `approve <n>` or `approve all` grants as named. |
| An approval used much later, somewhere else | **Place and turn binding.** A grant records the repository and folder it was shown for and is refused anywhere else. A grant the agent does not use in the turn that received it ends at that turn's end, with a message naming the command. Each grant carries a unique id, so approving the same command twice allows it twice, once per approval. |

A session's waiting commands and grants are removed when the session ends and when it is resumed.

Replies that approve and add a request follow a git-only rule: the reply starts with a plain approval, the rest has no condition word (but, first, before, after, only, except, without, unless, if, not, keep, instead) and names no path, branch or ref of the command, and the command does not discard the working tree or the index (`reset --hard`, path `checkout` or `restore`, `clean`, `stash drop` or `clear`). Any other combined reply grants nothing and names the command as still waiting. `classify_reply` keeps judging whole messages for approval rounds; its vocabulary grows to cover a corpus of at least 20 approving phrasings.

An approval round stays answerable until it is used, declined, replaced by a render with a different summary, or a later agent turn asks the owner something else. Showing the same round again with the same summary keeps it answerable.

## Alternatives considered

- **Keep 15 minutes.** Rejected: it is the cause of the incident and breaks the owner's rule.
- **A longer fixed window (2 hours or 24 hours).** Rejected: any fixed window still refuses a genuine late approval, which is what the owner ruled out; it moves the trap without removing it.
- **Restart the window when the closing message shows the command (v4.16.14).** Rejected: it depends on a turn-end signal that failed on 2026-12-31, and it still expires.
- **Grant on any approving reply with no targeting rule.** Rejected by the v4.17.4 plan review: the agent could show one command, block another before its turn ends, and collect the owner's "yes" for the one never shown; a "yes" to a later question could also approve a waiting `git reset --hard`.
- **Re-check the repository state when the grant is used.** Kept only where it is exact: the branch-state check for named branch deletions stays. A general state check for `clean` or `reset --hard` cannot tell which changes the owner accepted.

## Consequences

- The owner approves once, whenever they answer, in their own words. A second question appears only when the agent itself created ambiguity (two different commands waiting), when the agent's last closing message did not show the command, or for a combined reply on a command that discards work.
- A shown state-dependent command acts on the repository as it is when the agent runs it, which is within the turn of the approval; the owner judges it while seeing it.
- Residual risk: an agent that starts a nested `claude --continue` or `--resume` from a tool call can still send a prompt through the same session's prompt hook. This is recorded as a v4.17.4 known gap.
- Residual risk: a second approving reply keeps an unused approval, so a reply sent twice never costs a new request. After a turn that ended without a Stop event, that approval can reach the next turn (v4.17 DF-20).
- The process-ownership guard's approve-once path (v4.17 DF-4) should reuse these rules.
