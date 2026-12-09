# Decision: A turn-end gate for changed slide decks, on by default for Claude Code, Codex and Cursor

Status: implemented - in v4.15.25, `catalog/hooks/settings.json` registers `deck-gate.sh` on `UserPromptSubmit` and `Stop` (Codex renders its hooks from that file), Cursor's native hooks register it on `beforeSubmitPrompt` and `stop`, the core reads which mode to run from the payload's event name (Codex's renderer passes no arguments), and the core (`scripts/deck_gate.py`) acts only on Claude Code, Codex and Cursor payloads. This partially supersedes [2026-10-28-remove-completion-gate-stop-default.md](2026-10-28-remove-completion-gate-stop-default.md): that record still governs the completion gate; this one adds a second, narrower turn-end gate to the defaults.

## Problem

The owner's slide rules (2026-12-07) require every agent to render each slide, grade it against the rules, fix and repeat until clean, and view each image before handing a deck over. A rule that lives only in a skill fires only when an agent loads that skill, and agents report decks as done without checking them: decks came back with 12 to 14 pt template footers, shrunk text, mostly empty cards and empty bands, and the owner had to paste screenshots back.

## Decision

- **Gate only what changed.** At the session's first prompt the gate records every deck in the workspace (path and SHA-256). At each turn end it looks only at decks new or changed since then, so a session that touched no deck is never affected, and a deck the user already had is never gated.
- **Trust the verifier, not a file.** A deck passes when the installed `verify_deck.py` recorded a pass or an unverified grade for its exact bytes (schema 1, current rules hash, not a `--dev` run) and the installed size checker, re-run by the gate on the current bytes, finds no size or shrink violation. A hand-written record cannot pass the second test.
- **Honest exits.** An unverified grade passes only when the final reply says "unverified", where the platform supplies that reply (Claude Code, Codex; not Cursor).
- **Block once per deck version.** The gate blocks a given deck version at most once per session and puts the exact report to give in the block message, so it cannot loop.
- **Recover a lost baseline.** When the prompt-time run never recorded a baseline (Cursor killed it after 22 seconds on a loaded machine in the 2026-12-08 live check), the turn-end run records one itself and treats decks modified in the last 30 minutes as this session's work.
- **Fail open.** A malformed payload, a missing core or verifier, or any internal error allows the turn end.
- **Owner platforms only.** `settings.json` also reaches Qwen, Gemini CLI, Kimi and Copilot; the core stays silent for their payloads until they are wired deliberately (owner decision D3). Cursor's imported copy of the Claude hooks is also silent, so Cursor's native registration speaks once.

## Alternatives considered

- **Instruction-only rule** (rejected): the owner's goal is that an agent cannot hand over an unchecked deck, and an instruction can be skipped silently.
- **A PostToolUse check on deck writes** (rejected): decks are usually written by a script run through Bash, so the write is invisible to a tool-level hook and the deck path often appears nowhere in the tool input.
- **Reuse the opt-in completion gate** (rejected): it is off by default and judges plan completion, not artifacts.
- **Prove from the session log that each image was viewed** (rejected, owner decision D7): the transcript formats differ per platform and are not stable contracts, so a correct agent could be blocked; viewing stays an instruction and a required description in the report.
- **A deck-scoped turn-end gate** (chosen): silent without a deck change, one block per deck version, and an honest unverified exit answer the three reasons the 2026-10-28 record gave for removing the completion gate from the defaults.

## Owner decisions (2026-12-07)

| Id | Decision |
|---|---|
| D1 | v4.15.25, a standalone patch outside the active v4.15 minor run |
| D2 | Off Windows: full size check plus LibreOffice images; layout measurements reported unverified |
| D3 | On by default for Claude Code, Codex and Cursor; other platforms are a known gap |
| D4 | Unmeasurable decks: the size check must pass and the reply must say "unverified" |
| D5 | Sizes, shrink, overflow, mostly empty shapes and the empty band fail; alignment, spacing, words and slop warn until tuned |
| D6 | One block per deck version per session |
| D7 | Instruct the agent to view each image; do not parse session logs |
| D8 | Tune the warning thresholds later on owner-supplied decks |

## Consequences

- Every default install of Claude Code, Codex and Cursor gains two hook registrations and two installed scripts (`deck_gate.py`, `hook_continuation.py`), plus the `pptx-generation` skill as a shared runtime under `~/.nexus-hub/skills/`.
- `hook_continuation.py` now holds the refuse-the-stop formats for both gates; `completion_gate.py` re-exports them unchanged.
- Codex runs a non-managed hook only after the user trusts its exact definition through `/hooks`, so the gate is inert in Codex until then; the 2026-12-08 live check confirmed Codex ran no Nexus-Hub hook for the new entries.
- Decks saved outside the workspace are not gated; the skill tells agents to build and grade inside it. Disable with `NEXUS_DISABLED_HOOKS=deck-gate` or `NEXUS_HOOK_PROFILE=minimal`.
