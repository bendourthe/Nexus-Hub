# Approval Modes Phase 1

**Version**: v4.15.10
**Phase**: 1, Short-Reply Default
**Base**: `8bc65c62d72afdba2c9f00bf52eda710724c1e0e` (v4.15.8 branch tip; v4.15.4 content is already in this base)
**Worktree**: `~/.worktrees/nexus-hub-a564dd4d/v4.15.10`

## Subtasks

| Task | Outcome |
|---|---|
| T001 | `render_mode` in `scripts/check_plan_completion.py`: an unflagged `record render` prints the short-reply question and enables short replies for one explicit bound session; `--question` is an accepted no-op. |
| T002 | The minor path shares `render_mode` and `approval_page.emit`, so `--minor` renders follow the same default. |
| T003 | `--code-line` is the only way to print the legacy paste line(s); it conflicts with `--json`, `--page` and `--question` (exit 2). `--session auto` or no session prints the question without short replies, drops `compatibility_paste`, and names the flag to pass on stderr. |
| T004 | `tests/e2e/implement_full/stub_agent.py` passes its session id and answers `Approve`; the minor flow keeps one case on `--code-line`; every child the stub starts uses `CREATE_NO_WINDOW`. |
| T005 | Runbook add-class, supplement-scope and permit-manifest steps now render with the bound session, offer Approve and Decline through the host question tool, and consume the short reply. |
| T006 | `approval-page.md` describes the three render modes. |
| T007 | `.agents/workflows/implement.md` and `.agents/skills/implement/SKILL.md` carry the pause wording. The mirrored `.agents/skills/implement-phase/references/` runbook and approval-page copies are older than the catalog (their text does not contain the lines edited here), so there was nothing to edit in them; no mirror generator exists. |
| T008 | `catalog/commands/implement.md`: the pause instruction no longer shows a code-bearing line. |

Existing tests that parse the first output line as a paste line now pass `--code-line` (51 call sites in 13 validator files, added mechanically; call sites that pass `--question`, `--page`, `--json` or `--host-transcript` were left alone). New unit tests in `tests/validators/test_approval_page.py` cover `render_mode` for every flag combination and the unbound question.

## Plan delta

Disposition: no delta to plan prose. The base already holds the v4.15.4 checker; `ACTIONS` has 20 entries (the plan text says twelve), recorded for Phase 2.

## CI impact

None: no new command, dependency, or test path. New cases sit in `tests/validators/test_approval_page.py`; the e2e stub change adds no process launch.
