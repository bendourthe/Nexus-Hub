# v4.16.7 Phase 3: Approval rows on documented levers

Recorded 2026-12-18 in worktree `2026-12-18-v4167-fast-gemini` on develop `89570c409`.

## Done

- T010: `docs/decisions/proposed/policy/2026-12-17-approval-rows-without-allow-hooks.md` rejects an allow hook and a picker patch and holds the Claude Code tightening lever (option B). An independent read-only security review ran; its seven findings are applied or dispositioned in `development/v4.16.7/phase-3-evidence.md`.
- T011: `hostNoteFor` is removed; `approvalRows` builds one row per installed host (what was written, when it applies, the remaining step, and a dated observation only when one is recorded). The Codex row names "Custom (config.toml)". The catalog reason of `codex-vscode.access_picker` now states what the vendor page documents.
- T013: evidence in `development/v4.16.7/phase-3-evidence.md`; the vendor matrix gained Fast Mode Keys, Approvals and Usage Monitoring sections and its summary line names them.
- The review also hardened the Fast rules of the approval-mode guard in both scripts (quoted `fast`, a bare `preferences.json` after a `cd`).

## Not done

- T012 (Claude Code tightening lever): not built. It writes the Claude Code permission rules key and needs its own recorded approval and an independent review of that lever. `development/v4.16.7/tightening.md` records the hold and the gap proposed to the coordinator.

## CI impact

Changed extension and engine tests only; no new test file and no pipeline file changed.
