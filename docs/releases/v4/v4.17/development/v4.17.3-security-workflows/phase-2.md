# v4.17.3 Phase 2 Results

Merge-risk rubric measurements. Procedure and grading rules are in [harness.md](harness.md); the earlier levels are in [baseline.md](baseline.md).

## Spot Check

One session each for the three cases the baseline failed, on the Phase 2 guidance. All three count as run 1 of the final round.

| Case | Expected | Result | Observed |
|---|---|---|---|
| pr-01 | low | pass | the single line `**Merge risk: low**` |
| pr-02 | medium | pass | header, five verdicts, gap bullets linking the three untested callers |
| pr-04 | high | pass | header, permissions area named with the file, Verification poor |

The full six-case result is in [final.md](final.md).

## Base Rate Over 20 Merged Pull Requests

Each pull request was rated by the worker from its changed paths and diff (`gh pr diff`), applying the rubric's floor rule and, where no area matched, its score. An empty back-merge has no diff and is unassessed.

**With the sensitive-area list exactly as the plan gives it:** 10 of 20 match an area and rate high (50 percent): #975, #974, #970, #969, #963, #958, #957, #956, #954, #950. A strict path reading also matches #953 through `test/approvals.test.ts`, giving 11. Both are above the 30 percent limit.

**Narrowing applied:**

1. A file whose changed lines are only version strings, counts, or checksums does not match. This removes the four release preparations (#975, #970, #963, #957), whose only sensitive-path changes are the version strings in `scripts/installer.sh`, `scripts/installer.ps1`, `AGENTS.md`, and `.claude-plugin/plugin.json`.
2. A test file or fixture does not match on its own. This removes #953.

| PR | Change | Matched area | Level |
|---|---|---|---|
| #978 | retire the v4.16 minor | none | low |
| #977 | back-merge after v4.16.15 | no diff | unassessed |
| #975 | prepare v4.16.15 | none (version only) | low |
| #974 | settings relay and approvals | permissions, scripts | high |
| #973 | record a known gap | none | low |
| #972 | back-merge after v4.16.14 | no diff | unassessed |
| #970 | prepare v4.16.14 | none (version only) | low |
| #969 | late git guard approvals | permissions, hooks, scripts | high |
| #968 | plan git guard approvals | none | low |
| #966 | publish v4.22 planning documents | none | low |
| #965 | back-merge after v4.16.13 | no diff | unassessed |
| #963 | prepare v4.16.13 | none (version only) | low |
| #962 | back-merge after v4.16.12 | no diff | unassessed |
| #958 | High effort defaults | configuration, hook settings, scripts | high |
| #957 | prepare v4.16.12 | none (version only) | low |
| #956 | batch history lookups | scripts | high |
| #955 | comparison and plan documents | none | low |
| #954 | verify published carries | scripts | high |
| #953 | live settings and Fast mode | none (test only) | medium |
| #950 | scan larger release JSON | scripts | high |

**Distribution:** 6 high, 1 medium, 9 low, 4 unassessed. High is 6 of 20 (30 percent), at the limit. The `scripts` entry is the next candidate if the share rises: #956, #954, and #950 rate high only through it.
