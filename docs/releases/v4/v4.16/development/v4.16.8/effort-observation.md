# Effort Observation

Summary: what the relay's status record holds per session after an effort change, observed with `extensions/nexus-hub-settings/scripts/hub-probe.js` against stand-in vendor processes in a scratch hub (v4.16.8 sub-task 2.5). Read it to see which value comes from a vendor read-back and which is only requested or acknowledged.

## Method

`test/liveRelayEndToEnd.test.ts` ("effort per session, observed with the hub probe") starts the compiled relay (`out/liveEffortProxy.js`) between a client and a stand-in Claude Code process (stream-json control requests) and a stand-in Codex app-server, in a scratch hub under the OS temp folder. The shared effort is set to `high`, then to `low`. The stand-ins answer like the real protocols: Claude Code answers `get_settings` with `applied.effort` (the value the real build reports after `apply_flag_settings`), Codex answers `thread/settings/update` and then sends `thread/settings/updated` with the effort. No model request exists. `hub-probe` reads the scratch relay status record and prints it; `NEXUS_OBSERVATION_FILE` keeps the output.

## Result (run 2026-12-18)

Claude Code, one session:

- Status entry: `{"requested":"high","acknowledged":true,"effective":"high","manual":false,"stale":false}`.
- Probe line: `session | requested high | acknowledged true | effective high | manual false | stale false`.
- Source of "effective": the `get_settings` answer after the apply (`applied.effort`).

Codex, one thread:

- Status entry: `{"requested":"high","acknowledged":true,"effective":"high","manual":false,"stale":false}`.
- Probe line: `thread-1 | requested high | acknowledged true | effective high | manual false | stale false`.
- Source of "effective": the `effort` in the `thread/settings/updated` notification.

Both then followed a change to `low` through the same three states. The top-level probe row prints `effective not recorded` because the per-session lines carry it.

## What the panel shows

Requested, acknowledged and in effect per chat, built from these records (`effortEffectLines`), with one fixed line: "An acknowledgment is not the value in effect. The vendor's own effort label is shown by the vendor; Nexus cannot change it." The panel never states the state of the vendor's own label: no file or probe can read it. Whether that label moves in a real open chat is human check 3 of the final phase; if it lags, the owner decides the gap's owner.
