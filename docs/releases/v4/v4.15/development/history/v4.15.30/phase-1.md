# v4.15.30 Phase 1 - Approval Intent Classifier and Corpus

**Plan**: [v4.15.30 plan](../../../plans/v4.15.30-approval-by-meaning.md), tasks T001 to T005

**Date**: 2026-12-14

**Run**: full-auto, record nonce `c352c0d6a662320bcfca17fcb915c6b6`, worktree `~/.worktrees/nexus-hub/2026-12-14-v41530-approval-by-meaning`, branch `fix/v41530-approval-by-meaning` from `origin/develop` `f8065d459`

## What changed

- `scripts/approval_binding.py`: `classify_reply` (NFKC, invisible and direction-override characters refused, 120-character cap, envelopes and slash commands refused, emoji mapped), refusal-first hold words, plain-no decline reading, and a whole-message approval grammar (approval core plus courtesy and reference words; any other word makes the message neither). `canonical_reply_word` maps the verdict to `Approve` or `Decline`.
- `tests/fixtures/approval_replies.json`: 205 cases (approve, decline, neither) in English and French, including every former set word and the reviewer's adversarial forms.
- `tests/validators/test_approval_reply_classifier.py`: corpus test plus property checks (suffixes and openings that add hesitation, a question, a condition or another instruction never approve; hesitation never declines; non-text and over-cap input; canonical words).
- `scripts/ci/profiles.py`: a comment recording that shard A collects the new file by glob.

## Tests

- `pytest tests/validators/test_approval_reply_classifier.py`: 238 passed.
- `pytest tests/ci -k "collect or shard or cover or orphan"`: 25 passed (the new file is collected).

## CI impact

One new test file, collected by the existing validators shard A glob; no list edit was needed.

## Deviations

- T005 needed no list entry because shard A selects `test_a*` to `test_c*` by glob; the comment documents that instead.
- Bare "stop" is neither (not a decline), so "don't stop" cannot read as a no.

## Plan delta

**Disposition**: No delta.

**Evidence**: the classifier meets every Phase 1 gate; the corpus exceeds the 120-case floor.

**Consequence for remaining phases**: none.
