# Distribution Handbook Claim Review for v4.15.26 Version Markers

Reviewed 2026-12-09 on the release preparation branch cut from develop at `0505fe3ee`. The [v4.15.25 deck gate review](../v4.15.25-handbooks/distribution-claim-review-v41525-deck-gate.md) remains the evidence for the installer copy steps of the deck gate.

- The Windows installer updates its version marker from 4.15.25 to 4.15.26 and retains the UTF-8 BOM.
- The shell installer updates its version marker from 4.15.25 to 4.15.26.
- No other installer line changed. The approval and deck gate fixes change installed scripts, not the distribution routes described in the handbook. The rendered handbook digest remains the basis for the existing build and browser checks.
