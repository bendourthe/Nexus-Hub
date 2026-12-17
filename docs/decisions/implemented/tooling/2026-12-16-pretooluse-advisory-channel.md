# Decision: PreToolUse Advisory Channel

Status: implemented - the raw-fetch advisory travels as `hookSpecificOutput.additionalContext` on Claude Code and never with a permission decision.

## Problem

`rewrite-command` maps `decide()` onto a permission decision. Exit 0 means `allow`, so an advisory sent through the existing exit codes would auto-approve a command. The hook needs a way to tell the agent something without approving, denying or rewriting.

## Decision

Evidence, from the official hooks documentation fetched 2026-12-16 (`https://code.claude.com/docs/en/hooks`, page carries no date): the PreToolUse decision-control table lists `additionalContext` as "String added to Claude's context alongside the tool result", beside `permissionDecision`, `permissionDecisionReason` and `updatedInput`. The page states that exit 0 with no output means "the hook has no decision to report, so the tool call continues through the normal permission flow." The `additionalContext` row names no dependency on `permissionDecision`, and the page's only example of a hook returning fields without a decision concerns `updatedInput`. A live check is recorded in Phase 5.

Per platform that registers `rewrite-command` (from `catalog/hooks/settings.json` and `scripts/lib/integrations/`):

| Platform | Channel |
|---|---|
| Claude Code | `hookSpecificOutput.additionalContext` (documented above) |
| Codex, Copilot, Windsurf and other adapters of the same hook | No verified non-decision channel. The adapter treats the hook output as a permission decision; no document names an equivalent field. The hook still prints the same JSON; an adapter that ignores unknown fields drops it, and none is claimed to show it. |

Protocol change: `decide()` keeps its four exit codes. A separate pure `advise(command) -> str | None` returns a fixed string, never containing the URL or command. The hook emits `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "<advice>"}}` only when `decide()` returned passthrough, and emits nothing else. An advisory is never turned into `allow`.

Gate: at least one platform (Claude Code) has a documented non-decision channel, so the advisory was built.

## Alternatives considered

- Reuse exit code 0 with a message: rejected, exit 0 emits `allow`.
- Use `permissionDecision: ask` with the advice as the reason: rejected, it blocks the flow on a harmless command.
- Write the advice to stderr: rejected, a PreToolUse exit-0 stderr is not shown to the model.
- Skip the advisory: kept as the fallback if the live check fails.

## Consequences

Proven by tests: both hook siblings emit identical output for a passthrough `curl https://...` payload: advice on the decided channel, no `permissionDecision`, no URL. Every existing decision case is byte-identical to before. A piped, redirected or non-HTTP command yields no advice.

Risks: the documentation does not state outright that `additionalContext` works alone on PreToolUse. If a live check shows it is dropped, the advice is inert, not harmful. Other platforms receive an inert field.
