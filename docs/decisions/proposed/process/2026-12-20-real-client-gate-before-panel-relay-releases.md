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
