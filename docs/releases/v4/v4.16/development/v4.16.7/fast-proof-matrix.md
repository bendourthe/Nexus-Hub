# Fast Preference Proof Matrix

Summary: the local proof row behind the Nexus Fast preference (`internal.fast`) in `scripts/lib/settings_control/catalog.json`. It covers the preference only; the two vendor rows (`claude.fast_mode`, `codex.service_tier`) are admitted on vendor documentation and carry no row here. Read it before changing how `default_fast` is written or read.

## Control Proofs

| ID | Behavior | Status | Evidence |
|---|---|---|---|
| W40 | The Nexus Fast value persists in `preferences.json`, is read back by `show`, and turning it on needs a person | proven | `tests/settings_control/test_fast_mode.py` passed (set on with a person, refusal without one and inside an agent session, set off, dry run, reset, malformed file, managed override) |
