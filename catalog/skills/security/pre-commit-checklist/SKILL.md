---
name: pre-commit-checklist
description: Implement automated pre-commit quality checks including linting, formatting, type checking, tests, security scans, and commit message validation. Use when establishing team coding standards, preventing credential leaks, enforcing conventions, or implementing shift-left security.
summary_l0: "Implement pre-commit hooks for linting, security scanning, and commit validation"
overview_l1: "This skill implements automated pre-commit quality checks including linting, formatting, type checking, tests, security scans, and commit message validation. Use it when establishing team coding standards, preventing credential leaks, enforcing conventions, or implementing shift-left security. Key capabilities include pre-commit hook configuration, linter and formatter integration, type checking gates, test execution on staged files, secret detection and prevention, commit message convention enforcement (conventional commits), and multi-language hook orchestration. The expected output is a configured pre-commit setup with hooks for code quality, security, and convention enforcement. Trigger phrases: pre-commit, commit hooks, pre-commit checklist, credential leak prevention, commit validation, coding standards, shift-left security, git hooks."
---

# Pre-Commit Security and Quality Checklist

Implement comprehensive automated pre-commit quality checks that validate code before it enters version control. Prevent defects, security issues, and policy violations by catching problems at commit time through linting, formatting, type checking, unit tests, security scans, and commit message validation.

## When to Use This Skill

Use this skill when you need to:

- Establish quality gates before code enters version control
- Prevent committing secrets or sensitive data
- Enforce code style and formatting standards
- Run fast unit tests before each commit
- Validate commit message conventions
- Detect common security issues early
- Ensure type safety before commits
- Maintain consistent code quality across team
- Reduce CI/CD pipeline failures
- Implement shift-left security practices

**Trigger phrases**: "pre-commit hooks", "git hooks", "commit validation", "prevent secrets", "enforce formatting", "lint on commit", "husky setup", "pre-commit framework"

## What This Skill Does

### Core Capabilities

- **Git Hook Setup**: Install and configure pre-commit hooks
- **Code Formatting**: Automatic formatting enforcement
- **Linting**: Style and quality validation
- **Type Checking**: Static type verification
- **Unit Testing**: Fast smoke tests before commit
- **Security Scanning**: Detect secrets and vulnerabilities
- **Commit Message Validation**: Enforce conventions
- **File Size Checks**: Prevent large file commits
- **Merge Conflict Detection**: Catch unresolved conflicts

### Language Support

| Language | Formatting | Linting | Type Check | Security |
|----------|------------|---------|------------|----------|
| Python | Black, autopep8 | Flake8, pylint | mypy, pyright | bandit |
| JavaScript | Prettier | ESLint | TypeScript | eslint-security |
| Java | google-java-format | Checkstyle | - | SpotBugs |
| C# | dotnet format | StyleCop | - | Security Code Scan |
| Go | gofmt | golint | staticcheck | gosec |
| C/C++ | clang-format | clang-tidy | - | cppcheck |

## Prerequisites

- Git repository initialized
- Package manager for target language(s)
- Bash or PowerShell (for hook scripts)
- Development environment with command-line access

## Instructions

### Step 1: Choose Pre-Commit Framework

Full walkthrough: [step-1-choose-pre-commit-framework.md](references/step-1-choose-pre-commit-framework.md) (load this step when you reach it).

### Step 2: Configure Language-Specific Checks

Full walkthrough: [step-2-configure-language-specific-checks.md](references/step-2-configure-language-specific-checks.md) (load this step when you reach it).

### Step 3: Implement Secret Detection

Full walkthrough: [step-3-implement-secret-detection.md](references/step-3-implement-secret-detection.md) (load this step when you reach it).

Users who explicitly want a fast local secret-prevention hook may add gitleaks to that hook set. `security-review` owns full repository and history audit scope and the schema-v2 scanner receipts. Do not copy that recipe here, never auto-install gitleaks, do not add it as a Nexus-Hub repository dependency, and do not fall back to a hosted secret-scanning service.

### Step 4: Configure Commit Message Validation

Full walkthrough: [step-4-configure-commit-message-validation.md](references/step-4-configure-commit-message-validation.md) (load this step when you reach it).

### Step 5: Configure Fast Unit Tests

Full walkthrough: [step-5-configure-fast-unit-tests.md](references/step-5-configure-fast-unit-tests.md) (load this step when you reach it).

### Step 6: Configure File Size and Type Checks

Full walkthrough: [step-6-configure-file-size-and-type-checks.md](references/step-6-configure-file-size-and-type-checks.md) (load this step when you reach it).

### Step 7: Complete Multi-Language Configuration

Full walkthrough: [step-7-complete-multi-language-configuration.md](references/step-7-complete-multi-language-configuration.md) (load this step when you reach it).

### Step 8: Team Adoption and CI/CD Integration

Full walkthrough: [step-8-team-adoption-and-ci-cd-integration.md](references/step-8-team-adoption-and-ci-cd-integration.md) (load this step when you reach it).

## Pre-Push Size Guard

A large file is cheap to stop before a push and expensive after it: deleting it in a later commit leaves it in history. The Nexus-Hub installers put a git `pre-push` hook in place for this. The hook file `pre-push` (in `~/.git-templates/hooks/`) owns what it checks; this section covers using it.

**What it refuses:** a push that would add a file larger than 10 MiB to the remote. It names each path and its size, and nothing is pushed. Removing the file in a new commit is not enough, because the earlier commit is still pushed.

**Variables:**

- `NEXUS_PUSH_MAX_BLOB_BYTES`: the per-file limit in bytes (default `10485760`).
- `NEXUS_PUSH_ALLOW_LARGE=1`: push anyway, for a file that belongs in the repository. The files are still listed.

Bypass one push:

```bash
NEXUS_PUSH_ALLOW_LARGE=1 git push
```

```powershell
$env:NEXUS_PUSH_ALLOW_LARGE = '1'; git push; Remove-Item Env:NEXUS_PUSH_ALLOW_LARGE
```

**Add it to a repository cloned before installation:** run `git init` inside it. This copies the missing hook and never overwrites one that exists. If the repository already has its own `pre-push` hook, call the guard from that hook. In a Git LFS repository, git-lfs's own hook is usually there already; you can replace it with the guard (`cp ~/.git-templates/hooks/pre-push .git/hooks/pre-push`), because the guard also runs `git lfs pre-push`. A clone keeps the copy it was given, so use the same `cp` to update one.

**Remove it:** delete `~/.git-templates/hooks/pre-push` (the installer adds it again on the next run) and `.git/hooks/pre-push` in each clone. In a Git LFS repository, then run `git lfs update` to restore the git-lfs hooks.

If you already had your own `pre-push` file in the template directory, the installer leaves it unchanged and says so; new clones then get your hook and no size guard.

### Limits

- **Per clone.** The hook arrives through the git template directory, so it applies to repositories cloned or initialized after installation. Older clones need the step above.
- **`git push --no-verify` skips it.** It guards against accidents, not against intent.
- **Client side only.** A server-side `pre-receive` hook would be authoritative, but Bitbucket Cloud does not offer them and GitHub offers them only on Enterprise Server, so a client hook is the best available on those hosts.
- **Repository `core.hooksPath`.** A repository that sets its own hooks folder (some hook managers do) does not run it.
- **Per file.** Many files that are each under the limit still pass.
- **What the destination already has.** The hook trusts the tracking refs of a remote whose push and fetch URLs match. After you point a remote at a new, empty URL, or a branch is deleted on the server while your tracking ref remains, content those refs cover is not re-checked. Run `git fetch --prune` after such a change. When the hook does ask the destination, it has no time limit of its own; `NEXUS_PUSH_ALLOW_LARGE=1` skips the question.
- **Git LFS.** Because the guard is already there, git-lfs cannot add its own hooks, and `git lfs install` or `git lfs update` run inside the repository report `Hook already exists: pre-push` and exit with an error. Nothing is lost: the guard uploads LFS content itself. In setup scripts use `git lfs install --skip-repo`. Do not use `--force`, which replaces the guard without saying so. The git-lfs hooks used for file locking are not installed (`git lfs update --manual` prints them).

### CI Backstop

A CI step can catch what a skipped hook let through. It runs after the push, so it stops the merge but cannot keep the object off the remote. It needs full history (not a shallow clone):

```bash
set -euo pipefail; limit=10485760; base=origin/main   # base: the branch the change merges into
big=$(git rev-list --objects "$base"..HEAD |
  git cat-file --batch-check='%(objecttype) %(objectsize) %(rest)' |
  awk -v max="$limit" '$1 == "blob" && $2 + 0 > max')
[ -z "$big" ] || { printf 'Files over %s bytes:\n%s\n' "$limit" "$big"; exit 1; }
```

Nexus-Hub does not ship a workflow for this: it cannot enforce CI in your repository, and one file per CI provider would be four things to maintain for five lines you can paste.

### Why There Are Two Size Guards

`large-file-guard` and the pre-push guard answer different questions. Do not merge them; whichever survived would silently lose the other's behavior.

| Property | `large-file-guard` | Pre-push size guard |
|---|---|---|
| Trigger | Agent is about to use the `Write` tool | `git push` |
| Scale | 500 lines or 50 KB | 10 MiB per file |
| Behavior | Warns, never blocks | Refuses the push |
| Covers | Files an agent writes | Every push by any person or tool |

## Common Pitfalls and Solutions

Detailed guidance lives in [common-pitfalls-and-solutions.md](references/common-pitfalls-and-solutions.md) (load on demand).

## Common Rationalizations

| Rationalization | Reality |
|---|---|
| "CI already runs these checks, so pre-commit hooks are redundant" | A secret pushed to a branch is already in git history and the remote by the time CI fails; pre-commit is the only gate that stops the credential from ever leaving the developer's machine. |
| "I will just use --no-verify this once to unblock myself" | A high `--no-verify` rate is the signal that the hooks are too slow or too noisy; routinely bypassing them defeats the gate entirely, so the fix is to tune the hooks, not to skip them. |
| "Running the full test suite on every commit guarantees quality" | A 30-second-plus pre-commit hook trains developers to bypass it; only fast smoke tests (under 10 seconds) belong here, with the comprehensive suite offloaded to CI. |
| "The hooks are configured, so every developer is protected" | Hooks live in `.git/hooks` and are not cloned; a new team member who skips `pre-commit install` has zero protection, which is why CI must enforce the same checks as a safety net. |

## Verification

- [ ] `.pre-commit-config.yaml` exists in the repository root and `pre-commit install` has run (a hook exists at `.git/hooks/pre-commit`)
- [ ] A secret-detection hook is configured with a committed baseline (e.g. `.secrets.baseline`)
- [ ] The full hook set passes on a clean tree: `pre-commit run --all-files`
- [ ] A commit-msg hook enforces the convention: `pre-commit install --hook-type commit-msg` has run
- [ ] CI runs the same checks as a safety net (a `pre-commit run --all-files` step exists in the pipeline)
- [ ] Total pre-commit run time on a typical change is under 30 seconds

## Related Skills

- [[dependency-security-audit]] -- dependency vulnerability scanning that can run as a hook
- [[code-commit-workflow]] -- git commit conventions the commit-msg hook enforces
- [[security-review]] -- deeper security audit beyond the fast pre-commit gate. It owns full-repository and history secret-scan receipts. This skill may point at gitleaks as an optional local hook for users who explicitly want fast secret prevention; do not auto-install that hook, do not copy the full `security-review` gitleaks recipe, and do not add gitleaks as a Nexus-Hub dependency.
- [[code-quality]] -- code quality assessment the linting hooks support

## Additional Resources

Detailed guidance lives in [additional-resources.md](references/additional-resources.md) (load on demand).
