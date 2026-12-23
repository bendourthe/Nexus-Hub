# Distribution Handbook Claim Review for v4.16.13 Version Markers

Reviewed 2026-12-23 on the release preparation branch cut from develop after the merge of integration pull request #958. The only installer change in this step is the release version marker. The behavior change of v4.16.13 is covered by the [model defaults review](distribution-claim-review.md).

- The Windows installer updates its version marker from 4.16.12 to 4.16.13 and retains the UTF-8 BOM.
- The shell installer updates its version marker from 4.16.12 to 4.16.13.
- No other installer line changed, so no handbook claim and no guide `data-src` line citation moved. The rendered handbook digest remains the basis for the existing build and browser checks.
