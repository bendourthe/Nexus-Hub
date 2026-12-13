# v4.15.28 Phase 3 - Home Folder and Runtime Hygiene

**Plan**: [v4.15.28 plan](../../../plans/v4.15.28-approval-friction-and-machine-hygiene.md), tasks T012 to T018

**Date**: 2026-12-11

## Queue re-assessment

No drift in the queue. The phase's own assumptions moved in three places (see Plan delta).

## What changed

- T012 `catalog/hooks/usage-guard.py`: the usage answer inbox for the canonical install lives in the platform's per-user state folder (`%LOCALAPPDATA%\nexus-hub\usage-answers\<key>`, `~/Library/Application Support/nexus-hub/usage-answers/<key>`, `${XDG_STATE_HOME:-~/.local/state}/nexus-hub/usage-answers/<key>`). A legacy private `~/.nexus-usage-answers-<key>` is moved there once and removed. A non-default `NEXUS_HOME` keeps the earlier place beside it. `docs/guides/usage-limit-handoff.md` updated.
- T013 `catalog/hooks/_project_root.py` (new): the one not-a-project rule (the home folder, or a settings folder of it, without `.git`). `learning-capture.{sh,ps1}` and `session-summary.{sh,ps1}` ask it before writing `.nexus/`; the PowerShell siblings start Python with `CreateNoWindow`. `console-window-guard.py` keeps the same rule, held in step by a test.
- T014 to T016 `extensions/nexus-hub-settings/src/runtimeRetention.ts` (new), run at the start of the live-effort setup on activation:
    - vendor backups: a `native-ui/<vendor>-<hash>` folder is removed only when its vendor build is gone and no live receipt names a backup inside it; an empty lock folder after a day;
    - editor state: `wrapper-settings.json` entries for extensions folders that no longer exist (`pruneEditorState` in `vendorReceipts.ts`);
    - launch folders (`bridge.json` marker) that no remaining editor's launch setting uses, after a day; runtimes no kept launcher uses, keeping the newest; relay status files whose process is gone, after a day;
    - a dry run reports the same list and changes nothing.
- Extension test isolation: `test/isolatedHome.ts` (vitest `setupFiles`) gives every test file a temporary `NEXUS_HUB_HOME`; `installRoot` honors an override that is absolute on the host, so a test modeling Linux on Windows no longer falls back to the real home; `cliBridge.test.ts` clears the variable because each of its bridges passes its own home.
- T017 `scripts/nexus_worktrees.py`: `nexus-hub worktree project --rename <name>` (a dry run) and `--apply`. Refused for another repository's folder, a non-empty target, a locked worktree, a worktree a live run record names, an unreadable run record, or with `--alias`. Moves with `git worktree move`, runs `git worktree repair`, then updates `identities.json` and the folder marker; a failed move moves the earlier ones back and records nothing.
- T018: reported only; see DF-177.

## Tests

- `catalog/hooks/tests/test_usage_answer_capture.py`: 47 passed (2 new).
- `catalog/hooks/tests/test_project_root_rule.py` (new): 10 passed, both siblings of both hooks.
- Extension: `npx vitest run` 1105 passed, 4 skipped (46 files; `test/runtimeRetention.test.ts` new, 7 tests). `tsc` clean.
- `tests/validators/test_worktree_project_rename.py` (new, 7) with `test_worktree_dated_layout.py`: 19 passed.
- `tests/validators/test_ci_partition_proof.py` and `tests/ci/test_ci_engine.py`: 135 passed, 1 skipped.
- Carried from Phase 2: `test_hook_sibling_parity.py`, `test_installer_smoke.py`, `test_git_guardrails.py`: 871 passed, 9 skipped (32 minutes).

## Functional check and an unintended real-home run

The first extension run, before `test/isolatedHome.ts` existed, ran `installLiveEffort` from the `posix` live-effort tests against the real `~/.nexus-hub`. Those tests set a Windows-form temporary home that `installRoot` rejected under POSIX rules, so it fell back to the real home. The new retention therefore ran for real, not as a dry run:

- `native-ui`: 37 entries became 17 (vendor-backup folders for builds that are gone, and empty lock folders);
- `live-effort`: 204 entries became 37 (unused launch folders and runtimes older than a day);
- `live-effort/sessions`: 222 status files became 32 (dead processes);
- `wrapper-settings.json`: the three entries for removed worktrees were dropped, and the test added one for this worktree's `extensions` folder, which retention drops once the worktree is removed.

Every removal followed the rules above. Afterwards every launcher named in `wrapper-settings.json`, and both VS Code launch settings (`claudeCode.claudeProcessWrapper`, `chatgpt.cliExecutable`), point at files that exist; Cursor has no launch setting. After the isolation fix, a full extension run left the real `native-ui` and `live-effort` listings byte for byte unchanged (diff of path and modification time: 0 lines). A dry run against the real home afterwards lists nothing further to remove.

## CI impact

New test files: `catalog/hooks/tests/test_project_root_rule.py` (catch-all hook shard), `tests/validators/test_worktree_project_rename.py` (validator catch-all; partition proof passes), `extensions/nexus-hub-settings/test/runtimeRetention.test.ts` (extension job). New hook helper `catalog/hooks/_project_root.py`, copied with the hooks folder. No new command, dependency or environment variable.

## Plan delta

**Disposition**: Wrong (non-blocking).

**Evidence**:

- T012 named `~/.nexus-hub/state/usage-answers/` after verifying that `state/` is outside the adoption baseline. The adopter is a private evidence script, and the archived design shows probe writes under `state/` are suspended during adoption, which is exactly when the inbox must accept answers. The platform per-user state folder meets the goal (nothing directly in the home folder) without that unverifiable dependency.
- T013 named `session-start`; it writes nothing, so only `learning-capture` and `session-summary` changed.
- T014 said "keep the latest two per vendor and file". A newer backup can belong to a different installed build, so counting can delete a backup still needed for a restore. The rule became "the build is gone and no receipt names it", which restore itself treats as settled.
- The extension tests were not isolated from the real home; the fix is part of this phase.

**Consequence for remaining phases**: Phase 5's final gate must run the extension suite and confirm the real home is untouched again. The owner may want to know about the real-home run (reported above).
