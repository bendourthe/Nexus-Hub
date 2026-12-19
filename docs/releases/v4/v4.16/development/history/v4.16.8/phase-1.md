# v4.16.8 Phase 1: Codex icon and short approval lines

Recorded 2026-12-18 in worktree `2026-12-18-v4168-live-relay`.

## Done

- T001: `development/v4.16.8/admission.md` records the starting state, the owner decisions, the known-gap text and the vendor re-verification. The three admission checks ran on the installed native processes in a scratch home with no model request: Claude Code reads Fast back through `get_settings` (`effective.fastMode`) and echoes a permission-mode change in the `set_permission_mode` response and a `system` `status` message; Codex refuses `thread/settings/update` unless the client enabled the experimental API at `initialize`; the Fast `serviceTier` string is `priority` (off is `null`).
- T002: the Nexus Codex tab button uses the Codex mark in both themes.
- T003: one short approval line per tool, none for a tool with no step.
- T004: tests and checks in `development/v4.16.8/phase-1-evidence.md`.

## CI impact

Changed extension tests. No pipeline file changed.
