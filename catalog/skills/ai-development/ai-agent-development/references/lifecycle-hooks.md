# Agent Lifecycle Hooks

Lifecycle hooks fire at the boundaries of an agent's turn-and-tool loop. They are how you add cross-cutting behavior (audit logging, retries, persona shifts, cost caps, structured error recovery) without editing the loop itself.

## Two hook layers, do not confuse them

There are two distinct hook layers in play when you build an agent with an AI assistant:

- **AI-assistant runtime hooks** (the harness side). These govern the assistant that is building your agent: `PreToolUse`, `PostToolUse`, `Stop`, `SessionStart`, configured in `catalog/hooks/settings.json`. They fire around the assistant's own tool calls, not your agent's.
- **Agent-being-built lifecycle hooks** (the SDK side, this document's subject). These fire inside the agent your code creates, around its turns and its tool calls.

This reference is about the second layer. Mixing the two is a common source of confusion: a cost cap on your agent's turns belongs in the SDK lifecycle hook, not in a harness `PreToolUse` hook.

## The five events

### on_turn_start

Fires before the agent processes a turn. The natural place to enforce a hard cost cap: check accumulated spend and raise to abort before the next expensive turn begins. Also useful for injecting per-turn context or rotating a persona based on conversation state.

### on_turn_end

Fires after a turn completes. Carries token usage for the turn, which is the basis for cost accounting. Accumulate input and output tokens here, convert to an approximate cost with the current per-token rate, and attribute spend to the agent id. This is the passive half of the cost-cap pair whose active half lives in `on_turn_start`.

### on_tool_call_pre

Fires before each tool call, carrying the tool name, arguments, and the policy decision. This is the audit trail: emit one structured record per call so you can later answer "what did this agent try to do, and was it allowed". It is also where a wrapper can short-circuit a call that recently failed, but only a read or a confirmed idempotent call. Record the operation identity here (see [Recovery after an uncertain write](#recovery-after-an-uncertain-write)) so a later retry reuses it.

### on_tool_call_post

Fires after each tool call, carrying the result and duration. Use it for latency profiling and for bounded retry of reads and confirmed idempotent calls: classify the failure, and if it is transient (timeout, rate limit, 5xx) and the call cannot change state, schedule a bounded retry. A timeout or lost result on a mutation is not a retryable failure; its outcome is unknown, so follow [Recovery after an uncertain write](#recovery-after-an-uncertain-write).

### on_error

Fires on any failure in the loop. Centralize recovery here rather than scattering try/except around every call. The standard branches: route a recoverable tool failure or schema parse error back to the model with a corrective message; fail closed and report for fatal errors (invalid credentials, repeated unrecoverable failures, budget exceeded). Never branch an error on a mutation into a replay: first decide whether the effect is pending, completed or unknown. Structured error recovery, where a tool failure becomes a corrective system message that lets the model adapt, lives here.

## Use cases mapped to events

- **Audit logging** -- `on_tool_call_pre` (decision + args) and `on_turn_end` (token usage), emitted as structured JSON.
- **Retry with backoff (reads and confirmed idempotent calls)** -- `on_tool_call_post` (classify and retry transient failures) and `on_error`. Mutations follow the recovery section below.
- **Dynamic persona shift** -- `on_turn_start` (adjust standing instructions mid-conversation based on state).
- **Hard cost cap** -- `on_turn_start` (check) + `on_turn_end` (accumulate); raise to abort.
- **Structured error recovery** -- `on_error` (route the failure back to the model as a corrective message).

## Recovery after an uncertain write

A failure signal says what the caller saw, not what the service did. Classify every mutating call into one of three states before deciding anything:

| State | Evidence | Legal next step |
|---|---|---|
| Failed before dispatch | The request never left the process (local validation error, connection refused before send) | Fix and send once, under the same operation identity |
| Confirmed effect | Authoritative status, or the tool result, shows the change happened | Record it and continue; never send it again |
| Unknown outcome | Timeout, lost acknowledgment, lost output, crash or restart after dispatch | Reconcile first. Pause or route to the owner when reconciliation is not possible |

Rules for the unknown state:

- **Reconcile before retry.** Ask the authoritative source (the service's own status or read endpoint for that operation) whether the effect exists. Retry only when it reports that the operation did not run, and send the retry under the original operation identity.
- **Service idempotency is an alternative, with conditions.** A retry without status is acceptable only when the service documents idempotency and all of these hold: the retry carries the original key, the same destination, scope and payload, and the documented retention window has not expired. A label such as "idempotent" is not enough. An expired key, a changed payload or destination, or a status response that belongs to a different operation leaves the outcome unknown and never authorizes a replay.
- **Identity survives recovery.** Keep the original operation identity across retries, restarts, a changed instruction, a changed model and a changed provider. A restart, a lost output, a cancellation or a provider switch is never a reason to repeat a mutation by itself.
- **Absent or malformed status is unknown.** An unreachable or slow status service means pending. Pause, or hand the decision to the owner. Do not race a second attempt against the first.
- **Cancellation and denial win.** After a denial or a cancellation, do not retry or dispatch the same operation. Remembered approvals, summaries and imported history do not lift it.
- **Reads stay retryable.** A read, or a call the service confirms is idempotent, may use bounded backoff with a stated attempt limit.
- **Keep status evidence clean.** Record the operation identity, the status result and the decision. Do not copy credentials or raw sensitive inputs into it.
- **Name unsupported paths.** If the service offers no status lookup and no documented idempotency, say reconciliation is unsupported and route to the owner instead of guessing.

State and loop bookkeeping stay with the existing owners: see the loop-state fields in [loop-engineering](../../../workflow/loop-engineering/SKILL.md) and the native authorization policy in the implement-phase [completion contract](../../../workflow/implement-phase/references/completion-contract.md#authorization-policy). This section adds no store and no consent rule.

## Related

- [google-antigravity-sdk hooks example](../../google-antigravity-sdk/references/examples/hooks.md) -- a concrete five-event hook implementation with an audit log and cost cap.
- [google-antigravity-sdk observability.md](../../google-antigravity-sdk/references/observability.md) -- what to capture in each hook and why.
- [ai-billing-safeguards SKILL.md](../../ai-billing-safeguards/SKILL.md) -- the cost-cap layer the `on_turn_start` / `on_turn_end` pair enforces.
- [observability-setup SKILL.md](../../../infrastructure/observability-setup/SKILL.md) -- structured logging and tracing sinks for the audit records.
- [ai-agent-development SKILL.md](../SKILL.md) -- the parent skill (guardrails and observability sections).
