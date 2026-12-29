# Decision: A client-side pre-push size guard, installed through the git template directory

Status: implemented - a push that adds a file over 10 MiB is refused by a `pre-push` hook that both installers put into `~/.git-templates/hooks`

## Problem

A large file is cheap to stop before a push and expensive after it. Deleting it later leaves it in history, a rewrite changes every commit hash, and on Bitbucket Cloud objects pushed to a pull request stay on the server. A consumer repository reached 2.4 GB of a 4 GB hard limit this way while a full clone of it was under 20 MiB. The existing `large-file-guard` only advises, at agent write time, about files over 50 KB.

## Decision

- **A git `pre-push` hook, not an agent hook,** so every person and tool is covered. `catalog/hooks/pre-push` (bash, git and awk) and `pre-push.ps1` share one contract and one set of messages.
- **Per file, 10 MiB, strictly larger is refused.** The largest file either measured repository has tracked is 4.1 MiB. `NEXUS_PUSH_MAX_BLOB_BYTES` changes the limit; `NEXUS_PUSH_ALLOW_LARGE=1` lets one push through.
- **Only what the destination lacks.** Candidates come from the pushed range; before refusing, the hook asks the destination for its refs (`git ls-remote`) so a revert, a cherry-pick or a tagged release is not refused.
- **Fail open.** A hook defect warns and lets the push go. The deliberate non-zero exits are a refusal and a failed Git LFS upload.
- **The guard runs Git LFS.** A repository has one `pre-push` file, and git-lfs cannot install its own over ours, so the guard runs `git lfs pre-push` itself.
- **Never overwrite a user's hook.** The installers replace only a file that carries the guard's own tag.
- **Windows gets the bash file,** because Git for Windows runs `pre-push` through `sh` and never a `.ps1`.

## Alternatives considered

- **Extend `large-file-guard`.** It fires on the agent's `Write` tool, is non-blocking by construction, and never sees a person's push.
- **A server-side `pre-receive` hook.** Authoritative, but Bitbucket Cloud does not offer it and GitHub offers it only on Enterprise Server.
- **A CI workflow per provider.** Runs after the object has reached the remote, and Nexus-Hub cannot enforce CI in a consumer repository. The skill documents a five-line check instead.
- **A cumulative push-size limit.** Refuses a legitimate large refactor and does not describe the failure, which is one large object.
- **A 5 MiB limit.** Only 1.2 times the largest legitimate file; one dependency upgrade would refuse a good push and teach `--no-verify`.
- **Global `core.hooksPath`.** Would replace every repository's own hooks and collide with the attribution guard, which already owns that setting.
- **Not chaining Git LFS, and documenting it.** Rejected: pushes would succeed while large files were never uploaded.

## Consequences

- In a repository that received the hook, `git lfs install` and `git lfs update` report `Hook already exists: pre-push` and exit with an error; `git lfs install --force` silently replaces the guard. The git-lfs file-locking hooks are not installed.
- The guard applies to clones made after installation, does not run where a repository sets `core.hooksPath`, and `git push --no-verify` skips it. It is not a security control.
- A push with candidate files makes one extra `git ls-remote` call, with no time limit of its own. If it cannot be answered, the candidates are refused; the bypass variable skips the call.
- Tracking refs are trusted for a remote whose push and fetch URLs match, so a remote repointed at an empty repository, or a branch deleted on the server but still tracked locally, can let content through.
- A clone keeps the hook copy it was given; fixes reach existing clones only when copied.
