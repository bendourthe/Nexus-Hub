# Distribution Handbook Claim Review for v4.17.0 Version Markers

Reviewed 2026-12-29 on the release preparation branch cut from develop after the merge of integration pull request #979. The only installer change in the release commit is the version marker; the pre-push routine was reviewed in [the v4.17.0 claim review](distribution-claim-review-v4170.md).

- The Windows installer updates its version marker from 4.16.15 to 4.17.0 and retains the UTF-8 BOM.
- The shell installer updates its version marker from 4.16.15 to 4.17.0.
- No other installer line changed, so no handbook claim and no guide `data-src` line citation moved. The rendered handbook digest remains the basis for the existing build and browser checks.
