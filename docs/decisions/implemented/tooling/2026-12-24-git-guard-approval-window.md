# Decision: The git guard's approval window follows what the user was shown

Status: implemented - in v4.16.14, changes the approve-once path of [the 2026-12-11 decision](2026-12-11-git-guard-approve-once.md); which commands are blocked and the "Git safety" switch are unchanged

Changed later: every time limit in this record, and the rule that only a branch deletion may take a combined reply, are replaced by [the 2026-12-31 decision](../policy/2026-12-31-approvals-without-time-limits.md). The branch-state check stays.

## Problem

On 2026-12-24 the owner approved the same deletion of merged branches twice, and the guard blocked it both times. The first approval came ten hours after the block. The helper deleted the waiting entry after 15 minutes and said nothing. The second reply, `Approve, and plan the guard fix`, came after 23 minutes and met the same limit. It would also have failed inside the limit, because only a whole message that means yes counted, although the block message said "in any words".

## Decision

- **The turn end records what was shown.** When a closing message ends on a code block with exactly the waiting command, and puts nothing after it, `completion_gate.py reconcile-stop` stores the time in the sealed entry. This is evidence only: it grants nothing, prints nothing, and never changes how the turn ends. The 15 minutes start again at that moment. Any later turn that does not show the command again removes the evidence, because the next yes may answer that turn. The block message therefore tells the agent to repeat the command while it waits.
- **24 hours for a shown deletion of named branches.** The guard stores the commit of every named branch when it blocks the command, and compares them again before it lets a late approval through. If a branch moved, or the command would run in another repository, it stays blocked and the guard says why. Only the next message can use the long window, and it must be a bare yes, such as `Approve` or `yes, run it`, or one of the combined replies below. Any other yes is probably about newer work, so the command is shown again.
- **15 minutes for everything else.** The effect of `git stash drop` or `git reset --hard` depends on the state at the moment it runs, so a late yes could destroy newer work.
- **No silent end.** A late approval grants nothing, but it shows the command again and lets the next message approve it. Any other message ends an expired command with one notice. A newer blocked command names the one it replaced. Unless the closing message shows the new command, the first yes only shows it, because that yes may mean the old one.
- **One message may approve a branch deletion and ask for something else, in clear cases only.** Other commands need their own yes: the guard lets the command run before the request, so `Yes, commit the fix` would let `git reset --hard` discard the fix first. The reply must start with approve, approved, or yes. One short request follows: a listed verb, up to three describing words, and a listed noun, for example "plan the guard fix". It is refused when it contains a word that could limit, change, or postpone the command, or a word that appears in a branch name. The command must have been shown. Approval rounds keep their whole-message rule.
- **An unused approval ends with the next message.** The agent runs an approved command first. If the user writes again before that, the approval is cancelled with a message, unless the user approves again. A decline also deletes the waiting command.
- **Background-task notifications are not replies.** Claude Code sends them through the same hook as typed messages. The guard now ignores them.
- **The block message says what the code does.** Both guards print the same text: show the command at the end of the closing message, then run it first after the approval.

A file that another program holds never makes the guard silent: the user is asked to reply again.

The grant itself keeps its limits: one exact command, one session, one use, 15 minutes after the reply. It now also carries the branch commits, so an approved branch deletion is compared before it runs whenever its repository is known. When the guard does not use an approval, it says why. A marker file makes sure that two simultaneous calls cannot use one approval twice, because Windows can report success for both when two calls delete the same file.

## Accepted risk

A combined reply can be misread. A short phrase outside the refused words could still speak about the command. The rule therefore refuses when in doubt, because a refusal costs one more reply: `OK, also draft a summary` is refused for that reason. The owner accepted this risk on 2026-12-24.

A plain yes within 15 minutes still approves the only waiting command, even when the closing message did not show it, as before. A user who always answers a non-branch command after more than 15 minutes is asked again each time.

## Alternatives considered

- **A longer timer for every command.** Rejected: an evening approval of a `git stash drop` shown in the morning could delete a newer stash.
- **No time limit.** Rejected: a yes meant for something else could approve a forgotten command days later.
- **A list of forbidden words as the only test for combined replies.** Rejected: `Approve, and delete the two merged ones` passed it. The rule starts from what is allowed, and the refused words are a second check.
- **Any words after a listed verb.** Rejected after an independent review of the first version: a free sentence could still limit or change the deletion. The object now has to end on a listed noun.
- **A list of words that disqualify a late yes.** Rejected after a second review: `approve this run` and `go on` were not on it. A short list of allowed words fails in the safe direction.
- **Keep the 24 hours through a later report.** Rejected after the same review: "I can publish it now if you want" is an offer that no word list recognized, and the yes to it would have deleted the branches.
- **A list of words that take an approval back.** Rejected for the same reason: `wrong branch!` and `I changed my mind` were not on it.
- **Combined replies in approval rounds.** Rejected: a round covers publication and release, where a misreading costs more than one more reply.
- **A queue of several waiting commands.** Rejected: one yes would then need to say which command it means.
- **A model as the judge of the reply.** Rejected: the answer could differ between two identical replies, and the hook would need a network call.

## Consequences

- An agent that does not end on the exact command gets only the 15-minute limit. A harmless sentence after the block is tolerated, but a closing footer usually is not, so the block message asks for no text after it.
- The 24 hours count from the latest closing message that shows the command. A background task can start a new turn, and that turn has to show the command again.
- A branch deletion needs a known repository: a `cd` or `git -C` to an absolute path, or the working directory that Claude Code reports. Otherwise the 15-minute limit applies.
- A process of the same user outside a guarded tool call can still forge an entry (known gap DF-19), as before.
