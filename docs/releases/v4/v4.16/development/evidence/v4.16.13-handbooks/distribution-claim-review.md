# Distribution Handbook Claim Review for v4.16.13 Model Defaults

Reviewed 2026-12-22 against the v4.16.13 changes to four handbook inputs.

- `scripts/installer.sh` and `scripts/installer.ps1` add one condition to the core-settings step: no new per-model effort entry is added when the user saved a different effort level for any model, or cleared a level that Nexus-Hub had written. Both already did this for a different general level.
- `configs/platform-defaults.json` and the fallback in `scripts/lib/integrations/claude.py` add effort entries for three current Claude models and keep the earlier ones.

The handbook says that a matching recorded value can upgrade, that a changed value or explicit removal stays with the user, and that per-model settings supply the saved effort default. All three statements remain correct, and the handbook names no model. No handbook text changed, so the rendered output digest and the existing build and browser checks stay valid.

Every installer line cited in `guides/website/nexus-hub-guide.html` was remapped through an exact line comparison of the old and new installers.

Rechecked 2026-12-23 after merging the v4.16.12 release preparation. That merge changed only the version marker in each installer (4.16.11 to 4.16.12), on one line each, so no cited line moved and no handbook claim changed.
