# v4.15.13 Phase 2: carry to v4.16.0

Run 2026-12-07 from the v4.15 controller checkout (generation 8) on develop `46e7899fd`, after PR #850 put the Phase 1 ledger and the Summary count fix on develop.

## Done

- T004: `minor_close.py migrate --minor v4.15 --to v4.16.0` for each of the 217 still-open items named in the recorded migration grants, with the grant's own reason and evidence naming the reconciliation verdict. A full dry-run pass passed before any write; the real pass stopped at no refusal.
- T005: verification below.

## Deviation

The plan places this phase inside a native minor close and publishes once at the end. Under the 2026-12-07 maintainer decision the v4.15 record is retired through the v4.16 approval instead, and `minor_close.py` finds the record only from the controller checkout, so Phase 1 published as PR #850 and this phase publishes from the controller in its own pull request.

## Verification

- Ledger parser: v4.15 has 217 migrated, 8 resolved and 4 open items (DF-134 to DF-137, outside both grants and carried by the v4.16 approval); v4.16 has 217 `**Migrated from**: v4.15#` entries; no parse problems; both headers and every Summary `Open` cell match the items.
- `python -B scripts/ci/run.py --profile fast --quiet`: `PASS: 20 passed, 0 failed, 0 skipped, 0 advisory in 114.0s`.
- `minor_close.py status --minor v4.15`: `BLOCKED: minor-amendment-protocol-required`, the native close path that the retirement decision replaces.

## CI impact

None: documentation only.
