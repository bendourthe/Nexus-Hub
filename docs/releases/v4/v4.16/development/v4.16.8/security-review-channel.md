# Channel Security Review

Summary: the independent read of the signed-grant channel at the end of Phase 2 (sub-task 2.6), with every finding and its disposition. Read it before changing `grants.ts`, the verification in `liveEffortProxy.ts` or the guard's live-relay rules.

## Method

A read-only `security-reviewer` agent was given the staged diff of Phase 2 (`grants.ts`, the relay verification and apply logic, the controller's grant issuing, the wrapper contract, both guard siblings and `channel-design.md`) and the threat model (a same-user agent inside Claude Code behind a text-matching hook, an agent inside Codex with no hook, or any same-user process), and none of the author's conclusions. It ran 18 tool calls, started no model and changed no file. Review date 2026-12-18.

## Findings and dispositions

| # | Severity | Finding | Disposition |
|---|---|---|---|
| 1 | High | The relay judged "stricter" against the last mode it saw. After its own acknowledged change, after a client request the vendor refused, and after a Codex client's own approval fields on `turn/start`, that value could be stale, so a plain file could send a looser value with no grant | Fixed. After an acknowledged change the observed value is the value the vendor accepted (the echoed Claude mode; the Codex values sent). A client's own `set_permission_mode` and `turn/start` approval fields count only after a success response. Tests: `does not take a refused pick inside the chat as the current mode`, `judges the next plain value against the vendor's echo`, `judges a later plain-file value against the vendor's answer`, `does not take a refused client turn as the thread's value` |
| 2 | Medium | A held grant came back after the person tightened inside the chat: a new plain-file revision cleared the "set in the chat" mark and the held grant applied again with no click | Fixed. A pick made inside the chat (or Fast set inside the chat) drops the held grant for that field (`tightened` hook); a new revision then waits for a new confirmation. Test: `leaves a mode the user picked in the chat alone, and drops the held grant for it` |
| 3 | Medium | The confirmation window named a label ("Manual") while the signed value came from the installed engine catalog, a file nobody guards | Fixed in three parts. The window now names the exact vendor values that will be sent. A mode is signed only when every provider's mapped values are known and the three modes stay in strictness order (`targetsAgree`). The installed catalog is added to the guard's protected paths. Residual: a catalog edit that keeps the order and the label's meaning is visible in the window |
| 4 | Medium | Guard bypasses: `cd` into the folder then a redirect to a bare name; node, python and .NET write calls; `ln -s` of the directory; dot segments and doubled slashes in a write path; a settings edit that names the key only in `old_string`; `node -e` editing `settings.json` | Fixed for each listed string: redirect to any file, a write-API list, the bare `live-effort` directory, normalized write targets (`realpath -m` in the shell script, `GetFullPath` in the PowerShell script), `old_string` text included. Tests hold each string in both siblings. Residual (named in the policy text): a command that builds the path in pieces, a script that writes it, and a link target the PowerShell sibling does not resolve (it collapses dot segments only) |
| 5 | Low | The 64-file cap ran before verification, so junk files could push a revoke out of view | Fixed. Revokes are listed first and capped on their own. Test: `still sees a revoke when junk files fill the folder` |
| 6 | Low | A tighten could fail open: the revoke and the publish ran only on engine exit 0 | Fixed. A partial write (exit 1) also publishes and revokes; the stale-observation fix removes the second cause |
| 7 | Low | Symlink and TOCTOU gaps in reading a record | Fixed. One open descriptor is checked and read, a link as the last part is refused, and the inode must match. Residual: a link in a parent folder is guarded only by the path rules above |
| 8 | Info | `scope` and `direction` were signed but not enforced | Fixed for `direction` (it must agree with `kind`). `scope` stays informational: the host signs `both` and the relay applies a grant to open and new sessions alike |
| 9 | Info | `WRAPPER_CONTRACT.codex.overlaidRequests` described an overlay not yet built | Removed in this phase; Phase 3 adds it with the overlay |
| 10 | Info | Vendor error text is copied into the status record | Accepted: display data, truncated to 120 characters, never a security fact |
| 11 | Info | The PowerShell sibling matches tool names case-insensitively, the shell sibling case-sensitively | Accepted: existing behavior, not changed by this plan |

## Found sound by the reviewer

The canonical signing array and typed fields; the key id binding a record to one key; the nonce set checked after the signature; per-kind revokes with epoch order; the 24-hour ceiling; the private key held in memory only with exclusive, owner-only writes; the process-id prefix filter; launch-time Fast needing a verified grant; exact-value matching of approval grants; unknown values treated as looser; the host modal as the only signer (the panel's own confirmation never signs); the client process id taken from the launcher's parent, not an inherited value; the two guard siblings agreeing on the reviewer's ten payloads.

## Gate

No high finding is open: finding 1 is fixed and held by tests. Phase 3 may build on the channel.
