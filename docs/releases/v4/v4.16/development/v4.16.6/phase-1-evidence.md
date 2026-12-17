# v4.16.6 Phase 1 Evidence

Summary: commands and observed output for Phase 1 (feature state model and probes), recorded 2026-12-17 in worktree `2026-12-17-v4166-control-hub`.

## Verification Expectation

Run against a scratch home (`mktemp -d`), `node extensions/nexus-hub-settings/scripts/hub-probe.js --home <scratch>` printed one row per host and editor, the text "not found" for every absent product, and exit code 0:

```text
Vendor extensions
  VS Code | anthropic.claude-code | not found
  VS Code | openai.chatgpt | not found
  VS Code | google.google-antigravity | not found
  Cursor | ... | not found   (three rows)
  Antigravity IDE | ... | not found   (three rows)
Launch settings
  VS Code | claudeCode.claudeProcessWrapper | not set
  ...
Relay status records (not found)
Latest value in effect from vendor session records (internal vendor format, may change)
  not found
exit=0
```

`--json` on the same scratch home exits 0 and prints the same rows as one object.

Against the real home (read-only) the probe reported Claude Code 2.1.351 and Codex 26.1212.42035 in VS Code, both `qualified: false`; `chatgpt.newCodexPanel` and `chatgpt.openSidebar` declared by the Codex manifest; Antigravity extension 1.14.0 without a declared `antigravity.moveBetweenEditorAndSidebar` (the command is registered at run time, so a manifest does not list it); both launch settings routed to the relay in VS Code; and relay status records without the new fields printed as "not recorded".

## Commands

| Command | Result |
|---|---|
| `npm run compile` (extension) | passes |
| `npx vitest run` (extension) | 49 files, 1134 passed, 4 skipped |
| `npx vitest run test/featureState.test.ts test/featureProbe.test.ts test/hubProbe.test.ts` | 13, 9 and 7 passed |
| `npm run package` | `nexus-hub-settings-0.8.22.vsix` (51 files, 566.51 KB); the version bump lands with the last phase |
| `npm run verify:package` | passed (49 files; 49 required), `hosts.json` required, `scripts/hub-probe.js` not packaged |

## Deviations

- Sub-task 1.3 says to keep `editorCapabilities()` working by deriving its two booleans from the feature states. The function and its test are unchanged in this phase, and the feature states are attached to the view model only. Sub-task 3.3 removes the module and moves every caller to the feature states, so the derivation would be written and deleted within the plan.
- `UiEffortSummary` gained an optional `builds` map (one qualified-list status per running vendor build). The feature states need to know which builds are listed, and the summary did not carry it. Six assertions in `test/vendorUi.test.ts` moved from `toEqual` to `toMatchObject` for that reason.

## CI IMPACT

- New test files `test/featureState.test.ts`, `test/featureProbe.test.ts` and `test/hubProbe.test.ts` run through the extension's own `npm run test:coverage`, which `scripts/ci/profiles.py` already runs as the explicit-only `nexus-hub-settings` group (it collects `test/**/*.test.ts`). No listing change is needed.
- New packaged file `hosts.json`; `scripts/hub-probe.js` stays out of the package through the existing `scripts/**` rule.
- No pipeline file changed; no remote CI.
