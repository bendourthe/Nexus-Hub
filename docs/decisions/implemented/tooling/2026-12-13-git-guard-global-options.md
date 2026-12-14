# Decision: The git guard reads past git's global options

Status: implemented - in v4.15.29, changes the destructive and indirection rules and the approve-once decision in `catalog/hooks/git-guardrails.{sh,ps1}`; the approve-once helper and the global "Git safety" switch are unchanged

## Problem

On 2026-12-13, during the owner's manual test of v4.15.28, `git -C "<worktree>" clean -fdX` ran without being blocked (QG-26). Every destructive rule required the subcommand to follow `git` directly (`git\s+clean\s+...`), so any global option placed between them (`-C <path>`, `-c <key>=<value>`, `--git-dir`, `--no-pager` and others) skipped the guard. Both siblings already defined a full global-option prefix for the bypass-flag reader, but the destructive rules never used it. The plan review found three more problems:

- Several forms with the destructive flag later in the command passed: `git clean -d -f`, `git clean --force`, `git reset -q --hard`, `git branch --delete --force`, `git push origin +main`, `rm -fr .git`.
- The guard used up a grant on the first rule that matched, so with a prefix added, one `Approve` for `git -c core.fsmonitor=x reset --hard` would also have run the indirection.
- The PowerShell regex engine backtracks, so a long command with many quoted options could keep a match running until the hook timed out.

## Decision

- **One shared prefix.** `GIT_PRE` / `$gitPre` (built from `GIT_GOPT` and `GIT_VAL`) is defined once near the top of each sibling. The destructive rules, the two indirection rules (`core.hooksPath`, `core.fsmonitor`) and the bypass-flag reader all use it. A bare option value may not start with a quote, so it never overlaps a quoted value.
- **A per-segment net for destructive rules.** Each destructive rule matches `(prefix | net)`. The net (`GIT_ANY`) is `git`, then any text up to a `;`, `&`, `|` or line end, then the subcommand. The prefix handles a quoted value that holds a separator (`git -C "a;b" clean -f`). The net handles an option the prefix does not name (`git --attr-source=x clean -f`). An optional quote around the subcommand is accepted, so `git "clean" -f` is caught.
- **Accepted false blocks.** The net also matches quoted text that names a destructive command, such as `git log --grep "reset --hard"` or a `-m` message that contains one. Such a command is blocked, and one `Approve` clears it.
- **Flag-position forms.** `clean` with `-f` anywhere among its flags or `--force`; `reset` with `--hard` after other flags; `branch` with `-D` after other flags or `--delete --force` in either order; `push` with a `+<ref>` refspec; `rm` with `r` and `f` in either order before `.git`.
- **Approve-once only when every match is approvable.** Each sibling now runs every check first: the pattern list, the persistent `git config` check, the protected-branch check and the bypass-flag check. It then decides. If no check matched, the command runs. If any non-approvable check matched, the command is blocked with that check's message, and no grant is checked or used up. Only a command whose every match is approvable can use a grant.
- **Fail-closed PowerShell matching.** Every match in the PowerShell sibling runs through `Test-NexusMatch` with a 2-second timeout. A match that times out counts as a hit, and its message says that the command could not be checked in time. A timed-out indirection rule stays non-approvable. `grep -E` does not backtrack, so the bash sibling needs no timeout.

## Alternatives considered

- **A new, separate option list for the destructive rules.** Rejected: the bypass-flag reader's prefix already lists the documented global options, and two lists would drift apart.
- **Strip global options before matching.** Rejected: stripping needs the same quote-aware reading as matching, adds a second transformation that the two shells would have to keep identical, and still misses an option it does not know.
- **A full command parser now.** Deferred: v4.22.21 owns the add-only reading rules and its allow corpus. A parser here would conflict with that plan.
- **The prefix alone, with no net.** Rejected by the owner ("Prefix plus wide net"): an unlisted or newly added git option would silently skip the guard again.
- **The net for the indirection rules too.** Rejected: those rules are never approvable, so a false block on quoted text, such as a commit message that names the setting, could not be cleared and would trap the owner.

## Consequences

- `command git ...` and `env git ...` are caught by the net. A git name held in a variable, a git alias, a shell alias or function, or a script that runs git still skips the guard; this is recorded as known gap DF-179 for v4.22.21.
- v4.22.21 must keep this plan's T005 cases in its case table and keep the accepted false block in its allow-corpus exceptions. v4.17.0, which also edits git-guardrails, must rebase onto this change.
