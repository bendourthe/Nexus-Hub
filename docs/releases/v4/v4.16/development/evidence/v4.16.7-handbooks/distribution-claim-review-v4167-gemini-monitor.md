# Distribution Handbook Claim Review for the v4.16.7 Gemini Monitor Install

Reviewed 2026-12-18 on the v4.16.7 worktree branch cut from develop at `89570c409`. Both installers change in the Gemini monitor install step only.

- Shell installer: one new function (`editor_extension_state`), one new block under the GOOGLE header that installs the Gemini Usage Monitor into VS Code when `code --list-extensions` lists `google.google-antigravity`, and a new banner sentence. The Antigravity IDE target, the vendor header order and every other extension call are unchanged.
- Windows installer: the matching function (`Get-EditorExtensionState`), the matching block and the same banner sentence. The UTF-8 byte-order mark is kept and the file parses under Windows PowerShell 5.1.
- The distribution handbook describes the installer routes, the catalog and the ownership composition. It does not name any extension install target, so no handbook claim changed. The line numbers in the installers moved after line 2587 (shell) and line 2691 (Windows); the guide `data-src` citations that pointed past those lines were remapped by matching line text, and no cited text changed.
- The rendered handbook output digest stays the basis for the existing build and browser checks; only the two installer input digests moved.
