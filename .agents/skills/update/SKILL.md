---
name: update
description: "Run the /update command. Sync a repo to its current state and, at release scope, ship it - documentation, devlog, gitignore, version bump, changelog, refactor, config repair, commit message, and the full release flow. Use to \"update status\" (see `/status`), \"show implementation progress\", \"update the docs\", \"bump the version\", \"write the changelog\", \"sync the devlog\", \"refactor the project layout\", \"fix my config\", \"prepare a release\", \"commit this\", \"ship v3.0.0\". SKIP - authoring a brand-new doc from scratch (use the relevant generator) or code review (use /review); implementation status is supported here."
disable-model-invocation: true
---

# /update Command

Sync a repository to its current state and, at `release` scope, ship it. `/update` consolidates every "bring the repo up to date" action: documentation and README, devlog, gitignore, version bump (atomic across every version-carrying surface), changelog, docs/project refactor, platform-config repair, commit message, and the end-to-end release flow that commits, tags, pushes, and publishes the GitHub Release. Bare invocation asks for a scope.

This is a thin dispatcher following the contract in [`command-scope-mechanism.md`](../style-guides/command-scope-mechanism.md). The substantive logic lives in the retained skills; this file resolves scope and delegates. `/update release` is the flow `/implement` hands off to on a plan's final phase.

## Scope resolution

Resolve SCOPE from the first positional argument (`$ARGUMENTS`). Recognized scopes: `status`, `docs`, `devlog`, `gitignore`, `version`, `changelog`, `refactor`, `config`, `commit`, `release`.

- If `$ARGUMENTS` names a recognized scope, set SCOPE and skip the menu.
- Otherwise, present this menu and wait for a selection before doing any work:

      What scope?
        1. release   (recommended) - the full ship flow: docs + gitignore + version + changelog + devlog + refactor, then commit, tag, push, publish GitHub Release
        2. docs      - sync README, API docs, architecture docs, inline guides
        3. devlog    - refresh the DEVLOG index line for the current release
        4. gitignore - audit .gitignore, clean the index, recommend LFS
        5. version   - bump the version atomically across every surface (drift-guarded)
        6. changelog - regenerate / extend CHANGELOG.md from git history
        7. refactor  - reorganize docs/ and project artifacts to conventions
        8. config    - validate and repair installed platform configs (drift repair)
        9. commit    - generate a structured commit message for the staged changes
        10. status   - forwarding alias for /progress: report implementation progress (read-only)

      Reply with a number or a scope name.

- `release` first verifies the integration gate (below), then runs the focused scopes in order: `docs`, `gitignore`, `version`, `changelog`, `devlog`, and `refactor` **with `--canonicalize-layout` engaged**. It reconciles known gaps and CI/CD, regenerates the manifest, commits, integrates, cleans up, merges to the release branch, tags, pushes and publishes. Before each consequential action, apply the completion contract's authorization policy: use verified authority already granted for that exact scope, or obtain a genuine manual decision when it is not covered.
    - The CI/CD step is a CONFORMANCE RE-CHECK, not an authoring pass. The plan's final phase already ran the terminal reconciliation via `[[cicd-architect]]` before it published; by release time the pipeline is reconciled and this step confirms it still is. If it finds unreconciled drift, that is a finding against the plan's final phase, and the fix belongs there rather than in a release-time rewrite of the pipeline.

## Delegation

Dispatch the resolved scope to the retained skill(s). These targets are skills under `catalog/skills/`, NOT the consolidated-away v3.x commands: the old command names (`/update-documentation`, `/generate-readme`, `/update-devlog`, `/generate-changelog`, ...) were removed in v3.2.0 and no longer resolve, so never delegate to them.

      status    -> /progress (forwarding alias; read-only)
      docs      -> user-documentation (README + guides) + technical-documentation (architecture / ADRs) + documentation-consistency (link / staleness / sync audit); see the docs-sync checklist below
      devlog    -> devlog-generation (ONE index line per release, not a narrative entry; see the devlog scope below)
      gitignore -> built-in (audit .gitignore, clean the tracked index, recommend LFS for large binaries)
      version   -> version-upgrade, gated by scripts/check_version_sync.py (see below)
      changelog -> release-notes-writer (parse git history since the last tag into a CHANGELOG entry)
      refactor  -> docs-layout-refactor + project-refactor (per-version docs structure + archive normalization + empty-dir/duplicate/orphan/structure-complexity detectors; see the refactor scope below)
      config    -> update-config (built-in) + config-consistency-checker / nexus-hub doctor (see below)
      commit    -> code-commit-workflow
      release   -> integration gate (see below) -> docs -> gitignore -> version -> changelog -> devlog -> refactor (docs structure + cleanliness, ALWAYS with --canonicalize-layout) -> known-gaps reconciliation -> CI/CD conformance re-check -> manifest, then clean up, commit, merge to integration branch, retire merged branches + worktrees, merge to release branch, tag, push, publish GitHub Release (see below)

Pass any remaining arguments through unchanged. Heavy logic stays in the retained skills; this file owns only scope resolution and the release sequencing.

## Status scope

`/update status [vX.Y|vX.Y.Z|plan-path|plan-slug]` forwards to [`/progress`](progress.md) with the same argument and returns the same report, and does nothing else. No release scope is entered.

## docs scope (feature-level sync, not just counts)

The `docs` scope MUST refresh documentation CONTENT to the repo's current state, not merely bump version strings and counts (the atomic version bump is the `version` scope's job). Before finishing `docs` -- and therefore before every `release` -- reconcile each item below against the actual catalog and the latest `CHANGELOG.md` entry, and FIX any drift found:

- **Headline counts**: skills / commands / hooks / agents / rule-families in `README.md` and `AGENTS.md` match `data/skills.json` and the registries.
- **Internal MCP server list**: the README's "internal MCP servers" enumeration matches the `nexus-*` servers actually registered in `catalog/mcp-configs/mcp-servers.json` -- both the COUNT and the NAMES (e.g. when `nexus-context-compressor` was added in v3.2.0 the README still read "3 internal MCP servers").
- **"What's New" narrative**: the README has a section summarizing the headline features of the release being shipped. Do NOT leave the latest release undocumented -- a release whose only README change is the version/count bump has skipped this step (the exact failure the v3.2.0 release hit).
- **Removed / renamed surfaces**: no doc still presents a command, skill, flag, or path removed or renamed since the last release as if it were current.
- **Rendered artifacts pass their gate**: every generated `.html` the docs scope touches passes `geometric_audit.py` (exit 0) and, where the build records one, `check_attestation.py`. Exit 2 is unverified, not a pass. Rule: `catalog/rules/html/visual-self-verification.md`.
- **Per-version docs structure**: the active version's `docs/releases/v<MAJOR>/v<MAJOR>.<MINOR>/` tree exists with `plans/` and `comparisons/` subdirs per the `[[docs-layout-refactor]]` Version-directory resolution scheme; create or repair it (and relocate any stray comparison reports into `comparisons/`) if not.
- **Handbook content against the candidate**: run `[[technical-documentation]]` through `references/handbook-refresh.md` for full docs/documentation scope, including ordinary project documentation requests. Inventory every live handbook HTML recursively, review claims against the actual candidate code, preserve source/output mappings and approved presentation policies, rebuild and verify changed outputs. Explicit README-only or named-document scope stays narrow and is recorded. Missing sources, missing handbooks and missing generators are incomplete, not no-ops. Do not invent `docs/testing/` or `docs/validation/`.

When the scope is `release`, run this reconciliation as the FIRST step, before the version bump. A release whose only documentation change is the version/count bump has not run `docs`.

## docs and changelog scopes: Unicode hygiene (detect-first)

After writing or editing Markdown in the `docs` or `changelog` scope, check each touched file:

```bash
python scripts/validate_unicode_safety.py --strict --root . --path <file>
```

Detect here rather than fix, because these scopes routinely touch hand-edited prose whose punctuation may be deliberate, and an automatic rewrite would silently overrule the author. Resolve what the report names before finishing the scope: re-run with `--fix` on that file once the findings are confirmed unintentional, or edit by hand when a character is there on purpose (rewording an em-dash clause usually reads better than substituting `--`). The `release` scope is the one place this becomes an automatic fix-and-block gate, because a release artifact has no author left to consult.

Note that a `--path` which does not resolve under `--root` exits 2 rather than reporting a clean scan, so a mistyped path fails loudly instead of passing while checking nothing.

## devlog scope (one index line, never a narrative entry)

`docs/DEVLOG.md` is a bounded per-release **index**, not an append-only log: a short header plus one line per release carrying the date, version, a one-sentence summary, and links to that release's plan, `development/history/` directory, and `known-gaps.md`. `[[devlog-generation]]` owns the format contract; this command only decides when it runs.

Two consequences for the release flow:

- **`devlog` runs after `version` and `changelog`, not before.** The index line is keyed by the released version and dated by its changelog heading, so running it earlier would mean guessing both. This is why the release order changed in v3.18.0; a narrative entry needed neither.
- **An existing line for the version is updated in place.** Re-running the scope on the same release must be idempotent. Two lines for one version is a defect, because a reader cannot tell which is current.

Narrative content never goes here. A phase's story, its troubleshooting trail, and its decisions belong in the per-version `development/history/` file via `[[session-history]]`, and what changed belongs in `CHANGELOG.md`, which stays the authoritative record.

## version scope (atomic, drift-guarded)

The `version` scope MUST use `scripts/check_version_sync.py` so every version-carrying surface is bumped as one atomic set: `.claude-plugin/plugin.json` (canonical), `scripts/installer.sh` (`NEXUS_HUB_VERSION`), `scripts/installer.ps1` (`$script:NexusHubVersion`), `data/marketplace.json`, the latest `CHANGELOG.md` heading, and the README / AGENTS.md catalog-version prose. Run the guard before and after the bump: it must report a clean in-sync tree afterward. This closes the v2.4.0 drift class (installers stuck at one version while `plugin.json` moved to the next) systemically - a mismatch fails the build rather than shipping.

## release scope: supply-chain manifest (regenerate before the commit)

After every version-carrying surface is bumped (`version`) and the docs / changelog / refactor scopes have run, regenerate the supply-chain manifest so it reflects the exact bytes being released, then stage it into the release commit (before the tag is cut). Run `python scripts/generate_manifest.py`, which writes `MANIFEST.sha256` at the repo root over the distributed catalog tree (`catalog/`, `templates/`, `scripts/`, `data/`) in `sha256sum -c` text format. This MUST run after the version bump so the manifest hashes the bumped files, and before the commit so the manifest ships inside the release tag (and therefore inside the `~/.nexus-hub/src` tree the install bootstrap materializes). The manifest is what `nexus-hub verify` later diffs the installed catalog against; a release whose manifest is stale or missing leaves `verify` unable to confirm an install. The generator is strictly local (stdlib `hashlib`, no outbound call) and deterministic (sorted by path), so re-running it on an unchanged tree is a no-op diff.

Two properties of the generator worth knowing at release time, both learned from shipped defects. It hashes a tracked file's GIT BLOB bytes passed through the path's `eol` attribute, which is the DISTRIBUTED form, so the manifest no longer depends on the generating host's `core.autocrlf` (v3.16.7 `WN-1`) and correctly covers a path declared `text eol=crlf` (v3.16.8 `BG-2`). Two consequences: **stage before generating**, because tracked-but-unstaged edits are hashed as their staged form (the tool warns and names the dirty covered paths); and **a `.gitattributes` edit is a manifest-affecting change**, since altering an `eol` attribute alters the distributed bytes for every path it covers, so regenerate after one. The artifact round-trip gate below is what proves the result against the real download.

## release scope: the integration gate (the FIRST check, before any version mutation)

`release` starts only from a GREEN, MERGED integration result. Verify all four before touching a single version-carrying file:

1. **The plan branch is integrated.** Its pull request merged into the integration branch. An unmerged branch means the release would ship a tree that was never reviewed as a whole.
2. **Integration CI is green.** Every required check on that pull request reached success, and the post-merge work (if any) succeeded. A pending check is not a green check.
3. **The working tree is clean** and the local integration branch matches its remote.
4. **Release notes describe the ACTUAL diff.** Derive them from the real `<last-tag>..<integration-branch>` range. Verify the recorded `release-notes` authority through the completion contract, or obtain a manual decision before mutation. Notes derived from the plan alone describe intent rather than the released changes.

If any of the four fails, STOP and say which one. Do not bump a version to "get the release moving": a version bump is the point after which every subsequent step assumes the release is happening, and unwinding it is more work than waiting.

This ordering is the release-side half of the plan lifecycle. The plan's final phase owns publication and integration; `/update release` owns everything after the merge lands green. Neither reaches into the other.

## release scope: the pre-approved release path (full `/implement` runs)

A full `/implement` run records its initial authority once in `~/.nexus-hub/runs/`. The completion contract's "Authorization policy" and "Approval origin" sections own all automatic-versus-manual decisions. This release procedure consumes that authority action by action:

1. **Find the record.** `python ~/.nexus-hub/scripts/check_plan_completion.py record path <plan>` prints the record for the plan being released. Use it only when its `session_id` is this session's and the checker does not report `BLOCKED: record-tampered`. A standalone `/update release` with no bound record ignores run records entirely and keeps every gate. In a minor-scope run (`/implement vX.Y`) the record is the minor's: `record path --minor vX.Y`, and each member's release consumes that member's own `release` class, bound to its version.
2. **Verify the exact action immediately before acting.** Compare the repository, release version and tag, branches, and bound values with the native record. Use the contract's `record authorize` check for automatic continuation. A derived head SHA, tag commit, title or generated note within the approved action does not create a new consent requirement; it still needs the relevant correctness checks. A changed repository, branch, version, excluded action or expanded scope is outside the old authority and needs a new genuine decision.
3. **Log the authority used.** Keep the native result naming the action, its class, original scope and bounds, and whether authority came from the genuine initial approval or automatic continuation. Never label an automatic action as a fresh user answer.
4. **Preserve the limits and checks.** Apply the completion contract to planned CI, permission and secret changes, explicit exclusions, spend caps and bounded repairs. The pre-tag branch assertion, integration gate and artifact round-trip still run and stop the release on failure. Authority to repair within scope does not declare a failed check resolved.

Pin every `gh` call in this command with `--repo <owner/repo>` from the record (or from the remote when there is no record), so a misconfigured default repository can never receive a release, a merge, or a branch deletion.

## release scope: the publication sequence (develop, then cleanup, then main)

A release publishes in a fixed order. Each step exists because skipping it leaves a specific, observed defect behind.

### 1. Land the release on the integration branch FIRST

The release commit (version bump, changelog, manifest) lands on `develop` before `main` sees it. `main` is then fast-forwarded or merged FROM `develop`, so the two never diverge and `develop` is never a release behind.

Merging the release straight to `main` is the failure this ordering prevents. It leaves `develop` missing the version bump and everything shipped with it, so the next plan branches from a tree that predates the release, and the gap is invisible until someone notices a file that "just shipped" is absent. That is not hypothetical: v4.12.1 merged to `main` only, and `develop` sat five commits behind until a branch cut from it turned up missing a test module.

### 2. Clear what the release consumed, BEFORE tagging

Once the release is on `develop` and its checks are green, retire the branches and worktrees it just integrated, and every other one that is verifiably merged and idle, with the cleanup executor. Do not delete branches or worktrees by hand here:

1. **Dry run first**, and quote its output:

    ```bash
    python ~/.nexus-hub/scripts/cleanup_merged.py --dry-run --integration-branch develop
    ```

    Each line is `REMOVE <item>` or `KEEP <item> <check>`. The checks, and why each exists, are in `docs/decisions/proposed/policy/2026-09-28-verified-merged-and-idle-cleanup.md`. The dry run makes network calls (`git ls-remote` and the user's own authenticated `gh`); offline, every item is kept. A branch merged without a pull request is never a candidate, so it stays and is removed by hand if wanted.
2. **Apply only under an approval.** Under a run record that carries `cleanup-merged`, run `python ~/.nexus-hub/scripts/cleanup_merged.py --apply --receipt --plan <plan> --session <id>` (or `--minor vX.Y`), which also writes the final-pass receipt the completion contract reads. With no record, show the dry-run output and ask for an explicit confirmation before running `--apply`; a reply that does not confirm removes nothing. Quote the apply output. A `KEEP` line is never overridden by hand: the item stays and is reported, and `-D`, `--force`, and `worktree remove --force` are never used.
3. **Prune merged worktrees by history.** `cleanup_merged.py` keeps every worktree whose branch has no merged pull request with the same head (a detached worktree, a branch merged locally, a branch that moved after its merge), so it leaves most finished worktrees behind. Run the history-based pass beside it, for the repository's linked worktrees only:

    ```bash
    nexus-hub worktree prune-merged --repo . --fetch --integration-branch develop
    nexus-hub worktree prune-merged --repo . --integration-branch develop --apply
    ```

    The first command is the dry run: it prints `path | branch | merged | clean | action | reason` per worktree and a summary line, and removes nothing; quote it. The second removes a worktree and its local branch only when its head is already in `origin/develop` or `origin/main` (as an ancestor, or because a squash or rebase already holds every change), the worktree has no modified, staged, untracked or non-regenerable ignored files, no stash entry made on its branch, is not locked, is not the current directory of a live process, and has been idle for 24 hours. It never forces, never touches the primary checkout, never removes `develop` or `main`, and never deletes a branch whose ref moved since it was checked. This is routine housekeeping covered by the release request, so it needs no separate approval: a dirty or unmerged worktree is reported with its reason and stays. Run the same command at the end of a plan's integration merge with `--only <worktree path or branch>` for the plan's own worktrees, which skips the idle window for the named ones. Exit 3 means at least one removal was refused; the reason is in the table.
4. **Exit 3** (`BLOCKED: cleanup-running` or `BLOCKED: approval-not-covered`) stops the release cleanup and is reported; exit 1 means at least one `KEEP <item> removal-failed <reason>` line, which is reported with its partial state while the release continues.

Ordering matters here too. Cleaning before the tag means the tagged tree reflects the repository a user will actually clone, and it means stale worktrees never accumulate across releases. Ten shipped releases that each skip this leave ten orphaned checkouts, each pinning objects and each indistinguishable from the real repository at a glance.

### 3. Then merge to `main`, tag, push, publish

`main` receives the already-integrated, already-cleaned result. The pre-tag branch assertion below is the last check before `git tag`.

Self-gates: a repository with a single long-lived branch merges nothing, and a dry run with no `REMOVE` line applies nothing. Both are silent no-ops, not warnings.

## release scope: pre-tag branch assertion (the LAST check before `git tag`)

Immediately before `git tag`, and after nothing else, run:

```bash
python ~/.nexus-hub/scripts/check_release_preconditions.py --pre-tag [--release-branch main]
```

It exits 1 and prints `BLOCKED` unless HEAD is on the expected release branch AND equal to `origin/<release-branch>`. **Abort the release on a non-zero exit. Do not tag.**

This exists because of a specific failure, and its placement is the whole point. In the v3.17.5 release a `git checkout main` failed on a OneDrive-locked directory, HEAD stayed on an unrelated branch, and the tag was created there and published, shipping an unreleased plan file inside the release tarball. A check placed anywhere earlier in the flow cannot catch that: a checkout that failed silently is exactly the state being guarded against, so the assertion has to read live git state at the last possible moment. Re-running it after any retry is cheap and correct.

The same command also regenerates `MANIFEST.sha256` for HEAD in memory, with the same logic as `generate_manifest.py`, and compares it with the committed file. If any covered file changed after the manifest was generated, it prints `BLOCKED -- do not create the tag (stale manifest)`, names every differing path, and exits 1. Regenerate the manifest, commit it, push, and re-run before tagging. This exists because v4.15.0 shipped a manifest older than `scripts/ci/profiles.py`, so `nexus-hub verify` failed on every install.

The expected branch is configurable rather than hardcoded to `main`, because a gate that blocks a legitimate release from a differently-named release branch is a gate people learn to bypass, which is how the whole v3.17.6 defect class started.

## release scope: post-release back-merge (after the merge to the release branch)

After the release merges into the release branch, merge it back into the integration branch:

```bash
git checkout develop && git merge --no-ff main && git push
```

A PR-based release leaves a merge commit on `main` that `develop` does not have. Under `strict` branch protection ("require branches to be up to date"), that missing commit blocks the NEXT release PR until someone back-merges by hand, which is a self-inflicted delay discovered at the worst moment. Keep the existing confirmation gate: this pushes to a protected branch.

## release scope: member archive (after a minor-scope member's back-merge)

When the release just published is a member of a minor-scope run whose record carries `archive-member`, and it is not the run's last member, archive that member's own records as soon as its back-merge is on `origin/develop`, rather than leaving them for the minor close. Run the "Member archive" procedure in `implement-phase/references/implement-phase-runbook.md` ("Minor driver") under the record's approvals, never by hand: cut `chore/archive-vX.Y.Z` from the post-release `origin/develop`, run `python ~/.nexus-hub/scripts/minor_close.py archive-member --minor vX.Y --member vX.Y.Z --session <id>` (a dry run), then again with `--apply`, which moves only the member's plan and `vX.Y.Z-*` records, proves zero newly broken links, signs the member's archived identity, and commits once; then run the local fast gate, push once, and merge one pull request to develop once its required checks pass. Shared files (the known-gaps ledger, the minor's close evidence, comparisons, handbooks, and every unprefixed file) stay until the minor close. Without `archive-member` in the record, skip this step: the minor close archives everything, exactly as before.

## release scope: the minor close (after a minor-scope run's last release)

When the release just published is the last member of a minor-scope run, the run is not over until the minor closes. After this release's back-merge is on `origin/develop`, run the "Minor close" procedure in `implement-phase/references/implement-phase-runbook.md` ("Minor driver") under the minor record's approvals, never by hand: cut `chore/close-vX.Y` from the post-release `origin/develop`, migrate the frozen unfixable gaps, archive the minor when `archive-minor` is recorded (step 2a2 below), run the local fast gate, push once, open one pull request to develop, wait for its required checks, merge it under `minor-close-pr`, back-merge `main` into `develop` when needed, and then run the final `cleanup_merged.py --apply --receipt --minor vX.Y --session <id>` pass. Each step's output goes into `docs/releases/v<MAJOR>/v<MAJOR>.<MINOR>/development/vX.Y-minor-close-evidence.md`, which moves with the archive. A red required check on the closing pull request is reproduced locally and fixed narrowly under the completion contract's scoped repair authority and verification budget, and a develop that moved is merged into the closing branch, never rebased. There is always a closing pull request, because it carries the archive every minor needs; when nothing migrates, it carries only the archive.

The run is complete only when `python ~/.nexus-hub/scripts/check_plan_completion.py check-minor vX.Y` prints `MINOR COMPLETE vX.Y <head> <nonce>`; what that line requires is owned by the completion contract ("Minor verdict").

## release scope: run goal

The run ends on the completion checker's tool result: `PLAN COMPLETE` for a plan run or `MINOR COMPLETE` for a minor run. A published release is one required step. Verdicts and continuation authority belong to the [completion contract](../skills/workflow/implement-phase/references/completion-contract.md). A missing advisory native goal does not force repeated approval or invalidate an otherwise verified run record.

## release scope: branch hygiene and repository settings (advisory, before the commit)

```bash
python ~/.nexus-hub/scripts/check_release_preconditions.py --branches --repo-settings
```

Advisory only, exit 0 regardless. Three reports:

- **Merged remote branches.** Listed as cleanup candidates using local `git branch -r --merged` only, with no network call. It NEVER deletes anything, and never proposes a protected branch or one with an open PR: a merged branch is sometimes still wanted, and a release flow is the worst moment for a surprise deletion. Delete what you no longer need, by hand.
- **Branches surviving a CLOSED, unmerged PR.** A separate category, and on a repository with `delete_branch_on_merge` enabled it is the only accumulation left. GitHub deletes a branch when its PR MERGES and does nothing when a PR is closed unmerged, so `git branch -r --merged` reports a clean tree while stale refs pile up. Nexus-Hub found this on itself: the merged list was empty while ten stale branches sat on the remote. Needs `gh`; silent without it.
- **`delete_branch_on_merge`.** Reported when `gh` is available and authenticated, with the exact `gh repo edit --delete-branch-on-merge` command to enable it. **Nexus-Hub cannot set this on a user's repository at install time**: the installer holds no credentials, and acquiring any would breach the zero-outbound policy. Note also that the setting does NOT remove a branch whose PR was CLOSED unmerged, so throwaway branches still need manual cleanup.
- **Repository description drift.** The GitHub repository DESCRIPTION is not a version-carrying surface, so `check_version_sync.py` cannot see it and it drifts silently across releases. Nexus-Hub's own read "256 curated skills, 15 commands, 22 hooks" against an actual catalog of 273 skills. Only the skills count is authoritative (`data/skills.json` has exactly one entry per skill); commands and hooks are reported as HEURISTIC file counts that include aliases and helpers, so **confirm the intended figure before editing the description and do not copy the heuristic number**. The check self-gates to a no-op on a repository with no catalog.

## release scope: GitHub Release publishing (final step, after push)

After the tag is pushed, `release` publishes a GitHub Release for the new `vX.Y.Z` tag so the repo's Releases page (and the "latest release" badge / sidebar) tracks the tag. **Pushing a git tag does NOT create a GitHub Release** -- they are separate objects -- so omitting this step silently leaves the Releases page behind the tags (the exact drift that left the page at v3.5.0 while the v3.6.0 and v3.7.0 tags already existed). This step runs last because it requires the tag to be on the remote first.

- **Body = the finalized CHANGELOG section.** Use the `## [X.Y.Z]` block just written to `CHANGELOG.md` as the release notes, and reuse the tag annotation's one-line summary for the title (`vX.Y.Z - <summary>`).
- **Captured release6 body.** When the fixed v4.15 `.6-release-notes` supplement applies, run its guarded `prepare-release-notes` operation before first creation and again immediately before using the returned artifact. Require its exact captured body digest and deterministic path, then supply that verified artifact to the ordinary `v4.15.6` release creation under the separate original release class and all normal gates. Preparation requires no existing release and creates no tag, version or GitHub object. A changed body/path or mismatching existing artifact refuses. After publication, its `release-notes` operation verifies the published body read-only; it does not authorize overwriting later owner edits. See the completion contract's "Fixed v4.15 authority supplements".
- **Prefer `gh`, degrade gracefully (never fail the release).** If the GitHub CLI is present and authenticated (`gh auth status` succeeds), run `gh release create "vX.Y.Z" --title "vX.Y.Z - <summary>" --notes-file <file-holding-the-changelog-section>`. If `gh` is absent or unauthenticated, do NOT fail or roll back -- the tag and push already succeeded, so the Release can be published at any later time. Print the exact commands for the user to run: the `gh release create ...` form, plus a no-`gh` fallback (`curl -X POST -H "Authorization: Bearer <token>" https://api.github.com/repos/<owner>/<repo>/releases -d '{"tag_name":"vX.Y.Z","name":"vX.Y.Z - <summary>","body":"<notes>"}'`).
- **Idempotent.** If a Release for `vX.Y.Z` already exists, update it in place (`gh release edit "vX.Y.Z" --title ... --notes-file ...`) instead of erroring.
- **Authorization check.** Verify the matching release authority through the completion contract before creating or editing the GitHub Release. A covered publication proceeds under the original approval without a second prompt; an uncovered action uses the contract's concise manual decision.
- **Backfill.** When the Releases page is behind the tags (a tag exists with no matching Release), the same step publishes the missing Release(s) from each tag's CHANGELOG section -- run it per missing `vX.Y.Z`.
- **Path trap on a Bash-style shell.** `gh` is a native Windows binary and cannot read a Git-Bash `/tmp/...` path, so `--notes-file` (and `--dir`) need a native Windows path when the release is driven from Bash. A `/tmp` path fails with "The system cannot find the file specified."

## release scope: artifact round-trip (the FINAL gate, after publish)

Verify the release against the artifact a user actually downloads. This is the last gate in the flow and it exists because v3.16.7 passed every other check and still shipped a manifest that made `nexus-hub verify` report FAIL: every earlier check ran against a LOCAL reconstruction of the artifact (the index, the working tree), and each of those shares its assumptions with the generator it was checking. Only the published artifact is independent of them.

```bash
gh release download "vX.Y.Z" --archive=tar.gz --dir <native-path>
tar -xzf <native-path>/<repo>-X.Y.Z.tar.gz -C <native-path>
python scripts/verify_install.py --root <native-path>/<repo>-X.Y.Z
```

Expect `verify: PASS` with 0 modified, 0 missing, 0 extra.

- **It never fails the release.** By this point the tag is pushed and the Release is published, so an unavailable `gh`, no network, or a slow download means printing the commands for the user to run later -- the same degradation posture the publish step already carries.
- **A FAIL here is a known-gaps entry plus a follow-up patch, NEVER a history rewrite.** The release is already public. Record the finding with its measured evidence (which files, which hashes) and fix it in the next patch. Do not retag, force-push, or delete a published Release to hide it.
- **A pre-release local check is possible, but it MUST pin the line-ending config.** To check before publishing, archive the index (`git write-tree` then `git archive <tree>`) rather than trusting the working tree -- but pass `git -c core.autocrlf=false -c core.eol=lf archive ...`. Without those, a Windows host applies CRLF to every `text=auto` file and the check reports mass false mismatches (about 1180 of 1231 on this catalog) that look catastrophic and mean nothing. GitHub generates its tarballs on Linux, so those two settings are what make a local archive comparable to the published one. A path with an EXPLICIT `eol=crlf` attribute is host-independent and converts either way, which is exactly why the manifest generator models the attribute rather than the host.

## config scope (platform-config drift repair)

The `config` scope validates installed platform configs and repairs drift, reusing the `config-consistency-checker` skill / `nexus-hub doctor`. In particular, a Codex `~/.codex/config.toml` that defines `[permissions.*]` profiles MUST set `default_permissions`, or the config fails to load. Repairing an already-broken user config (a `[permissions.*]` table present but `default_permissions` missing) requires TOML-aware insertion of `default_permissions` before the first `[permissions...]` table, and the idempotency guard must NOT skip such a config - it is broken, not already-fixed. When Codex's elevated-sandbox setup fails on Windows, optionally surface the `[windows] sandbox = "unelevated"` recommendation.

## refactor scope (docs structure + project cleanliness)

The `refactor` scope delegates to `[[docs-layout-refactor]]` (the `docs/` tree) and `[[project-refactor]]` (everything else), and enforces the v3.11.0 governance:

- **Whole docs-tree migration (any repo)**: migrate the ENTIRE docs tree - every version directory AND the archive, not just the active version - to the `docs/releases/v<MAJOR>/v<MAJOR>.<MINOR>/` scheme (with `plans/` and `comparisons/` subdirs). Reshape any flat `docs/<vSEMVER>/` or old three-level `docs/versions/v<MAJOR>/<vSEMVER>/` directory into `docs/releases/v<MAJOR>/v<MAJOR>.<MINOR>/`, merge patch releases into their shared minor dir, relocate stray comparison reports into `comparisons/`, normalize `docs/archives/` to `docs/archives/v<MAJOR>/v<MAJOR>.<MINOR>/`, and repair every internal reference. This generalizes to ANY repo: `/update refactor` (and, at release, `/update release`) canonicalizes that repo's whole docs tree via the `[[docs-layout-refactor]]` `--canonicalize-layout` path, so a project adopting Nexus-Hub gets the same migration with one command.
- **Living docs canonicalize**: if `docs/handbooks/` or `docs/decisions/` is missing, scaffold the required living tree (detection-first; never overwrite inherited files). Do not invent `docs/testing/` or `docs/validation/`.
- **Project cleanliness**: run the `project-refactor` cleanliness detectors - empty directories (respecting `.gitkeep`), duplicate/redundant files, non-version orphans, and overcomplicated structure - propose-only, with the skill's confirmation gate.

- **At `release` scope the canonicalize path is ALWAYS engaged** (v4.0.1). `/update release` invokes `[[docs-layout-refactor]]` with `--canonicalize-layout` so a repository still on a legacy layout has the migration DETECTED and PROPOSED as part of the release, rather than receiving only the passive `Continuing in place; run /update refactor to migrate` notice. Without this the flag was never set at release, so Step 8's canonicalize branch could not run and the drift was silently carried into the release. Most projects never think about their docs structure and will never run `/update refactor` on its own; the release is the one moment the check is guaranteed to happen.
- **Engaging the path first produces a proposal and link-integrity proof.** Apply moves only under matching recorded `refactor-moves` authority or a manual decision through the completion contract. Uncovered structural drift is reported for that decision; declined changes leave the existing layout in place.

Both delegate skills stay propose-then-apply; this scope surfaces the checks and defers the procedure to them.

## release scope: known-gaps, architecture refactor, and CI/CD (before the commit)

Beyond running the `refactor` scope, a `release` performs these governance steps before the release commit, each keeping its confirmation gate:

Before stopping for any governance confirmation below, follow the active instruction template's `Consequential Decisions` rule and explain what the proposed action changes, the alternatives including doing nothing, and the recommendation.

1. **Known-gaps reconciliation** via `[[known-gaps-tracker]]`: resolve, defer, or transfer each open item and finalize the per-minor `known-gaps.md`.

    **Sweep EVERY version, not only the one being released.** Glob every `docs/**/known-gaps.md` (canonical and legacy layouts) whose Status is in-progress or whose Open Items remain, and give each open item a disposition: Resolved, still-deferred with an accurate Reason plus Suggested next step, or transferred to the version that will carry it. Also sweep unchecked task lines (`- [ ] T...`) in the plans of already-released minors, which are either completed-but-unticked or genuinely abandoned, and are indistinguishable until someone looks. If a file is unreachable, record the glob result and continue with what was found.

    This is a consistency repair, not a new duty: `[[implement-phase]]` gate 9.0 duty 2 already reconciles "this version AND every other `docs/**/known-gaps.md`", and this command already claims below to mirror that gate. Scoping step 1 to the current version is what made the claim false, and it is why deferred work accumulated silently across releases while every individual release reported a clean reconciliation. A per-version sweep can only ever report on the version least likely to have stale gaps.

    Expect the first widened run to surface a large backlog. That backlog is the finding, not a failure of the release: disposition it explicitly rather than re-deferring it wholesale, since an item deferred twice with no changed Reason is an item nobody has decided about.
2. **Full architecture refactor** via `[[project-refactor]]` (the empty-dir / duplicate / orphan / structure-complexity detectors) plus `[[docs-layout-refactor]]`, leaving a clean, intuitive layout.

    When this release changes a project instruction file or substantive instruction templates, review only the changed standing rules within this existing refactor step. Record each rule's named failure mode and a keep, make contextual, remove, or defer verdict in the release evidence. Compare before-and-after line counts and approximate token counts with the project's last available local instruction audit; if no baseline is available, say so explicitly. Do not run a full instruction audit for an unrelated release. Preserve trust-boundary, data-loss, security, accessibility, and verification safeguards; obtain the scope and concrete decisions required by the active plan before applying a contextual conversion or removal.

2a. **Generated-doc regenerate-and-fail-on-stale**: use the handbook refresh owner and its source/output map for every live output, including topic folders and native generators. Fail the release when generated output is missing or stale, or required content/rendered evidence is absent. Run this as the first content step after green integration prerequisites and before version mutation; governance numbering does not move it after a version bump. For Nexus-Hub, `python scripts/check_release_preconditions.py --pre-version` is the read-only evidence gate. Unchanged verified dependencies reuse final-phase output; missing trees or build sources are never a no-op. After version-dependent mutation, rebuild only affected documents and recheck final-byte evidence before release qualification. A known-gap note cannot waive a failed required handbook.
2a2. **Closed-minor archival report**: list every minor under `docs/releases/v<MAJOR>/v<MAJOR>.<MINOR>/` that is fully closed - its `known-gaps.md` explicitly states a finalized or closed Status and `**Open items**: 0`, has no contradictory `OPEN` marker, in-progress or open status, unchecked box, or `NI-`/`DF-`/`BG-`/`WN-`/`MT-`/`QG-` id under Open Items, and none of its plans carries an unchecked task line - yet still holds `plans/` or `comparisons/` in the active tree. Those two subtrees move to `docs/archives/`; `known-gaps.md` stays active so the next `/plan` reads it without a directory hop. For Nexus-Hub, `python scripts/check_docs_retention.py` produces this list; it is repo-internal tooling and is not installed, so in any other repository apply the same closure test by reading the files. A minor with no `known-gaps.md` has no closure proof and is not reported as closed. Self-gates to a silent no-op in a repository with no `docs/releases/` tree. The move itself belongs to `[[docs-layout-refactor]]`.

    **Under a minor record's `archive-minor` approval, archive; otherwise report and ask.** When the release closes a minor-scope run (`/implement vX.Y`) and that minor's run record carries `archive-minor`, run the "Archive a closed minor" procedure of `[[docs-layout-refactor]]` for that minor on the closing branch, dry run first, and quote both outputs:

    ```bash
    python ~/.nexus-hub/scripts/minor_close.py archive --minor vX.Y --dry-run
    python ~/.nexus-hub/scripts/minor_close.py archive --minor vX.Y --apply
    ```

    Expected: `ARCHIVED vX.Y <tree> -> docs/archives/vM/vM.m commit=<sha> ... newly_broken=0`. Any `REFUSED:` line (an open gap, an unreleased or unlisted plan, a live worktree, an unmerged branch touching the tree, a newly broken link, a locked directory) leaves the tree unmoved: report it, fix its cause, and never move the tree by hand. The procedure's closure test counts a verified migration as closed; which migrations verify is owned by the completion contract ("Minor gaps and archive"). Every other minor on the list keeps the rule below.

    **Report here; move under `[[docs-layout-refactor]]` with confirmation.** Relocating a directory tree and repairing its references is not something a release flow performs unattended without that recorded approval, so for any other minor this step surfaces the list and stops. The detector is deliberately conservative: an unparseable or ambiguous register and a minor with no register at all both read as OPEN, because a false "closed" archives live work while a false "open" costs one advisory line. Those two errors are not symmetric, which is why the check leans to the cheap one.

2b. **Living-reference snapshot**: snapshot living reference sources, including the source/output map, build inputs and verified outputs from `docs/handbooks/`, into `docs/archives/v<MAJOR>/v<MAJOR>.<MINOR>/` at release close, with handbooks under `docs/archives/v<MAJOR>/v<MAJOR>.<MINOR>/handbooks/`. Name every snapshot for the version its content describes, not the release that merely prompted the copy. Require last-phase evidence (`<version_dir>/development/<version>-last-phase-evidence.md`) when a plan is in flight.
3. **CI/CD create/update/optimize**: ensure the pipeline covers every change in the release and is optimized to reduce action minutes (path filters, concurrency cancel-in-progress, caching, gating expensive-OS/matrix jobs) while keeping comprehensive testing.
4. **Platform read-contract re-verification** via `[[platform-contract-verification]]`: for a distribution catalog whose installer targets multiple external AI platforms, re-verify each supported platform's CURRENT skill/command/rule/hook discovery format (via targeted web searches) so the next release is guaranteed to surface the catalog everywhere. The skill self-gates: it does real work only in a repo that ships `docs/policy/platform-read-contracts.md` + `scripts/lib/integrations/` (i.e. Nexus-Hub itself) and is a silent no-op in any other project, so the release flow stays generic. On drift it updates the machine-readable `docs/policy/platform-read-contracts.json` (mirrored into the `.md` table), the affected integration adapter, and both installers, adds a CHANGELOG note, and re-runs `scripts/verify_platform_contracts.py`. It then re-stamps the JSON's `meta.verified_for_version` (+ `last_verified`) to the release version. This last step is mandatory, not advisory: `scripts/check_platform_contract_freshness.py` (in `make validate` and CI) fails the release the moment the version is bumped past the stamped value, so the release cannot ship on a stale contract. Degrades gracefully offline (record 'unverified this cycle').

5. **Installer parity hard gate**: when a repository ships more than one installer, run its declarative cross-installer parity checker (for Nexus-Hub: `python scripts/check_installer_parity.py`) in the same governance pass as `[[platform-contract-verification]]`. The platform-contract skill proves where each host reads; installer parity proves every supported operating system delivers the same artifacts, platforms, named capabilities, and documented external-tool fallbacks. This step self-gates to a silent no-op in single-installer repositories. It is a HARD gate: a broken installer makes an entire operating system's release unusable, so parity failure must stop the release rather than ride as an advisory note.

5a. **Queued-plan impact review** via `[[plan-queue-assessment]]`: evaluate the state this release establishes against every still-open queued plan, and report which of them the release changed, naming the affected task lines. A release is the single largest step-change to the codebase that queued plans were written against, so it is the moment their assumptions are most likely to have gone stale. This step **reports; it does not edit a queued plan** - the finding is recorded so that plan's own next `/implement` re-assessment inherits it. A queue with nothing affected produces an explicit statement to that effect, never an omitted section, because an omitted section is indistinguishable from a skipped check. It self-gates to a silent no-op in a repository with no `docs/releases/*/*/plans/` tree. Enumerate with `python scripts/enumerate_plan_queue.py`; do not restate the classification or ranking rules, which that skill owns.

    The review MAY also surface a re-ordering recommendation. Acting on one is a **separate, explicitly confirmed** operation and never part of the release flow: see the renumber procedure in `[[plan-queue-assessment]]`. A release must not silently renumber a queued plan, because that rewrites version identity that merged pull requests and published documentation already reference.

6. **Model-prompting-profile staleness check** via `[[model-prompting-research]]`: report whether the per-model prompting profile layer still matches the live model roster. Like step 4 it self-gates, doing real work only in a repo that ships the profile layer (`catalog/skills/ai-development/model-prompting-research/assets/profiles-index.json`) plus `[[model-routing]]`, and is a silent no-op in any other project. It enumerates the live roster via `model-routing`'s `enumerate-models` helper, passes those ids to `scripts/check_model_prompting_freshness.py --advisory`, and on DRIFTED prints a one-line note naming the added or removed models plus an offer to run `/tune-prompting` before releasing.

    **This step is ADVISORY, and that is the opposite of step 4 by design.** Read the contrast before changing it. The platform read-contract MUST be re-verified for the release being cut, so step 4 hard-gates and a stale contract fails the build. Prompting freshness is different: models ship on the vendor's clock, so gating it would let a model released on a Tuesday wedge every Nexus-Hub release until someone ran a research swarm. Therefore this step:

    - **never blocks the release.** `--advisory` exits 0 on every path, including DRIFTED, a missing bundle, a corrupt index, and no live roster.
    - **never re-stamps a freshness marker to force a pass.** Only a real research run may write `meta.last_verified`; re-stamping it here would fake currency and is the one action that would make the check worthless.
    - **is never wired into `make validate` or CI.** `check_model_prompting_freshness.py` is deliberately absent from both, unlike its structural sibling `verify_model_prompting_profiles.py`, which IS a hard gate on the layer's shape.
    - **degrades to a logged no-op offline.** No web tool means print the reason and continue; the verdict is UNKNOWN, not a failure.

    A future editor who "fixes" this into a blocking gate will couple the release clock to the model-release clock, which is the exact failure this design avoids.

    **Non-blocking is not the same as skippable: ENUMERATE THE ROSTER FIRST.** `check_model_prompting_freshness.py` takes model ids as arguments and reports `UNKNOWN: no live roster supplied, so drift cannot be determined` when it gets none. Run with no arguments it therefore always "passes" while verifying nothing, and recording that UNKNOWN as a satisfied step is indistinguishable from never running it. So:

    - Enumerate the roster BEFORE invoking the check (the `model-routing` `enumerate-models` helper, or the vendor docs directly), and pass the ids: `python scripts/check_model_prompting_freshness.py --advisory <id> <id> ...`.
    - The step's acceptable terminal outcomes are **IN SYNC** or **DRIFTED**. UNKNOWN is acceptable only when web access genuinely failed, and then it must be recorded WITH that reason, not as a clean pass.
    - **Also refresh the model map, which is a DIFFERENT artifact.** This step grades the prompting-profile layer (`profiles-index.json`). The tier-to-id map lives in `catalog/skills/ai-development/model-routing/references/last-known-model-map.json` and is what a future `/plan` reads as its offline fallback. Nothing else in the release flow refreshes it. In v3.16.7 the profile layer was IN SYNC while the map sat 11 days stale across two releases, missing a Gemini release and a Cursor model, so checking one and assuming the other is the observed failure. Refresh both, validate the map with `model-map.py validate <path>`, and record any tier-placement judgment as a judgment.

    Both artifacts stay non-blocking on the release itself; what changed is that the step must now produce a verdict rather than a shrug.

6.5. **Plan worktree integration and teardown**: an active minor controller or active worker kept by the cleanup executor remains available until a supported handoff or final minor cleanup; report the exact `KEEP` reason. Never override a `KEEP`, rewrite signed roots, or delete active work to force teardown. This narrow minor-run exception follows `implement-phase/references/completion-contract.md`: only cleanup predicates may wait past ordered member release, and final minor completion still requires cleanup. For all other eligible plan worktrees, when the release closes a plan that ran in its own worktree (the default since v4.12.1, see `[[implement-phase]]`), confirm the worktree is fully integrated and then removed, before the release commit. Three checks in order, each fail-closed. First, the plan branch is **fully merged** into the integration branch: it appears in `git branch --merged <base>` and `git log <base>..<branch>` is empty. Second, the worktree has **no uncommitted or untracked work**: `git -C <worktree> status --porcelain` is empty, and a non-empty result stops the release rather than being force-removed. Third, once both hold, the worktree is removed via `[[using-git-worktrees]]`, its directory and branch are deleted, `git worktree prune` runs, and `git worktree list` no longer shows the path. Quote the result. This step exists because the cost of parallel plans is otherwise permanent: ten shipped plans leave ten stale checkouts, each pinning objects, each editable by mistake, and each indistinguishable from the real repository at a glance. Self-gates to a silent no-op when the release closed no worktree-backed plan. Never remove a worktree before its merge is green and merged, and never with `--force` past a dirty tree; both convert unfinished work into deleted work.

7. **Capability usage gate**: when the release introduces or materially changes an OPT-IN capability, workflow, managed skill, or host surface, the release notes MUST carry five elements for each affected surface. Shipping a switch without teaching the user how to operate it is how an opt-in surface becomes either unused or over-trusted.

    | # | Element | What it must state |
    |---|---|---|
    | 1 | **Activation** | The exact opt-in mechanism, verbatim and copy-pasteable: the env var and its accepted values, the installer flag in both shells, or the file the user must create. |
    | 2 | **Validation** | A minimum runnable command that reads back whether activation actually took effect, so the user confirms rather than assumes. |
    | 3 | **Rollback** | The exact disable / uninstall / revert path, including what activation already wrote and whether turning it off removes those artifacts. |
    | 4 | **Authority boundary** | What activation does NOT grant - the privilege, data access, or scope a user might reasonably infer from the feature's name but that turning it on does not confer. |
    | 5 | **Documentation link** | A canonical versioned link to where the surface is documented in full. |

    **Element 4 is the one most often skipped and the one whose absence does the most damage.** Elements 1 through 3 fail loudly: a user who cannot activate a surface, cannot verify it, or cannot turn it off finds out immediately. An unstated authority boundary fails silently, by letting a user over-trust a surface they enabled - which is the failure mode with no error message.

    Nexus-Hub ships an unusually high density of these surfaces, so the gate is grounded in real ones rather than stated abstractly. Use them as the worked examples:

    - `NEXUS_HUB_COPILOT_SKILLS` - off by default; writing `.github/skills/` is commit-visible, which is exactly the kind of consequence element 4 exists to surface.
    - `--enterprise` / `-Enterprise` - the installer flag gating the Gemini CLI integration, and a case where activation differs per shell, so element 1 must give both forms.
    - `NEXUS_DISABLED_HOOKS` and `NEXUS_HOOK_PROFILE=minimal` - per-session hook suppression, where element 4 must be explicit that suppressing a guardrail hook does not make the underlying action safe.

    **Scope it tightly.** The gate applies ONLY to opt-in surfaces, never to every changed line, and it is not a checklist to run against the diff. A release that changes no opt-in surface satisfies the gate with one explicit declaration in the release notes ("This release changes no opt-in capability, installer flag, or host surface"), which is deliberately one line of work: an already-long release flow earns no ceremony, and an explicit no-change statement is what distinguishes "checked and none applied" from "never checked".

    **Mechanical support is MANDATORY and runs with `--strict` (promoted v3.16.8).** Run `python scripts/check_release_capability_docs.py <notes-file> --strict --surface <name>` (repeat `--surface` per changed opt-in surface), or `python scripts/check_release_capability_docs.py <notes-file> --strict --expect-no-optional-capability-changes` for a release with none. Extract `<notes-file>` from the finalized `## [X.Y.Z]` CHANGELOG section, which is the same text the GitHub Release body uses, so the check grades what actually ships.

    The promotion condition this command file already stated has been met, so it is recorded rather than left implicit. In v3.16.7 the gate was satisfied by a hand-written declaration reading "introduces no NEW opt-in capability, ..." -- semantically exact, and matching none of the checker's patterns, because the word "new" sits between `no` and `opt-in`. The checker was never run, so nothing caught it, and the release shipped in the same evidentiary state as one where the gate had been skipped. That is precisely the false CLEAR the gate exists to prevent, and it is why the checker is no longer optional: a declaration a human accepts and a machine cannot see provides no evidence.

    Wording that satisfies the no-change form: `changes no opt-in capability`, `no opt-in capability`, `no opt-in surface`, `no applicable opt-in`, or `no optional capability changes`. Detection is marker-based rather than prose-inferring: each surface declares its five elements as labeled lines (`Activation:`, `Validation:`, `Rollback:`, `Authority:`, `Docs:`) or as a Markdown table row, because a checker that guessed at free text would produce confident false passes.

**Rendered-artifact and generated-source gate**: every generated `.html` this release ships passes the `rendered-artifact-verified` gate, which also asserts that generated regions have a single source of truth and that line endings are unchanged from baseline. The procedure and the reasoning behind both live with their owner, `[[document-to-interactive-html]]`; this dispatcher only states that the gate runs.

7. **Unicode-hygiene gate on release artifacts (BLOCKING)**: sanitize what this release actually ships, before it is committed.

    ```bash
    python scripts/validate_unicode_safety.py --strict --fix --root . --path CHANGELOG.md --path README.md --path docs/releases/v<MAJOR>/v<MAJOR>.<MINOR>/
    ```

    Add one `--path <file>` for any `RELEASE_NOTES` file the repo keeps. Five rules govern it:

    - **A residual non-zero exit AFTER the fix BLOCKS the release commit.** Exit 1 means a finding survived automatic repair (a character with no mechanical ASCII replacement); exit 2 means a target was missing, unreadable, or not valid UTF-8. Neither is a warning to note and move past.
    - **Scope it to release-cycle artifacts, never the whole repository.** Archived documentation carries over a thousand grandfathered warnings (the `WN-v23-3` lineage) that a repo-wide `--fix` would mass-rewrite, burying the release's real content in an enormous unrelated diff. The gate covers what this release ships, not what it inherited.
    - **Run it BEFORE the supply-chain manifest regeneration**, so the manifest always hashes post-sanitize bytes. Today's artifact list sits outside the manifest's roots (`catalog/`, `templates/`, `scripts/`, `data/`), which makes the ordering harmless right now; fixing the order anyway makes correctness a property of the flow rather than a coincidence that a future scope change would quietly break.
    - **It composes with CI rather than duplicating it.** CI keeps its repo-wide DETECT pass (warnings allowed, errors fail). This gate is earlier (pre-commit, so nothing ships and gets caught afterwards) and stricter (it promotes punctuation to errors and repairs it) over the narrow set a release publishes.
    - **The one-time historical normalization is already done (v3.16.8).** A changelog is a single file holding both the new entry and all past ones, so file-level scoping cannot spare its history: the gate's first run rewrote 7 non-ASCII dashes in already-released `CHANGELOG.md` sections. That was performed deliberately and once, in the release that introduced this gate, and is recorded in its changelog entry. Every subsequent run is a no-op on history, so a future release seeing a large `CHANGELOG.md` diff from this gate should stop and investigate rather than accept it.

This mirrors the `implement-phase` final-phase gate - `/implement` hands off to `/update release` on a plan's last phase - so the same refactor + known-gaps + CI/CD + platform-contract + installer-parity + prompting-staleness + capability-usage work runs whether the release is reached through `/implement` or invoked directly.

## Next-plan handoff (after the release is published)

During an active minor run, return to the existing implement-phase coordinator after each member release. Resume or refill its admitted workers within their existing parent approval and aggregate limits. Treat the queue selector below as a hint only: never start a second standalone implementation run for a member governed by that active minor. Independent implementation can continue while publication and release remain sequential.

A released plan leaves the queue in a state only the repository knows. Close the
release by printing the handoff so the next session starts with a command rather
than an investigation:

```bash
python ~/.nexus-hub/scripts/plan_status.py --next
```

It reports the next plan with open tasks AT OR ABOVE the released version, the
copy-paste `/implement <version> in-full` command, and ONE tier and effort level.

**One recommendation, and it is the maximum rather than the average.** `in-full`
executes every phase in a single invocation, so the setting must carry the
HARDEST phase in the plan. A phase-by-phase breakdown would be correct advice
for a command nobody is running, and the modal value would under-provision the
phase most likely to need the headroom.

The per-platform rows come from the plan's own dated `## Current model map`. The
script never invents a model id: an absent or stale map is reported as such,
because a confidently wrong id is worse than none. Cursor, OpenCode and Copilot
have no scriptable model switch, so those are set in the picker before starting.

The version floor matters. Plans from shipped cycles keep unticked tasks - some
predate the checkbox convention, others were closed without anyone ticking them
- so an unfiltered scan proposes archaeology. The first version of this selector
offered v3.0.0 while the repository sat at v4.11.0.

## Release closing output

The message that closes a `release`-scope run uses the Completed / Verified / Open / Next shape from `catalog/style-guides/agent-communication.md`: **Completed** names the version shipped and the surfaces bumped; **Verified** carries the gate results (validate, tests, version-sync, capability-docs, contract freshness) and the published tag and Release URL; **Open** lists any hold condition, deferred gap, or advisory that did not block; **Next** states the follow-on action or that there is none. Link the finalized `## [X.Y.Z]` CHANGELOG section instead of inlining it, since that section is already the Release body. Skill: `[[agent-communication]]`.

## Notes

- This command replaces `/update-documentation`, `/update-devlog`, `/generate-devlog`, `/generate-readme`, `/update-gitignore`, `/update-version`, `/generate-changelog`, `/generate-commit-message`, `/refactor-docs`, and `/refactor-project` (removed in v3.2.0).
- `/commit` is retained as a permanent convenience alias forwarding to `/update commit` (high-frequency mid-dev use).
- Keep this dispatcher thin. The update procedures live in the retained skills; this file owns only scope resolution, the release sequence, and the version-sync / config-repair contracts above.
