# Decision: Bind product promises to CI and run a daily vendor canary

Status: implemented - the December 2, 2026 decision adds a product promise registry, a daily credential-free vendor check on three operating systems, and sandboxed upgrade tests for the installers.

## Problem

Checking that the installer put a file in a vendor's read path verifies placement. It cannot verify how the vendor discovers that file or uses it after an update. A claim can also name a supported operating system while its check runs only on another one.

## Decision

- The product docs mark their claims with stable promise IDs. Each registry entry points to a command or test, lists the platforms and operating systems it covers, and names any account dependency. The guard checks both directions and resolves each declared operating system against the CI jobs it can see.
- Linux, macOS and Windows run supported credential-free checks on the vendor schedule. The hosted readers resolve stable releases and use temporary homes. Supported live discovery and protocol checks use no account. Settings fixture coverage has separate evidence from live chat rendering.
- Only the issue reporter can write issues. It reads bounded records, reconstructs issue text from registry IDs and validated version fields, and executes no vendor tool. Its checks remain advisory to protected-branch CI.
- A pull request tests the latest starting release. The full upgrade job tests the last three releases and v4.7.0 using both installers as applicable. It uses isolated homes and published checksums.
- Account-required behavior and tools that cannot be installed unattended have an explicit maintainer check in the known-gaps ledger.

## Alternatives considered

**File-placement checks alone.** They are fast and useful during installation, but they could stay green after a vendor changes its discovery or protocol behavior.

**Use one hosted job to run vendor code and open reports.** Keeping tools and issue writes in one process would expose write credentials to newly downloaded code. Separate jobs keep the report input narrow and the write permission limited.

**Run the full upgrade history on every pull request.** This would repeat old-start work on changes unlikely to affect it and increase required CI time. Keeping a latest-release check required and the deeper set scheduled detects both kinds of failure.

**Automate with real provider account credentials.** Account-required checks would consume live account privileges. The adopted canary exercises supported behavior without accounts and records the remaining manual proof separately.

## Consequences

A register can link different promises to the same CI check, so a failure identifies the missing proof and the runner where it failed. A vendor install failure is recorded separately. The writer can still report established failures from completed operating system legs when another leg stops early.

## Verification

Use the [promise registry](../../../policy/promise-registry.md) for the coverage model and the [final-phase evidence](../../../releases/v4/v4.15/development/v4.15.21-last-phase-evidence.md) for the local and hosted checkpoints.
