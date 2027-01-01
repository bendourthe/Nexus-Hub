# Approval Click Capture

Summary: per-platform verdict on whether a click in a host question box (Approve / Decline) is proof that the user answered, under a three-part evidence bar. No platform passes the bar. Since v4.15.26 the owner has accepted the risk for Claude Code, where a choice-box Approve records the decision; everywhere else a click is descriptive and one typed approving word records the decision.
Read this when: you change how an `/implement` approval round is answered, edit `CLICK_RECEIPTS` in `scripts/approval_binding.py`, edit the `click_capture` field in `docs/policy/completion-levers.json`, or consider letting a click approve on a platform.
Covers: the evidence bar, the verdict table for Claude Code, Codex, Cursor, GitHub Copilot and Antigravity, the sources fetched, the turn-end display evidence each host delivers, and the rule for changing a verdict.

## Evidence Bar

A `verifiable` verdict requires all three pieces of evidence:

- **(a) Vendor statement:** a fetched official vendor document states that the model cannot supply or pre-fill the answer to the question tool.
- **(b) Separate receipt channel:** the answer reaches Nexus-Hub through a channel that is separate from typed prompts and from files the agent's operating-system account can write.
- **(c) Negative test:** a recorded test in which a pre-filled answer, a pasted reply envelope, and an appended transcript line each fail to produce a receipt.

A local observation may only downgrade a verdict. It never grants one. An unknown platform is `not-verifiable`.

An `accepted-risk` verdict is not evidence. It records a maintainer decision to let a click record the decision on one platform although the bar is not met, and its row links that decision record.

## Verdicts

Fetched on 2026-12-03. "None" means the fetched official page does not state it.

| Platform | Question tool | Click receipt | Verdict | Evidence (a) vendor statement | Evidence (b) separate channel | Evidence (c) negative test | Verified date |
|---|---|---|---|---|---|---|---|
| `claude` | `AskUserQuestion` | Tool result seen by a tool hook | `accepted-risk` | Fails. The hooks reference documents an optional `answers` input and a hook that answers with no prompt. | Fails. Hooks are registered in settings files the same account can write. | Not run. The owner accepted the risk on 2026-12-08: a pre-filled question input is still refused, and the click counts only on the exact sealed round ([decision](../decisions/implemented/policy/2026-12-09-claude-code-question-click-records-approval.md)). | 2026-12-03 |
| `codex` | `request_user_input`, `request_user_input_async` | Reply envelope inside an ordinary prompt | `not-verifiable` | None. The hooks page does not mention the question tool. | Fails. The answer arrives as prompt text, and the session transcript is writable by the same account. | Not run. | 2026-12-03 |
| `cursor` | Ask questions (`AskQuestion`, `ask_question`) | None documented | `not-verifiable` | None. The agent page only says the agent asks clarifying questions. | None. The hooks page lists no question-answer event. | Not run. | 2026-12-03 |
| `copilot/cli` | `ask_user` | Tool result seen by a tool hook | `not-verifiable` | None. The hooks reference only says "Ask the user a clarifying question." | Fails. A hook may substitute tool arguments and tool results. | Not run. | 2026-12-03 |
| `copilot/vscode` | `vscode/askQuestions` | Tool result seen by a tool hook | `not-verifiable` | None. The fetched pages do not describe the answer path. | Fails. A hook may replace the tool input, and hook files are writable by the same account. | Not run. | 2026-12-03 |
| `antigravity2` | `ask_question` | None documented | `not-verifiable` | None. The hooks page lists the tool and its arguments only. | Fails. The post-tool payload carries no tool result, and a hook may replace tool arguments. | Not run. | 2026-12-03 |

The rows `copilot`, `antigravity2/cli` and `antigravity` follow their surfaces above: `copilot` takes the weaker of its two surfaces, `antigravity2/cli` shares the Antigravity hooks page, and no page scopes the question tool to Antigravity 1.0. Every other row in `completion-levers.json` was not assessed and is `not-verifiable`.

## Result

No platform passes the bar. `CLICK_RECEIPTS` holds one `accepted-risk` row, Claude Code:

- On Claude Code, an Approve click in the `AskUserQuestion` box records the decision for the exact sealed round, when the round allows a one-word reply and its summary was complete. A question input that already carries an answer is refused, a Decline or "Other" answer records nothing, and the typed word still works.
- On every other platform, the choice box is shown, a click is recorded only as a description of what the user chose, and the decision is recorded by one approving reply typed after the round was shown. On Claude Code the reply has no time limit and may follow other messages, as long as no later turn asked something else (v4.17.4); on a host read from its transcript (Codex), it must still be the first message after the round.

The accepted risk: a hook or the agent could pre-fill or fabricate a Claude Code question result, because hooks live in settings files the same account can write. The owner accepted it on 2026-12-08 after the typed-word requirement trapped a run in a turn-end loop.

The rule that binds the typed word to the shown round is owned by the completion contract, sections "Manual decisions" and "Approval origin".

## Sources

Each claim above was read from these pages on 2026-12-03.

**Claude Code:**

- `https://code.claude.com/docs/en/hooks`: the `AskUserQuestion` input lists `answers` as "Optional. Maps question text to the selected option label. [...] Claude doesn't set this field; supply it via `updatedInput` to answer programmatically". The same page says a `PreToolUse` hook may return `permissionDecision: "allow"` together with `updatedInput` that holds the answer, "so the tool runs without prompting".
- `https://code.claude.com/docs/en/agent-sdk/user-input`: the application returns `answers` through `updatedInput`.
- Reading: the page describes what the model normally does. It does not state that the input rejects a model-supplied `answers` value, and it documents an answer path with no user. The maintainer decision of 2026-12-02 records the same conclusion.

**Codex:**

- `https://developers.openai.com/codex/hooks.md` redirects to `https://learn.chatgpt.com/docs/hooks.md`. The page lists the hook events and their inputs and does not mention `request_user_input`, a question tool, or user answers.
- Local observation (downgrade only): an answer arrives as a `<send_user_message_question_reply>` envelope inside an ordinary prompt-submit event, which any prompt can contain, and the session transcript under the user's Codex folder is writable by the same account.

**Cursor:**

- `https://cursor.com/docs/agent/overview` and `https://cursor.com/docs/agent/hooks` redirect (HTTP 308) to `https://docs.grok.com/build/agents-window/agent/overview` and `https://docs.grok.com/build/agents-window/hooks`.
- The agent page says: "Ask clarifying questions during a task. While waiting for your response, the agent continues reading files, making edits, or running commands. Your answer is incorporated as soon as it arrives." It names no tool schema and does not say who may supply the answer.
- The hooks page lists 21 events. None is a question-answer event.

**GitHub Copilot:**

- `https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-hooks-reference`: `ask_user` is described as "Ask the user a clarifying question." A `preToolUse` hook may return `modifiedArgs` ("Substitute tool arguments to use instead of the originals."), and a `postToolUse` hook may return `modifiedResult`.
- `https://raw.githubusercontent.com/microsoft/vscode-docs/main/docs/agents/reference/hooks-reference.md`: a `PreToolUse` hook may return `updatedInput` ("Optional replacement tool input."). The page does not mention the questions tool.
- `https://code.visualstudio.com/docs/agents/run/approvals` and `https://code.visualstudio.com/docs/agents/reference/ai-features-cheat-sheet.md`: neither page describes how a question answer is returned.

**Antigravity:**

- `https://antigravity.google/docs/hooks.md`: "`ask_question`: Ask multiple-choice questions." with arguments "`questions` (array of questions with `question`, `options`, `is_multi_select`)". A `PreToolUse` hook may return replacement arguments "merged (shallow top-level merge) into `toolCall.args` before execution". The `PostToolUse` input carries `toolCall` (`id`, `name`, `args`), `stepIdx` and an optional `error`, with no tool result.

## Turn-End Display Evidence

The typed word counts only after the turn-end hook observed a delivered message that is the round's summary. That needs the final assistant text in the turn-end hook input. The same pages state:

| Platform | Turn-end hook input | Final message text delivered |
|---|---|---|
| `claude` | `last_assistant_message` on `Stop` | Yes |
| `codex` | `last_assistant_message` on `Stop` ("Latest assistant message text, if available.") | Yes |
| `cursor` | `status` and `loop_count` on `stop` | No |
| `copilot/cli` | `transcriptPath` and `stopReason` on `agentStop` | No |
| `copilot/vscode` | `stop_hook_active` on `Stop` | Not documented |
| `antigravity2` | Not read for this field | Not established |

On a host that does not deliver the final message text, the display cannot be observed, so a typed word is refused with `short-reply-undisplayed` and the round stays pending. The maintainer decided on 2026-12-03 to keep this strict refusal on those hosts. The legacy code-bearing line stays accepted there, and a display observer per host is a recorded known gap.

## Changing a Verdict

- Changing any row to `verifiable` needs its own maintainer decision through the approval flow, with all three pieces of evidence cited in the row.
- Changing any row to `accepted-risk` needs a maintainer decision recorded under `docs/decisions/`, linked from the row's negative-test cell.
- The table, the `click_capture` field in `completion-levers.json`, and `CLICK_RECEIPTS` change together. `tests/validators/test_approval_click_capture.py` fails when they disagree.
- Nothing reads this document or the JSON field at run time. Only the reviewed constant in `scripts/approval_binding.py` can let a click approve.
