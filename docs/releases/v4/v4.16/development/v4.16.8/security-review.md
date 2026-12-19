# Final Security Review

Summary: the independent read of everything Phases 2 and 3 built (signed grants, the relay's overlay and `set_permission_mode` paths, the classification rule, the guard change and the decision record), with every finding and its disposition, and the status of each finding of `security-review-channel.md`. Read it before release and before widening the relay.

## Method

A second read-only `security-reviewer` agent, started from a fresh context, was given the whole diff since the Phase 1 commit (code, tests and policy text), the threat model, and the list of the first review's findings as items to re-check in the current code; it was not given the author's dispositions. It ran 25 tool calls, started no model and changed no file. Review date 2026-12-18. Verdict: no critical or high finding.

## Findings And Dispositions

| # | Severity | Finding | Disposition |
|---|---|---|---|
| 1 | Medium | The guard missed Windows short names (`LIVE-E~1`) and a trailing dot on a folder name in the shell sibling (the one that runs on Windows), the two siblings disagreed on them, and programs that write files without a listed verb (`curl`, `link`, `mklink`, `fsutil`, `xcopy`, `tar`, `perl -i`, `cpSync`, `linkSync`) passed | Fixed in both siblings: a short name or a trailing dot or space under the hub folder is blocked, the write-program and write-API lists grew, and each string is in the parity test (every case runs both siblings). Residual: a script that builds the path in pieces, a link target the PowerShell sibling does not resolve |
| 2 | Medium | Only two of the four relay runtime files were guarded, and the host's own code, the Windows launcher source and the package manifest were not | Fixed: the whole installed extension folder (`nexus-hub.nexus-hub-settings-<version>`) is guarded for writes and for command mutations; the repository folder `extensions/nexus-hub-settings` is not, so development is not blocked. Tests name `nativeStreamProcess.js`, `extension.js`, `effort-launcher.cs` and `package.json` |
| 3 | Medium | A held Codex approval grant overrode the person's later, stricter pick inside the chat: the overlay replaced the client's stricter fields on every turn and no Codex pick ended the grant | Fixed: the client's own approval fields are remembered per thread; a change between two requests of one thread, or a client `thread/settings/update` that carries approval fields, is a pick made in the chat: the thread is marked "set in the chat", the overlay leaves it alone, and the held Codex grant is forgotten, so a new revision needs a new confirmation. Test: `leaves a permission the person picks inside the chat alone from then on, and drops the held grant for it`. The documentation now states that a relay keeps an accepted value until a revoke, its own tightening, a pick in the chat, or its end, not for 15 minutes |
| 4 | Low | Junk folders named like records could use up the caps and could not be removed | Fixed: only the two record name shapes count before the caps, the host removes a folder or link found where a record should be, and a record with a second hard link is refused. Tests: `is not blocked by junk entries or folders named like records`, `refuses a record that has a second hard link` |
| 5 | Low | A stricter value was not published, and held grants were not ended, when the engine call failed or rolled back | Fixed: a stricter value (or Fast off) is published and its grants ended before the write; a looser value is signed and published only after the write succeeded. Tests: `tells the relays about a stricter value ... even when the write fails`, `signs a grant after the write succeeded, never before it` |
| 6 | Low | A grant was signed before the write, so a failed write left a usable grant for 15 minutes | Fixed with finding 5 |
| 7 | Low | An edit of the editor settings that changed only the launcher value (the key not named) passed | Fixed: the guard also checks the text of an edit of an editor `settings.json` for the relay paths, with backslashes and doubled slashes normalized. Test: `an edit that swaps only the launcher value is blocked` |
| 8 | Info | `scope` is signed and not enforced | Accepted: the host signs `both` only; the field is kept for a later split |
| 9 | Info | The catalog is read twice (modal text and signed values) | Accepted: both reads go through `grantsFor`, and the modal text is built from the same list that is signed |
| 10 | Info | Under a grant, the overlay adds `sandbox` to a `thread/resume` that omitted it, which the vendor might refuse | Accepted and recorded in `codex-approval-route.md` as unobserved without a live turn; a refusal shows as a refused request, never as a loosened chat |

## Earlier Findings (`security-review-channel.md`)

| Earlier finding | Status in the current code |
|---|---|
| 1 High: stale observed mode (own acknowledged change, refused client request, a Codex turn's own fields) | Closed, held by tests; the Codex path now also records only what the vendor accepted |
| 2 Medium: held grant returning after a pick in the chat | Closed for Fast, Claude Code and, after finding 3 above, Codex |
| 3 Medium: modal names a label, catalog value signed | Closed: exact values shown, strictness order checked, installed catalog guarded |
| 4 Medium: guard bypasses | Closed for the listed strings; finding 1 above covers the later ones |
| 5 Low: cap before verification | Closed, with finding 4 above |
| 6 Low: tighten failing open | Closed, with finding 5 above |
| 7 Low: descriptor reads | Closed, plus the hard-link refusal |

## Found Sound By The Reviewer

The relay never sends or overlays a looser value without a verified grant on any path the reviewer traced; `looser()` fails closed on an unknown value; every observed value comes from a vendor answer or from a request the vendor accepted; the profile swap writes only to the field the client itself used; launch-time Fast is on only when a grant verifies; a grant is signed only after the host's modal and the panel page alone cannot cause a signature.

## Gate

No high finding is open. The three medium findings and the lows are fixed and held by tests. The accepted residual risks are the ones in the decision record.
