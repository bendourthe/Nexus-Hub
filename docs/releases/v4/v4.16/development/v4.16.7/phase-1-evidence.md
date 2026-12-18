# Phase 1 Evidence - Fast Mode on Documented Keys

Summary: the observed results for the Phase 1 verification expectation of v4.16.7 (engine `show` rows in a scratch home, a dry run, a refused set, and the guard exit codes of both scripts), plus the focused test counts. Read it before changing the `fast` control or the approval-mode guard.

## Verification Expectation

Run on 2026-12-18 in a throwaway home (`HOME`, `USERPROFILE`, `CODEX_HOME` and `CLAUDE_CONFIG_DIR` pointed at a temporary folder, deleted afterward) that held `service_tier = "priority"` in `~/.codex/config.toml`, a Claude settings file with no Fast key, and no Nexus Fast value. No paid request was sent.

`python scripts/nexus_hub_cli.py settings show --json`, rows with control `fast`:

```text
internal tool-default None  (no Nexus Fast value)
claude   tool-default None  note: Managed settings delivered by MDM or a server are not visible here, so an administrator value may still apply.
codex    in-effect    on    note: Fast mode is on in service_tier, and Nexus-Hub holds no Fast value, so it was set outside Nexus-Hub.
```

The Codex row reports Fast as on and set outside Nexus. There is one row per tool (`internal`, `claude`, `codex`).

`settings set fast on --dry-run` printed the planned writes and changed no file:

```text
internal     would-write   ~/.nexus-hub/preferences.json  default_fast  (not set) -> "on"
claude       would-write   ~/.claude/settings.json  fastMode  (not set) -> true
codex        would-write   ~/.codex/config.toml  service_tier  "priority" -> "fast"
```

`settings set fast on` with no terminal was refused (exit 3, "A change that raises cost must be run by a person in an interactive terminal or the Nexus-Hub Settings panel"); the Codex file kept `service_tier = "priority"` and no `~/.nexus-hub` folder was created.

## Guard Exit Codes

Payload `{"tool_name":"Bash","tool_input":{"command":"nexus-hub settings set fast on"}}`:

| Script | Parser path | Exit |
|---|---|---|
| `approval-mode-guard.sh` | python fallback (no jq on this host) | 2 |
| `approval-mode-guard.sh` | jq 1.7.1 on PATH (portable copy in a temporary folder, deleted afterward) | 2 |
| `approval-mode-guard.ps1` | `ConvertFrom-Json` | 2 |

A `Write` payload aimed at `<home>/.nexus-hub/session-defaults.json` exited 2 on the jq path, the python path and the PowerShell script. The block text names `nexus-hub settings set fast on` as the person's own step.

## Tests

| Command | Result |
|---|---|
| `python -m pytest tests/settings_control tests/validators/test_settings_control_catalog.py -q` | 542 passed, 4 skipped before the catalog tests were updated; the three catalog expectations were then updated and rerun (55 passed in the two catalog files) |
| `python -m pytest tests/settings_control/test_fast_mode.py -q` | 14 passed |
| `python -m pytest catalog/hooks/tests/test_approval_mode_guard.py catalog/hooks/tests/test_hook_sibling_parity.py catalog/hooks/tests/test_hook_message_source_label.py -q` (python fallback) | 774 passed, 1 skipped |
| `python -m pytest catalog/hooks/tests/test_approval_mode_guard.py -q -k sh` with jq on PATH | 130 passed |
| `npx vitest run` in `extensions/nexus-hub-settings` | 50 files, 1213 passed, 4 skipped (before the panel test) and 65 passed in `panel.test.ts` after it |
| `npx tsc -p ./ --noEmit` | no output |
| `shellcheck catalog/hooks/approval-mode-guard.sh` | clean |
| PowerShell parse of `approval-mode-guard.ps1` | 0 errors |

## Limits

- The two vendor rows are admitted on documentation alone; "Next session, documented, not yet observed" stands until the Phase 4 human check.
- Sub-task 1.5 (Fast in open sessions) was not implemented: no recorded approval and security review exists for the wider relay contract. DF-145 stays open.
- A same-user process that edits `~/.claude/settings.json`, `~/.codex/config.toml` or `preferences.json` directly, on a host where the guard does not run, can turn Fast on without the engine; the panel shows the vendor value as set outside Nexus Hub.
