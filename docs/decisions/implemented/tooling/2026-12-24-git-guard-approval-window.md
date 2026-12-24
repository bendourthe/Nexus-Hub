# Decision: The git guard's approval window follows what the user was shown

Status: implemented - in v4.16.14, changes the approve-once path of [the 2026-12-11 decision](2026-12-11-git-guard-approve-once.md); which commands are blocked and the "Git safety" switch are unchanged

## Problem

On 2026-12-24 the owner approved the same deletion of merged branches twice, and the guard blocked it both times. The first approval came ten hours after the block. The helper deleted the waiting entry after 15 minutes and said nothing. The second reply, `Approve, and plan the guard fix`, came after 23 minutes and met the same limit. It would also have failed inside the limit, because only a whole message that means yes counted, although the block message said "in any words".

## Decision

- **The turn end records what was shown.** When a closing message ends on a code block with exactly the waiting command, and asks nothing after it, `completion_gate.py reconcile-stop` stores the time in the sealed entry. This is evidence only: it grants nothing, prints nothing, and never changes how the turn ends.
- **24 hours for a shown deletion of named branches.** The guard stores the commit of every named branch when it blocks the command, and compares them again before it lets a late approval through. If a branch moved, or the command would run in another repository, it stays blocked and the guard says why. Only the next message can use the long window.
- **15 minutes for everything else.** The effect of `git stash drop` or `git reset --hard` depends on the state at the moment it runs, so a late yes could destroy newer work.
- **No silent end.** A late approval grants nothing, but it shows the command again and lets the next message approve it. Any other message ends an expired command with one notice. A newer blocked command names the one it replaced.
- **One message may approve and ask for something else, in clear cases only.** The reply must start with a plain yes, followed by one short request that begins with a listed verb such as plan, write, or fix. It is refused when it contains a word that could limit, change, or postpone the command, or a word taken from the command. The command must have been shown. Approval rounds keep their whole-message rule.
- **Background-task notifications are not replies.** Claude Code sends them through the same hook as typed messages. The guard now ignores them.
- **The block message says what the code does.** Both guards print the same text: show the command at the end of the closing message, then run it first after the approval.

The grant itself is unchanged: one exact command, one session, one use, 15 minutes after the reply.

## Accepted risk

A combined reply can be misread. A sentence outside the refused words could still speak about the command. The rule therefore refuses when in doubt, because a refusal costs one more reply. The owner accepted this risk on 2026-12-24.

A plain yes within 15 minutes still approves a command that the closing message did not show, as before.

## Alternatives considered

- **A longer timer for every command.** Rejected: an evening approval of a `git stash drop` shown in the morning could delete a newer stash.
- **No time limit.** Rejected: a yes meant for something else could approve a forgotten command days later.
- **A list of forbidden words as the only test for combined replies.** Rejected: `Approve, and delete the two merged ones` passed it. The rule starts from what is allowed, and the refused words are a second check.
- **Combined replies in approval rounds.** Rejected: a round covers publication and release, where a misreading costs more than one more reply.
- **A queue of several waiting commands.** Rejected: one yes would then need to say which command it means.
- **A model as the judge of the reply.** Rejected: the answer could differ between two identical replies, and the hook would need a network call.

## Consequences

- An agent that does not end on the exact command gets only the 15-minute limit.
- A branch deletion needs a known repository: a `cd` to an absolute path, or the working directory that Claude Code reports. Otherwise the 15-minute limit applies.
- A process of the same user outside a guarded tool call can still forge an entry (known gap DF-19), as before.
