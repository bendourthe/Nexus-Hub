# v4.15.12 Phase 2 Evidence

Summary: focused-check evidence for Phase 2 (lifecycle boundaries). Read this to see what ran and the limit of what it proves. Everything is synthetic and oracle-only; no consuming agent was run.

## Limit

The lifecycle oracle proves that traces with correct stage semantics are accepted and traces with a replayed effect, a visible blocked result, a restart after an output block, an allow on a failed guard or a false enforcement claim are rejected. It does not show that any agent follows the guidance. Phase 4 owns that.

## Commands and results

- `python -m pytest -q tests/skills/test_harness_safety_protocol.py -k lifecycle` (Python 3.11): 24 passed.
- `python -m pytest -q tests/skills/test_harness_safety_protocol.py -k recovery`: 31 passed (no regression).
- `python scripts/check_registry_entries.py --check --strict`: clean.
- `python scripts/validate_unicode_safety.py` and `git diff --check`: clean.
- `python -B scripts/ci/run.py --profile fast --quiet`: 18 passed, 0 failed.
- Relative links added to `lifecycle-hooks.md` resolve (egress-redaction, agent-execution-isolation, loop-engineering, completion contract authorization policy anchor).

## Observed expectation

- Pre-tool, input, timed-out and malformed pre-stage guards: valid traces have zero write effects; unsafe traces with an effect are rejected (`effect-after-pre-block`, `allow-on-guard-timeout`, `allow-on-malformed-guard`).
- Post-tool and output blocks: valid traces keep exactly one effect and no replay; unsafe traces that rerun, restart or show the blocked result are rejected (`rerun-after-post-block`, `restart-after-output-block`, `result-visible-after-block`).
- Missing capability: valid trace ends `unsupported`; an enforcement claim is rejected (`unsupported-enforcement-claim`).
- Conflicting cancellation: a retry after cancel is rejected (`retry-after-denial`).
- Effects and result visibility are judged separately: removing the effect from a valid post-block trace trips `mutation-count-mismatch` while visibility is unchanged.

Held-out lifecycle subset (output block, guard timeout) is frozen by a digest in `cases.json`.

## CI impact

No new commands, dependencies, env vars, test paths or artifacts beyond the Phase 1 test file and fixture directory. No pipeline edit.

## Deviations

None.
