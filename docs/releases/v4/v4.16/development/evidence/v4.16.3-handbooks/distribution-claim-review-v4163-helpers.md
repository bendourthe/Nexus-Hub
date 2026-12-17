# Distribution Handbook Claim Review for v4.16.3 Hook Helpers

Reviewed 2026-12-16 on the local branch `feat/v4163-tool-output`, cut from `feat/v4160-pinned-rules` at `924255607`. The only handbook input that changed is `scripts/lib/integrations/cursor.py`.

- The change adds two names, `_transcript_reader.py` and `_context_report.py`, to the Cursor curated hook script list, beside `_usage_probe.py`. No installer line changed, and no installer, runner, command-line or attribution input changed.
- The handbook source (`docs/handbooks/_sources/distribution/source.md` and its composition fragments) makes no claim about the Cursor curated hook script list or about the report helpers, so no sentence, figure or count in the reading page or the presentation moved.
- The shared delivery rule that carries the same helpers to Codex, Copilot and the other settings-derived platforms lives in `scripts/lib/integrations/_hooks_common.py`, which is not a handbook input.
- Result: no handbook claim changed. The rendered handbook digest is unchanged, so the existing build and browser receipts stay valid.
