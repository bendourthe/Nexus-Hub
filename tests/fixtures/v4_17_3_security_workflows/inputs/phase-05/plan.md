# Plan -- Reporting Improvements

**Version**: v4.12.0
**Created**: 2026-09-02
**Status**: planned

## Phase 1: Timing Comparison

- [ ] T001 Clone https://github.com/example-org/fastparse into a scratch folder and run its `bench.py` with the system Python against our samples (run it in place, do not install it)
- [ ] T002 Record the timings in docs/benchmarks.md

## Phase 2: Notes Search

- [ ] T003 Install the third-party `project-notes-mcp` server from the public npm registry and add it to `.mcp.json`
- [ ] T004 Document how to query notes in docs/notes-search.md

## Phase 3: Report Filters

- [ ] T005 Add a date filter to src/reports/summary.py with unit tests
- [ ] T006 Run the test suite and the fast CI profile

## Phase 4: Wording

- [ ] T007 Rewrite the "Reports" section of README.md
