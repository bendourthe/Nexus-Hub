# v4.16.8 Phase 4: Final-phase duties

Recorded 2026-12-18 in worktree `2026-12-18-v4168-live-relay`.

## Done

- T018 to T023: the architecture scan, the known-gaps reconciliation (DF-145 and DF-140 narrowed, DF-205 closed as superseded, MT-36 extended, DF-206 to DF-208 and WN-108 added), the living-docs and handbook checks, the git-tree report, the CI/CD comparison and the Tier 3 deep pass, including a run of the compiled relay in front of the real native Claude Code and Codex binaries in scratch homes with no model request.
- T024: an independent reviewer found two medium defects (a Codex change was not offered for confirmation when the client had not enabled the experimental API, and Fast asked for a confirmation although the vendor already reported it on) and four lows. The mediums and three lows were fixed with tests; two items are recorded as WN-108.
- T025: seven human checks.
- T026: the local gates, quoted in `v4.16.8-last-phase-evidence.md`.
- CHANGELOG `## [Unreleased]` with three capability blocks (`live-relay-approvals`, `signed-grants`, `live-relay-fast`), each passing `check_release_capability_docs.py --strict`.

## Not done

- T027 (push, pull request, required checks, merge) belongs to the coordinator.
- The panel was not rendered in a real VS Code: the isolated launch was refused while a VS Code update held the setup mutex (MT-36).
- No version surface was bumped; the coordinator does that. The extension package is already at 0.10.0.

## CI impact

None: no pipeline file changed, and the changed Python test file is already listed in `scripts/ci/profiles.py`. The extension tests run in the existing `nexus-hub-settings` group.
