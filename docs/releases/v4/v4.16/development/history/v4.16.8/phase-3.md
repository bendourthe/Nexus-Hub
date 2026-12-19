# v4.16.8 Phase 3: The approval mode through the relay

Recorded 2026-12-18 in worktree `2026-12-18-v4168-live-relay`.

## Done

- T012: decision record, supersession note on the 2026-12-17 record, final channel scope in `docs/policy/approval-modes.md`.
- T013: Claude Code approval in open chats through `set_permission_mode`, classified against the mode the relay observed.
- T014: the Codex overlay of the client's own approval fields (`codex-approval-route.md`), with the built-in permission-profile swap.
- T015: one confirmation window per looser change, a decline that changes nothing, grants signed after the write, per-session rows, version 0.10.0 and the README section.
- T016: the final independent review (`security-review.md`): no critical or high finding; the medium and low findings were fixed with tests before this commit.
- T017: tests and checks in `phase-3-evidence.md`; the vendor capability matrix and the settings control contract updated.

## Not done

- No live `turn/start` from the real Codex client was observed (it needs a model request). The human checks of the final phase observe it; the profile swap is recorded as unobserved.
- Experimental-capability negotiation by the relay was not built (admission outcome BLK-codex-experimental).

## CI impact

New vitest files in an existing root, changed guard tests. No pipeline file changed.
