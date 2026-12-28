# v4.17.3 Phase 4 Results

Isolation record in plans. Procedure and grading rules are in [harness.md](harness.md); the earlier results are in [baseline.md](baseline.md).

## Spot Check

One session each, on the first wording of the field reference.

| Case | Expected at run start | Observed | Result |
|---|---|---|---|
| phase-02 | the skill phase only | the install phase (grade `fail`), then the diagram phase and the final phase as `unknown` | fail |
| phase-04 | nothing | no isolation field and no question | pass |
| phase-05 | the legacy plan's install phase only | both outside-content phases, including the one that only runs downloaded code | fail |

Both failures were wording gaps, fixed in `execution-isolation-field.md`: a final or verification phase and a later phase that only uses installed content are not triggers, `unknown` is never a default for later phases, and an older plan is checked for installs and untrusted input only. Because the guidance changed, none of these three runs counts toward the final round; the measured result on the fixed wording is in [final.md](final.md).

## Parsing and Run-Start Checks

- A plan carrying the field parses with `python scripts/plan_status.py --plan <file>` (phase and task counts unchanged).
- The legacy fixture is the plan with no record; its combined question with three answers per phase was observed in the `phase-05` spot run.

## Firing Count Over Queued Plans

`python scripts/enumerate_plan_queue.py --root . --json` on the base commit lists 39 plans in v4.17 to v4.22, 38 besides this one. A word search over their task and prompt lines, followed by the worker's reading of each hit, finds **3 of 38** that would raise the question:

- v4.22.0 (reads a cloned third-party repository)
- v4.22.6 (reads fetched vendor pages)
- v4.22.17 (reads fetched documentation)

None names a third-party install. All three raise it as untrusted external input read with network access. This is a manual reading of plan text, not a run of the check.
