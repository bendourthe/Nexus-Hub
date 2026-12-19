# Codex Tab Icon Check

Summary: render check of the Nexus "Open Codex in a Tab" button icon in the light and dark themes (v4.16.8 sub-task 1.2).

## Result

- The command `nexusHubSettings.openCodexTab` now uses `{ "light": "media/codex-tab-light.svg", "dark": "media/codex-tab-dark.svg" }`. The two files are the Codex Usage Monitor's Codex mark. The monitor names its files by the theme they are drawn on top of, so its `codex-dark.svg` (fill `#424242`) became `codex-tab-light.svg` and its `codex-light.svg` (fill `#e8e8e8`) became `codex-tab-dark.svg`.
- Capture: `icon-check.png` (4 KB, 640 by 140 pixels, headless Edge, device scale 1), inspected after rendering. On a white background the mark is a dark gray cloud with a terminal prompt (`>_`); on a `#1e1e1e` background it is a light gray cloud with the same prompt. Both are readable at 16 pixels and at 64 pixels.
- Distinct from OpenAI's own button: OpenAI's "Open Codex Sidebar" button uses OpenAI's blossom; this mark is a cloud with a prompt, so the two buttons cannot be confused.
- The title stays "Open Codex in a Tab (Nexus Hub)". `npm run verify:package` lists both SVGs as required and passes (51 files).
