# Decision: effort and Fast stay hidden for the agents built into Cursor and Antigravity IDE

Status: implemented - the Nexus Hub Settings panel shows only the approval mode in Cursor and Antigravity IDE

## Problem

After testing v4.16.15, the owner asked whether effort and Fast are really impossible for the agents built into Cursor and Antigravity IDE, where the panel shows only the approval mode. The standing rule is that the panel shows a control on an editor only if it works reliably there, needs no manual step, keeps keyboard focus where it is, and says only true things.

`docs/decisions/rejected/` holds no record on editor effort or Fast.

## Decision

Keep both controls hidden in both editors. The evidence is DF-254 in the [v4.16 known gaps](../../../releases/v4/v4.16/known-gaps.md), from a research round on 2026-12-28 in isolated copies of Cursor 3.33.23 and Antigravity IDE 1.107.0, with no message to a model.

- **Cursor:** effort and Fast for new chats work only while Cursor's Default Model setting is "Last Used", which no command can set, and keyboard focus can jump back to a new chat in its first 0.4 seconds. Open chats have no reliable path.
- **Antigravity IDE:** the level Antigravity draws cannot be read back, a stored default can be overridden by two code paths, and personal accounts have no Fast setting.

## Alternatives considered

- **Effort and Fast for new Cursor chats, shown only while "Last Used" is set.** Proven 10 of 10 with that setting through Cursor's documented `sessionStart` hook. Declined: the person must change a Cursor setting by hand, the old value shows for about 0.4 seconds, focus can move, and the hook payload carries the person's email and transcript path, which Nexus would have to discard.
- **Effort for new Antigravity chats through the stored default.** Declined: Nexus cannot read the level Antigravity shows, a wrong id is silently ignored, and reading valid ids needs a 335 MB private backend that signs in by itself.
- **A button that opens the editor's own model menu.** Declined: it is a manual step, which the panel does not ask of the person.

## Consequences

- The panel stays as shipped in v4.16.15: Cursor and Antigravity IDE show only the approval mode, so nothing in the panel can claim an effort or Fast value the editor does not use.
- A person who wants another effort or Fast in those editors picks it in the editor's own model menu.
- The question is reopened only by new evidence: a vendor documents a setting or command, or a new editor version changes the measured behavior. Any new probe of the Antigravity backend needs the owner's go-ahead first, because it signs in with the person's account.
