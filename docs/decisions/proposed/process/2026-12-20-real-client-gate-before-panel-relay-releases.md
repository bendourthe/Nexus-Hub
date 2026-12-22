# Decision: The real-client gate is the required pre-release check for panel, relay and launcher changes

Status: proposed - a change to the Nexus Hub Settings panel, the relay or the launchers does not ship until `npm run test:real-clients` passes on the release build; unit tests and fake-protocol runs no longer count as proof that the panel works in a real editor

Summary: why a release that touches how Nexus Hub Settings draws its panel or talks to Claude Code and Codex must pass a run in a real VS Code, what the gate checks, and what it deliberately does not cover. Read it before shipping a change to `extensions/nexus-hub-settings` that affects the panel, the relay or the launchers, and before proposing to replace the gate with a cheaper check.

## Problem

Versions 0.9.0 to 0.10.1 of the settings extension passed their unit tests and a worker run against a fake protocol, and still failed in a real editor. A rig that drives a portable VS Code with the real Claude Code and Codex extensions found nine defects, among them 32 of 60 real clicks dropped, a confirmation drawn under the wrong heading, Codex Fast never reaching the model request, and a pinned effort reported as in effect while requests kept the old value. Each defect was invisible to a test that never rendered the panel or never ran the vendor client, because the defect lived in the contact between our code and theirs.

## Proposal

1. The gate is `npm run test:real-clients` in `extensions/nexus-hub-settings`. It builds the VSIX from the release branch, installs it into a portable VS Code, runs the real vendor extensions against a local fake model server, clicks with the real mouse and checks the model requests and the drawn page. It sends no paid request and touches none of the owner's folders.
2. A release that changes the panel, the relay or the launchers (the files under `extensions/nexus-hub-settings/src` that draw the panel, talk to a vendor protocol or start a vendor process) must record a passing run of the whole gate on the release build in its last-phase evidence. The run takes about 25 minutes on a Windows desktop session.
3. A change to a check, a scenario or a vendor version in the gate is reviewed like product code, because a gate that passes for the wrong reason is worse than none.
4. When a vendor release changes behavior the gate reads, the gate is updated first and the extension second, so the failure shows up in the gate before it shows up for a person.

## Alternatives considered

- **Keep unit tests and a protocol-level worker run only.** Rejected: that was the state that shipped the nine defects.
- **Wire the gate into CI.** Not now. The gate needs a Windows desktop session, downloads two vendor extensions and a VS Code build, and takes about 25 minutes; a hosted run would add cost and flakiness to every pull request for a surface that changes rarely. A scheduled job is a later option once the run is stable.
- **A manual owner test before each release.** Rejected as the only check: it costs a person's time on every patch and found these defects only after a release. It stays as the live-login check the gate cannot do.
- **Screenshots compared by pixels.** Rejected: theme and font differences between machines make pixel diffs fail for reasons unrelated to the panel. The gate reads computed layout and text, and keeps screenshots only as evidence outside the repository.
- **Doing nothing.** Leaves every later panel or relay change to fail in the owner's editor first.

## Acceptance criteria

- The last-phase evidence of a release that touches the panel, the relay or the launchers quotes a passing gate run on the release build, with the check count.
- `python scripts/ci/run.py --profile fast` and the extension suite still pass without the gate, because the gate is not a CI step.
- `npm run verify:package` shows that `test/` stays out of the VSIX.

## Risks

- The gate runs on one machine and one operating system, so a defect specific to macOS or Linux is not seen. Mitigation: the product claims for those systems stay at the level the unit tests prove.
- A vendor update can break the gate without breaking the product. Mitigation: the vendor versions are pinned in `test/real-clients/versions.json`, and a bump is a deliberate change.
- The gate can be skipped under time pressure. Mitigation: this record makes a missing run a named gap in the release review instead of a silent omission.
- The gate does not test the owner's real logins, restored chats, Cursor or Antigravity; those stay open as DF-210.

## Amendment 2026-12-21: owner acceptance, upgrade and multi-host scenarios

The first gate reported 33 of 33 for v4.16.10 and the owner still found defects in 0.10.2 within minutes. It judged success by the model request of the next message, tested only a clean install, and ran one editor. The owner judges by what the vendor chat window shows in a chat that is already open, after an upgrade, in whichever editor they use.

1. **Success is what the vendor window shows.** A release check reads the vendor chat's own text within 5 seconds of a panel change, with no message sent, in a chat that is already open and in a new one. The model request stays as secondary evidence and never decides a check.
2. **Upgrade is a scenario.** `owner-upgrade` installs the previous release tag, uses it, installs this build over it with the window open and reloads. It must show the new relay after one reload.
3. **More than one window.** `owner-multiwindow` changes a value in one window and reads another window's chats and panel.
4. **More than one editor.** `owner-hosts` runs the owner checks in Cursor and Antigravity in isolated profiles that keep their own sign-in. A host that stops at a sign-in or terms page is reported, never passed around.
5. **A failure is accepted only as a vendor limit with proof.** The accepted set for 0.10.3 is the new-chat labels in an already-open Claude "New Session" view and Codex side-bar view, and the saved Codex mode (DF-211, DF-212). Any other failure stops the release.
6. **The release gate is** `owner-clean`, `owner-upgrade`, `owner-multiwindow`, `owner-card`, `owner-pin`, `panel`, `pinned-relay` in VS Code and `owner-hosts`; the run takes about two hours on a quiet Windows desktop session. The earlier request-based scenarios stay as `-- legacy`.

### Alternatives considered

- **Keep the request-based checks as the release gate.** Rejected: they passed while the owner saw the defects.
- **Run the owner checks in VS Code only.** Rejected: the owner uses Cursor and Antigravity too, and each host showed its own harness problems (a sign-in wall, a terms page, a slower spinner).
- **Accept the vendor terms or sign in for the person who runs the gate.** Rejected: the person signs in once in the isolated profile; the gate keeps that sign-in and deletes only Nexus's own editor state.
- **Reload the chat views automatically to refresh labels.** Rejected after measurement: see DF-211.
- **Doing nothing.** Leaves the owner as the test rig.
