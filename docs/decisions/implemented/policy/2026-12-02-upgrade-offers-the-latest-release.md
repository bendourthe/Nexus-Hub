# Decision: Plain `nexus-hub upgrade` offers the latest release on a release install

Status: implemented - amends the pinning rule of `2026-09-05-verifiable-pinnable-installs.md`; `nexus-hub upgrade` moves a release install to the newest release tag, and only a version chosen with `--ref` is treated as a deliberate lock

## Problem

Since v4.7.0 the bootstrap writes `~/.nexus-hub/PINNED_REF` for every release-tag install, and `nexus-hub upgrade` refused (exit 3) on any install with that marker. `upgrade --latest` installs the newest release tag, so it wrote the marker again: an install that once came from a tag needed `--latest` on every upgrade, forever. The owner hit this on two computers in v4.15.16 and reported that plain `nexus-hub upgrade` should install the latest version. The marker could not tell a version chosen on purpose from one reached by a routine upgrade.

## Decision

- **Plain `upgrade` offers the newest release.** On a release install it moves to `v<latest>` through the same verified tarball path, after the existing y/N prompt. Amended in v4.15.18: an install with no lock marker moves to `v<latest>` too, instead of re-downloading `main` (see "v4.15.18 amendment").
- **Only `--ref` records a deliberate lock.** After a successful `upgrade --ref <tag>`, the CLI adds a second line, `explicit`, to `PINNED_REF`. Markers without it (every marker written before v4.15.17, and every routine move) are not deliberate.
- **A deliberate lock is never moved without a person.** The prompt names the lock first; `upgrade --yes` refuses it (exit 3) and names `--latest`, which moves it unattended.

## Alternatives considered

- **Keep refusing every release install.** Rejected: the refusal fired on installs nobody locked, and `--latest` re-created it, so the guard taught users to always type the flag, which protects nothing.
- **Refuse only deliberate locks, and make each existing install run `--latest` once more.** Rejected by the owner: existing markers cannot be told apart, so every user would hit the refusal one more time for a lock they never chose, while the y/N prompt already gives a deliberate lock its confirmation.
- **Move a release install to the `main` branch.** Rejected: it would leave the verified tarball path for an unverifiable branch archive, the trade the original decision declined.

## Consequences

- A user who locked an install with `-Ref` on the first install (not through `upgrade --ref`) is treated as not deliberate: plain `upgrade` offers to move it, and the prompt shows the lock. `upgrade --ref <tag>` records the lock on purpose.
- Automation that runs `nexus-hub upgrade --yes` on an install locked with `--ref` still stops with exit 3, as before.

## v4.15.18 amendment

The owner's laptop had no `PINNED_REF`, so the v4.15.17 upgrade downloaded `main` with the warning `unverified 'main' tarball (no published checksum)` while the other computer took the verified release. Without a marker the install never gained one, so every later upgrade repeated the unverified download. From v4.15.18, plain `upgrade` re-runs the bootstrap on `v<latest>` for every install; the bootstrap then writes the marker. The download choice is made by the CLI already installed, so an unmarked install still takes `main` once, on the upgrade to v4.15.18, and the verified tag from then on. An install that tracked a branch on purpose uses `nexus-hub upgrade --ref <branch>`.

Alternative considered: keep following `main` for unmarked installs and only warn. Rejected, because an unmarked install is almost always a first install made before v4.7.0 or from the one-line bootstrap's default, not a deliberate branch choice, and the warning repeats on every upgrade without making the download verifiable.
