# v4.16.14 Baseline

**Summary:** How the git guard handled the two refused approvals before this patch, and which new tests fail on that code. Key topics: timeline, host notification text, conflict check, failing cases.

**Date:** 2026-12-24
**Baseline commit:** `cb3747ecc` on `develop`

## Timeline

| Time (UTC) | Event | Result |
|---|---|---|
| 07:15:05 | The guard blocks the branch deletion | A waiting entry is stored |
| 17:14:35 | The owner replies `Approve` | Ten hours old: the entry is deleted with no message |
| 17:15:28 | The agent runs the command again | Blocked; a new entry is stored |
| 17:39:06 | The owner replies `Approve, and plan the guard fix` | 23 minutes 38 seconds old: deleted again with no message |
| 17:39:12 | The agent runs the command again | Blocked |

## Host Notification Text

Claude Code sends the end of a background task through the same hook as a typed message. The text observed in the session of 2026-12-24 (identifiers and paths shortened):

```text
<task-notification>
<task-id>...</task-id>
<tool-use-id>...</tool-use-id>
<output-file>...</output-file>
<status>completed</status>
<summary>...</summary>
</task-notification>
```

`<tool-use-id>` is not always present. The guard therefore checks only the opening tag at the start of the message.

## Conflict Check

- `replan_minor.py` on v4.16 reported no conflict and proposed no change.
- One open v4.15 or v4.16 task names a claimed file: T030 of v4.15.10. That version is already released, so there is no real conflict.

## Tests on the Unchanged Code

| Set | Result |
|---|---|
| `test_git_guard_approve_once.py` before the new cases | 36 passed |
| The same file with the new cases | 143 collected: 47 failed, 96 passed |

`observe_display` did not exist, so an empty stand-in replaced it for this run only. Without it, the cases would fail on a missing name and prove nothing.

| Failing group | Cases |
|---|---|
| Block message text | 6 |
| Both refused replies at their real ages, both guards | 4 |
| A moved branch, another repository, or an unknown repository | 6 |
| Expiry and replacement messages | 6 |
| Unreadable or future times | 10 |
| Evidence that the command was shown | 5 |
| Combined replies | 7 |
| Decline at any age, notification, grant limits | 3 |

The refusal cases passed before and after the change. They are regression checks.
