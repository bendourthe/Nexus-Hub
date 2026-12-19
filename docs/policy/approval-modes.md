# Approval Modes

Summary: the three approval modes (`manual`, `auto`, `full-auto`), the machine-readable table that defines them, the fixed limits no mode changes, who may set a mode, and what the seal and the guard do and do not prevent.
Read this when: you change how `/implement` asks for decisions, edit `docs/policy/approval-modes.json`, set a mode, or need the exact residual risk of `full-auto`.
Covers: modes in plain words, the table, fixed limits, who may set the mode, guard and seal limits, fallback rules, relation to the permission-mode contract.

## Modes

One setting, `approvals`, decides how often an `/implement` run asks for a decision. It also derives the host `posture` control, so there is one switch.

- `manual`: the run asks for every decision. Example: resuming a paused run, adding a plan to a minor, and starting the run each ask. This is the default for existing installs and for any missing, unreadable, or invalid mode file.
- `auto`: the run asks once at the start and afterwards only for a fixed list of cases. Example: rebinding a live, unpaused run to a new session proceeds, and an added-plan amendment still asks.
- `full-auto`: the run never asks. It stops with a plain message where a fixed limit or an unplanned high-risk action is reached. Example: a minor `record create` stops with `STOPPED: action (create)`, the reason, and the command that continues. The re-push bound is not counted by the checker yet (known gap DF-102).

An ask is shown as a short summary in chat and a choice box, and is answered with one approving word (such as `Approve`, `Yes` or `Go ahead`) typed as the next message right after the round is shown; the completion contract's "Manual decisions" lists the exact words and the shown-round rule. A code line is printed only with `record render --code-line`.

## Table

`docs/policy/approval-modes.json` is the single owner of the behavior. It has one row per approval action (`approval_page.ACTIONS`) and one per blocker category (`check_plan_completion.BLOCKER_CATEGORIES`). Each mode cell is `ask`, `proceed`, or `stop`. A row with a `condition` proceeds only while the condition holds and otherwise takes the `otherwise` value for that mode.

The checker's own copy of the table is generated into `scripts/approval_binding.py` by `scripts/build_approval_modes.py --apply`; `--check` fails when the copy drifts. The installed checker cannot read `docs/policy/`, which is why a generated copy exists.

The effective result of a decision is the strictest of: the action row, the blocker-category row, the mode copied into the signed run record, and the current mode (`stop` over `ask` over `proceed`). A mode weakened after a run started therefore waits for the next run.

Eleven rows are for actions the plan did not name (`permit-member-paths`, `correct-read`, `withdraw-implementation`, `defer-t027-unmeasured`, `reconcile-member-checkpoint`, `supplement-v415-authority`, `amend-plan`, `resolve-legacy-blocker`, `add-plan-class`, `name-gaps`, `rebind`) and carry an author note in the JSON. Path-bearing rows follow the path rule of `permit-outputs`, releases follow `correct-ci-read`, and anything that adds scope or re-binds a signed run asks in `auto` and stops in `full-auto`. The one exception is `add-plan-class`, which follows `add-class`: it can append only the three fixed closing classes, so it proceeds in `auto` and `full-auto`. `name-gaps` asks in `auto` and stops in `full-auto`, because each security or high-severity gap it names is authority the owner grants item by item.

## Fixed limits

No mode raises a limit, and no mode changes the repository, remote, branch, tag, or version.

- Re-push bound: at most 3 re-pushes after a red required check.
- Deletion rule: only inside the `cleanup_merged.py` rule under a recorded approval; any other deletion stops in every mode.
- Repository identity: unchanged.
- Spend caps: shown and not measured. The checker has no record of money spent, so a cap is displayed and not enforced. Real spend measurement is a known gap.

## Who sets the mode

A person sets the mode through `nexus-hub settings set approvals <mode>` (terminal) or the Nexus Hub settings panel. A weaker value (`auto` or `full-auto`) needs the settings engine's human-presence check and refuses when `NEXUS_RUNNER_LAUNCH=1`. A stricter value needs nobody. Brand-new installs start in `auto`; existing installs stay `manual` until a person picks a mode once.

## Open chats

Since v4.16.8 the Nexus Hub settings extension's relay also applies the mode to Claude Code and Codex chats that are already open, and overlays it on the approval fields the Codex client sends with its own requests, so new Codex chats follow it too. A stricter value applies at once; a looser one, or any change from a mode the relay cannot read, applies only after a grant signed in the extension host after a person's click in a window that names the exact values. A chat the relay does not control is shown as "not controlled by Nexus" and keeps its mode. Two limits: an already-open Codex chat is changed only when the Codex client enabled the experimental API (otherwise it follows on its next request through the overlay), and no live Codex turn was observed. Decision and residual risks: [`2026-12-18-live-relay-for-fast-and-approvals.md`](../decisions/proposed/policy/2026-12-18-live-relay-for-fast-and-approvals.md); design: `docs/releases/v4/v4.16/development/v4.16.8/channel-design.md`.

## Guard and seal

What each protects, and what it does not:

- The seal is an HMAC over the mode file with the run secret. It detects hand edits and corruption. It does not prove who wrote the file: an agent runs as the user and can read the run secret.
- The guard (`catalog/hooks/approval-mode-guard.sh` and `.ps1`) blocks an agent tool call that changes the mode or writes the mode file, the counter file, the run secret, or the settings panel token. It does not step aside in a full-access session. It covers hosts in `guarded_hosts` only, and only tool calls that pass through the hook.
- Since v4.16.7 the same guard also blocks an agent tool call that turns Fast mode on, because Fast raises cost: it blocks `nexus-hub settings` with `set`, `reset` or `remove-override` for `fast`, and a direct write the guard can recognize to `session-defaults.json` or `~/.nexus-hub/preferences.json`, the two files that hold the Nexus Fast value (a command that builds the file name in pieces or runs a script that writes it is outside what text matching can see, the same class as DF-19). The block message tells a person how to turn Fast on themselves. The scope limits above apply: the guard runs on Claude Code only, and an agent that edits a vendor settings file directly (`~/.claude/settings.json`, `~/.codex/config.toml`) can still turn the vendor's own Fast setting on; the panel then shows that value as set outside Nexus Hub.
- Since v4.16.8 the guard also blocks an agent tool call that changes what decides whether the live relay believes a grant: the window's public key and the grants folder (`live-effort/control`), the relay config and launcher folders (`live-effort/claude-*`, `live-effort/codex-*`), the installed relay runtime (`live-effort/runtime-*`), the `live-effort` directory itself, the relay's approval-target file, the installed copy of the engine catalog (`~/.nexus-hub/scripts/lib/settings_control/catalog.json`), the installed relay script (`out/liveEffortProxy.js` and `out/grants.js` in the Nexus Hub extension folder), and the editor settings `claudeCode.claudeProcessWrapper` and `chatgpt.cliExecutable`. It matches command text (shell verbs, redirects, and the write calls of node, python and .NET) and the path of a write tool after it collapses dot segments and, where `realpath` exists, resolves links; a write tool aimed at an editor `settings.json` is blocked when its old or new text names either launch key. The guard runs on Claude Code only. A command that builds a path in pieces, a script that writes it, an agent running inside Codex (no guard runs there), and a process outside a guarded tool call are outside what it can see; the design and the accepted residual risks are in [`channel-design.md`](../releases/v4/v4.16/development/v4.16.8/channel-design.md).
- A process running as the user outside a guarded tool call can forge run state. This is the residual risk recorded as known gap DF-19 and is not closed by this feature.
- On a host not in `guarded_hosts`, or where the guard is disabled, `full-auto` is refused and the run behaves as `auto` (reason `no-guard`).

## Fallback

A missing file means `manual` (reason `absent`). A malformed file, a missing or invalid seal, an unknown value, a newer schema, a lower write counter than recorded, or an unavailable run secret each mean `manual` with a fixed reason. A fault never raises the mode.

## Related

- `docs/policy/permission-mode-contract.md`: the guard is an explicit exception to the rule that guards step aside in `bypassPermissions`, because it protects the switch that decides friction.
- Decision record: `docs/decisions/implemented/policy/2026-11-11-approval-modes-one-switch.md`.
- Completion contract: `catalog/skills/workflow/implement-phase/references/completion-contract.md`.
