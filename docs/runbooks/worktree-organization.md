# Worktree Organization

Summary: how Nexus-Hub places, creates, lists, audits and migrates linked Git worktrees under one configured root. Read it before creating a worktree by hand, when `nexus-hub worktree` refuses a request, when a guard blocks a `git worktree` command, or before moving existing worktrees. Key topics: the dated layout and root policy, project folders and aliases, duplicate and legacy-folder refusals, commands and exit codes, what the guard covers and does not cover, and the migration contract with the MileStone procedure.

## Layout

New linked worktrees live at `<root>/<project>/<YYYY-MM-DD>-<worktree-name>`, for example `C:\Users\<you>\.worktrees\milestone\2026-11-22-merchant-offers`. Main repositories stay where they are.

- **Root:** the `NEXUS_WORKTREE_ROOT` variable, then `config/worktrees.json` (`{"root": "<absolute path>"}`) under the Nexus-Hub home, then `~/.worktrees`.
- **Project:** the main checkout's folder name in lowercase, or an explicit alias (see Project Folders). No hash appears in any folder name.
- **Date:** the day the worktree was created, in local time. It is part of the folder name and never changes afterward; `create` for an existing worktree reports its original date.
- **Name:** a short readable form of the requested name, without a date (a name that starts with `YYYY-MM-DD-` is refused because the date is added for you). A name that changes while it is sanitized (a slash, a space, capitals, a reserved Windows name, Unicode) gets a six-character hash suffix, so `feat/x` and `feat-x` stay apart.
- **Repository identifier:** a hash of Git's canonical common directory. It is kept in `identities.json` under the state directory and in a `.nexus-project.json` marker inside the project folder, so two clones with one name or one remote never share a folder, without showing the hash.

The root is refused when it is relative, a network or UNC path, inside a repository, inside a tool directory (`.claude`, `.cursor`, `.vscode`, `.idea`, `.codex`, `.gemini`, `.windsurf`, `.agents`) or the Nexus-Hub home, in a synchronized folder, a symlink or junction, or on a volume that is not mounted. A repository file never sets it, and an invalid override is an error, never a silent fallback. A root on another local volume is supported.

Shared root and children are not independent clones: a linked worktree still depends on its main repository's Git storage.

## Project Folders

One repository owns one project folder. The resolver never combines two repositories, and never writes into a folder it cannot prove belongs to the repository.

- **Same name, different repositories:** the second repository is refused with `project-name-conflict`. Record a readable alias for it: `nexus-hub worktree project --repo <checkout> --alias <name>`. The alias is saved in `identities.json`, so later `create`, `path`, `list`, `audit` and `migrate` calls use it with no flag. `create` and `path` also accept `--project-alias <name>` (`create` records it). An alias is lowercase letters, digits, `.`, `_` or `-`, at most 32 characters; anything else is refused with a suggested spelling, never rewritten silently. An alias cannot be changed once it is recorded or once a dated worktree exists in the folder.
- **Folder with legacy or foreign entries:** a project folder that already holds anything this repository does not own (another repository's checkout, a loose file, an unregistered folder) is refused with `project-folder-legacy`, and nothing in it is moved, renamed or overwritten. The alias fixes this the same way. A folder holding only this repository's own registered worktrees, such as undated ones from an older layout, is shared safely: new dated worktrees sit beside them, `project` lists them under `legacy_entries`, and they show as `in_policy: false` until the reviewed migration renames them. A folder with another repository's `.nexus-project.json` is refused with `project-name-conflict`.
- **Duplicate names:** a descriptive name already used in the project folder under another date is refused with `name-duplicate`, and an existing folder is never overwritten. Asking `create` again for the same branch and name returns the existing worktree (`exists`); a different branch is refused with `destination-registered-other-branch`. Names differing only by letter case are refused with `case-collision`.
- **Old hashed folders:** worktrees under `<root>/<project>-<hash>/` from the earlier layout are never moved by `create`. They show as `in_policy: false` with their dated destination in `canonical_destination`, and move only through the reviewed migration.

## Commands

Run these in any terminal where `nexus-hub` is on the path. Every action prints JSON with `--json`.

- `nexus-hub worktree path --repo <checkout> --name <name> --json` resolves the destination and writes nothing. `--project-alias <name>` previews an alias and `--date YYYY-MM-DD` sets the creation date (default today).
- `nexus-hub worktree create --repo <checkout> --branch <branch> --base <commit> --name <name>` creates a new branch and its worktree. It is serialized per repository and rechecks the destination under the lock. Running it again for the same branch and name reports `exists`. It accepts the same `--project-alias` and `--date`.
- `nexus-hub worktree project --repo <checkout> [--alias <name>] --json` shows the project folder, whether it is usable, and any legacy entries; with `--alias` it records the alias after the same checks.
- `nexus-hub worktree list --repo <checkout> --json` shows registered worktrees, their canonical destinations and whether each is in policy.
- `nexus-hub worktree migrate --dry-run|--approve|--ack|--apply --manifest <file> --expect-sha256 <digest>` runs the reviewed move campaign; `--ack` also takes `--item`, `--token` and `--checkpoint-note` from the notice line. See Migration below. `--approve` belongs to the user and `--ack` to each worktree's owner.
- `nexus-hub worktree audit --machine --json --output <new-report>` scans every fixed local volume, read-only, and writes a coverage report. `--root <dir>` limits it, `--deep` removes the dependency-folder exclusion hints, `--max-seconds` and `--resume` split a long scan.

Exit codes: 0 complete, 2 refused before any change, 3 partial or could not verify. A refusal prints `{"status": "refused", "code": ...}`. A partial audit is never exit 0, and it leaves a checkpoint that `--resume` continues.

## Enforcement Coverage

The `worktree-policy` guard is a PreToolUse hook for the Bash and PowerShell tools. It reads only the proposed command, never runs it, and refuses a recognized `git worktree add` or `git worktree move` whose destination is not `<root>/<project>/<YYYY-MM-DD>-<name>` (a real calendar date). It checks the shape only: it cannot see which repository owns a project folder, so `nexus-hub worktree create` stays the only way to get the ownership and duplicate checks. It also refuses a worktree mutation it cannot certify: a destination built from a variable, substitution or wildcard, or a mutation inside `bash -c`, `eval`, `iex` and similar wrappers.

- **Always on:** it does not honor `NEXUS_HOOK_PROFILE=minimal` or `NEXUS_DISABLED_HOOKS`, and it applies in every host permission mode. The only override is changing the root.
- **Covered:** Claude Code (through `settings.json`), Cursor (through the imported Claude settings), and Antigravity (through the `run_command` hook group).
- **Not covered:** a plain terminal, an IDE git panel, Codex and Copilot agent worktrees, Cursor's own agent worktrees, git aliases, scripts that call Git, and any host that does not run Nexus-Hub hooks. Use `nexus-hub worktree create` there. `audit` reports a worktree placed elsewhere.
- **Native tools:** `EnterWorktree` with `name` creates inside `.claude/worktrees/`, which this policy forbids. Create with `nexus-hub worktree create`, then enter by `path`.

This is organizational enforcement inside supported Nexus-Hub surfaces, not an operating-system boundary.

## Migration

`nexus-hub worktree migrate` moves existing worktrees to their canonical dated destinations. A worktree that is not already at `<root>/<project>/<YYYY-MM-DD>-<name>` is proposed for a move: its date is the day its folder was created (read from its `.git` pointer file) and its name is its folder name, or its branch when the folder name is not a clean name. Both are shown in the manifest, so review them. `--date <path>=YYYY-MM-DD` and `--name <path>=<name>` on the dry run set a different date or descriptive name for one worktree, and the manifest records the result. The only mutation input is one reviewed manifest file. Main repositories, removal and branch deletion are never touched here: removal stays with `scripts/cleanup_merged.py`.

### Steps

1. Run the audit and keep its report: `nexus-hub worktree audit --machine --json --output <new-report>`.
2. Propose: `nexus-hub worktree migrate --dry-run --inventory <report> --manifest <new-manifest>`. This writes the manifest, a notice file per item under the Nexus-Hub state directory, and nothing else. It prints the manifest's SHA-256. A worktree with uncommitted changes is proposed as an `exception-pending` item with the reason `uncommitted-changes`; `--include-dirty` proposes it as a move instead.
3. Review the manifest. Every item names a disposition (`move`, `retain`, `pending`, `exception-pending`, `remove-candidate`), a reason and an owner. Edit nothing: any change alters the digest and apply refuses.
4. Approve the items you accept, as the person who owns the decision, in your own terminal: `nexus-hub worktree migrate --approve --manifest <manifest> --expect-sha256 <digest> --item <id> --item <id> --approver <your name>`. Repeat `--item` once per item to approve the whole reviewed set in one command. This writes a local approval receipt bound to the digest and records the approver name you give. Approval is a human step: the `worktree-policy` guard refuses `--approve` (through `nexus-hub`, `nexus_worktrees.py` or a nested shell) in an agent's tool call. Planning approval, a green test run and an agent's own judgment are not approval.
5. Hand the notice for each moved worktree to the agent or person working in it. The owner checkpoints their work and acknowledges: `nexus-hub worktree migrate --ack --manifest <manifest> --expect-sha256 <digest> --item <id> --token <token> --checkpoint-note "<what was saved>"`. The absence of a detected process is not consent.
6. Apply: `nexus-hub worktree migrate --apply --manifest <manifest> --expect-sha256 <digest>`. Exit 0 means every item moved and verified or is retained; exit 3 means at least one item is pending or refused, listed with a code and an owner.

### What a move preserves and checks

Immediately before an item moves, the executor revalidates the repository identity, HEAD, branch, working and index state, the untracked and ignored inventory, the destination's ownership, the approval and the acknowledgment. It locks the repository, builds a preservation package (the index, the tracked-change patch, copies of untracked files, and a hashed inventory of ignored files) outside every worktree, and moves with `git worktree move`. Afterward it compares the registry, the repository's back-pointer, HEAD, branch, status, index bytes, patch and every inventory entry against the manifest. Any difference leaves the item pending with a receipt.

Ignored files are hashed in sorted order up to a per-worktree byte budget (default 512 MiB); beyond it only the size is compared. Opening many small files can be slow on a host with real-time antivirus scanning, so the proposal accepts `--hash-budget-mib <n>`. The manifest records the budget it used (`hash_budget_bytes`) and apply recomputes fingerprints with that recorded budget, so a proposal and its apply always compare like with like. A manifest without the field uses the default. A file beyond the budget is compared by its size and modification time, so a same-size rewrite that keeps its timestamp is not detected there.

It refuses, and never forces: a locked worktree (it is never unlocked), a worktree with submodules, a move across volumes, a path bound to a live signed run, a destination that exists or changed, a changed source, a competing writer, a repository lock held by another operation, and an ancestor that became a symlink or junction.

Cooperative-writer boundary: the final ancestor check runs just before Git starts. A writer that replaces a destination ancestor after that point cannot be stopped from inside this process. Close editors and stop agents on the repository first, which is why the owner acknowledgment is required.

### Interruption and recovery

Each item writes a receipt (`started`, `preserved`, `moving`, `verified`) and re-running the same apply continues. A receipt in `moving` with the source still present is revalidated from the start. A receipt in `moving` with the destination registered and the source gone is verified against the manifest and then marked recovered. Anything else, or any difference from the manifest, stays `pending` as `recovery-ambiguous` or `recovery-unverified`. Nothing is reset, stashed, unlocked, pruned or removed automatically.

### Path-bound state to reopen

The proposal lists files that embed the old absolute path: editor settings (`.vscode`, `.idea`), `.claude/settings.local.json`, virtual environment configuration, task scripts, native controllers and live agent working directories. A virtual environment created inside the folder holds absolute paths; recreate it after the move. Reopen the editor and the shell at the new location, and do not recreate the old path. An optional smoke command per item (`--smoke <path>=<JSON argv list>`) is bound into the manifest and runs at the destination after the move; its result is part of the item result.

### Signed runs

A worktree named by a live signed run record finishes in place. When the run reaches its valid terminal result, propose again and move or retire it. No record or signature is edited, and the run's bound path stays valid until then, so the old and new layouts coexist. A new owner-specific relocation adapter is out of scope.

### MileStone Procedure

How to move the existing MileStone worktrees to `<root>/milestone/<date>-<name>` after this rule is installed. Nothing here runs on its own: the dry run only writes a manifest, and the move needs your approval and each owner's acknowledgment. Run every command in your own PowerShell 5.1 terminal on the machine that holds the worktrees, and replace each `<...>` value: `<MileStone checkout>` is the main MileStone repository folder, and `<parent>` is the folder that holds the sibling worktree folders such as `MileStone-v0.6.0-merchant-offers`.

1. Check the project folder (read-only). Expected: `"project": "milestone"` and `"project_folder_state": "absent"`. A `project-name-conflict` or `project-folder-legacy` refusal means the folder is taken: record an alias such as `milestone-app` with `--alias` and use it from then on.

    ```text
    nexus-hub worktree project --repo <MileStone checkout> --json
    ```

2. Audit the folder that holds the sibling worktrees (read-only; the report path must be new).

    ```text
    nexus-hub worktree audit --root <parent> --json --output $env:TEMP\milestone-audit.json
    ```

3. Propose (writes the manifest and notices only). Add one `--name` and one `--date` pair for each worktree whose folder name is not the descriptive name you want or whose creation date is wrong; the example below names two.

    ```text
    nexus-hub worktree migrate --dry-run --inventory $env:TEMP\milestone-audit.json --manifest $env:TEMP\milestone-manifest.json --name "<parent>\MileStone-v0.6.0-merchant-offers=merchant-offers" --date "<parent>\MileStone-v0.6.0-merchant-offers=2026-11-22" --name "<parent>\MileStone-fix-trackers-nav=fix-trackers-nav"
    ```

    Expected: JSON with `"status": "proposed"` and a `sha256`. The audit covers every repository under that folder, so list only the MileStone items:

    ```text
    (Get-Content $env:TEMP\milestone-manifest.json -Raw | ConvertFrom-Json).items | Where-Object { $_.repository.main_path -like '*\MileStone' } | ForEach-Object { '{0}  {1}  {2}  {3}' -f $_.id, $_.disposition, $_.destination, $_.reason }
    ```

    Items with uncommitted changes appear as `exception-pending` and stay where they are; an item bound to a live signed run appears as `pending` with owner `native-run-owner` and also stays.

4. Approve the MileStone `move` items you accept (your own terminal, your own name), repeating `--item` for each id.

    ```text
    nexus-hub worktree migrate --approve --manifest $env:TEMP\milestone-manifest.json --expect-sha256 <digest> --item <id> --item <id> --approver "<your name>"
    ```

5. Have each worktree's owner acknowledge it, using the line for that worktree in `<state>/notices/milestone-manifest.txt`.

6. Apply, then check the result. Exit 0 means every approved item moved and verified; exit 3 lists what stayed and why.

    ```text
    nexus-hub worktree migrate --apply --manifest $env:TEMP\milestone-manifest.json --expect-sha256 <digest>
    nexus-hub worktree list --repo <MileStone checkout> --json
    ```

    Expected: every moved worktree shows `"in_policy": true` under `...\.worktrees\milestone\<date>-<name>`. A rerun of step 3 after a partial result proposes only what is left. `tests/validators/test_worktree_dated_layout.py` runs this same flow against a throwaway repository.

## Agent Notices

Two copy-ready notices for the agents and people who work in moved worktrees. Never send a notice that claims a move before apply verified it.

Where the bracketed values come from:

- `<manifest>` and `<digest>`: the manifest file the dry run wrote (at the `--manifest` path it was given) and the `sha256` it printed (the user's approval receipt is `<state>/approvals/<digest>.json`).
- Only move items get a notice line. An exception item (uncommitted changes, a live signed run, a lock, another repository) has no id line and no token: it stays where it is, nobody acknowledges it, and the next dry run proposes its move once the owner commits or discards the work or the run ends.
- `<id>` and `<token>`: the line for this worktree in `<state>/notices/<manifest name>.txt`, which the dry run wrote. Match it by the old path; `list` does not show item ids.
- `<state>` is `NEXUS_WORKTREE_STATE` when set, otherwise `~/.nexus-hub/state/worktrees`.
- The owner is the person or agent working in that worktree. A worktree nobody is working in is owned by the user, who acknowledges it. An agent never acknowledges a worktree it was not working in.
- Check for uncommitted work with `git -C <old path> status --porcelain`; any output keeps the worktree in place as an exception.

### Before a move (proposed)

```text
Worktree move proposed for <old path>.
New location after approval: <root>/<project>/<YYYY-MM-DD>-<name>
(find it with: nexus-hub worktree path --repo <main checkout> --name <name> --json).
Policy: docs/runbooks/worktree-organization.md and the using-git-worktrees skill.
What to do now:
1. Commit or save your work. Uncommitted changes keep the worktree in place as an exception.
2. Close editors, terminals and agents opened in the old path.
3. Acknowledge as the owner:
   nexus-hub worktree migrate --ack --manifest <manifest> --expect-sha256 <digest> --item <id> --token <token> --checkpoint-note "<what you saved>"
Nothing moves without the owner acknowledgment and the user's approval.
```

### After a move (adopted)

```text
Worktree moved: <old path> -> <new path>.
Branch, HEAD, index and files were verified after the move (receipt state: verified).
Find any worktree's location with: nexus-hub worktree list --repo <main checkout> --json
(fields path, canonical_destination, in_policy).
Reopen your editor and shell at the new path. Recreate a virtual environment created inside the old folder.
Do not recreate the old path. Create new worktrees only with:
nexus-hub worktree create --repo <main checkout> --branch <branch> --base <commit> --name <name>
```

A worktree that stayed in place (uncommitted changes, a live signed run, a lock, another repository) keeps its old path until its owner resolves it; `list` shows it with `in_policy: false`.
