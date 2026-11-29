# Phase 1 Evidence

**Version**: v4.15.8
**Phase**: 1, Candidate Intake
**Task**: T005

## Checks run

From `extensions/nexus-hub-settings` in the admitted worktree:

- `npm ci --silent --no-audit --no-fund`: exit 0 (about 45 seconds).
- `npm run compile --silent`: exit 0.
- `npx vitest run`: `Test Files  31 passed (31)`, `Tests  510 passed | 3 skipped (513)`.
- `git status --short` after the above: empty.

Boundary exercised: the real package build and the real test suite against the adopted source. The candidate hashes matched by ancestry: both owner checkpoints are ancestors of the base, and no candidate file was ported.

## Preservation

No file outside the worktree changed. The installed Codex extension, Cursor, VS Code and Antigravity profiles, the Hub home and PATH were only read where stated in `intake.md`.

## CI impact

None. No workflow, pipeline profile, script, test shard or dependency changed in this phase.

## Open items carried forward

- External receipt staging did not occur; receipts are recorded directly in `intake.md` and `admission-scope.md` (reason in `intake.md`).
- The installed Codex build differs from the reviewed adapter recipe (feasibility is Phase 3, T011).
