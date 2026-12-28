# Decision: Vendor features use three layers, and code patches run only on qualified builds

Status: implemented - effort, Fast mode, Refresh and Restart use official controls first, a wrapper process second, and code patches last; a patch runs only on a build named in the list shipped inside the extension, always leaves a receipt, and can always be undone.

## Problem

The Nexus-Hub Settings extension adds live effort, Fast mode, Refresh and Restart to Codex, Claude Code and Cursor. Until v4.15.20 it did this mostly by editing the vendors' installed files, and it did so in ways the user could not see or reverse:

- It patched any unknown future build by searching for text patterns, before that build first ran.
- It kept the original bytes without a record of which file they belonged to, and the product had no restore.
- It rewrote Cursor's integrity checksum.
- Its wrapper process ran on Windows only and remembered one vendor binary path, so a vendor update broke it.
- The Claude usage monitor used Claude Code's one-time refresh token and wrote the result into Claude Code's credential store, which could sign the user out.

On 2026-12-02 the maintainer met three failures from this design in one session: a Refresh button that did nothing, a vendor process that pointed at a folder an update had removed, and no way to put the vendor files back. Vendors publish new builds several times a week, so a design that guesses at unknown builds fails often and fails silently.

## Decision

Every feature is delivered by the most stable layer that can deliver it. The mapping per feature, vendor and operating system is in `docs/policy/vendor-capability-matrix.md`.

- **Layer 1, official controls:** documented vendor settings and commands. The effort defaults in `~/.claude/settings.json` and `~/.codex/config.toml`, and the editor's own "reload webviews" and "restart extension host" commands behind a confirmation that says what else reloads.
- **Layer 2, the wrapper process:** a process the vendor extension starts through its own documented setting (`chatgpt.cliExecutable`, `claudeCode.claudeProcessWrapper`). It runs on Windows, macOS and Linux, finds the vendor binary again at every start, changes only the messages listed in its contract, and passes everything through unchanged when it does not recognize the vendor's version or when Nexus-Hub is removed.
- **Layer 3, code patches:** only where no other route exists, and only under these rules:
    - A build is patched only when `extensions/nexus-hub-settings/qualified-builds.json` names its version, and the installed files have the hashes listed there. The recipes allowed are those of the list entry whose hashes match. The list ships inside the extension. An unlisted build is left untouched and shown as pending.
    - Every changed file gets a receipt before the write: the file, the hash of the vendor's bytes, the hash written, and where the original is kept.
    - "Nexus-Hub: Undo vendor changes" restores every receipt. The same restore runs by itself at start-up for any change the shipped list no longer allows, and at uninstall where the editor runs the uninstall script. A restore reads receipts only; it needs no recipe and no list entry.

New builds reach the list through review:

- **Codex and Claude Code:** a daily CI job (`.github/workflows/vendor-canary.yml`) reads the newest package of each registry and platform target, derives a candidate profile with `scripts/vendor_qualify.py`, applies it to a copy, and opens a pull request. The job that reads vendor packages cannot write to the repository; the job that writes runs no vendor code and accepts a candidate only after validating every field. The maintainer reviews and merges, and a patch release ships it.
- **Cursor:** a script the maintainer runs locally (`extensions/nexus-hub-settings/scripts/qualify-vendor-build.js`), because Cursor has no unattended install for CI.

The Claude usage monitor reads Claude Code's token and never refreshes it or writes credentials. An expired token shows "waiting for Claude Code".

Two choices inside this decision were made by the owner on 2026-12-03:

- **The four qualified adapters stay unchanged.** They also write the effort inside the vendor process, which duplicates the wrapper. That write is the adapter's guard for the effort picker: without it the picker could show an effort no session confirmed while the wrapper is not connected. A change to code injected into a vendor process cannot be verified without that vendor build running, so the adapters are left as qualified.
- **A candidate the generator produces is not added by hand.** Claude Code 2.1.336 produced a passing candidate during development and was not added to the list; it arrives through the reviewed pull request like every other build.

## Alternatives considered

**A remotely delivered list of qualified builds.** The extension would download the list (and the profiles) from a server, so a new vendor build could be enabled within minutes and without a release. Rejected. The profile decides what code is placed inside a vendor process on the user's machine. A downloaded list makes whoever controls that download, or the connection to it, able to inject code into Codex, Claude Code and Cursor on every installation, outside review and outside the verified release. It also adds a network call the extension does not otherwise make. A patch release within a day of the vendor's release, with a plain pending state in between, costs the user a short wait and keeps every injected line reviewed.

**Keep patching unknown builds by text patterns (regex anchors).** This is what the extension did: when a build was not known, it searched the minified code for patterns and patched whatever matched. It needs no release per vendor build. Rejected. A pattern that still matches after the vendor changed the surrounding code produces a patch nobody tested on that build, applied before the build first runs, and the failures it causes look like vendor bugs. The patterns remain in the extension only to recognize and undo changes earlier versions made.

**Remove code patches entirely and keep layers 1 and 2 only.** The safest design. Rejected for now, because three features have no other route today: Fast mode in open conversations, single-tab Refresh in Codex, and effort and Fast mode sync in Cursor's Agent. The matrix records these as layer 3 so each can move down when a vendor documents a control.

**Qualify new builds by hand only.** The maintainer would inspect each vendor build and write its profile. Rejected because the vendors release more often than a person can follow, and the delay would leave most users pending most of the time. The generator derives the same profile a person would, tests it on a copy, and leaves the review to the maintainer.

**One CI job with write permission that also reads vendor packages.** Simpler than two jobs. Rejected. A job that parses untrusted packages should hold no credential; the split means a hostile package can at most produce a candidate file, which the second job treats as data and validates before use.

**Let the usage monitor keep refreshing the Claude token.** It keeps the usage figure current when Claude Code has been closed for a while. Rejected, because the refresh token can be used once: using it from a second program races Claude Code and can sign the user out. Reading only costs a stale figure until Claude Code runs again.

## Consequences

- After a vendor release, features on layer 3 show `pending for <build>` until a patch release lists that build; layers 1 and 2 keep working. For Codex and Claude Code this is usually within a day; for Cursor it lasts until the maintainer runs the qualification script.
- Each newly qualified build costs one reviewed pull request and one patch release.
- A build whose code changed where a recipe attaches does not qualify with a list entry alone: the daily job opens an issue that names the anchor, and the recipe needs work. Codex 26.51123.101703 is the first such build.
- The uninstall script runs only where the editor supports `vscode:uninstall`. No official Cursor document states that it does, so in Cursor the undo command is the supported path.
- Anyone who adds a vendor feature must first place it in the capability matrix and use the lowest layer that works; a new layer 3 recipe needs a list entry and a receipt like the existing ones.
- The vendor canary workflow must never produce a required status check, because a scheduled workflow does not run on a pull request.

## Amendment (2026-12-23, v4.16.15)

The Codex relay no longer compares the app-server major version. That gate came with the wrapper contract (v4.15.20) as a guard against a changed protocol. Codex is on major version 0, where any minor release can change the protocol, so the number gave little protection and would have turned the relay off at 1.0 with an unchanged protocol. The relay now asks for the shape it reads: an `initialize` result with a `userAgent`. Later messages are checked one by one, and a field of unknown shape is left as the client sent it. A response without that shape still passes all traffic through unchanged.
