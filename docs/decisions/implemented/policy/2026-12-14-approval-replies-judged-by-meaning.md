# Decision: Approval replies are judged by meaning

Status: implemented - in v4.15.30, changes how `scripts/approval_binding.py`, `scripts/completion_gate.py` and `scripts/git_guard_grant.py` read the user's reply to an approval round or a blocked git command; the user-origin checks are unchanged

## Problem

On 2026-12-14 the owner approved the v4.16 run three times and the capture refused every reply. "I approve" was refused because only thirteen set words counted (Approve, Approved, Continue, Yes, Go ahead, Go, Agreed and their lower-case forms). Two later "Approve" replies were refused as `short-reply-undisplayed`, because the agent's text around the round's summary contained "reply" and "type", which the display check read as the agent asking a different question, so the round was never marked as shown. The owner ruled that any message that indicates approval counts, judged by meaning, with nothing hard-coded into a limited set of words, and told the agent to stop asking for more approvals.

## Decision

- **One judge.** `classify_reply(text)` returns `approve`, `decline` or None for the whole message. It refuses first: a question mark, hesitation ("wait", "not yet", "maybe"), a condition or scope ("if", "but", "only", "after"), another instruction ("and also push", "then delete main"), a quotation, a host envelope or slash command, invisible or direction-override characters, a line break, or more than 120 characters. Then a plain no ("no", "no thanks", "I do not approve", "pas d'accord", a thumbs-down) declines. Then the message approves only if every word fits a plain yes: an approval core in English or French ("approve", "yes", "ok", "go ahead", "sounds good", "lgtm", "d'accord", a thumbs-up) with courtesy words and references to the shown action ("please", "the plan", "v4.16"). Anything else is neither, so the round stays open. Hesitation never declines.
- **Signed form unchanged.** The capture hook judges the raw prompt once. A reply that is already a set word is stored exactly as before. Any other judged reply is stored with the digests of `Approve` or `Decline`, so every reader and all nine signed-history verifiers in `completion_minor.py` see an ordinary set-word row. The original digests stay in audit fields; raw text is never stored.
- **Audit seal.** A judged row carries an HMAC under the run secret over its session, event id, canonical and original digests and verdict (`judged_reply_sealed`). It proves the capture hook wrote the judgment. It adds no proof of user origin beyond the hook boundary: a process running as the same account could already write a set-word row (known gap DF-19).
- **Every path.** The Codex transcript path judges new phrasing once per event and matches its canonical word; the git guard's approve-once path grants on a judged yes and drops the command on a judged no.
- **Display check.** A request word (reply, type, answer, respond, say, confirm, approve) asks the user something only as an imperative at the start of a line, sentence or list item or after a colon. The same word inside a sentence no longer hides the display. A question mark still does.
- **Wording.** The renderer, the run controller's guidance, the git guard's block message, the completion contract, the runbook and the approval-page reference say that any reply meaning yes approves, with examples.

## Alternatives considered

- **A longer word list.** Rejected: it is still a fixed list, which the owner explicitly ruled out, and every natural phrasing it misses repeats the 2026-12-14 failure.
- **A model judge (host model or API call).** Rejected for this patch: the capture hook cannot rely on a network call or on a host model feature across Claude Code, Codex and the other platforms, and a model verdict cannot be pinned by a deterministic test. Kept as a deferrable follow-up for replies the classifier leaves undecided.
- **Storing the raw reply text and judging later.** Rejected: the capture store deliberately keeps only digests, and a later judge would read text the agent can see and influence.
- **Prefix matching ("starts with yes").** Rejected after review: "yes, then delete main" starts with yes. The whole-message grammar makes any extra word a refusal.
- **Rewriting every approving reply to `Approve`.** Rejected: set words keep their own signed text, so every existing record and test stays byte-identical.

## Consequences

- A reply that means yes in a form the grammar does not know (another language, an unusual idiom) stays undecided and keeps the round open; the user can answer again in plainer words. Other languages and a model judge for undecided replies are recorded as deferred gaps.
- Bare acknowledgments ("ok", "sure", "fine", a thumbs-up) approve, because they count only as the first message after a shown round or a blocked git command.
- The owner's standing rule since 2026-12-14 is that one clear chat approval is enough; this change makes the capture honor it instead of re-asking.
