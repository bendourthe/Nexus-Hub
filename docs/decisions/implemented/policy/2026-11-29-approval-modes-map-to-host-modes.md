# Decision: Each approval mode sets the host tool's own mode, with a fallback

Status: implemented - v4.15.10 (local; the live check after a reinstall is pending). Supersedes the D12 paragraph of `2026-11-11-approval-modes-one-switch.md`.

## Problem

After a reinstall the maintainer chose Manual and saw no change in a new Claude Code conversation in VS Code or in Codex. The approval mode only derived a posture that the engine wrote for Claude Code's CLI file and two Codex keys, so the host tools' own pickers kept their old mode.

## Decision

- Nexus Manual, Auto and Fully automated map to each tool's documented mode: Claude Code (`default`, `auto`, `bypassPermissions`), Codex (Ask for approval, Approve for me, Full access), Cursor CLI (`allowlist`, `auto-review`, `unrestricted`) and Antigravity CLI (Request Review, Auto, Always Proceed). The native Claude `auto` mode is now used for Auto, which reverses D12.
- Claude Code in VS Code and Cursor gets `claudeCode.initialPermissionMode`; for Auto the key is removed because the key does not accept `auto`.
- A mode the files rule out is replaced by the next one in the catalog chain, and each set and `show` reports the chosen mode, the preferred one and the reason.
- A write the vendor documents but Nexus-Hub has not observed is admitted with `admission_basis: "vendor-documented"`. The live check stays a maintainer step.
- `claudeCode.allowDangerouslySkipPermissions` stays a user choice and is never written.
- Tools with no documented file key (Cursor IDE, Antigravity IDE, Codex IDE) are listed as known gaps and re-checked at each release.
- Maintainer decisions 2026-11-30: v4.15.10 ships with new-conversation support only. Open-conversation switching for Claude Code and Codex moves to v4.15.14 (DF-112), which also makes Codex new chats follow the mode through the `setAgentMode` bridge (DF-109) and switches Claude Code Plan-mode conversations too, disclosed in the confirmation window.

## Alternatives considered

**Keep Auto on `acceptEdits` (the earlier D12 decision).** Rejected by the maintainer on 2026-11-29: Auto should select Claude Code's own `auto` mode and fall back to Edit automatically.

**Keep requiring a Proof Record before any new write.** Rejected for this change: the vendor documents each lever, an agent cannot run a VS Code window, and waiting left the maintainer's Manual choice with no effect. The status is stated as documented, not observed.

**Write the bypass toggle so Fully automated always works.** Rejected. The toggle is the user's own safety choice, so Fully automated falls back to Auto and says why.

**Probe the host's real mode after each write.** Rejected: Claude Code and Codex expose no read-only query of the mode a new session will start in, and starting a session spends model requests.

## Consequences

- A fallback is computed from files only. Plan, server-side and MDM limits cannot be read, so the panel says Auto "may fall back to Manual" inside Claude Code.
- Applying a mode again after a managed file or the toggle changes recomputes the fallback.
