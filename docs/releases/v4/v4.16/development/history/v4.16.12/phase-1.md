# v4.16.12 Phase 1: Robust live settings and gate

Recorded 2026-12-22 in worktree `2026-12-21-settings-robust-live`.

## Done

- Relay generation 4: the effort label of a Claude Code chat with no message follows a panel change; Claude Fast is turned on and off with `/fast on` and `/fast off` and read back with `get_settings`; the synthetic `result` line is removed (`7a26df6a9`).
- Panel: a compact rated card, one row per rating, placed directly under the clicked control (`7a26df6a9`).
- Vendor dependency audit `docs/reference/settings-vendor-dependencies.md`, with no version comparison and a read-back on every live step (`7a26df6a9`, decision record of 2026-12-22).
- Gate: `owner-nomsg`, `owner-clicks` with a lost-click detector, card geometry, warm-launch polling, `npm run test:real-clients:latest`, and a Codex tap that follows the installed build (`398be3c7d`, `f083916a2`, `5b73c27ad`, `aab41425f`).
- The confirmation card is raised at the click ahead of background work, a person's choice runs before a waiting quiet refresh, and the card names its approval mode (`caf0cc4b4`, `318f1d136`).
- Gate setup: 180 s warm launch, a bounded wait for the vendor's trust dialog, CPU and memory records, a wait-for-quiet script (`d58b8356a`, `4679f3ffd`, `d23263d82`).
- Settings extension 0.10.4 (`c8507f89c`).

## Not done

- New-chat labels in an already-open Claude "New Session" or Codex side-bar view, and a person's saved Codex mode (DF-211, DF-212).
- The unexplained Cursor miss at the Low step (DF-215); the detector is in place.
- Deletion of the frozen exact-hash patch recipes.

## Host table

| Editor | `owner-clean` passed | failed |
|---|---|---|
| VS Code 1.151.1 | 99 | 9 |
| Cursor 3.33.23 | 100 | 8 |
| Antigravity IDE 1.107.0 | 99 | 9 |

Final gate commit `318f1d136`.

Newest vendor builds (Claude Code 2.1.357, Codex 26.1218.51550): `owner-nomsg` 16 of 16, `owner-clean` 99 of 108, `owner-card` 36 of 36. Multi-window (VS Code): 50 passed, 0 failed.

## CI impact

Changed extension source and tests, plus the unpackaged `test/real-clients/` folder. No pipeline file changed and the gate is not wired into CI.
