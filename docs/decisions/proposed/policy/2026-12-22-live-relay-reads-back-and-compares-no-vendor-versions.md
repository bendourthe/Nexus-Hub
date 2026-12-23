# Decision: The live relay compares no vendor version numbers and reads back every step it takes

Status: proposed - the relay and the launchers of Nexus Hub Settings decide nothing from a vendor version number; each live step ends with a read-back from the vendor and a step that fails says why in the panel row; no new exact-build vendor patch is added

Summary: why Nexus Hub Settings stopped depending on which Claude Code or Codex version is installed, which dependencies on vendor behavior remain and how each one fails, and what the gate runs against the newest vendor builds. Read it before adding a version check, a vendor file patch or a new request to a vendor process, and before widening what the relay assumes about a vendor message.

## Problem

The owner's run of 0.10.3 showed a Claude Code chat with no message yet keeping its old effort label, and the Fast switch changing a flag without switching the model. Both came from the relay leaning on vendor behavior it had observed in one build: the label redraw waited for a session id that the vendor sends only with the first message, and Fast used `apply_flag_settings` where the vendor's own toggle sends `/fast`. A vendor update changes such behavior without notice, and the exact-hash patch recipes in `qualified-builds.json` cover only builds named in advance.

## Proposal

1. **No version comparison.** Nothing in the relay or the launchers compares a version number. The only protocol check is the shape of the first `initialize` answer. An unlisted vendor build is never patched.
2. **Read-back on every live step.** Each step (effort, Fast, approval mode) ends with a read from the vendor (`get_settings` for Claude Code, the app-server answer for Codex). A request has an answer limit of 5 seconds. A step that fails shows `not changed: <reason>` in its row; a cosmetic step such as the label redraw never decides success.
3. **Use the vendor's own toggle.** Claude Code Fast is turned on and off with `/fast on` and `/fast off`, the text the vendor's own command sends. The synthetic `result` line is removed.
4. **No new exact-hash patch.** `qualified-builds.json` is frozen: no new entry, restore stays, deletion is a later minor.
5. **Audit table.** `docs/reference/settings-vendor-dependencies.md` lists every dependency on vendor behavior, the documented alternative and the decision. A new dependency adds a row in the same pull request.
6. **Gate against the newest builds.** `npm run test:real-clients:latest` runs the owner scenarios against the builds installed on the machine, the newest marketplace builds and the pinned builds.

## Alternatives considered

- **Keep a table of qualified builds and refuse the rest.** Rejected: a person on a build not in the table gets nothing, and the table is always behind the vendor.
- **Compare the vendor version and branch on it.** Rejected: a number says nothing about whether a message exists; the read-back asks the vendor directly.
- **Patch the vendor webview for the labels that stay stale in a new chat.** Rejected: it needs an exact-hash recipe per build, which this decision stops adding (see DF-211).
- **Keep `apply_flag_settings fastMode` for Fast.** Rejected: it sets a flag, does not switch the model and skips the account checks the vendor makes for `/fast`.
- **Doing nothing.** Leaves each vendor release as a possible silent regression for the owner.

## Acceptance criteria

- `grep` finds no version comparison in `extensions/nexus-hub-settings/src` that decides relay behavior.
- A Claude Code chat with no message follows an effort change within 5 seconds (`owner-nomsg`).
- `/fast on` and `/fast off` reach a chat with and without a message, and the next request carries the matching speed.
- The latest-build gate run passes the same checks as the pinned run.

## Risks

- The `system/session_metadata` redraw of the effort label is observed behavior with no documented alternative; it is cosmetic and its failure is not a failed step.
- `/fast` is refused on a subscription with usage credits off and on some models; the row then shows the vendor's sentence. The live check on the owner's account is MT-36.
- A vendor can rename `/fast`; the read-back shows the step as not changed.
