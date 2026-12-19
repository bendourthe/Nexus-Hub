# v4.16.9 Phase 1: Live fixes after the owner test

Recorded 2026-12-19 in worktree `2026-12-19-v4169-live-fixes`.

## Done

- Relay generation number on every status record, and a reload line that names a provider whose relay is older (`9b25de97e`).
- A Codex client that follows the relay's own approval change is no longer read as a pick in the chat (`9b25de97e`).
- Purple Codex tab button sorted before Codex history and refresh, and confirmations back in the panel with a one-time host id (`35ee7946d`).
- Settings extension 0.10.1.

## Not done

- Whether the real Codex client replays its own old effort or tier on `turn/start` is unobserved; recorded as DF-209.

## CI impact

Changed extension tests only. No pipeline file changed.
