# v4.15.30 Phase 2 - Capture, Rounds, Codex and Git Guard Read the Judged Reply

**Plan**: [v4.15.30 plan](../../../plans/v4.15.30-approval-by-meaning.md), tasks T006 to T011

**Date**: 2026-12-14

## What changed

- `scripts/completion_gate.py`: `_judge_reply` runs in the capture hook. A reply that is already one of the owner's set words is stored exactly as before. Any other reply that means a plain yes or no is stored with the digests of `Approve` or `Decline`, keeps its original digests in `original_prompt` and `original_trimmed`, never stores raw text, and is sealed with an HMAC under the run secret (`verdict_mac`).
- `scripts/approval_binding.py`: `judged_reply_sealed` verifies the seal (audit evidence only; it adds no origin proof beyond known gap DF-19). The Codex transcript path judges new phrasing once per event (`canonical`), `_event_matches` matches an event's canonical word, and the transcript cross-check accepts the canonical digest. A set-word spelling keeps its own word on both paths. Literal invisible and direction-override characters that Phase 1's source carried are now escapes.
- `scripts/git_guard_grant.py`: `observe_prompt` judges the reply by meaning (set words still read as before); its reminder no longer asks for one exact word.

## Tests

- `pytest tests/validators/test_approval_reply_classifier.py tests/validators/test_approval_reply_binding.py catalog/hooks/tests/test_git_guard_approve_once.py`: 475 passed.
- New binding cases: natural approvals record and are signed `Approve` with the canonical capture digest; non-plain replies leave the round open; natural declines decline; a judged row keeps audit digests and a valid seal, and a forged verdict fails the seal; a set word is stored exactly as before; the owner's 2026-12-14 "I approve" records once.
- Changed cases (owner rule): "ok" and "approve it" now approve; whitespace and full-width forms of a real yes now approve; homoglyphs, invisible characters and a line break inside still never approve.

## CI impact

None: the changed tests are in existing files and shards.

## Deviations

- Set words keep their own signed text instead of being rewritten to `Approve`, so every existing record and test stays byte-identical; only new phrasing is canonicalized.
- The console-window guard refused to run tests while a test file held a literal U+2028 (its line splitter broke the string); all such characters are now escapes.

## Plan delta

**Disposition**: Incomplete (non-blocking).

**Evidence**: T007 planned the seal as a read gate; since a canonical-digest row reads the same with or without a verdict, the seal is audit evidence only, and the decision record says so.

**Consequence for remaining phases**: Phase 3's decision record states the seal's real scope.
