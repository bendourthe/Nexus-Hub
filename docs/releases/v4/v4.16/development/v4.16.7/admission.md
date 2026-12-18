# Admission - v4.16.7 Control Hub Fast Mode, Gemini Monitor and Approval Rows

Summary: the state v4.16.7 starts from (integration SHA, installed vendor builds, owner decisions, known-gap text) and the vendor levers re-verified on 2026-12-18. Read it before judging whether a Fast, Gemini monitor or approval-row decision still holds.

## Start State

- Integration branch: `develop` at `89570c4099def3c7b50767b9c0ce788eb0bbe0c9` (merge of PR 924, the back-merge of v4.16.6 into develop).
- Merge commit of v4.16.6 on the integration branch: `d25ffe418` (PR 923, release/v4.16.6), carried into develop by `64c909dce`.
- Worktree and branch: `feat/v4167-fast-gemini`, created from `origin/develop`.
- Queue: `python scripts/enumerate_plan_queue.py --root . --json` exited 0. No queue verdict changed that this plan depends on: v4.16.6 is merged, v4.16.5 is not started and shares no write path.

## Installed Builds On This Host

| Product | Version |
|---|---|
| Claude Code (CLI) | 2.1.332 |
| Claude Code (VS Code extension) | `anthropic.claude-code` 2.1.351 and 2.1.352 |
| Codex (CLI) | 0.136.0 |
| Codex (VS Code extension) | `openai.chatgpt` 26.1212.42035 and 26.1215.22330 |
| Antigravity extension | `google.google-antigravity` 1.14.0 |
| Antigravity IDE | not probed (no write or install into any real editor is done by this plan) |

## Owner Decisions In Force

- 2026-12-17: Nexus approval mode was "Fully automated"; each open decision took its recommended answer (see the planning review).
- 2026-12-18: the owner started v4.16.7 and asked for no further approval prompts.
- Covered consequential actions: both installers (Phase 2), the approval-mode guard pair (Phase 1), the new Fast catalog control behind the presence check, both extension version bumps.
- Not covered, not implemented in this run: sub-task 1.5 (wider relay contract for Fast in open sessions) and sub-task 3.3 (lever that writes Claude Code permission rules). Each needs its own recorded approval and a security review first.
- No spend approval is recorded for a Fast proof run, so no paid request is sent (sub-task 1.2, option A).

## Known Gaps As Read

- DF-110: the v4.15.8 reader assumed `service_tier` of `fast` or `priority`; Phase 1 verifies it against the vendor page below.
- DF-134 and DF-135: approval control not yet a catalog row, stricter-host notice not built; unchanged here.
- DF-140: the Codex IDE access picker ignores config.toml; Phase 3 states the one step the user keeps.
- DF-142, DF-143: no documented file key for Cursor IDE run modes or Antigravity IDE presets; unchanged.
- DF-145: Fast in open conversations stays on the adapter; unchanged because sub-task 1.5 is not implemented.
- DF-162: Cursor documentation redirects to a third-party host; unchanged.

## Vendor Lever Re-verification

A lever counts as verified only from an official vendor page fetched on 2026-12-18.

| Lever | URL | Fetched | Still documented |
|---|---|---|---|
| Claude Code `fastMode` (Boolean, any settings file) | https://code.claude.com/docs/en/settings-reference and https://code.claude.com/docs/en/fast-mode | 2026-12-18 | Yes. Limits: needs a supported model; on Fable 5.2 the setting alone has no effect until `/fast` is typed on that model; draws on usage credits; managed `fastMode: false` and `fastModePerSessionOptIn: true` block or reset it; ignored on Google Cloud providers |
| Claude Code settings reload in a running session | https://code.claude.com/docs/en/settings | 2026-12-18 | Yes for `permissions`, `hooks` and credential helpers; `fastMode` is not listed as reloaded, so Fast is a next-session setting here |
| Codex `service_tier` in config.toml | https://learn.chatgpt.com/docs/config-file/config-reference | 2026-12-18 | Yes: "Use `fast` or another tier advertised by the active model; `fast` maps to the request value `priority`." The page names `fast`, not a `priority` file value |
| Codex permission mode "Custom (config.toml)" | https://learn.chatgpt.com/docs/permission-modes | 2026-12-18 | Yes: listed beside Ask for approval, Approve for me and Full access, described as "Uses permissions defined in config.toml". The page does not say whether the other presets ignore config.toml values |
| Codex IDE settings panel | https://learn.chatgpt.com/docs/developer-settings?surface=ide | 2026-12-18 | No Fast, service-tier or permission-picker setting on the page |
| Codex app-server `turn/start` `serviceTier` | https://learn.chatgpt.com/docs/app-server | 2026-12-18 | Not confirmed: the first 100000 characters of the page do not show the field. Only matters for sub-task 1.5, which is not implemented |
| Antigravity VS Code extension | https://antigravity.google/docs/ide/extensions/vscode/ | 2026-12-18 | Extension id `Google.google-antigravity` and the local `agy` backend are documented. The page documents no exports or usage API; the monitor's read of the extension exports (`endpointFromHostApi`) is existing code verified by its tests and a live observation, not by a vendor page. The monitor shows an unavailable state when it cannot verify its source |

## Blockers

- None for Phase 1 sub-tasks 1.3 and 1.4: both Fast levers are documented.
- Phase 2: the extension exports are not vendor documented. The plan already requires an unavailable state when the source cannot be verified, so this is a limit, recorded here, not a blocker.
