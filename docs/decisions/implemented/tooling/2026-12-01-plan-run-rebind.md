# Decision: One-plan run records can be rebound to a new session, branch and start commit

Status: implemented - `record rebind` moves a schema-1 record to the capturing session, optionally to one other branch with a proven start commit, from a genuine captured decision, never deleting a record

## Problem

A one-plan run started in one host session and continued in another could not be carried over. `record resume` loads the record through the integrity check, so a record whose plan was edited reads `BLOCKED: record-tampered` and cannot be resumed, while `record amend-plan` (the repair for that state) requires the record's own session. The only exit was `record retire` plus a new `record create`, whose new `start_head` made 128 of 138 finished tasks read `unmet`, because a task is met only when a commit after the start touches its path. When the integration branch was later rewritten upstream and the work replayed on a new branch, the saved branch no longer existed and the saved start commit was not in the new history.

## Decision

`record rebind` (render, consume, `--dry-run`) is one captured decision that:

- adopts the record into the session that captured the paste, through the existing continuation machinery, and appends one `rebinds` entry signed under `nexus-native-rebind-v1`;
- verifies the signature and the signed histories but not the plan hash, so the plan amendment can follow from the new session;
- optionally re-targets the saved push, merge and cleanup approvals to one other branch that is checked out, named explicitly, not protected and not claimed by another live run, in the same repository and push remote;
- maps the signed start commit onto the current history only with an exact-tree proof anchored on the live tip of the target branch at the signed push URL (`git ls-remote` in a private scratch folder under the runs directory, pinned with `GIT_DIR` and `GIT_CEILING_DIRECTORIES` so no enclosing repository is discovered, with no system config and a temporary global config holding only the caller's credential helpers for that host, never `origin`'s fetch URL and never `gh`), taking the newest match only when it descends from every other match, re-verified on every check, with `--replay-of` adding exact per-commit replay evidence; task credit is counted over `HEAD ^mapped ^signed-start` so a mapping never credits work inside the signed start's own history;
- revives a retired record from a copy, refusing completed sources, the same run live or completed elsewhere, and a newer record owned by another session.

Every check and `record authorize` read the last rebind's branch, so the old branch stops being authorized and the new one starts. A source is selected by the signed `approvals.plan`, refused when its signed release version or tag disagrees with the plan, when a longer same-run copy contains it, and a completed or foreign-session newer record is never displaced. Approvals, nonce, creation time, cleanup scope, blockers, pause, plan amendments and the signed start commit are never rewritten. A rebind never writes `completed`, marks a task, accepts evidence or clears a blocker. The mapped start changes only where task credit starts counting; a start that cannot be verified makes ticked tasks read `cannot-verify`.

## Alternatives considered

- **Retire and create again.** Already possible, and the cause of the problem: the new start head discards the credit of work done before it.
- **Let `resume` load a tampered record.** Widens the one command that clears a pause and would adopt a record whose plan binding is broken without a separate, visible decision.
- **Rewrite `approvals.source_branch` and `start_head` in place.** Both are inside the signed payload, so the original authority and its baseline would be lost; an append-only history keeps both.
- **Trust a start commit the owner names.** A named commit is only as good as the owner's attention; the exact-tree proof ties it to the signed baseline and to reviewed history.
- **A proof over only the task paths' content.** Rejected by the maintainer for this change: other files may differ, so equivalence would not hold.
- **Move the retired record back (revive in place).** Loses the evidence that it was retired and lets one record exist in two states; copying keeps the original byte for byte.
- **Anchor through `git ls-remote origin`.** The fetch URL can be redirected to a repository the agent controls while the push URL stays approved.
- **Drop every caller setting including helpers.** Used in the second review round; it made private https remotes unusable, and helpers cannot redirect a query.
- **Anchor through `gh api`.** Used in the first review round; `gh`'s configuration (a socket or config directory) can be redirected by the caller, so the isolated `git ls-remote` on the signed push URL replaced it.
- **Default to the checked-out branch.** A session-only adoption from the wrong checkout would silently change the branch; the branch change is opt-in.

## Consequences

- A helper without the rebind protocol reads a rebound record as `record-tampered` (fails closed), so the four completion scripts must be installed together.
- The proof is as strong as the external protection of the target branch, which the contract treats as a verified repository setting.
- When an upstream rewrite changed file content, no automatic proof exists and the rebind refuses with `rebind-start-unproven`.
- The new branch is protected from cleanup while the run is live, but is not added to the saved cleanup scope.
- The pre-existing over-credit for a start that is not an ancestor was fixed separately (task checks read `cannot-verify`).
- Credential helpers are the one piece of caller configuration the anchor query keeps, because a helper can supply a user name and a login phrase but cannot change the URL, and TLS still authenticates the signed host; a private https remote therefore works. A remote whose credentials are not supplied by a helper (a token in the URL, an extra HTTP header) cannot be anchored; an ssh remote works through the ssh agent.
- A retired run cannot reopen a plan whose newer run completed (`rebind-plan-completed`).

## Addendum: merge-twin start proof

A start commit taken from a release-source line has no equal-tree commit on a rewritten develop, so the first proof refused with `rebind-start-unproven`. `merge-twin` adds a second proof, tried only after equal-tree finds nothing and only with `--replay-of`: the old branch's single first-parent merge M, the exact-tree twin D' of M's second parent on the anchored target, and a tree-for-tree match of the new commits after D' with M and the old commits after it. The mapped start is D'. The same anchor rules apply to D' (isolated `ls-remote` of the signed push URL, fetched, no fallback), D' must be unique, and every comparison is an exact tree id, so a start cannot be mapped to an unrelated commit.

Alternatives considered:

- Replay the eight pre-merge commits one by one: rejected, they conflict because the old develop changed the same files, which is why they were carried as one exact-tree commit.
- Accept a twin without the old branch (tree match only): rejected, a tree match alone cannot show the start belongs to this run's history.
- Pick the newest candidate when several twins exist: rejected, `equal-tree` may pick the newest because it can only credit fewer tasks; here the choice moves the whole counted range, so it refuses instead.
- Let the owner type a start commit by hand: rejected, it is unproven authority.

## Follow-ups

- Open, not part of this change: every other gate that shells out to `gh` (`_gh_json` and the cleanup executor) inherits the caller's environment, so a caller can redirect `gh` with `GH_CONFIG_DIR`, a unix socket setting or a proxy. Hardening the shared `_env()` for all `gh`-based gates (a fixed config directory, no proxy or socket variables) needs its own change and tests. The rebind anchor does not depend on `gh`.
- Open: the isolated anchor query keeps `PATH`, `HOME`, `USERPROFILE`, `LOCALAPPDATA`, `APPDATA` and the ssh agent socket so git, ssh and credential helpers (Git Credential Manager keeps its store under `LOCALAPPDATA`) can run; a hostile `PATH`, home directory or ssh configuration is out of scope here, as it is for the push-route check. `TEMP`, `TMP` and `TMPDIR` are not passed on: a caller's temporary folder inside a repository with an `insteadOf` rule used to let git discover that repository and follow the rewrite, so the scratch folder is created under the runs directory instead.
