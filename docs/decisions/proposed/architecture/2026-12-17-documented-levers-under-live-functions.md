# Decision: Keep live functions on by default and put a documented lever under each one

Status: proposed - the settings extension keeps its live relay on by default, lists every path a control has on the running build (documented, relay, adapter, undocumented), states the value each session reports in effect, and ships a Nexus-owned Codex tab button that needs no vendor file change.

## Problem

On 2026-12-17 no installed vendor build was on the qualified list. The Codex tab button, the effort label, Fast mode and every Cursor control were inactive while the panel still reported success. Two causes: the exact-build adapters depend on one named build each, and the generator tied the Codex menu recipe to recognition of the chat code, so a chat-code change removed the tab button from a build whose manifest was unchanged.

## Proposal

1. A feature state module lists, per control and host, every path that exists on the running build with its source and a plain reason; the headline is the fastest working timing.
2. Nexus-owned title-bar buttons open Codex and Antigravity in a tab; the Codex route is the declared custom editor with a unique query, with the documented command as the second route. No vendor file changes.
3. The relay records requested, acknowledged and in-effect values per session. Status records are display data a same-user process can forge; no security claim is derived from them.
4. The generator derives each recipe independently.

The live relay stays on by default (owner decision, 2026-12-17).

## Alternatives considered

**Make the relay opt-in.** Declined by the owner on 2026-12-17: the live functions are the product's distinguishing feature, and an opt-in default would hide them from the people who need them.

**Remove the vendor adapters and rely on documented levers only.** Declined: the adapters on listed builds are the only way to reach the effort label and Fast mode in open conversations. They stay on listed builds, unchanged, and the panel states what each build can do.

**Download compatibility data to extend the qualified list.** Declined: the rule in `vendorQualification.ts` stands. A new build is qualified by a reviewed pull request and a release; nothing is fetched at run time.

**A hook that answers a vendor permission request with allow.** Rejected in planning: the mode file's seal does not prove who wrote the mode file. The v4.16.7 plan owns the full record of this decision.

**Nexus-managed conversations.** Declined: it would put Nexus Hub between the user and the vendor's session, which is a separate owner decision.

## Risks

- A feature state is only as good as its probe: a vendor that registers a command without declaring it, or the reverse, makes a path read wrong until the next probe (on an extension change and every ten minutes).
- The Antigravity tab command is undocumented and may disappear; the button then hides and the state reads Manual.
- Opening Codex with a unique query adds one editor group per click on Codex 26.1212; a later Codex build may treat the query differently.

## Acceptance criteria

- On a build that is not on the qualified list, the Nexus Codex button opens a conversation editor in a tab, confirmed through the tab API, with no vendor file changed.
- Each control states, per host, a headline and each path with its source and reason.
- The panel shows requested, acknowledged and in-effect effort per session, and an acknowledgment is never labeled as in effect.
- A failed anchor for one recipe does not remove another recipe from a proposed entry.
