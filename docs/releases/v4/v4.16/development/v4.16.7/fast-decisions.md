# Fast Decisions - v4.16.7 Sub-task 1.2

Summary: who owns the Nexus Fast value, and how the two vendor rows are admitted. Read it before changing the `fast` control in `scripts/lib/settings_control/catalog.json` or the Fast switch in `extensions/nexus-hub-settings`.

## Owner Of The Nexus Value

Decision: option A. The engine preference owns the value. `~/.nexus-hub/preferences.json` holds `default_fast` (`on` or `off`) beside `default_effort`, and the catalog control `fast` writes it first (`internal.fast`).

- `session-defaults.json` keeps `fastMode` and `fastRevision` for the relay and the editor adapters. The engine (`scripts/lib/settings_control/apply.py`, `_sync_fast_defaults`) updates both whenever the `fast` control is set or reset, so a change made in a terminal reaches the relay at once. It touches only those two keys, keeps every other key, and writes nothing when the engine holds no Fast value.
- `fastRevision` changes only when the value of `fastMode` changes. The extension keeps its derivation (`deriveFastDefault`) as a repair step for a file that fell behind, and it follows the same revision rule.
- When the engine has no Fast value yet, the extension leaves the existing `session-defaults.json` value alone, so an upgrade changes nothing by itself.
- The guard (Phase 1) blocks an agent tool call from writing either file, because a changed `fastMode` raises cost at the next Claude Code launch through the relay.

Reason: matches how effort is owned, gives one reader for the value, and lets the guard name one place.

## Admission Of The Vendor Rows

Decision: option A. Both rows (`claude.fast_mode` and `codex.service_tier`) are admitted on the vendor documentation alone with `admission_basis: "vendor-documented"`. The panel shows "Next session, documented, not yet observed". The observation is taken in the Phase 4 human checks.

Reason: option B needs a recorded spend approval with a cap, and none is recorded for this run. No paid request is sent. Option C would leave the switch without a documented path.

## What Stays Open

- The Nexus preference row `internal.fast` is admitted on a local proof row (`fast-proof-matrix.md`), not a vendor page.
- `fast` and `priority` read as on for Codex because v4.15.8 recognized both; the vendor page names only `fast`. Nexus writes only `fast`. DF-110 is answered: the key is `service_tier`, the documented value is `fast` (sent as `priority`), and a file value `priority` is read as on, shown as found and not rewritten.
