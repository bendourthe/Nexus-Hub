# Decision: One approval switch with three modes

Status: implemented - v4.15.10 (local; the fresh-session proof and publication are pending). One setting, `approvals` (`manual`, `auto`, `full-auto`), decides how often an `/implement` run asks and derives the host `posture` control. Table: `docs/policy/approval-modes.json`. Prose: `docs/policy/approval-modes.md`.

## Problem

`/implement` asked for approval too often and in the hardest form: a pasted one-time code line. On 2026-11-11 the maintainer was asked for two pasted lines in twenty minutes and a plain "Continue" was refused. Nothing let a user choose how much to be asked, and the host's full-access mode was the only lever, which the checker treated as a separate gate.

## Decision

- The unflagged `record render` prints the short-reply question; the code line needs `--code-line`.
- One setting, `approvals`, with three values. The table of per-action behavior lives in one JSON file and the checker's copy is generated from it.
- One authority function applies the table. The strictest of the action row, the category row, the mode copied into the run record, and the current mode wins.
- A missing or invalid mode file means `manual`. A hook guard blocks agent-issued mode changes; where no guard exists `full-auto` runs as `auto`.
- Limits stay fixed in every mode. Spend caps are shown and not measured.
- Amendment to `2026-10-13-hooks-defer-to-the-hosts-full-access-mode.md`: the new guard hook does not step aside under `bypassPermissions`. It protects the switch that decides friction, so deferring to the mode it guards would be circular.

## Alternatives considered

**Map the Auto approval mode to Claude Code's native `auto` permission mode (D12).** Declined by the maintainer on 2026-11-29, then reversed the same day: see `2026-11-29-approval-modes-map-to-host-modes.md`, which supersedes this paragraph. Commands stay visible and predictable under `acceptEdits`, and a classifier model would decide in place of the user. Evidence, fetched 2026-11-29: https://code.claude.com/docs/en/permission-modes lists the `defaultMode` values `default`, `acceptEdits`, `plan`, `auto`, `dontAsk` and `bypassPermissions` (`manual` is an alias for `default`) and says: "Auto mode lets Claude execute without routine permission prompts. A separate classifier model reviews actions before they run and blocks the ones it judges risky." Admins can disable it with `permissions.disableAutoMode = "disable"` in managed settings; it needs a supported model and, on native Windows, Claude Code v2.1.233 or newer; from v2.1.283 it is the built-in starting mode in the terminal and VS Code. https://code.claude.com/docs/en/settings says: "permissions.defaultMode values auto and bypassPermissions don't take effect from project or local settings; set them in user or managed settings instead." It is honored in `~/.claude/settings.json`. In VS Code, `claudeCode.initialPermissionMode` accepts `default`, `manual`, `acceptEdits`, `plan` and `bypassPermissions` and "doesn't accept auto"; its precedence is `initialPermissionMode`, then the last mode picked in the indicator, then `defaultMode` from managed settings or `~/.claude/settings.json`, then the built-in default, and bypass also needs the "Allow dangerously skip permissions" extension toggle. The catalog row `claude.posture` records this evidence in its notes and keeps `acceptEdits` for Auto.

**Two separate switches (run approvals and host posture).** Rejected. Two switches can disagree and the user has to learn both; `approvals` derives `posture` inside one lock and one presence check.

**Agent judgment for "not sure" cases.** Rejected. The point of a fixed list is that a test can assert the exact `auto` ask set; an agent deciding its own prompts is the behavior the guard exists to stop.

**A mode file inside the repository.** Rejected. A repository file travels with a clone and a pull request, so a contributor could ship a weaker mode to another user. The mode is a per-user setting.

**An environment variable.** Rejected in `2026-10-13-hooks-defer-to-the-hosts-full-access-mode.md` because it stays set after the user returns to a prompting mode. A sealed setting written together with host posture differs: it is one stored value with a seal, a counter, and a guard, and `show` reports a mismatch with the host.

**A missing file meaning `auto`.** Rejected. Deleting the file would then weaken the mode. Missing means `manual`; only a brand-new install writes a sealed `auto`.

**Storing prompt text to recognize `/implement`.** Rejected. The capture log keeps digests only, and storing prompts adds a privacy surface for no gain.

**Removing limits under `full-auto`.** Rejected. A mode that asks less must not raise a spend cap, the re-push bound, or the deletion rule.

**A seal key in the operating-system credential store.** Deferred to known gaps. It would move the key out of reach of a same-user file read, but needs a per-OS store and a recovery path. The run secret is the existing key.

## Consequences

- The seal detects hand edits and corruption; it does not prove origin against a process that can read the run secret. The guard covers `guarded_hosts` and guarded tool calls only. A same-user process outside both can forge run state (DF-19 residual).
- Per-project override, spend measurement, a seal key outside same-user reach, and a clickable approve button are known gaps.
