# Nexus-Hub Settings

Summary: how to set the default effort, model, approval posture, commit attribution, and git-guardrails mode once for Claude Code, Codex, and GitHub Copilot, with the `nexus-hub settings` command or the "Nexus-Hub Settings" panel in VS Code, and how to see and undo anything that stops a default from taking effect.
Read this when: you want every new agent session to start at the same effort or approval posture, a default you chose is not taking effect, you need to undo a change, or you want to know what the panel can never change.
Covers: the five native controls, approval modes, the shared effort mapping, guardrail switches, compact status labels and hover, the stepped effort control, override states and synchronization, `remove-override`, human presence, `reset`, uninstall and runtime delivery.

Nexus-Hub Settings is the one place where you choose the defaults a new agent session starts with. Each tool keeps its defaults in a different file with a different key and a different set of values, and several other layers (an environment variable, a project file, an organization policy, a mode the tool remembers) can quietly beat the file. The command line writes the files and reports every layer that overrides your choice. The VS Code panel is a thin front end over the same command, so the two always agree.

Native approval controls remain defaults for new sessions. Settings 0.4.0 also connects Windows Claude Code and Codex extension processes so shared effort changes apply to their next request in existing sessions. Reload the editor once to connect the bridge; a response already executing retains its current effort. Guardrail switches apply on the next hook invocation, including in full-access mode. The panel has one effort control and five switches in the logo's cyan palette, with stacked effort labels at narrow widths. Claude Max maps to `max`; Ultra enables Ultracode with `xhigh`. Connected Codex sessions use the model's advertised effort capabilities, including native Max and Ultra where supported; older CLI defaults use compatible `xhigh`. Copilot, native Cursor and native Antigravity effort remain unsupported and appear in the footer. Shared persistence and guardrail keys are documented in the [preference reference](../docs/reference/settings-preferences.md).

A control exists only where its effect was observed changing a fresh session before it shipped. Everything else is shown as "Not settable" with its reason, never as a switch that silently does nothing. The admission rule and the vendor sources are in the [settings control contract](../docs/policy/settings-control-contract.md).

The Settings 0.4.0 native tests did not prove immediate picker refresh in every editor. Interactive verification found that Claude can keep a stale effort label after native effort changes, and Codex drafts can retain a cached label. Connected Codex conversations update their picker on real settings notifications. Settings 0.4.1 distinguishes an unbridged process that needs an editor reload from a native effort acknowledgment; it does not claim to refresh every vendor picker. See the [editor follow-up evidence](../docs/releases/v4/v4.15/development/settings-041-editor-followup.md).

## Release Capability Usage Gate

- **Activation:** install or upgrade Nexus-Hub. The installers build Settings once and install the same package into each detected VS Code, Cursor and Antigravity editor. Open "Nexus-Hub Settings" in the activity bar. A saved shared effort is reconciled on startup and supported settings changes in trusted workspaces; the CLI also accepts explicit `nexus-hub settings set ...` changes.
- **Validation:** run `nexus-hub settings show` (add `--json` for machine-readable output). Each control and tool prints exactly one state. After a `set`, a fresh session in the tool shows the value, and `nexus-hub settings explain <control>` names the file, key, and proof for each write.
- **Rollback:** run `nexus-hub settings reset <control>`. To remove the panel itself, run `code --uninstall-extension nexus-hub.nexus-hub-settings`.
- **Authority:** the live bridge changes effort in connected native sessions, including when the shared preference is set with `nexus-hub settings set effort high --json`. It does not change a running response, native permissions, organization policy or unsupported controls. A change that lowers a safety barrier needs a person at a terminal or a confirmed panel dialog, and it is refused inside an agent session. No model request is needed to apply effort. Configuration writes retain ownership-aware restoration.
- **Docs:** this guide is the canonical operating reference.

## Controls

The five controls, and what each one means for each tool today. Run `nexus-hub settings explain <control>` for the exact file, key, value map, source, proof, and overrides of every write. This table states the meaning, not the keys, so it cannot drift from the catalog.

| Control | Values | Claude Code | Codex | GitHub Copilot CLI | VS Code Copilot Chat |
|---|---|---|---|---|---|
| Default effort | `low`, `medium`, `high`, `xhigh`, `max`, `ultra` | Authoritative environment effort plus valid persistent fallbacks | Compatible model-aware reasoning effort | Not settable: no Proof Record yet | Not settable: public API omits supported per-model values and setter |
| Default model | A model name, chosen per tool | The `model` default | The `model` default | Not settable: no Proof Record yet | Not settable: only an organization policy sets it |
| Approval posture | `ask`, `accept-edits`, `auto`, `full-auto` | The default permission mode | Approval policy, sandbox and reviewer | Not settable: no Proof Record yet | Not settable: no Proof Record yet |
| Commit attribution off | `off` | Not settable: the vendor documents the key and the default commit trailer was observed, but the empty case was not, so there is no Proof Record yet | Not settable: the vendor documents no key | Not settable: no Proof Record yet | Not settable: no user-level key |
| Git-guardrails mode | `on`, `off` | Nexus-Hub's own switch, read by the hooks on every command | Same switch | Same switch | Same switch |

Reading the table:

- **Effort** takes one value that is applied to every tool that can take it, with an optional override per tool. Model is chosen per tool because each tool has its own model family.
- **Posture** `full-auto` means no approval prompts for ordinary actions. It is not "no limits": see [Cannot remove](#cannot-remove).
- **Git-guardrails** is the `block_git_bypass_flags` switch in `~/.nexus-hub/guardrails.json`. Hooks on the platforms that run Nexus-Hub hooks enforce it. The environment variable `NEXUS_GUARD_GIT_BYPASS` (`1` forces it on, `0` forces it off) overrides the file, and the panel shows that as an override.
- A "Not settable: no Proof Record yet" cell moves to a control only after the effect is observed in a fresh session of the real tool and the catalog validator passes. The reason is always shown by `show` and `explain`.

### What a new session starts with

If you choose High effort and Full auto through the CLI, the intended result per tool is below. This is CLI reference material; the compact panel does not expose this scenario table or a native approval-mode selector.

| Tool | Intended result | Today |
|---|---|---|
| Claude Code CLI | High effort, `bypassPermissions` | Settable |
| Claude Code in VS Code and Cursor | New conversations start in the mode of `claudeCode.initialPermissionMode` (`default`, `acceptEdits` or `bypassPermissions`), which outranks `permissions.defaultMode`. `bypassPermissions` also needs you to turn on "Allow dangerously skip permissions" yourself; Nexus-Hub never sets that toggle. A mode you picked in the indicator can carry over | Settable on the vendor documentation (decided 2026-11-29); a live check in a VS Code window stays a maintainer step (`docs/releases/v4/v4.15/development/v4.15.10-vscode-posture-observation.md`) |
| Codex | High reasoning effort, approval `never`, sandbox `danger-full-access` | Settable |
| VS Code Copilot Chat | No tool-approval prompts | Not settable yet: needs a manual observation in a VS Code window |
| Copilot CLI | High effort, with `--yolo` accepted | Not settable yet: Copilot CLI was not available to observe |

## Approval Modes

One setting, `approvals`, decides how often an `/implement` run asks you for a decision. It has three values and it also derives the `posture` control for the host tools Nexus-Hub can set, so there is a single switch.

- **Manual:** the run asks for every decision. Example: starting the run, resuming a paused run, and adding a plan to a minor each ask. This is the value for every existing install, and for a missing, unreadable or invalid mode file.
- **Auto:** the run asks once at the start and afterwards only for a fixed list of cases. Example: rebinding a live, unpaused run to a new session proceeds, and adding a plan to a minor still asks.
- **Full-auto:** the run never asks. It stops with three plain lines where a fixed limit or an unplanned high-risk action is reached. Example: a minor `record create` stops with `STOPPED: action (create)`, the reason, and the command that continues.

A brand-new install starts in Auto. An existing install stays in Manual until a person picks a mode once.

### What each mode changes

Each Nexus mode becomes the host tool's own mode for NEW sessions, where the vendor documents a setting. The column shows the vendor's label and the key Nexus-Hub writes. A fallback is chosen from your files each time you apply a mode, and the panel and `settings set approvals` report it per tool.

| Where | Manual | Auto | Full-auto |
|---|---|---|---|
| `/implement` run | Asks for every decision | Asks once at the start, then for a fixed list | Never asks; stops with a plain message |
| Claude Code CLI (`permissions.defaultMode` in `~/.claude/settings.json`) | Manual (`default`) | Auto (`auto`); falls back to Edit automatically (`acceptEdits`) | Bypass permissions (`bypassPermissions`); falls back to Auto, then Edit automatically |
| Claude Code in VS Code and Cursor (`claudeCode.initialPermissionMode` in the editor user settings) | `default` (observed 2026-11-30: a new conversation started in Manual) | Key removed (observed 2026-11-30: a new conversation started in Auto), so VS Code uses the mode you last picked in the conversation indicator, then `permissions.defaultMode` (`auto`); falls back to `acceptEdits` | `bypassPermissions` only when you have turned on "Allow dangerously skip permissions" (Nexus-Hub never sets that toggle); otherwise as Auto |
| Codex CLI (`approval_policy`, `sandbox_mode`, `approvals_reviewer` in `~/.codex/config.toml`) | Ask for approval: `on-request`, `workspace-write`, reviewer `user` | Approve for me: `on-request`, `workspace-write`, reviewer `auto_review`; falls back to Ask for approval | Full access: `never`, `danger-full-access`, reviewer `user`; falls back to Approve for me |
| Codex in VS Code | Not settable: you pick the mode yourself in Codex for now. Observed 2026-11-30: new chats stayed on Full access although `config.toml` was written, so the picker ignores it. A bridge is planned for v4.16 (DF-109) | Same | Same |
| Cursor CLI (`approvalMode` in `~/.cursor/cli-config.json`) | Allowlist (`allowlist`) | Auto-review (`auto-review`) | Run Everything (`unrestricted`); backup Auto-review |
| Cursor IDE run modes | Not settable: no documented file key | Same | Same |
| Antigravity CLI (`agentMode`, `toolPermission` in `~/.gemini/antigravity-cli/settings.json`) | Request Review: `agentMode` `""`, `toolPermission` `request-review` | Auto: `agentMode` `auto`, `toolPermission` `request-review` | Always Proceed: `agentMode` `""`, `toolPermission` `always-proceed` |
| Antigravity IDE presets | Not settable: no documented file key | Same | Same |
| Copilot CLI | Not settable: no Proof Record yet | Not settable: no Proof Record yet | Not settable: no Proof Record yet |
| VS Code Copilot Chat | Not settable: no Proof Record yet | Not settable: no Proof Record yet | Not settable: no Proof Record yet |

How a fallback is chosen:

- **Claude Code:** Bypass permissions is skipped when `permissions.disableBypassPermissionsMode` is `"disable"` in any managed source (the managed settings file and its `managed-settings.d` folder, the Windows registry policy) or settings file, when Claude Code runs as root on macOS or Linux, or, in VS Code and Cursor, when the toggle is off. Auto is skipped when `disableAutoMode` or `permissions.disableAutoMode` is `"disable"` in those files, or when the configured `model` is Sonnet 4.5, Opus 4.5, Haiku 4.5 or a `claude-3` model. A plan or server-side limit cannot be read, so Auto may still fall back to Manual inside Claude Code.
- **Codex:** `requirements.toml` (`%ProgramData%\OpenAI\Codex\requirements.toml` on Windows, `/etc/codex/requirements.toml` elsewhere) can list `allowed_approval_policies`, `allowed_sandbox_modes` and `allowed_approvals_reviewers`. A value missing from a list that is present is unavailable. macOS MDM is not readable.
- **Cursor CLI and Antigravity CLI:** Nexus-Hub edits the file only when it already exists, keeps every other key (the allow list in `permissions.allow` is never touched), and cannot see administrator restrictions. Antigravity's Auto is unavailable on business and enterprise accounts and needs a terminal sandbox; the vendor then falls back to its default mode.
- Choosing a mode applies the file keys and the editor key in the one action. The Apply to host tools button appears only when a host key differs afterward, for example after a hand edit, and the panel lists each differing key under it. In Cursor and Antigravity the panel adds one line at the top of the Approval mode section saying the editor has no vendor setting, so only the CLI changes.
- The mode of a session that is already running does not change. Claude Code in VS Code also keeps the mode you picked in the indicator when the key is removed.

`nexus-hub settings set approvals <mode>` prints each key it would write before it writes anything (add `--dry-run` to see only that list). A tool shown as not settable keeps its own prompts in every mode. A session that is already running keeps its host permission mode; the new value applies to the next session.

### Turn it on

- **Terminal:** run `nexus-hub settings set approvals auto` or `nexus-hub settings set approvals full-auto`. A value that asks less than the current one needs a person at a terminal, and it is refused inside an agent session and when `NEXUS_RUNNER_LAUNCH=1`.
- **Panel:** open "Nexus-Hub Settings" in the activity bar and use the "Approval mode" section (extension 0.8.13). The panel asks you to confirm and lists every key it will write.
- **Full-auto needs the guard:** `full-auto` is honored only on a host listed in `guarded_hosts` (Claude Code today) with the `approval-mode-guard` hook registered. Anywhere else the run behaves as Auto and `settings show` says why.

### Check it

Run `nexus-hub settings show`. The last block prints one line for the mode, `approvals: Manual`, `approvals: Auto` or `approvals: Fully automated` once the host tools match, or for example `approvals: Auto (host tools not yet set)` while they do not. Add `--json` and read the `approvals` object (`value`, `reason`, `derived_posture`, `host_tools_match`). Then run `python ~/.nexus-hub/scripts/check_plan_completion.py check-minor <version>` in a repository with a minor run. Its error stream prints `notice: approval mode auto (sealed); run record mode auto`, which names the current mode, why, and the mode the run was approved in. The current mode must equal the mode shown by `settings show`. A run keeps the mode it was approved in, and the stricter of that mode and the current mode applies, so lowering the mode takes effect at once and raising it applies to the next run.

### Turn it off

Run `nexus-hub settings set approvals manual`. A stricter value needs nobody. This writes the sealed mode and restores the derived host posture. A missing or damaged mode file has the same effect: the run asks for everything.

### Stops in full-auto

Full-auto stops instead of asking in these cases. Each stop prints three lines: the action or limit, why the rule exists, and the command that continues.

| Stop | When it happens | Continue |
|---|---|---|
| `create` | A minor run, or a plan that asks for more than the catalog baseline, starts without a captured answer | `record render --action create`, then answer it, or `nexus-hub settings set approvals manual` |
| `resume` | The run was paused by you | `record render --action resume`, then answer it |
| `retire` | Another session retires the run | Retire it from the run's own session |
| `answer` | Any blocker answer, because the evidence that would let a mode close it is not checked | `record render --action answer`, then answer it |
| Path and scope actions | `supplement-scope`, `permit-outputs`, `permit-member-paths`, `permit-member-execution-paths`, `reconcile-member-checkpoint` and `amend-minor` | `record render --action <name>`, then answer it |
| Re-binding actions | `amend-plan`, `supplement-v415-authority`, `defer-t027-unmeasured`, `resolve-legacy-blocker` and `rebind` | `record render --action <name>`, then answer it |
| Blocker categories | `user-edit-guard`, `destructive-outside-approval` and `record-tampered` stop in Auto as well | Fix the cause, then answer the blocker yourself |

Spend caps are shown in the approval page and are not measured: the checker has no record of money spent. The re-push bound is in the runbook and in a recorded class bound; no counter enforces it yet (known gap DF-102).

### What it does not grant

- **Limits:** no mode raises a limit or changes the repository, remote, branch, tag, or version. Deletion stays inside the `cleanup_merged.py` rule under a recorded approval; any other deletion stops in every mode.
- **Host protections:** deny rules, organization policy, managed settings and a Codex sandbox still apply. `full-auto` removes approval prompts, not these barriers (see [Cannot remove](#cannot-remove)).
- **Agent changes to the switch:** the `approval-mode-guard` hook blocks an agent tool call that sets the mode or writes the mode, counter or secret files, including in a full-access session.
- **Residual risk:** the seal detects hand edits and corruption, and it does not prove who wrote the file. A process running as you outside a guarded tool call can forge run state (known gap DF-19).
- **Runner-launched sessions:** a session started by the runner cannot lower the mode, and it follows the mode only for a run whose start you approved.

The table, the fallback rules and the guard limits are in [Approval modes](../docs/policy/approval-modes.md).

## Commands

Run these in any terminal after installing Nexus-Hub. Every action accepts `--json`, `--dry-run`, and `--project <dir>`. `--tool <tool>` limits `set`, `reset`, and `remove-override` to one tool (`claude`, `codex`, `copilot-cli`, `vscode-copilot`, or `internal`).

```bash
nexus-hub settings show
nexus-hub settings explain posture
nexus-hub settings set effort high --dry-run
nexus-hub settings set effort high
nexus-hub settings reset effort
nexus-hub settings remove-override effort --tool claude
```

- `show` reports one state per control, tool, and surface.
- `explain <control>` prints the keys, value map, timing, sources, proof, overrides with their fixes, and the Cannot remove list. It is the reference for exact keys, and it replaces any copy of those keys in a document.
- `set <control> <value>` writes the value into each tool's user file for new sessions. `--dry-run` prints the plan and writes nothing.
- `reset <control>` undoes what `set` replaced (see [Reset](#reset)).
- `remove-override <control>` removes a known leftover override after you confirm (see [Remove override](#remove-override)).

Writes preserve comments and unrelated keys, follow a symlink to the real file, keep the file's permissions, and are atomic. A file that does not parse is never written.

## Status bar

In VS Code, the Nexus mark sits next to the usage monitors with a compact label such as `High (effort)`. Turn off `nexusHubSettings.compactStatusBar` to show `Nexus Settings: High (effort)`. It uses the stored shared effort preference. A warning marker means a conflicting or unverified default, or an unavailable guardrail. An unsupported platform is described in a compatibility note without a warning marker.

The multiline hover separates effort, guardrails and actions. Its cyan effort segments are command links that save through the panel's existing settings controller; they are inactive in an untrusted workspace or while saving. Native VS Code hovers support Markdown images and command links rather than HTML form controls. The hover also switches compact mode. Clicking the status-bar label opens Settings. The panel contains one autosaving stepped effort control and five named switches; `nexus-hub settings show` retains detailed diagnosis. To hide the entry without uninstalling the panel, right-click the status bar and clear "Nexus Settings".

## Override states

`show` gives each control and tool exactly one of these states. A note the command cannot verify (for example, that the Claude Code panel remembers the last mode you picked) appears as a separate note, never as a second state.

| State | Meaning | What to do |
|---|---|---|
| `in-effect` | Your value applies | Nothing |
| `tool-default` | Nothing is set, so the tool's documented default applies | Run `set` if you want a different default |
| `overridden-by <layer>` | A higher layer beats your value. The layer names the file, environment variable, or policy | Follow the one-line fix printed beside it |
| `not-settable` | No write is proven for this cell. The reason is printed | Nothing; the reason says what would be needed |
| `not-covered <model-id>` | A current Claude model has no effort entry | Run `set effort <value>` again to add the entry |
| `unverified-for-version <x>` | The installed tool is older than the first version the write was proven on (a newer tool keeps its state with a note) | Update the tool; the layers found are still listed |
| `tool-not-installed` | Neither the tool's command nor its configuration folder exists | Install the tool, or ignore the row |
| `cannot-detect` | A layer or file cannot be read, for example a file that does not parse, or VS Code organization policy | Fix the file the reason names; for VS Code, look for the lock icon in the Settings editor |

The usual overrides and their fixes:

- **An effort environment variable.** Applying shared effort writes Claude's authoritative settings environment value and synchronizes existing editor launch overrides. Unrelated environment variables are preserved. Native policies and explicit session overrides can still cap a model.
- **A project file.** Existing effort keys in the active trusted project are synchronized reversibly. Other project settings and untrusted Codex project files are preserved. In a multi-root workspace, native engine project synchronization currently covers the first local folder; editor launch overrides are reconciled in every local folder.
- **A leftover seed.** An older Nexus-Hub install may have written a key that now blocks your choice, for example `env.CLAUDE_CODE_EFFORT_LEVEL` or a bypass block. Use [`remove-override`](#remove-override).
- **A remembered mode.** The Claude Code VS Code panel remembers the last mode you picked. Nexus-Hub cannot read or clear it. Pick the mode in the indicator.
- **A managed or organization policy.** Managed settings, MDM, `requirements.toml`, and VS Code organization policy outrank every user value. Ask your administrator.

## Remove override

`remove-override` is for an override that Nexus-Hub probably seeded earlier but has no seed record for, so the installer will not remove it by itself. It applies only to a short list kept in the catalog: the legacy `env.CLAUDE_CODE_EFFORT_LEVEL` for Claude Code, and the `permissions.disableBypassPermissionsMode` block for Claude Code and Copilot CLI.

It removes the key only after you confirm, and it records the removal, so `reset` puts the key back exactly where it was. In the panel it appears as "Remove this override" on a row that has one. A key that is not in the catalog list is never removed. Every removal follows the [human-presence rule](#human-presence), including a removal that does not touch a safety barrier, because it deletes a setting you did not choose through Nexus-Hub.

## Human presence

Three kinds of change need a person: a change that lowers a safety barrier (the `full-auto` posture, git-guardrails off, any VS Code auto-approve write), every `remove-override`, and a `reset` that would put back a weaker value than the one Nexus-Hub wrote (for example the `bypassPermissions` you had before you chose Ask). A `reset` that returns a safe value stays open to an agent, and `--dry-run` never asks anyone.

- In a terminal, the command asks you to type `yes`, and only runs when both standard input and standard output are terminals.
- In the panel, the confirmation dialog lists every key to be written (or restored) and what will still prompt, and repeats VS Code's own warning for the auto-approve switch, which the configuration API skips.
- Both paths are refused when an agent session marker is present (for example `CLAUDECODE=1`), even after confirming. There is no flag that bypasses this.
- Codex, Copilot CLI, and VS Code document no agent session marker, so for those tools the terminal test is the barrier.

The panel confirms through a one-time file (valid 30 seconds, for one action, control, value, and tool) that holds only the digest of a secret the panel hands to the one command it starts, so a file that is planted or merely read is useless. A process running as you can still do everything the panel does, so this stops a planted file and a replay, not a deliberate forgery by a program you run. The agent marker refusal and the terminal test are the barriers against an agent session, and a hook rule that blocks the command inside an agent's tool call is planned as a second layer.

## Cannot remove

Choosing `full-auto` removes approval prompts, not every barrier. These still apply, per tool. `nexus-hub settings explain posture` prints the current list.

- **Claude Code:** deny rules and explicit ask rules (deny blocks in every mode, including `bypassPermissions`); tools that require user interaction; recognized critical-path `rm` and `rmdir` removals; connector tools your organization set to ask; cross-session messaging safeguards; managed settings, including a bypass block set by an administrator; a running session's mode.
- **Codex:** the sandbox (approval `never` keeps `workspace-write`, so commands that need the sandbox lifted are not run); `requirements.toml` and cloud-managed requirements, which can forbid `never`; a running session's approval policy.
- **Copilot CLI:** deny rules and enterprise restrictions; an MDM `disable` value for the bypass block, which always wins; non-interactive runs, which ignore the default permission mode.
- **VS Code Copilot Chat:** the organization policy that disables auto-approval; any workspace-level value that overrides your user setting.

## Reset

`reset <control>` restores what `set` replaced, for each tool it wrote to. Nexus-Hub keeps an owner-only record at `~/.nexus-hub/settings-control.json` of the first previous value and the value it wrote, per tool, file, and key.

- A key is restored only while it still equals what Nexus-Hub wrote. If you changed it since, `reset` refuses, names both values, and drops the entry so the key is treated as yours.
- A key that did not exist before is removed again, and a key you removed with `remove-override` is put back where it was.
- A reset that would put back a weaker value (for example `bypassPermissions`) asks for the same confirmation as setting it.
- Two commands at once are safe: they take turns on a lock file, and the second one waits.
- VS Code keys the panel wrote are restored in the same profile that wrote them, and only while they still hold what was written.
- After a successful reset the entry is gone, so the installers' normal seeding resumes for that key.

While an entry exists, both installers and the platform-defaults seeder skip that key, so an upgrade never replaces a value you chose. An unreadable record stops seeding for the files it could affect, so a recorded choice is never overwritten blind.

## Uninstall

1. Reset the controls you changed, so each tool file returns to its earlier state: run `nexus-hub settings reset effort`, then the same for `model`, `posture`, `attribution`, and `git_guardrails`.
2. Remove the VS Code panel: run `code --uninstall-extension nexus-hub.nexus-hub-settings`.
3. Optionally delete `~/.nexus-hub/settings-control.json`. A missing record means no recorded choices, and installer seeding resumes everywhere.

If you skip step 1, the values already written stay in the tool files as ordinary user settings. Uninstalling the panel does not change a tool file.

## Related

- [Approval modes](../docs/policy/approval-modes.md): the table, the fixed limits, the guard and the fallback rules.
- [Settings control contract](../docs/policy/settings-control-contract.md): the admission rule, the vendor sources, the write rules, and the panel contract.
- [Platform defaults levers](../docs/policy/platform-defaults-levers.md): the defaults the installer seeds, which the catalog points to where a key is shared.
- [Panel README](../extensions/nexus-hub-settings/README.md): requirements and the panel's safety properties.
