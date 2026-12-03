# Distribution Handbook Claim Review, v4.15.18 Release Version Delta

This review re-binds the unchanged distribution handbook to the v4.15.18 release commit after two inputs changed: `scripts/installer.ps1` and `scripts/installer.sh`.

## Delta

Each installer changed in one line only, the version constant:

- `scripts/installer.ps1` (0565ad9f97d69658841bd782373d4342a670bbed5bedbc37abd98d4bf241a919 to fed3df223519657190c12d4ba76e6de000a1e93c67c769024b3a1b6d33722467): `$script:NexusHubVersion` moved from "4.15.17" to "4.15.18".
- `scripts/installer.sh` (eb427fd55b153288c3fa08a4a76a355672a8de5b159edd4f8064e1e707977b64 to b62a612e09b8fe3ee4fffc438e29d66bfa616f3598a0eb1b836fd9928648e0f3): `NEXUS_HUB_VERSION` moved from "4.15.17" to "4.15.18".

The starting digests are the ones recorded by the previous review, [distribution-claim-review-v41518-upgrade-refresh.md](distribution-claim-review-v41518-upgrade-refresh.md). Digests are computed over the file bytes with CRLF normalized to LF.

## Claims

The handbook explains installer-to-adapter translation, managed ownership, optional extension failure, and hidden subprocess behavior. It does not quote the installer version, so every existing claim stays accurate. No model section, source.md content, figure or generated output changed.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
