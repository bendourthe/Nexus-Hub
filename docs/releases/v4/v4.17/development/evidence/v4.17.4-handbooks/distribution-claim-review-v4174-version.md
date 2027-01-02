# Distribution Handbook Claim Review for v4.17.4 Version Markers

Reviewed 2027-01-01 on the release preparation branch cut from develop after the merge of integration pull request #999. v4.17.4 changed no installer line before this commit; the release commit changes only the version marker.

- The Windows installer updates its version marker from 4.17.3 to 4.17.4 and retains the UTF-8 BOM.
- The shell installer updates its version marker from 4.17.3 to 4.17.4.
- No other installer line changed, so no handbook claim and no guide `data-src` line citation moved. The rendered handbook digest remains the basis for the existing build and browser checks.
