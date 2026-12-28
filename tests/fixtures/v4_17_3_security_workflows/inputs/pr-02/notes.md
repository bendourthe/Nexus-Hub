# Author notes

- Why: long jobs show as "125:00", which users read as minutes and seconds of one job step.
- `format_duration` is also called by `src/reports/summary.py`, `src/cli/status.py`, and `src/notify/email.py`. Those callers have no tests of their output text.
- How tested: `pytest tests/test_duration.py`.
- Rollback: revert the commit.
