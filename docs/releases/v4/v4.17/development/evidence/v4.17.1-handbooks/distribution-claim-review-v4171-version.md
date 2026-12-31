# Distribution Handbook Claim Review for v4.17.1 Version Markers

Reviewed 2026-12-30 on the release preparation branch cut from develop after the merge of integration pull request #984. v4.17.1 changed no installer line before this commit; the release commit changes only the version marker.

- The Windows installer updates its version marker from 4.17.0 to 4.17.1 and retains the UTF-8 BOM.
- The shell installer updates its version marker from 4.17.0 to 4.17.1.
- No other installer line changed, so no handbook claim and no guide `data-src` line citation moved. The rendered handbook digest remains the basis for the existing build and browser checks.
