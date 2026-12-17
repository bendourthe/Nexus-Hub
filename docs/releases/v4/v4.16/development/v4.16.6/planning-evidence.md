# v4.16.6 and v4.16.7 Planning Evidence

Summary: the facts behind plans v4.16.6 and v4.16.7 (the control hub plans), gathered on 2026-12-17 from two independent reviews of Nexus-Hub Settings 0.8.22 on one Windows machine. Read it before implementing any phase of either plan. Key topics: installed builds, mechanism per control, what the vendors' own session records showed, the vendor documentation behind each lever, and what stayed unverified.

Every vendor fact below must be re-fetched at implementation time. A lever counts as verified only from an official vendor page fetched that day, recorded with its URL and date.

## Installed Builds

| Product | Installed | Newest listed build | Result |
|---|---|---|---|
| Claude Code (VS Code) | 2.1.351 | 2.1.332 | No adapter. Files match the open proposal in pull request 908 |
| Codex (VS Code) | 26.1212.42035 | 26.1209.21055 | No adapter and no menu edit. Issue 806 records `codex.webview.asset: not found` |
| Cursor | 3.33.23 | 3.29.9 | No adapter |
| Antigravity extension (VS Code) | 1.14.0 | none | No Nexus integration |
| Antigravity IDE | 1.107.0 | none | Gemini monitor present, no control path |

Between 2026-12-04 and 2026-12-17 the machine logged nine Claude Code builds and eight Codex builds as pending. In that time the list gained two Codex builds and no Claude Code build.

## Mechanism Per Control

| Control | Mechanism in 0.8.22 | Works when |
|---|---|---|
| Effort, new sessions | Vendor settings files, through the settings engine | Always |
| Effort, open sessions | Relay process on the session stream (`liveEffortProxy.ts`) | Relay connected |
| Effort label in open sessions | Adapter in vendor code | Listed builds only |
| Fast mode | Adapter in vendor code; a launch option for new Claude Code sessions | Listed builds only |
| Approval mode | `claudeCode.initialPermissionMode`; Codex, Cursor and Antigravity command-line files | New Claude Code sessions only |
| Codex tab button | Edit of the Codex manifest (recipe `codex-tab-menu`) | Listed builds only |
| Cursor effort and Fast | Adapter in the Cursor program file | Cursor 3.29.9 only |

The qualification script ties the Codex menu recipe to recognition of the chat code (`scripts/vendor_qualify.py`, the `Vendor("codex", ...)` definition and `codex_webview_asset`). A change in the chat code therefore removed the tab button.

## Runtime Observations

The Nexus effort preference changed from medium to high at 09:38:56 local time.

- **Acknowledgment:** five Claude Code relay processes started between 09:22 and 09:23 wrote `applied: true` at 09:38:57. The acknowledgment came from a change in a running session.
- **Next request, Claude Code:** three sessions opened before the change sent `output_config.effort = high` on their first turn after it (09:46:28, 09:54:22, 10:03:47). The panel label in one of them still read Medium.
- **Stale record:** one session's relay record said high while every request in that session used `max`. The record is read once and does not follow a later change in the session.
- **Next request, Codex:** in one open thread, `turn_context.effort` was medium at 09:23:09 and high at 09:51:54.
- **Fast mode, Codex:** every `thread_settings_applied` event that day carried `service_tier = "priority"` while the Nexus switch read off. `~/.codex/config.toml` holds `service_tier = "priority"`, which Nexus does not write.
- **Fast mode, Claude Code:** every request carried `usage.speed = "standard"`.
- **Approvals, Claude Code:** transcripts record `permissionMode` per prompt and a `permissionDecision` with source `config`, `hook` or the user. Hook decisions already take effect in VS Code sessions.
- **Antigravity in VS Code:** the extension starts `agy --hub` with `--app_data_dir=antigravity`, as the Antigravity IDE does. Its `activate()` returns `{ csrfToken, port }`. It registers `antigravity.moveBetweenEditorAndSidebar` at run time and sets the context key `isJetskiSidebarHidden`.

The session-record fields above (`effort`, `usage.speed`, `permissionMode`, `turn_context`, `thread_settings_applied`) are internal formats. Anthropic's documentation says the transcript format "changes between versions". Use them for tests and never as a product dependency.

## Vendor Documentation

| Lever | Source, fetched 2026-12-17 |
|---|---|
| Claude Code effort keys are read once at session start; `permissions` rules reload in a running session | https://code.claude.com/docs/en/settings.md |
| Claude Code `fastMode` setting and its limits (model, credits, Fable 5.2 needs `/fast` in the session) | https://code.claude.com/docs/en/fast-mode.md |
| Claude Code hook input carries `permission_mode` and `effort.level`; `PermissionRequest` can allow, deny and set the mode | https://code.claude.com/docs/en/hooks.md |
| Claude Code telemetry carries `effort`, `speed` and `permission_mode` | https://code.claude.com/docs/en/monitoring-usage.md |
| `claudeCode.claudeProcessWrapper`: "conversations can start in a different permission mode, and terminal and tab access is unavailable" | https://code.claude.com/docs/en/vs-code-settings.md |
| Codex `service_tier`, `model_reasoning_effort`, `approval_policy`, `sandbox_mode` | https://learn.chatgpt.com/docs/config-file/config-reference |
| Codex hooks: `PermissionRequest` returns allow or deny; `PreToolUse` can deny | https://learn.chatgpt.com/docs/hooks |
| Codex permission mode "Custom (config.toml)" | https://learn.chatgpt.com/docs/permission-modes |
| Codex command ids, including `chatgpt.newCodexPanel` | https://learn.chatgpt.com/docs/ide/commands |
| Codex per-turn fields `effort`, `serviceTier`; `thread/settings/update` documents no effort field | https://learn.chatgpt.com/docs/app-server |
| Cursor hooks `preToolUse`, `beforeShellExecution`, `beforeMCPExecution` (Cursor is now named Grok Build) | https://docs.grok.com/build/agents-window/hooks |
| Antigravity hooks `PreToolUse` with `force_ask` and `auto_approve` | https://antigravity.google/docs/hooks |
| Antigravity `agy usage --json` | https://antigravity.google/docs/cli/commands/usage/ |
| Hiding a tool bar action in VS Code | https://code.visualstudio.com/docs/configure/custom-layout |

## Unverified

- Whether a Claude Code turn that is already running changes effort mid-turn.
- Whether Codex reads `config.toml` again in an open chat once "Custom (config.toml)" is selected.
- Whether Codex hooks run in IDE sessions, and whether Antigravity hooks run in the VS Code extension.
- Whether `agy usage --json` reports the same quota as the Antigravity panel.
- The Antigravity tab command was read from the installed bundle and never executed.

## Owner Decisions

- 2026-12-17: the live relay stays on by default. The live functions are the product's distinguishing feature.
- 2026-12-15: the adoption plan keeps v4.16.5; no queued plan is renumbered.

## Planning Decisions

Two levers in the table above are documented and still not used, after the planning review of 2026-12-17:

- **Hook that answers a permission request with allow:** rejected. The Nexus mode file's seal does not prove who wrote it, and the approval guard runs on Claude Code only.
- **`agy usage --json`:** excluded. An agent can replace that program file, and the monitor would then run it outside the agent's sandbox.
