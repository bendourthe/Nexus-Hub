# Distribution Handbook Claim Review for v4.15.28 Version Markers

Reviewed 2026-12-12 on the release preparation branch cut from develop at `e6c5b6a07`. The [v4.15.28 claim review](distribution-claim-review-v41528.md) remains the evidence for the installer changes of this plan (the `git_guard_grant.py` copy steps and the `printf` output lines).

- The Windows installer updates its version marker from 4.15.27 to 4.15.28 and retains the UTF-8 BOM.
- The shell installer updates its version marker from 4.15.27 to 4.15.28.
- No other installer line changed in the release preparation. The rendered handbook digest remains the basis for the existing build and browser checks.
