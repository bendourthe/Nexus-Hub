# v4.15.24 Phase 1: carry of the later-section items

Recorded 2026-12-08 in the worktree `2026-12-08-v4.15.24-later-gap-carry` on develop `7abb64418`.

## Done

- T001: `development/v4.15.24-carry.md` lists the 99 granted ids with reason, v4.15 state, v4.16 id and migration date, generated from the recorded grant and the ledgers with the checker's parser.
- T002: no new migration. The v4.15.13 Phase 2 pass (PR #851) already carried both recorded grants, these 99 included; running `migrate` again would be refused for items that are no longer open.
- T003: verification below.

## Verification

- Carry record generator: `99 granted; 0 problems`.
- Ledger parser: v4.15 4 open, v4.16 244 open; headers match.

## CI impact

None: documentation only.
