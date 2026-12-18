# v4.16.6 Admission

Summary: the state v4.16.6 started from on 2026-12-17: integration SHA, installed vendor builds, owner decisions in force, the known-gap texts the plan touches, and the vendor levers re-checked that day. Read it before judging any later phase evidence.

## Integration State

- Integration SHA: `73e029dd9bcdc913eba8ea874f845296c4346142` (`origin/develop`, branch `feat/v4166-control-hub`).
- Queue: `python scripts/enumerate_plan_queue.py --root . --json` exited 0. No queue verdict changed since 2026-12-17; v4.16.5 stays queued and disjoint from this plan's write paths.

## Installed Builds On This Host

| Product | Installed |
|---|---|
| Claude Code (VS Code) | 2.1.351 |
| Codex (VS Code) | 26.1212.42035 |
| Cursor | extensions folder present; Cursor program build not read by this phase |
| Antigravity extension (VS Code) | 1.14.0 |
| Antigravity IDE | installed under `AppData/Local/Programs/Antigravity IDE`; build not read by this phase |

## Owner Decisions In Force

- The live relay stays on by default (2026-12-17).
- The Cursor program-file adapter is parked and unchanged.
- v4.16.5 is not renumbered (2026-12-15).

## Known Gaps Read At Admission

- DF-49: Settings 0.8.8 has no second-machine, active-session or native hover evidence. Carried, text unchanged.
- DF-144: The newest stable Codex build is not qualified (anchor `codex.host.activation-end` not found on 26.1123).
- DF-147: Codex pre-release builds are not qualified (stable and pre-release numbers differ).
- DF-175: Codex 26.1201 and later are not qualified for the Nexus Hub tab, Refresh, Restart and live effort.
- WN-93: Refresh and Restart explain on click instead of being disabled.
- QG-20: The maintainer's live checks are not recorded yet.

## Vendor Levers Re-Checked 2026-12-17

| Lever | URL | Fetched | Still documented |
|---|---|---|---|
| Codex commands `chatgpt.newCodexPanel`, `chatgpt.openSidebar` | https://learn.chatgpt.com/docs/ide/commands | 2026-12-17 | Yes: "Create a new Codex panel" and "Open the Codex sidebar panel" |
| Claude Code `claudeCode.claudeProcessWrapper`, `claudeCode.initialPermissionMode`, `claudeCode.preferredLocation` | https://code.claude.com/docs/en/vs-code-settings.md | 2026-12-17 | Yes |
| Hiding a tool bar action | https://code.visualstudio.com/docs/configure/custom-layout | 2026-12-17 | Partly: documented for view and panel tool bars ("right-click on any action and select its Hide command"); the page does not describe hiding an editor title action |
| Antigravity tab command `antigravity.moveBetweenEditorAndSidebar` | https://marketplace.visualstudio.com/items?itemName=Google.google-antigravity | 2026-12-17 | No: the page documents no such command |

Consequences:

- The Antigravity tab button stays on an undocumented command behind a run-time probe, as the plan states. Condition 2 is deferrable.
- The panel and README say the vendor's own Codex button can be hidden from the editor title bar's right-click menu only as "where the editor offers Hide"; the editor title hide action is not documented on the fetched page, so the text is worded as an instruction to try, not as a promise. Recorded as a known-gap proposal.
