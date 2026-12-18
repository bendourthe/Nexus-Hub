# v4.16.6 Relay Observations

Summary: which protocol messages the relay sees in each direction, taken from the recorded transcripts under `extensions/nexus-hub-settings/test/fixtures/transcripts/`, and what each observation permits (sub-task 3.1). Read it before adding a new source of the value in effect.

## What The Relay Sees

| Provider | Direction | Message seen in the recorded transcript | Used for |
|---|---|---|---|
| Claude Code | native to client | `system` / `init` with `session_id` | the session key of the status entry |
| Claude Code | native to client | `result` (turn result) | triggers one read-only `get_settings` check |
| Claude Code | client to native | `control_request` with `set_permission_mode`, `initialize` | not used |
| Claude Code | client to native | `control_request` `apply_flag_settings` with `settings.effortLevel` | a pick made inside the session (host request) |
| Codex | client to native | `turn/start` with `params.threadId` and `params.effort` | the documented source of the effort in effect |
| Codex | native to client | `thread/settings/updated` with `threadSettings.effort` | undocumented source, accepted only when the field is present |
| Codex | native to client | `thread/started`, `turn/completed`, `thread/closed` | thread lifecycle; a closed thread removes its entry |

## Not Visible In The Recordings

- The recorded Claude Code transcript contains no host `apply_flag_settings` request. The relay sits on the stream between the extension and the native process, so a host request of that shape is visible to it by construction, but this plan did not observe the real extension sending one when the user picks an effort in the session. The periodic read (after each turn result, and at most once every sixty seconds while idle) is therefore the fallback that records a pick regardless of how it was made, and the code path for the host request is covered by a synthetic fixture only.
- No recorded transcript carries a `thread/settings/updated` notification with an effort field from a real session; the Codex fixtures show the same notification in `test/wrapperUpdate.test.ts` from a stand-in process. The field is read only when present.

## Decisions Taken From This

- A read-only check uses a new internal pending kind. The existing read path compares the answer with the requested value and reports "did not match the saved preference", which would report a user's own pick as a fault. The new kind records `applied.effort` as effective and raises no error. The wire request type does not change (`get_settings`).
- The relay sends nothing of its own when no shared effort is set, so the byte-identical pass-through guarantee for that case stays.
- A check never overlaps an apply: both use the existing busy flag, and an apply that arrives during a check is deferred until it ends.
- Status records keep the older top-level fields and add `entries` (a map keyed by a short id of letters, digits and hyphens, at most 64 entries, `truncated` when more existed), `startedAt`, and per entry `requested`, `acknowledged`, `effective`, `manual`, `stale` and `at`.
