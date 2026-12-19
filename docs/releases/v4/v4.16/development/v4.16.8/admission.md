# v4.16.8 Admission

Summary: starting state, owner decisions, known-gap text and vendor levers re-verified on 2026-12-18 for the v4.16.8 plan (live Fast and approvals through the relay, Codex tab icon). Read it before changing the relay contract in `extensions/nexus-hub-settings/src/liveEffortProxy.ts`.

## Starting State

- Integration branch `develop` at `3342fd8aa` (merge of PR 930, the v4.16.7 back-merge); the v4.16.7 release merge is `515e2ca82` (PR 929).
- Worktree `2026-12-18-v4168-live-relay`, branch `feat/v4168-live-relay`, plan commit `dad8a6341`.
- `python scripts/enumerate_plan_queue.py --root . --json` exited 0 and listed 70 plan records, including this plan.
- Installed builds (read from disk, nothing in them was changed): VS Code 1.151.0; Claude Code extension 2.1.353 (native binary `claude.exe`); Codex extension `openai.chatgpt` 26.1215.40051 with app-server `0.179.0-alpha.5.1`; node v24.13.0, Python 3.12.10.

## Owner Decisions In Force

- 2026-12-18: all five findings of the Nexus Hub Settings 0.9.0 test are in scope (Codex tab icon, Fast in open sessions, effort display, approval mode in open and new sessions, short approval text).
- 2026-12-18: a looser approval mode or Fast on is applied only after the person confirmed it in the panel; a stricter change needs no confirmation.
- 2026-12-18: the full plan scope was approved for implementation of Phases 1 to 3; Phase 4 belongs to the coordinator.
- 2026-12-17 record `2026-12-17-approval-rows-without-allow-hooks.md`: no hook answers allow (unchanged).

## Known Gaps Quoted

- DF-140: "The Codex IDE access picker ignores config.toml" - new Codex chats in VS Code stayed on Full access in Manual and Auto although `config.toml` held the Manual and Auto values.
- DF-145: "Fast mode in open conversations stays on the adapter" - the live change stayed on the adapter because the only read-back then known re-sent `initialize`; no Codex service-tier control was found.
- DF-205: "Claude Code tightening lever is held for its own approval" - the permission-rules lever was not built.
- MT-36: "Fast, Codex Custom mode and the Gemini monitor in VS Code are not observed live" - no spend approval was recorded.

## Vendor Levers Re-Fetched 2026-12-18

| Lever | Source | Result |
|---|---|---|
| Claude `setPermissionMode()` and `applyFlagSettings()` | https://code.claude.com/docs/en/agent-sdk/typescript | Documented: `setPermissionMode()` "Changes the permission mode (only available in streaming input mode)"; `applyFlagSettings(settings)` "Merges settings into the session's flag settings layer at runtime"; a `permissions.defaultMode` passed there leaves a running session's mode unchanged |
| Claude `SDKSystemMessage` init | same page | Documented: `permissionMode: PermissionMode` and `fast_mode_state?` are fields of the `system` `init` message |
| Claude `PermissionMode` values | same page | `default`, `acceptEdits`, `bypassPermissions`, `plan`, `dontAsk`, `auto` |
| Codex `ThreadSettingsUpdateParams` | https://raw.githubusercontent.com/openai/codex/main/codex-rs/app-server-protocol/src/protocol/v2/thread.rs | Fields `approvalPolicy` (experimental nested), `sandboxPolicy`, `serviceTier` (double option: null clears, omitted keeps), `effort`; `ThreadSettings` read-back carries `approvalPolicy`, `sandboxPolicy`, `serviceTier`, `effort` |
| Codex `AskForApproval`, `TurnStartParams`, `ThreadStartParams`, `ThreadResumeParams` | https://raw.githubusercontent.com/openai/codex/main/codex-rs/app-server-protocol/schema/json/codex_app_server_protocol.v2.schemas.json | `AskForApproval` is `untrusted`, `on-request`, `never` or `granular`; `turn/start` carries `approvalPolicy`, `sandboxPolicy`, `serviceTier`, `serviceTierForTurn`; `thread/start` and `thread/resume` carry `approvalPolicy`, `sandbox` (a mode name) and `serviceTier` |

## Wire Name Of Claude `setPermissionMode`

The recorded transcripts under `extensions/nexus-hub-settings/test/fixtures/transcripts/` are constructed from documentation ("Not captured from a live vendor process"), so they were not used as evidence. The wire name was taken from the real native binary instead (below): a `control_request` with `request.subtype` `set_permission_mode` and `request.mode`.

## Admission Checks (real native processes, scratch home, no model request)

Probes ran the installed Claude Code 2.1.353 binary and the installed Codex app-server with `HOME`, `USERPROFILE`, `CLAUDE_CONFIG_DIR` and `CODEX_HOME` pointed at a temporary folder (removed afterward). No turn was started.

- BLK-claude-readback: PASS for Fast, PARTIAL for the permission mode.
    - After `apply_flag_settings` with `settings.fastMode` true, `get_settings` returned `effective: {"fastMode": true}` with source `flagSettings`; before it `effective` was `{}`. So Fast has a real read-back.
    - `get_settings` `applied` does not list the permission mode. The mode read-back is the `set_permission_mode` response (`response.mode` echoes the mode) and a stream message `{"type":"system","subtype":"status","permissionMode":"acceptEdits"}` emitted right after it. The documented source of the current mode is the `system` `init` message `permissionMode` (needs a first turn, not observable without a model request).
    - Disposition: the relay reads `permissionMode` from `system` `init` and `system` `status` messages as the observed mode; "in effect" for an approval change is set only from one of those messages. A response without a later status message reads "acknowledged".
- BLK-codex-experimental: PARTIAL, handled with the honest fallback. With a plain `initialize` (no capabilities) `thread/settings/update` is refused: `thread/settings/update requires experimentalApi capability` (error -32600). With `capabilities.experimentalApi` true at `initialize` it is accepted for `approvalPolicy`, `sandboxPolicy`, `serviceTier` and `effort`, and `thread/settings/updated` reports all of them back. The relay does not negotiate the capability (that would rewrite `initialize` and widen the contract). It records whether the client's own `initialize` enabled it; when it did not, the relay sends no `thread/settings/update`, shows "the Codex client did not enable the experimental API", and relies on the stable overlay of `thread/start`, `thread/resume` and `turn/start`, which need no capability. Negotiation is recorded as a possible later widening for the security review, not built.
- BLK-service-tier: PASS. `model/list` reports `serviceTiers: [{"id":"priority","name":"Fast","description":"2x speed, increased usage"}]` for the default model. `thread/settings/update` with `serviceTier: "priority"` read back as `serviceTier: "priority"`; `serviceTier: null` read back as `"default"`. Fast on sends `"priority"`; Fast off sends `null`. The relay reads the id from the model catalog when `model/list` offers one and otherwise uses the value verified here.
- Claude stream message carrying the mode: `system` `init` (documented) and `system` `status` (observed).

## Do-Not-Invent Note

Every field name above is quoted from the fetched schema or observed on a real process on 2026-12-18. Claude `apply_flag_settings` with `fastMode` and `get_settings` `effective.fastMode` are observed behavior of build 2.1.353; the SDK page documents `applyFlagSettings` but does not list the control subtype names.

## Addendum: Where The Relay Learns The Current Claude Mode (2026-12-18, build 2.1.353)

The `initialize` control response of the real native binary carries `current_permission_mode` (observed `"default"`) and `fast_mode_state` (observed `"off"`, with `fast_mode_disabled_reason` `"preference"`). Neither field is listed on the SDK reference page that was fetched, so both are observed behavior of this build, not documented. The relay reads the mode from `initialize` (observed), then from `system` `init` (documented) and `system` `status` (observed); a build that sends none leaves the mode unknown, and an unknown mode makes any change count as looser, so the relay then asks for a grant instead of guessing.
