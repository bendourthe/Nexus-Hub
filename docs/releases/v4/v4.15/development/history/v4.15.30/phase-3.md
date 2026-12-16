# v4.15.30 Phase 3 - Display Check and Wording

**Plan**: [v4.15.30 plan](../../../plans/v4.15.30-approval-by-meaning.md), tasks T012 to T020

**Date**: 2026-12-14

## What changed

- `scripts/approval_binding.py` (`_ASKS`): a request word (reply, type, answer, respond, say, confirm, approve) asks the user something only as an imperative at the start of a line, sentence or list item or after a colon; inside a sentence it asks nothing. A question mark still asks. This is the trap that kept the owner's two "Approve" replies from counting on 2026-12-14.
- `scripts/approval_page.py`: the choice line and the word request say "approve in your next message, in any words you like"; both pass the display check's own question test.
- `scripts/run_plan.py`: the native owner-decision steps say the same.
- `catalog/hooks/git-guardrails.sh` and `.ps1`: the block message says the user approves it in their next message, in any words (siblings byte-identical in this sentence).
- Completion contract, runbook, approval-page reference, `SKILL.md` and `/implement`: approval by meaning; the contract's "Accepted words" section becomes "Accepted replies".
- `.agents/skills/implement-phase/references/`: the three installer-written mirrors refreshed from the catalog (they were a paste-line-era copy that still told agents to show a line to paste).
- Decision record `docs/decisions/implemented/policy/2026-12-14-approval-replies-judged-by-meaning.md`.

## Tests

- Display regressions: three summaries wrapped in text that mentions the request words mid-sentence now count as shown and accept the reply; imperative requests and questions still ask; mid-sentence uses ask nothing.
- `tests/integrations/test_native_owner_continuation.py` and the approve-once tests updated to the new wording.
- Results: see the phase commit and the Phase 4 full-suite record.

## CI impact

None: changed tests are in existing files and shards.

## Deviations

- T019 refreshed all three mirror files from the catalog instead of editing one sentence, because the mirror was an older copy with no matching sentence.

## Plan delta

**Disposition**: No delta.

**Evidence**: the Stability Gate grep returns nothing in `scripts/`, `catalog/`, `templates/` or `.agents/`.

**Consequence for remaining phases**: none.
