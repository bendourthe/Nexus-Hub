# Approval Modes Phase 3, Second Continuation

**Version**: v4.15.10
**Phase**: 3, Checker Authority (continuation of `phase-3b.md`)
**Base**: commit `08d4ac07a` on `feat/v4.15.10-approval-modes`
**Worktree**: `~/.worktrees/nexus-hub-a564dd4d/v4.15.10`

## What was routed, in the approved order

| Command | Result in `auto` | Result in `full-auto` | Tests |
|---|---|---|---|
| minor `add-class` | proceeds with a signed `mode-authorized` entry and a class entry whose `added` block has no captured answer | same | `test_approval_mode_routing.py` add-class section (14 cases) |
| `permit-manifest`, `correct-ci-read` | ask (unchanged) | ask (unchanged) | not routed, see below |
| plan `retire` of another session's live run | asks (unchanged) | stops with three lines | retire section (9 cases) |
| plan `create` | asks (unchanged) | starts a baseline run with no question; stops above the baseline | create section (21 cases) |

`permit-manifest` and `correct-ci-read` were not routed. They append a member-history entry whose `accepted` block has a fixed shape with a captured prompt; a dozen validators read that shape and the minor transaction has an append guard for each history, so a mode-authorized entry needs a signed variant in every one of them. That is the same change for every remaining command and is recorded as DF-94.

## Rules added on the way

- Only the record's own session acts on it for every action except `resume` and `create`; `create` and `resume` need a genuine captured user prompt in the session.
- `create` in `full-auto` needs the classes to carry nothing above the baseline (`spend`, `unattended-with-bypass`, `defer-gaps`, `carry-gaps`, `gap-migration`, `archive-minor`, `minor-close-pr` are above it) and no `autonomy` policy in the spec. The record gets no `authorization_context`, a random 32-hex nonce, class text "Created by the full-auto approval mode; no captured answer.", and a first `mode_authorizations` entry for `create`.
- A runner-launched session follows the mode only for a run whose start was genuine (`start_approval_genuine`: a captured answer, or a signed non-runner mode-authorized `create`). The runner cannot ask the user at all (`record render` refuses under `NEXUS_RUNNER_LAUNCH`), so the stub's decisions run in its first turn.
- Every signed entry records `runner_launched`.
- `NEXUS_RUNNER_LAUNCH` is an environment variable an agent can also set, so it is not a barrier by itself; the mode, the guard on the mode file and the genuine-start rule are.

## Isolation fix

`tests/validators/conftest.py` gains an autouse fixture that points `NEXUS_HUB_HOME` at a scratch directory and clears `NEXUS_RUNNER_LAUNCH`. Without it the checker would read the maintainer's real `~/.nexus-hub/approvals.json`, so choosing `auto` would change what unrelated tests observe. The stub run sets its own scratch home.

## T031: the stub run per mode

`run_e2e.py --agent stub --approval-mode <mode>` seals the mode in a scratch home and runs a whole plan; the stub tries create, pause and resume the way an agent would and counts a request as a prompt. Results through PLAN COMPLETE: manual 3 (create, pause, resume), auto 1 (create), full-auto 0. `tests/e2e/implement_full/test_approval_modes.py` pins them. Not covered: `STOPPED: limit (repush)`; the checker keeps no re-push counter (DF-102), so T031 stays unticked.

## Plan delta

Disposition: T026, T027 and T031 stay unticked: `permit-manifest`, `correct-ci-read`, `answer`, `supplement-scope`, `permit-outputs`, `amend-minor`, minor `create` and the repush stop remain (DF-94, DF-95, DF-102). One quirk is recorded in DF-102: the stricter of the recorded and the current mode includes the stop rows, so a record created in `full-auto` keeps a foreign retire stopped even after the mode is set back to `manual`; the record's own session retires it.

## CI impact

One new e2e test file (a whole stub run per mode, three runs plus the default, about 40 seconds each) in the existing e2e job; the validators fixture is shared by every validators shard. No new command or dependency.
