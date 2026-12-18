# v4.16.6 Phase 4 Evidence

Summary: commands and observed output for Phase 4 (independent recipes), recorded 2026-12-17 in worktree `2026-12-17-v4166-control-hub`.

## Verification Expectation

Generator, local candidate mode, on the real installed Codex 26.1212.42035 (win32-x64), whose chat code the generator does not recognize:

```text
python scripts/vendor_qualify.py --vendor codex --bundle <installed Codex folder> --dry-run
Codex 26.1212.42035 (marketplace, win32-x64): candidate ready for `codex-tab-menu`. 1 of 1 checks passed on a patched copy.
  Recipe `codex-ui-exact` is not in the candidate: anchor `codex.webview.asset`: not found.
```

Before this change the same build produced "not qualified" and no menu recipe. The recorded fixture (a Codex build with a valid manifest and an unrecognized chat code) is `test_an_unrecognized_chat_code_still_proposes_the_menu_recipe_and_names_the_failed_anchor`: candidate recipes `["codex-tab-menu"]`, empty profile, files `{"package.json": <hash of the whole manifest>}`, failure `codex-ui-exact` at `codex.webview.vscode-bridge`.

Install side (`extensions/nexus-hub-settings/test/vendorUiInstall.test.ts`, "an entry that lists only the menu recipe and the manifest hash"): the menu edit installs, one receipt exists (`package.json`, recipe `codex-tab-menu`), `out/extension.js` is byte-identical, a second install changes nothing, and a manifest whose hash differs from the listed one is refused with "does not match the listed build" and no receipt. No gap was found, so `src/vendorUiInstall.ts` and `listedMatch` are unchanged.

## Commands

| Command | Result |
|---|---|
| `python -m pytest tests/validators/test_vendor_qualify.py tests/validators/test_vendor_qualify_rspack.py -q` | 183 passed |
| `npx vitest run test/vendorUiInstall.test.ts test/vendorQualification.test.ts` | 39 passed |
| `python scripts/validate_decision_records.py` | 163 records OK |
| `python scripts/check_docs_conventions.py` | OK |

## Notes

- The generator changed in the places the plan names: `derive` (per recipe), `parse_candidate`, `_recipe_files`, `apply_candidate`, `list_entry`/`render_recipe` (the manifest hash is never written into the adapter recipe files), `verify` (only the exact files go to the patch check), `qualify` and `describe` (named failures), and `failed_summary` (one line per recipe when none passed). The existing four Codex entries do not carry a manifest hash; `files_agree` lets a new candidate for one of those versions agree with them.
- No rule of the qualified list changed: an unknown hash is still refused, nothing is downloaded, and no entry was added to `qualified-builds.json`.

## CI IMPACT

Changed test fixtures only (`codex_files(menu=...)`, new tests in the two generator test files and `vendorUiInstall.test.ts`). `tests/validators` is collected as a directory and the extension tests run through the existing coverage command. The daily canary workflow consumes the candidate shape: a menu-only candidate now parses and applies; no workflow file changed and no remote workflow was run.
