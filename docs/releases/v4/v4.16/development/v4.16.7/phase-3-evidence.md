# Phase 3 Evidence - Approval Rows on Documented Levers

Summary: observed results for the Phase 3 verification expectation of v4.16.7 (one approval row per installed host, the corrected Codex reason, the Fast and approval guard hardening after the security lens review) and the disposition of every security finding. Read it before changing `approvalRows`, the approval-mode guard rules for Fast, or the Codex picker reason.

## Verification Expectation

Run on 2026-12-18 on this host, no paid request, nothing installed outside scratch folders.

Isolated profile (`extensions/nexus-hub-settings/scripts/live-check.js`, scratch user-data and extensions folders, scratch home, fake tool versions): the packaged `nexus-hub-settings-0.9.0.vsix` installed, the trusted and the untrusted host both ran the panel model with status `ready`, and the model carried the new `fast` object with one row per installed vendor (Claude Code and Codex, "Next session", Fast off, no difference). The assertions in `live-check.js` passed (install, version, trust, view opened). That harness home holds no copy of the approval mode script, so its `settings show` has no `approvals` object and the model's `approvals.rows` is absent there. The rows were therefore read from the real engine output as follows.

Rows from the real `settings show --json` of a scratch home (Claude Code and Codex installed, Antigravity CLI absent), passed through the shipped `approvalRows` and `resolveFeatureStates` of the compiled extension, with the approval value set to each of the three modes:

| Mode | Rows | Claude Code wrote | Codex wrote | Codex step | Antigravity |
|---|---|---|---|---|---|
| manual | claude, codex, antigravity | "Manual through claudeCode.initialPermissionMode ... and permissions.defaultMode ..." | "Ask for approval through approval_policy and sandbox_mode" | select "Custom (config.toml)" once; Nexus Hub cannot select it | "Nothing: ... not installed"; "Set the mode in the host" |
| auto | same | "Auto through ..." | "Approve for me through ..." | same | same |
| full-auto | same | "Bypass permissions through ..." | "Full access through ..." | same | same |

Every `observed` value was null: no host has a dated observation in the proof matrix, so no row reads "observed".

`settings explain posture --json` now reports for `codex-vscode.access_picker` (not settable): "Select it yourself in Codex: its permissions control lists Ask for approval, Approve for me, Full access and Custom (config.toml), which the vendor describes as using the permissions defined in config.toml. Nexus-Hub writes approval_policy and sandbox_mode to config.toml but cannot select Custom (config.toml) for you, and the vendor does not say whether the other modes ignore those keys." Source: https://learn.chatgpt.com/docs/permission-modes, fetched 2026-12-18.

## Security Lens Findings

An independent read-only review of the decision record and the Fast rules in `approval-mode-guard.sh` ran on 2026-12-18 (no scanner was run, so the review claims no scanner coverage). Disposition of each finding:

| # | Finding | Severity | Disposition |
|---|---|---|---|
| 1 | Acceptance criterion "no hook returns allow" is false: `compress-output.sh` returns `permissionDecision: "allow"` for every Bash command once `NEXUS_CONTEXT_COMPRESS=1`, and the two description formatters return allow when the user's own allow patterns match | High, real | Applied: the criterion now reads "no hook added by this plan, and none that derives its answer from the Nexus mode file or the approval mode, answers allow"; the existing hooks are listed in the record; the compress-output answer is proposed to the coordinator as a known gap |
| 2 | "Stale, not weaker" is wrong when the person tightens the mode | Medium, real | Applied: the record says so, and the Claude Code row tells the person to restart open conversations after choosing a stricter mode |
| 3 | Missing reasons for holding option A: the guard does not protect `~/.claude/settings.json`; an `ask` rule beats the user's own `allow` rules | Low, real | Applied: both reasons are in the record |
| 4 | `settings set 'fast' on` (quotes) passed the command check | Medium, real | Fixed in both scripts: quotes are dropped before matching; tests added for single and double quotes (both scripts) |
| 5 | `cd ~/.nexus-hub && ... > preferences.json` and a write through `$NEXUS_HUB_HOME/preferences.json` passed the file check | Medium, real | Fixed in both scripts: a bare `preferences.json` counts when the same command names the hub folder or `NEXUS_HUB_HOME`; tests added |
| 6 | Building the file name in pieces, scripts, and the vendor's own `fastMode` key are not caught | Low, out of scope (same class as DF-19) | Recorded: `docs/policy/approval-modes.md` now says "a direct write the guard can recognize" and states the limit |
| 7 | False blocks: `set fast off` and `reset fast` are blocked; a command naming `session-defaults.json` with any write-like word is blocked; the Write tool is blocked for fixtures under any `.nexus-hub` folder | Low, real | Accepted: the plan says to block set, reset and remove-override for `fast`; the file rules follow the existing approval-file rules. A person typing the command in a terminal is not affected |

A second independent review that names the Claude Code tightening lever is still owed before it is built (sub-task 3.3 is not built).

## Checks

| Command | Result |
|---|---|
| `python -m pytest catalog/hooks/tests/test_approval_mode_guard.py -q -k "blocked or look_alike or fast or write"` (python fallback) | 230 passed |
| `python -m pytest tests/settings_control tests/validators/test_settings_control_catalog.py -q` | 550 passed, 4 skipped |
| extension `npx vitest run` | 50 files, 1221 passed, 4 skipped |
| extension `npx tsc -p ./ --noEmit`, `npm run verify:package` | clean; 49 files, 49 required |
| `python -m pytest tests/validators/test_promise_registry.py -q` | 25 passed |
| `python scripts/check_docs_conventions.py` | OK |
