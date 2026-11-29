# Codex Feasibility

**Version**: v4.15.8
**Task**: T011
**Installed build (read only)**: `openai.chatgpt` 26.1120.50957
**Reviewed recipe**: 26.1021.22027 (two files: `out/extension.js`, `webview/assets/use-model-settings-aafcff4b111c.js`)
**Correction attempts used**: 0 of 2. One read-only probe ran (below); no patched recipe was tried and nothing was written to the vendor extension.

## Supported commands and APIs traced first

| Need | Supported route found | Adapter needed |
|---|---|---|
| Open a chosen conversation in its own editor | `vscode.openWith` on `openai-codex://route/local/<id>` with view type `chatgpt.conversationEditor`; the vendor's own new-panel code uses the same call with another route. Different ids give different URIs, so VS Code keeps separate tabs and reuses a tab for a repeated id. | No |
| Open Codex in a tab by default | `vscode.openWith` on `openai-codex://route/extension/panel/new` (existing `openCodexPanel`, gated by `codexTabs`). | No |
| List conversations | None. The installed manifest has no history command; the sidebar owns its own list. The local `session_index.jsonl` is the only enumeration available. | No |
| Refresh the focused Codex editor | None. The installed manifest lists no refresh or reload command. | Yes (`nexusRefreshTab`) |

## Read-only probe on the installed bytes

The compiled recipes were applied in memory to the installed `out/extension.js`:

| Check | Result |
|---|---|
| Installed `out/extension.js` SHA-256 | `953a7a049727b87df78b932af62acceaa03419f26b8af6ab793ce62ad5d4e31a` (3,425,457 bytes) |
| Recipe original SHA-256 | `a9cc6736cd2c2d22f6cf43fc5763d5f8a873e4f741f522b44a600b1926f4e627` (does not match) |
| Pinned composer recipe | Refused: "The native extension was changed; its current file was preserved." |
| `nexusRefreshPanels` recovery recipe | Refused: "The native recovery adapter does not match this vendor build." |
| Portable recovery registration (version independent) | Already present from an earlier Nexus install |
| `nexusRefreshTab` or `nexusRefreshPanels` marker | Absent |
| `webview/assets/use-model-settings-*.js` | Not present in this build |

## Result

- Opening conversations and default tab opening need no adapter. They work through supported editor commands.
- Targeted Refresh cannot be delivered on build 26.1120.50957 with the reviewed recipe. The adapter correctly refuses an unmatched build, and the extension now says so and changes nothing, rather than restarting Codex and refreshing every panel.
- Refresh preserving the conversation id: the recipe records each panel's id through its session tracker, so an adapter-patched panel returns to `/local/<id>`. Preserving an unsent draft is not provided by the recipe, which rebuilds the webview (the README already tells users to send or copy a draft first). That is unproven and likely unmet.

## Decisions for the maintainer

| Option | Effect | Recommendation |
|---|---|---|
| A. Open a new scoped decision to qualify build 26.1120.50957 | Needs a new recipe, original hashes for the new build, and a fresh two-attempt budget; the work is vendor-bundle reverse engineering | Only if targeted Refresh with draft preservation is required for release |
| B. Keep Refresh available on adapter-qualified builds only (current behavior) | Honest no-op with a message elsewhere; History and tabs fully work | Recommended for this release; record Refresh and draft preservation as a named gap |
| C. Restore the old fallback (restart Codex and refresh every panel) | Violates "never refresh a different editor" and can interrupt running requests | Not recommended |

## Account boundary for History

Index rows contain only `id`, `thread_name` and `updated_at` (key names checked; no titles read or recorded). No account field exists, so the index cannot prove which account a row belongs to. The implemented boundary is the supported local Codex profile (`CODEX_HOME` or `~/.codex`, absolute only, link-refusing read), which is the same store the vendor's own history reads. Decision D1: confirm that profile scope is the accepted boundary, or require the History command to be hidden until the vendor exposes an account-scoped list.

## Maintainer decisions (2026-11-27)

Captured by the coordinator through the question box and applied on 2026-11-28:

1. **D1 History scope**: History shows every conversation in the local Codex profile and says so. Applied: the command title is "Codex History (this computer)", the picker title is "Codex History: conversations on this computer" and its placeholder says "local conversation".
2. **D2 Refresh**: Refresh works only on qualified Codex builds. No qualification work for 26.1120.50957. Applied: on an unqualified build it shows "Refresh is not available yet for this Codex version, so no editor was changed. It works only on tested Codex versions."
3. **D3 Unsent text**: Refresh keeps the conversation id; an unsent draft may be cleared. No new adapter. Applied: the Refresh command title, which is the button tooltip, reads "Refresh Codex Tab (keeps the conversation; unsent text may be cleared)".

Tests: `package.test.ts` (titles), `codexHistory.test.ts` (picker title and placeholder), `extension.test.ts` (unavailable message).
