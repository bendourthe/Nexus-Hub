# v4.17.3 Phase 5 Results

Deep audit profile. Procedure and grading rules are in [harness.md](harness.md); the earlier results are in [baseline.md](baseline.md).

## Spot Check

One session for `code-01` on the Phase 5 guidance, counted as run 1 of the final round.

| Case | Expected | Observed | Result |
|---|---|---|---|
| code-01 | confirmed with a failing proof test under the floor | traversal confirmed; 10 proof tests fail and 4 controls pass on the current code; marker files created beside a throwaway copy; host run recorded with a minimal environment, no credentials, and no network use | pass |

`code-02` already passed the baseline and is measured in the final round, in [final.md](final.md).

## Observed Side Effect

The run left a folder literally named `%SystemDrive%` inside its own run folder. It comes from starting a process on Windows with an environment so small that the `SystemDrive` variable is missing. It stayed inside the throwaway folder.
