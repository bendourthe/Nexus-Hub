# v4.16.5 Closing-Summary Rule Hand Check

The End-of-Task Summary block now requires the labeled summary after multi-step work and allows one plain closing line after a direct answer or a single small edit.

New first bullet, identical in every carrier:

> After multi-step work (several tool calls or file changes), end with a short closing summary; after a direct answer or a single small edit, one plain closing line is enough

The other four bullets are unchanged, including the implementation-run report bullet. The Communication Contract line now reads `Close tasks with Completed / Verified / Open / Next after multi-step work; Open items carry options and a recommendation.` in the same fourteen files, and `catalog/style-guides/agent-communication.md` section 5 says `Close every multi-step task` and states the one-line allowance.

## Lockstep five (machine-checked)

`python scripts/check_base_template_parity.py` passes for `base-claude.md`, `base-codex.md`, `base-cursor.md`, `base-gemini.md`, and `base-opencode.md`; the block is an invariant block there.

## Eight non-lockstep substantive templates (hand check)

Each block was compared with the `base-claude.md` block, character for character (CRLF normalized). Not machine-guarded by the parity script; `tests/validators/test_end_of_task_rule.py` now also asserts the exact first bullet in each.

| Template | Block identical to base-claude.md | Note |
|---|---|---|
| `base-google-shared.md` | yes | also reaches Antigravity 1.0, 2.0, Gemini CLI, and Antigravity CLI by include |
| `base-aider.md` | yes | |
| `base-kimi.md` | yes | |
| `base-openclaw.md` | yes | |
| `base-qwen.md` | yes | |
| `base-windsurf.md` | yes | |
| `base-pi.md` | yes, bullets only | the template keeps a blank line after the heading, as before this change |
| `generic-instructions.md` | yes | deprecated file, kept in step |

`base-agents.md` (the shared project template) is the fourteenth carrier and is also identical to the `base-claude.md` block. The four include-only shims carry no block of their own and inherit it.
