# Distribution Handbook Claim Review, v4.15.19 Release Version Delta

This review re-binds the unchanged distribution handbook to the v4.15.19 release commit after two inputs changed: `scripts/installer.ps1` and `scripts/installer.sh`.

## Delta

Each installer changed in one line only, the version constant:

- `scripts/installer.ps1` (fed3df223519657190c12d4ba76e6de000a1e93c67c769024b3a1b6d33722467 to 850d4027b779d9cfc51edd36d61b464a40fb07053229180d8ddea33019b0caf0): `$script:NexusHubVersion` moved from "4.15.18" to "4.15.19".
- `scripts/installer.sh` (b62a612e09b8fe3ee4fffc438e29d66bfa616f3598a0eb1b836fd9928648e0f3 to 2edb6f11a4f02f0812ecf8623b3245fc7bdb94529813a3b10e165b839ade5267): `NEXUS_HUB_VERSION` moved from "4.15.18" to "4.15.19".

The starting digests are the ones recorded by the previous review, [distribution-claim-review-v41518-version.md](../v4.15.18-handbooks/distribution-claim-review-v41518-version.md). Digests are computed over the file bytes with CRLF normalized to LF.

## Claims

The handbook explains installer-to-adapter translation, managed ownership, optional extension failure, and hidden subprocess behavior. It does not quote the installer version, so every existing claim stays accurate. No model section, source.md content, figure or generated output changed.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
