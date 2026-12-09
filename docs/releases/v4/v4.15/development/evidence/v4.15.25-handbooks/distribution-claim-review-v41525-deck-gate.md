# Distribution Handbook Claim Review for the v4.15.25 Slide Deck Gate

Reviewed 2026-12-07 on `feat/slide-typography-grading`, cut from develop at `a377526e9`. The [v4.15.23 version review](../v4.15.23-handbooks/distribution-claim-review-v41523-version.md) remains the evidence for the version markers.

Changed distribution inputs and what each change does:

- `scripts/installer.sh` and `scripts/installer.ps1` copy two more scripts by explicit name into `~/.nexus-hub/scripts/`: `hook_continuation.py` (the turn-end continuation formats, now shared by `completion_gate.py` and `deck_gate.py`) and `deck_gate.py` (the slide deck gate core). Both also copy the `pptx-generation` skill as a shared runtime under `~/.nexus-hub/skills/specialized-domains/pptx-generation`, next to the existing implement-phase shared runtime. `installer.ps1` keeps its UTF-8 BOM.
- `scripts/lib/integrations/cursor.py` copies `deck-gate.sh` into Cursor's hook folder and registers it on `beforeSubmitPrompt` and `stop`.
- `catalog/hooks/settings.json` registers `deck-gate.sh` on `UserPromptSubmit` and `Stop`; Codex renders its hooks from that file.

Claims re-read against the diff:

- "Both installer entry points prepare the bundle and invoke platform integration logic": unchanged.
- "Both installers also distribute nexus_process.py beside native commands": unchanged; the two new scripts are distributed the same way, by explicit name.
- "standalone hooks carry their own hidden-window options": holds for the new `deck-gate.ps1` (ProcessStartInfo with `CreateNoWindow`) and for every child `deck_gate.py` starts (`CREATE_NO_WINDOW`).
- Owned-file writing, the installation manifest and attribution hooks: not touched.

No handbook claim is contradicted or made incomplete, so the handbook text is unchanged; the rendered handbook digest remains the basis for the existing build and browser checks. The evidence snapshot is refreshed to the new input digests.
