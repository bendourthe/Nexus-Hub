# Decision: One panel confirmation is kept until the value changes, and a stated Codex mode is never loosened

Status: proposed - Nexus Hub Settings stores a person's confirmation of Fast or a looser approval mode in the editor's secret storage and signs the short grant again from it; the Codex relay replaces a mode the client states only with an equal or stricter one

Summary: why the second confirm buttons were removed, what is now stored and where, how long a signature lasts, what the Codex relay changes on a request, and the residual risks a security review must accept.

## Problem

A grant lasts 15 minutes and its signing key lives in one window's memory. Any relay that started later (after a window reload, in a new window, or for a new chat) found only an expired grant, so the panel asked a person to confirm the same value again with a second button. The owner rejects that step.

Separately, a held grant let the relay replace the approval fields a Codex client sends with looser ones. The client sends what its permission chip shows (a pick saved in Codex's own menu, or a value read before the panel changed), so a turn could run with more access than the chip said.

## Proposal

1. **What is stored.** At most one confirmation per kind and provider (`kind`, `provider`, `value`, panel `choice`, and `at`, the time of the click) in VS Code `SecretStorage` under `nexusHub.confirmedLive.v1`. It is written only after a person's click on the panel card or dialog for that value and after the write succeeded. It is never in a file under the hub.
2. **Signing.** The signed format, key handling, scope check and 15 minute lifetime of a record are unchanged. Every window signs the stored confirmations at start, when the store changes, and every 5 minutes. The `epoch` of a record is now the time of the choice it carries (before: a counter that started at the window start), and a renewal or a mirrored copy keeps it, so a revoke or a pick made later always wins. A mirrored revoke keeps its epoch too, and ends only confirmations older than it.
3. **End.** A confirmation is deleted when a stricter value is chosen in any window or a panel read shows another value. A window whose panel read shows another value ends only confirmations made before that read began, and its revoke carries the ended confirmation's own time, so a window that has not yet seen a newer click cannot cancel it (observed with two real windows). A pick inside a chat does not delete it: the relay that saw the pick refuses every confirmation of that kind made before the pick, so the person must choose the mode again for that relay. The Codex relay serves all Codex chats of a window; a Claude relay serves one chat.
4. **Also granted from the card.** A click on the card of a value is a confirmation even when the engine asked for none, because open chats can still be stricter than that value.
5. **Codex requests.** A field the client states with a known strictness is replaced only by an equal or stricter value. A looser value reaches a thread through `thread/settings/update`. A grant still applies where the client omits a field or states a value with no known strictness.

## Residual risks

- A confirmation now has no time limit. If the value is made stricter outside the panel while no window is open, the stored confirmation is signed again at the next start and is dropped only when a panel next reads the settings. An agent that writes the looser value back in that interval would reach chats without a new click.
- A process that can decrypt the editor's secret storage as this user could add a confirmation. That is a stronger position than the one the grant files already assume.
- A Codex view with no message yet keeps its old label (DF-211, DF-212).

## Alternatives considered

- **Keep the confirmation only in extension host memory and renew from it.** Stronger: nothing on disk can bring a looser value back. Not chosen: after the editor restarts, a confirmed value needs a second choice wherever the vendor setting does not hold it, and the owner rejects a second step. The vendor setting cannot carry it, because an agent can write that file. A reviewer who weighs the residual risk higher can take this option by not persisting; the renewal and ordering rules stay the same.
- **A longer grant lifetime.** Rejected: it does not survive a reload, which removes the key, and it lengthens how long a stolen record works.
- **Persist the signing key.** Rejected: a key on disk lets any process of the user sign any value.
- **Keep the confirmation in a file under the hub.** Rejected: an agent can write it.
- **Restrict Codex `configRequirements/read` so a saved pick is dropped.** Tried in the real client 26.1218.51550: it overrides the pick after a window reload (sometimes after a new chat), never in a view as it stands. Codex's own menu then shows the mode greyed out as "Disabled by requirements.toml". Lifting the restriction brings the saved pick back, so it cannot move the selection once and leave the menu free. It also cannot force a looser mode.
- **Reload the Codex webviews, or edit the vendor's state database or files.** Rejected: the reload loses open tabs, and the other two need the owner's decision.
