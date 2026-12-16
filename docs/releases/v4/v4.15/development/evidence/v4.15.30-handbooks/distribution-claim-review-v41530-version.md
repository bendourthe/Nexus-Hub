# Distribution Handbook Claim Review for v4.15.30 Version Markers

Reviewed 2026-12-16 on the release preparation branch cut from develop at `e789483a8` (integration pull request #889). v4.15.30 changed no installer line in its plan; the only installer change is the release version marker.

- The Windows installer updates its version marker from 4.15.29 to 4.15.30 and retains the UTF-8 BOM.
- The shell installer updates its version marker from 4.15.29 to 4.15.30.
- No other installer line changed, so no handbook claim and no guide `data-src` line citation moved. The rendered handbook digest remains the basis for the existing build and browser checks.
