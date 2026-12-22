# Decision: The relay applies Fast and the approval mode to open and new chats, with signed grants for anything looser

Status: proposed - the relay changes Fast and the approval mode in open Claude Code and Codex chats and overlays the approval fields of new Codex chats; a stricter value needs nothing, a looser one needs a grant signed in the extension host after a person's click; no hook answers allow

Summary: why Nexus Hub now changes Fast and the approval mode in chats that are already open, which design won and what it beat, and the residual risks that remain. Read it before widening the relay contract, changing the grant checks, or proposing a hook, a patch or a rule file that decides a permission.

Superseded in part: this record replaces the parts of [2026-12-17-approval-rows-without-allow-hooks.md](2026-12-17-approval-rows-without-allow-hooks.md) that kept an open conversation on its old mode and held the tightening lever (its proposal items 3 and 4). Its rejection of hooks that answer allow and of a patch of the vendor picker stands unchanged.

## Problem

The owner tested Nexus Hub Settings 0.9.0 in VS Code on 2026-12-18: Fast did not reach open Claude Code or Codex chats, the approval mode did not work for Codex in open or new chats and worked only for new Claude Code chats, and the panel text under the selector was longer than the control. The cause is one fact: the panel writes files that only new sessions read. The Codex client also sends its own `approvalPolicy` and `sandboxPolicy` on every `turn/start` from its permissions picker, which overrides a thread setting, so a thread-level change alone does not stick.

The relay (the wrapper that `claudeCode.claudeProcessWrapper` and `chatgpt.cliExecutable` point to) already sits on both vendor protocols and already changes effort in open chats. Changing Fast or the approval mode there is a security decision, because a looser value lets an agent act with fewer prompts or at a higher price.

## Proposal

1. The relay applies Fast and the approval mode to open chats through the vendors' documented requests: Claude Code `apply_flag_settings` with `fastMode` and `set_permission_mode`; Codex `thread/settings/update` with `serviceTier`, `approvalPolicy` and `sandboxPolicy`. It reads each result back (`get_settings`, the `system` `init` and `status` messages, `thread/settings/updated`) and reports requested, acknowledged and in effect separately; "in effect" appears only from a read-back.
2. For new and open Codex chats it overlays Nexus's approval values on the client's own `thread/start`, `thread/resume` and `turn/start`, with this precedence per field: a Nexus value that is provably as strict as the client's or stricter replaces it; a looser value, or a client value with no known strictness, replaces it only under a grant; where the client omits the field, the Nexus value is added only under a grant.
3. A stricter value, Fast off, and any value provably as strict as the one the relay observed need no grant. Fast on, a looser mode, and any change from a mode the relay cannot read need a grant: an Ed25519 signature made in the extension host's memory over `{kind, provider, scope, value, direction, epoch, nonce, issuedAt, expiry, keyId}`, after a click in the host's own modal that names the exact values and the number of open chats. The relay holds only the public key. The design, its decisions and its bypass table are in `docs/releases/v4/v4.16/development/v4.16.8/channel-design.md`.
4. The approval guard (both siblings) blocks an agent tool call that writes the key, the grants, the relay config, the launcher, the installed runtime or script, the engine catalog copy or the launch settings.
5. No hook answers allow. A chat the relay does not control (opened before the relay or before the window reload, started in a terminal, or running an older relay) is shown as "not controlled by Nexus" and is never reported as changed.

## Alternatives considered

- **A hook that answers a vendor permission request with allow.** Rejected, unchanged from the 2026-12-17 record: the mode file's seal does not prove who wrote it, the guard covers Claude Code only, and a confirmation for a setting is not a standing decision-maker.
- **A shared-key signature or the panel-token file.** Rejected: the relay must read the key, so a same-user agent can read it and sign too.
- **A local endpoint with peer verification.** Rejected: Node exposes no peer process identity or credentials for a named pipe or socket, so the relay could not tell the extension host from another local process.
- **Ask rules in `~/.claude/settings.json` (option A of the 2026-12-17 record).** Not built. An agent can delete the rules, so they only add prompts and are not a security control; the relay route replaces their purpose and the held lever (DF-205) is closed by this record.
- **A patch of the vendor permission picker.** Rejected: it edits vendor code, breaks on the next vendor build, and the vendor documents Custom (config.toml) as its supported route.
- **Doing nothing.** Leaves the owner's report open: Fast and the mode stay next-session only, and the Codex picker keeps overriding the mode in every new chat.
- **Negotiating the Codex experimental capability from the relay.** Not built. It would rewrite the client's `initialize` request and widen the contract; the overlay of the client's own stable requests needs no capability, and a change to an already open Codex chat is sent only when the client itself enabled the experimental API.

## Acceptance criteria

- A looser Fast or approval value never reaches a chat without a signature from the same window's host: tested with no grant, an expired grant, a replayed nonce, a grant signed by another key, a tampered value, another window's grant, and a revoke (`grants.test.ts`, `liveFields.test.ts`, `liveRelayEndToEnd.test.ts`).
- A stricter value applies with no window; a decline changes nothing (`liveApprovals.test.ts`, `fastMode.test.ts`).
- The relay classifies a change against the mode it observed from the vendor, never against the saved preference, and a refused or unacknowledged request never changes that value.
- The guard tests pass for both siblings with every protected path and the bypass strings the independent review found.
- Two independent security reviews are recorded, with no high finding open (`security-review-channel.md`, `security-review.md`).

## Risks

Accepted residual risks, in plain words:

- Whoever can write the public-key file can substitute a key and sign grants.
- An agent running inside Codex, where no guard runs, can write the same paths.
- A process that runs outside a guarded tool call can do the same.
- Editing the bridge binary, the launcher or the installed relay script defeats the relay on a host the guard does not cover; the guard matches text and cannot see a path built in pieces or written by a script.
- The relay relies on an experimental Codex method for chats that are already open; a vendor update can change it, and an unknown protocol version passes through unchanged.
- Chats the relay does not control get no live change.
- The signature scheme is classical (Ed25519). The records live minutes and stay on one machine, so the exposure is small; revisit when the extension's minimum Node offers a stable post-quantum signature.

Review result (2026-12-18): two independent reads. The first, at the end of Phase 2, found one high issue (a stale observed mode let a plain file send a looser value) and several medium and low ones; all were fixed and are held by tests (`security-review-channel.md`). The second, over the whole change, found no critical or high issue and three medium ones (guard bypasses on Windows names and file-writing programs, an unguarded rest of the relay, and a held Codex grant that overrode a later stricter pick in the chat) plus lows; all were fixed and are held by tests (`security-review.md`). A third, general review of the final diff at the end of Phase 4 found the signed-grant rule intact and two medium defects in the relay's messages to the panel (a Codex change was not offered for confirmation when the client had not enabled the experimental API, and a Fast request asked for a confirmation although the vendor already reported Fast on); both are fixed and held by tests, and the lower findings are recorded as known gap WN-108. The remaining risks are the ones listed above, plus DF-206 (an open Codex chat needs the experimental API) and DF-207 (no live Codex turn observed).

## Amendment 2026-12-19: confirmation in the panel

The owner decided on 2026-12-19, after a plain explanation of the trade-off, that a looser approval mode or Fast on is confirmed in the Nexus panel card instead of the editor host's window. The host window is used only when the panel is closed. A confirmation counts only when it carries a one-time id that the extension host issued for that exact question; a stale or invented id is ignored, and the host still signs the grant only after it receives a matching answer.

This slightly lowers the rule in the 2026-12-18 review that only the host window signs a grant. The residual risk is that broken or tampered panel code could answer a question. An agent tool call or a file still cannot, because neither can obtain the id the host issued. Tests: `fastMode.test.ts` and `liveApprovals.test.ts`.

### Alternatives considered

- **Keep the host window only.** Rejected by the owner: the window text was unreadable and sat far from the control, and the owner accepted the small residual risk after the explanation.
- **Confirm in the panel with no one-time id.** Rejected: any message from the panel page would then sign a grant.
- **Doing nothing.** Leaves the unreadable window in place.

## Amendment 2026-12-20: one confirmation, every window

The owner asked that a change made in one window apply to all open windows. Effort, stricter values, Fast off and the guardrail switches already reach every window through the shared hub files. A looser value did not: a grant is signed with one window's key and a relay reads only its own window's key, so a confirmed Fast on or looser approval mode reached the chats of the window that was clicked and no other.

Each window now also reads the signed grant records of the other running windows of the same user (`GrantMirror` in `src/grants.ts`, polled every 500 ms by `createLiveControl`). A record is used only when it verifies against the public key that window published, exactly as a relay verifies it, and its window is a running process. The window then signs the same value again with its own key for its own relays. A copy takes the source's expiry, so it never outlives it; a revoke is copied, so a stricter choice in any window ends the copies; a value chosen later in this window is never replaced by an older record from another; a record is copied once, so two windows cannot pass copies back and forth. No window signs a looser value that no window signed after a person's click.

What this accepts: a process that can already write another window's key file and grants folder can sign for that window, so it can now also reach the other windows. That is the first residual risk above (the control folder is the trust boundary) and it is not widened to a process that cannot write there. What it does not accept: a record that fails verification, one from a window that is not running, an expired one, or a looser value with no signed source. Tests: `grantMirror.test.ts`; gate scenario `owner-multiwindow`.

### Alternatives considered

- **One shared key for all windows.** Rejected: a key that lives in one window's memory cannot be shared without writing it to disk.
- **Let every relay accept any live window's key.** Rejected: it widens what a relay trusts, and a relay is the component that must stay small and strict.
- **Confirm again in each window.** Rejected by the owner's request: one click must apply everywhere.
- **Doing nothing.** Leaves Fast on and looser approval modes in the clicked window only.
