# Codex Approval Route

Summary: which approval and sandbox fields the Codex VS Code extension sends on `thread/start`, `thread/resume` and `turn/start` in each permissions preset and in Custom (config.toml), what the app-server reads back, and how the relay overlays Nexus's value (v4.16.8 sub-task 3.3). Read it before changing `overlayApproval` in `extensions/nexus-hub-settings/src/liveEffortProxy.ts`.

## Evidence And Its Limits

- The recorded transcripts under `test/fixtures/transcripts/` are constructed from documentation and carry no approval fields, so they were not used.
- Client side, read-only on 2026-12-18: the installed Codex extension 26.1215.40051 (`out/extension.js`, a minified bundle; nothing in it was changed). It builds a settings object per preset with these helpers: the workspace preset (`activePermissionProfile` `{id: ":workspace"}`, a `workspaceWrite` sandbox policy, `approvalPolicy` defaulting to `on-request`), the read-only preset (`{id: ":read-only"}`, `readOnly`, default `on-request`), and the full-access preset (`{id: ":danger-full-access"}`, `dangerFullAccess`, default `never`). A request helper returns `{ permissions: <profile id> }` when a profile is active and `{ sandboxPolicy }` when it is not; a second helper returns `{ permissions }` or `{ sandbox: <mode name> }` for the thread requests. Custom (config.toml) builds the settings from the file's `approval_policy` and `sandbox_mode` with no active profile (`activePermissionProfile: null`).
- Server side, observed on 2026-12-18 on the installed app-server 0.179.0-alpha.5.1 in a scratch home with no model request: `thread/start` accepts `approvalPolicy` and `sandbox` (a mode name) and answers with `approvalPolicy` and `sandbox` (a policy object) and `serviceTier`; `thread/settings/update` (experimental) accepts `approvalPolicy`, `sandboxPolicy` and `serviceTier` and `thread/settings/updated` reports all three.
- Not observed: a live `turn/start` from the real client (it needs a model request, which no phase may send). The exact field set of each preset's `turn/start` is therefore read from the client code and the stable schema, not from a captured turn. The human check "Approvals" of the final phase observes it.

## What The Client Sends

| Client state | `thread/start`, `thread/resume` | `turn/start` |
|---|---|---|
| Ask for approval (workspace) | `approvalPolicy` `on-request`; `sandbox` or `permissions` `:workspace` | `approvalPolicy`; `permissions` `:workspace` |
| Read-only | `on-request`; `:read-only` | `approvalPolicy`; `permissions` `:read-only` |
| Full access | `never`; `:danger-full-access` | `approvalPolicy` `never`; `permissions` `:danger-full-access` |
| Custom (config.toml) | the file's `approval_policy` and `sandbox_mode` as `approvalPolicy` and `sandbox` | `approvalPolicy` and `sandboxPolicy` from the file, no `permissions` |

These rows are the client's behavior as read from its code. Every `turn/start` carries them and "applies for this turn and subsequent turns" (the stable schema), which is why a thread-level change alone does not stick and why the owner saw new Codex chats stay on Full access (DF-140).

## The Overlay

The relay changes the approval fields of `thread/start`, `thread/resume` and `turn/start` (never an ephemeral utility thread), and sends `thread/settings/update` to open threads when the client enabled the experimental API. Per field the precedence is: a Nexus value provably as strict as the client's, or stricter, replaces the client's; a looser Nexus value, or a client value with no known strictness (a granular policy, an external sandbox, an unknown profile), replaces it only under a grant that names the exact `<policy>|<sandbox>` pair; where the client omits a field, the Nexus value is added only under a grant. The two fields are judged on their own. When the client names one of its three built-in profiles, the profile for the Nexus sandbox replaces it in the same field (never a `sandboxPolicy` beside a profile, which the schema forbids); an unknown profile is left alone and only the policy follows Nexus. Each row of the matrix above is held by a test in `liveFields.test.ts` ("Codex approval overlay on the client's own requests") and the compiled relay by `liveRelayEndToEnd.test.ts`.

## Read-Back

`thread/start` and `thread/resume` answers carry `approvalPolicy` and `sandbox`; `thread/settings/updated` carries `approvalPolicy` and `sandboxPolicy`. "In effect" is shown only from these. After the relay's own accepted request, the accepted values become the observed values (so a later plain file is judged against them) but are not shown as in effect until a vendor message says so.

## Open Items

- The overlay of a named profile uses the three ids the client itself sends in the same field. It was not exercised against a live `turn/start`; an id the app-server refuses would show as a refused turn. Human check 6 of the final phase observes it, with the spend decision (MT-36) noted for any prompt that needs approval.
- Experimental-API negotiation by the relay is not built (admission outcome BLK-codex-experimental); a change to a chat that is already open needs the client to have enabled it.
