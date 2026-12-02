# Decision: Dated project layout for centralized worktrees

Status: implemented - worktrees live at `<root>/<project>/<YYYY-MM-DD>-<name>`, the repository identifier stays in state and a marker file, and name clashes and legacy folders are refused

## Problem

The v4.15.6 layout, `<root>/<repo>-<hash8>/<name>`, put a hash in a visible folder name and gave no cue about when a worktree was made, so a user browsing `~/.worktrees` could not tell projects or ages apart. The maintainer approved a readable layout: a project folder and a creation-date prefix, with repository identifiers kept out of sight. Three hazards follow from dropping the hash: two repositories can share a project name, a project folder can already hold entries from an older layout (the real `~/.worktrees/nexus-hub` holds a live controller worktree and loose files), and the same descriptive name can be reused on another day.

## Decision

- **Layout:** `<root>/<project>/<YYYY-MM-DD>-<name>`. The project is the lowercase repository name or an explicit alias. The date is the local creation date and is part of the folder name, so the name stays stable; asking `create` again for the same branch and name returns the existing worktree with its original date. A name that already starts with a date is refused.
- **Identifier storage:** the hash of Git's common directory stays the internal key. It lives in `identities.json` under the state directory, which now also records the project folder and whether it is an alias, and in a `.nexus-project.json` marker inside the project folder. The marker lets a relocated main repository re-adopt its identity through its worktrees, as the hashed folder name did before.
- **Shared names:** a repository whose project name is held by another live repository is refused with `project-name-conflict`. `nexus-hub worktree project --repo <checkout> --alias <name>` records a readable alias (lowercase, at most 32 characters, no silent rewriting). An alias cannot change once recorded or once a dated worktree exists in the folder. The audit reports `duplicate-project-name`.
- **Legacy and foreign folders:** a project folder is used only when it is absent, empty, marked as this repository's, or holds nothing but this repository's own registered worktrees. Anything else (another repository's checkout, a loose file, an unregistered folder, another repository's marker) is refused with `project-folder-legacy` or `project-name-conflict`, and nothing in it is moved, renamed or overwritten. A folder holding only this repository's own undated worktrees is shared: new dated worktrees sit beside them and `project` lists them as `legacy_entries`. This is how the reviewed migration can rename them in place.
- **Duplicate names:** a descriptive name already used in the project folder under another date, or by an unregistered folder, is refused with `name-duplicate`; letter-case twins with `case-collision`. No existing folder is overwritten.
- **Guard:** the `worktree-policy` hook checks the shape (`<root>/<project>/<real date>-<name>`). It cannot see ownership, so `create` remains the checked path.
- **Migration:** the reviewed-manifest executor is unchanged in its safety steps. Its destination for an existing worktree is `<root>/<project>/<date>-<name>`, where the date is when its folder was created (its `.git` pointer file) and the name is its folder name or branch; `--date PATH=` and `--name PATH=` on the dry run override both and the manifest records the result. Worktrees bound to a live signed run stay put. Nothing existing is moved by this change; the maintainer runs the documented MileStone procedure after the rule ships.

## Alternatives considered

- **Keep the hash folder and add a readable symlink or junction beside it.** Rejected: links are refused inside the root by existing policy, break on some Windows setups, and double the folders to browse.
- **Silently suffix a colliding project name (`app-2`).** Rejected: the maintainer asked for an explicit readable alias, and a silent suffix hides which repository owns which folder.
- **Mix new dated worktrees into a project folder that holds foreign entries.** Rejected: it combines unrelated checkouts and loose files, and a migration or cleanup could then touch the wrong ones.
- **Move or rename the legacy `~/.worktrees/nexus-hub` contents to clear the name.** Rejected: it contains a live controller worktree and run-bound paths; relocation needs the reviewed migration, never a side effect of `create`.
- **Derive the date on every call from the folder's age and rename.** Rejected: a name that changes breaks recorded paths, handoffs and run records.
- **Store the identifier only in the marker file.** Rejected: a deleted or hand-edited marker would orphan the folder with no way to detect another repository claiming it, so the state file stays the registry and the marker is a second witness.
- **Hash-free ownership with no marker.** Rejected: relocation adoption and the foreign-folder test need a durable statement of who owns a folder.
- **Do nothing.** Rejected: the hash stays visible and ages stay unreadable.

## Consequences

- Every surface that named `<root>/<identity>/<name>` now names the dated layout: resolver, `create`, `list`, `audit`, `migrate`, `prune-merged`, the guard, the session-start notice, the skill, the runbook and the instruction templates.
- A machine whose project folder is occupied (the real `nexus-hub` folder) must record an alias before the first create, or finish the migration of that folder's own worktrees first. The refusal says so.
- Old hashed-folder worktrees and sibling worktrees report `in_policy: false` until migrated.
- The hook accepts any `<project>` folder, so a hand-made `git worktree add` into a wrong or foreign project folder passes the guard; the helper's refusals apply only through `nexus-hub worktree`.
- New tests: `tests/validators/test_worktree_dated_layout.py`, plus updates to the resolver, migration and guard suites.
