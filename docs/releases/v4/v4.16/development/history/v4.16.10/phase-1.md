# v4.16.10 Phase 1: Real-client fixes and gate

Recorded 2026-12-20 in worktree `2026-12-19-settings-live-real-clients`.

## Done

- Panel: every click is kept (60 of 60), no idle redraws, no control replaced under the pointer, confirmation cards under their control, status essays and manual-step text removed (`dff7534cf`, `f9d286b2a`).
- Relay: Codex Fast through a `serviceTier` overlay on `turn/start`, Codex first-turn effort follows the panel, Claude Code effort label redraws through `session_metadata`, a pinned `CLAUDE_CODE_EFFORT_LEVEL` is reported as not applied, relay generation 2 (`dff7534cf`, `f9d286b2a`).
- The real-client gate `npm run test:real-clients` and its hardening after a from-scratch run (`f9d286b2a`, `862ac01b1`).
- Settings extension 0.10.2.

## Not done

- The Claude Code Fast icon redraws only with the next reply; no message the relay may add redraws it earlier.
- Real logins, chats restored from history, Claude `max` and `ultra` request values, Cursor and Antigravity hosts were not tested. Recorded as DF-210.

## CI impact

Changed extension source and tests only, plus the unpackaged `test/real-clients/` folder. No pipeline file changed and the gate is not wired into CI.
