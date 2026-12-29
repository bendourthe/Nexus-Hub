# Distribution Handbook Claim Review for the v4.17.0 Installer Change

Reviewed 2026-12-28 on the v4.17.0 worker branch. Both installers gained one routine, `install_git_pre_push_hook` / `Install-GitPrePushHook`, called right after the existing commit-msg routine, and the banner above it now reads "Git commit-msg and pre-push hooks". No other installer line changed.

- The handbook makes no claim about git hooks, the git template directory or the pre-push event, so no handbook statement becomes stale.
- The one related claim, that Nexus-Hub preserves a file authored by the user, still holds: the new routine leaves a `pre-push` hook the user wrote unchanged.
- A later Phase 5 fix makes the Windows routine ask git where `~/.git-templates` is, so the hook lands where git reads it. The handbook makes no claim about that path.
- The Windows installer keeps its UTF-8 byte-order mark and parses under Windows PowerShell 5.1; `bash -n` passes on the shell installer.
- The rendered handbook output is unchanged (`build_presentation.py --check` verifies digest `244be8bb60f452da3ff8d1d705bc53afa33e0c9e224aae38a5463727f855ee65`), so the existing build and browser checks still apply.
- The guide's 47 installer `data-src` citations were moved to the new line numbers and point at byte-identical lines.
- 2026-12-29, coordinator: the pull request's Linux run showed that `Install-GitPrePushHook` under PowerShell 7 on Linux or macOS wrote the hook without the executable bit, so git ignored it. Four lines after the write now run `chmod +x` on Unix. The handbook makes no claim about file modes; the guide citations after that point were moved by four lines and re-verified.
