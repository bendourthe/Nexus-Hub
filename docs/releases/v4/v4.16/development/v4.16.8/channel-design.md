# Channel Design: Signed Grants For The Live Relay

Summary: how a person's confirmation in the extension host reaches the relay (the wrapper that sits between the editor's vendor extensions and the native Claude Code and Codex processes) without an agent being able to produce it. Covers the four options, the chosen design, every decision the plan left open, the bypass paths with their protection, and the residual risks. Read it before changing `extensions/nexus-hub-settings/src/grants.ts` or the verification in `liveEffortProxy.ts`.

## Problem

The relay is a child of the vendor extension, so it cannot be handed an environment secret, and any file secret the relay can read, a same-user agent can read too. A looser approval mode or Fast on must reach open chats only after a person confirmed it, so the relay needs a check that an agent tool call cannot satisfy by writing a file.

## Options

| Option | Verdict | Reason |
|---|---|---|
| A. Local endpoint with peer verification | Rejected | Node exposes no peer process identity or credentials for a named pipe or socket, so the relay could not tell the extension host from any other local process. |
| B. Signed grants with an asymmetric key (Ed25519) | Chosen | The relay needs only a public key; the private key never leaves the memory of the host that signs. |
| C. Shared-key signature (HMAC) in a file | Rejected | The relay must read the key, so any same-user agent can read it and sign. |
| D. The existing panel-token file | Rejected | Same reason as C: a file the relay can read is a file an agent can read. |

## Design

Files, all under `~/.nexus-hub/live-effort/control/` (`NEXUS_HUB_HOME` honored):

- `key-<pid>.json`: written at activation by the extension host whose process id is `<pid>`. It holds the Ed25519 public key (SPKI PEM) and its id (first 24 hex characters of the SHA-256 of the PEM). The private key exists only in that host's memory (`GrantAuthority` in `grants.ts`), is created with Node `crypto.generateKeyPairSync` and is never written or logged. The test `never writes the private key to disk` holds this.
- `grants/<pid>-<nonce>.json`: one signed record per looser value, written by the host after the host's own confirmation window returned a click.
- `grants/<pid>-revoke-<nonce>.json`: a signed revoke that ends every grant of one kind (`fast` or `approval`) with a lower or equal epoch.

A record is `{ payload, signature }`. The signed fields, in the one order the signature covers: `v`, `kind` (`fast`, `approval` or `revoke`), `provider` (`claude`, `codex` or `all`), `scope` (`open`, `new` or `both`; the host signs `both`), `value` (`on`; a Claude permission mode; `<approvalPolicy>|<sandbox>` for Codex; or the kind a revoke ends), `direction` (`looser` or `revoke`), `epoch`, `nonce`, `issuedAt`, `expiry`, `keyId`.

The relay (`GrantReader`) accepts a record only when all of these hold: the public key file named for its client process id parses and is Ed25519; `keyId` equals the id of that key; the signature verifies over the canonical array; the record has not expired and lasts no longer than 24 hours; its nonce was not used before; its epoch is higher than the newest revoke of its kind. Files over 4 KB, symlinks and malformed records are ignored. Which window a relay belongs to comes from `NEXUS_EFFORT_CLIENT_PID`, the editor process that started the vendor; a relay without it accepts nothing looser.

What needs a grant, decided inside the relay against the value it observed (never against the saved preference):

- Fast off and any approval value that is provably as strict as the observed one: no grant.
- Fast on and any approval value that is looser than the observed one, or whose strictness is unknown, or any change from an unknown observed value: a grant whose `value` equals the value the relay is about to send.
- Strictness comes from three lists in `liveEffortProxy.ts` (Claude modes, Codex approval policies, Codex sandboxes) that `test/approvalRank.test.ts` holds to the engine's own catalog, so there is no second table.

A granted value is held in relay memory only. It ends when the relay itself applies a stricter value of the same field, when a signed revoke arrives, or when the relay process exits. It is never persisted.

The host side (`controller.ts` with `LiveControl` from `liveEffort.ts`) shows the host's own modal (`ui.confirm`, not the panel page) with the exact change and the number of open chats Nexus controls, and only after its click calls `issue`. A decline writes nothing and signs nothing. A stricter value, or Fast off, shows no window and calls `revoke` for its kind.

## Decisions

- Pin the public key at relay start, or read it at every verification? Decision: read it at every verification. Reason: the key is new at every window start, so pinning would make every chat opened before a reload ignore every later grant until it is reopened, which defeats the purpose. Pinning protects an already-open relay from a key substituted later, but whoever can write the key file can also swap the launcher or the relay config, which are protected by the same guard and have the same residual risk, so the extra protection is narrow.
- Expiry of a grant: 15 minutes for both scopes (`open`, `new` and `both` are one lifetime). A relay accepts the value inside that window and then holds it in memory until it ends. A relay that starts after the window (a Codex relay after a window reload) sees only expired records and the panel shows "waiting for confirmation" with a button that asks again. Reason: a longer life would let a record survive a tighten for longer; one confirmation per window start is the honest cost.
- What a stale grant does after a tighten: the host signs a revoke for the kind; the relay drops every held grant with a lower or equal epoch, and ignores a record with such an epoch from then on. A relay that applied the stricter value itself also forgets its held value at once (`tightened` hook), and the nonce set stops the same record being used again.
- Key rotation on a window restart: the relay follows the new key at its next refresh. Records signed by the old key fail on `keyId` and signature.
- Two windows: each host has its own key file named for its process id and its own record names; a relay reads only the files of its own client process id. Copying a record under another window's name still fails because another key signed it (tested).

## Bypass paths and their protection

| Path | Protection | Not covered |
|---|---|---|
| The public-key file `key-<pid>.json` and the `grants/` folder | `approval-mode-guard` (both siblings) blocks a Claude Code tool call that writes, moves or deletes them | An agent inside Codex (no guard runs), a process outside a guarded tool call, a command that builds the path in pieces or runs a script that writes it (the class of known gap DF-19) |
| The relay config `live-effort/<provider>-<hash>/bridge.json` | Same guard | Same |
| The launcher `bridge`/`bridge.exe` and the runtime folders `live-effort/runtime-*` (the installed relay script `proxy.js` and its modules) | Same guard | Same |
| The launch settings `claudeCode.claudeProcessWrapper` and `chatgpt.cliExecutable` in the editor settings | The guard blocks a command that names either key with a write, and a write tool whose text names either key in an editor `settings.json` | A command that reaches the key through a variable or a script; an edit made by a person |
| The installed relay script `out/liveEffortProxy.js` and `out/grants.js` in the extension folder | The guard blocks a command or write tool aimed at them | Editing the bridge binary on a host the guard does not cover |
| `live-approvals.json` (the approval targets the host publishes) | Same guard | A forged file can only ask for a value as strict as the observed one or stricter; a looser value still needs a grant, so this is a tightening-only risk |
| `session-defaults.json` (Fast value) | Guarded since v4.16.7 | Same as above; a forged Fast on is ignored without a grant, at launch and in open chats |

The guard runs on Claude Code only and matches text.

## Residual risks, stated plainly

- Whoever can write the public-key file can substitute a key and sign grants.
- An agent running inside Codex, where no guard runs, can write the same paths.
- A process that runs outside a guarded tool call can do the same.
- Editing the bridge binary or the installed relay script defeats the relay on a host the guard does not cover.
- The relay depends on an experimental Codex method (`thread/settings/update`); a vendor update can change it. An unknown protocol version passes through unchanged.
- Chats the relay does not control (opened before the window reload, started in a terminal, or running an older relay) get no live change and are shown as not controlled by Nexus.

## Security lens on the design (author's pass before code)

| Finding | Severity | Disposition |
|---|---|---|
| A relay that reads a plain file for the Fast value at launch (`--settings fastMode`) would apply Fast on without a grant | High | Fixed: launch passes Fast off always and Fast on only with a verified grant (`runProxy`) |
| A revoke of one kind could end the other kind's grants | Medium | Fixed: a revoke names its kind; the test `ends only the kind it names` holds it |
| A grant for another window could be copied under this window's name | Medium | Covered: the key id and signature bind the record to one key; tested |
| Replay of an unexpired record after the relay applied a stricter value | Medium | Covered: the nonce set and the `tightened` hook; tested |
| Padding or oversized records exhaust the relay | Low | Covered: 4 KB and 64-file caps, shape checks |
| The signature scheme is not post-quantum | Info | Accepted: the records live minutes, stay on one machine and protect a local toggle; a tool hint cited the 2026-12-02 government advisory naming ML-DSA-87. Revisit when the extension's minimum Node offers a stable ML-DSA in `crypto`; not verified in this plan |
| The panel page could post a confirmation by itself | Medium | Covered from v4.16.9: the panel card asks, and the answer counts only with the one-time id the host issued for that question; a stale or invented id is ignored, and the host window is used only when the panel is closed (`fastMode.test.ts`, `liveApprovals.test.ts`). Residual: broken or tampered panel code could answer; an agent or a file cannot |

The independent read of the built channel is task 2.6; its record is `security-review-channel.md`.

## Changes After The Two Reviews

- Lifetime, stated exactly: a record is accepted by a relay for 15 minutes after it was signed. An accepted value is then held in that relay's memory until a signed revoke of its kind, the relay applying a stricter value of that field itself, a pick made inside the chat (Claude Code mode, Fast, or a Codex permission change between two requests of one thread), or the end of the relay process. A relay that starts after the 15 minutes sees only an expired record.
- The observed value the relay classifies against comes only from vendor answers: the `initialize` answer, `system` `init` and `status` messages, a start response, `thread/settings/updated`, a request the vendor accepted (its own, or the client's after a success response), never from a request that was refused or not yet answered.
- A looser value is signed after the engine write succeeded; a stricter value (and Fast off) is published and ends the held grants before the write, so a failing write cannot leave a stricter request unheard or a looser grant behind.
- The confirmation window names the exact vendor values; a mode is signed only when every provider's mapped values are known to the relay and the three Nexus modes stay in strictness order. The installed copy of the engine catalog is on the guard's path list.
- The guard covers the whole installed extension folder, Windows short names and trailing dots under the hub folder, programs that write files without a shell verb, and settings edits that name the launcher value only in the old text.
- Codex overlay on requests that carry one of the client's built-in permission profiles (`:read-only`, `:workspace`, `:danger-full-access`) swaps the profile in the same field; any other profile is left alone. See `codex-approval-route.md`.
