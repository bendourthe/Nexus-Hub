# Extension Delivery Phase 3

**Version**: v4.15.8
**Phase**: 3, Codex Conversations
**Evidence**: `docs/releases/v4/v4.15/development/v4.15.8-extension-delivery/phase-3.md`

## Subtasks

| Task | Outcome |
|---|---|
| T011 | Feasibility recorded; reviewed recipe does not match installed Codex 26.1120.50957; 0 of 2 attempts used. |
| T012 | History hardened; Refresh targets only the focused Codex tab and no longer restarts and refreshes everything. |
| T013 | Independent tab behavior proven at the command boundary. |
| T014 | Adapter operations serialized with an exclusive lock and manifest identity recheck. |
| T015 | 14 new tests across history, adapter, refresh and manifest. |
| T016 | This record and one local commit. |

## Plan delta

Disposition: no delta to plan prose. The plan assumed the candidate's recipe fits the installed build; it does not, which is recorded as a blocker with options rather than reworked.

## CI impact

None.
