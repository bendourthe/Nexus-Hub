# Phase 2 Evidence - Gemini Monitor in VS Code

Summary: observed results for the Phase 2 verification expectation of v4.16.7 (both installers plan a Gemini monitor install into VS Code only beside the Google Antigravity extension, and the monitor's discovery returns an endpoint from the extension's exports). Read it before changing the Gemini install step or the monitor's discovery.

## Verification Expectation

Run on 2026-12-18 with stub editor commands in temporary folders (no real editor, profile or home was touched, and nothing was installed).

Installer step, driven through each installer's exact helper and call text (`tests/installer/test_optional_extension_build.py`, five scenarios, bash and PowerShell each):

| Scenario | VS Code lists the extension | Antigravity IDE | Gemini monitor installed into |
|---|---|---|---|
| all hosts, without VS Code, failed Cursor | no | yes | Antigravity IDE only |
| `gemini_in_vscode` | yes | yes | Antigravity IDE, then VS Code |
| `gemini_vscode_only` | yes | no | VS Code only |

Cursor never receives it in any scenario. The editor listing helpers, run with stub editor commands that print a list, print another list, or exit 7:

- `editor_extension_state` (bash, run by hand in Git Bash): `with=0`, `without=1`, `broken=2`.
- `Get-EditorExtensionState` (PowerShell 5.1, test): `present`, `absent`, `unknown`.

An unreadable list prints "Skipping the Gemini Usage Monitor install in VS Code: its extensions could not be listed." and the Antigravity IDE install proceeds as before.

Monitor discovery (`extensions/gemini-usage-monitor/test/languageServer.test.ts`): a VS Code host with valid exports that answer `GetUserStatus` returns the endpoint; absent or malformed exports return `not-antigravity`; an endpoint that does not answer returns `server-unreachable` and process discovery never runs; requests leave from the loopback address; two overlapping refreshes share one request.

## Findings

- `remove_legacy_vscode_extensions` and `Remove-LegacyVSCodeExtensions` only list retired ids (`devai-hub.claude-usage-monitor`, `nexus-hub.github-usage-monitor`, and Copilot in Cursor). Neither names the Gemini monitor, so neither was changed and neither removes the monitor from VS Code. A structure test holds that.
- `configs/installer-parity.json` needed one entry for the new helper pair (the parity gate fails without it).
- `tests/installer/test_optional_extension_build.py` extracts the shipped Gemini call line; it now also extracts the new host-selection block, so the existing routing test keeps running the shipped text.

## Checks

| Command | Result |
|---|---|
| `python scripts/check_installer_parity.py` | PASS |
| `bash -n scripts/installer.sh`; `shellcheck scripts/installer.sh` | syntax ok; 4 findings, the same 4 as before the change |
| PowerShell 5.1 parse of `scripts/installer.ps1` | 0 errors; file still starts with the UTF-8 byte-order mark (`ef bb bf`) |
| `python -m pytest catalog/hooks/tests/test_installer_smoke.py -q` | 44 passed |
| `python -m pytest tests/installer/test_optional_extension_build.py -q` | 14 passed |
| monitor `npx vitest run` | 13 files, 133 passed, 1 skipped |
| monitor `npx tsc -p ./ --noEmit` and `npm run compile` | clean |
| monitor `npx vsce package --no-dependencies` | `extensions/gemini-usage-monitor/gemini-usage-monitor-0.2.0.vsix` (46 files, 275.53 KB), not installed anywhere |
| `python scripts/check_release_preconditions.py --pre-version` | handbooks `overview` and `distribution` verified after the evidence refresh |

## Limits

- The Antigravity extension's exports are not documented by the vendor; the monitor shows an unavailable state when it cannot verify them. The live comparison with the Antigravity panel is a Phase 4 human check.
- The monitor activates `google.google-antigravity` when it is installed but not active, waiting at most eight seconds.
