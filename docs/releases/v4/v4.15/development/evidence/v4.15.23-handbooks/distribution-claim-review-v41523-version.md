# Distribution Handbook Claim Review for v4.15.23 Version Markers

Reviewed 2026-12-06 on the release preparation branch cut from develop at `ec9eca639`. The [usage guard review](distribution-claim-review-v41523-usage-guard.md) remains the evidence for the guard change in this release.

- The Windows installer updates its version marker from 4.15.22 to 4.15.23 and retains the UTF-8 BOM.
- The shell installer updates its version marker from 4.15.22 to 4.15.23.
- The released usage, monitor, settings and experiment-control changes do not change the distribution routes described in the handbook. The rendered handbook digest remains the basis for the existing build and browser checks.
