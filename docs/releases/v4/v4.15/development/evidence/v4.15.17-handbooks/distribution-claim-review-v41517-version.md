# Distribution Handbook Claim Review, v4.15.17 Release Version Delta

This review re-binds the unchanged distribution handbook to the v4.15.17 release commit after two inputs changed: `scripts/installer.ps1` and `scripts/installer.sh`.

## Delta

Each installer changed in one line only, the version constant:

- `scripts/installer.ps1` (7970f957dd68bdf3d066b2b0295ebd44beb2f76fc5077fe7929ef6ed5aacacaa to 54a78ce5e296f20d8a8a6f9a95517b44868fc6431f88c8015f699e06587386f8): `$script:NexusHubVersion` moved from "4.15.16" to "4.15.17".
- `scripts/installer.sh` (a85564f40315d12ef7f33b5ae0af75c038714bc3717fe6d975ac749521098750 to 733fd818911034f0133ea1e337e914af902c92168c9e8bd49f6c054babf385c6): `NEXUS_HUB_VERSION` moved from "4.15.16" to "4.15.17".

The starting digests are the ones recorded by the v4.15.16 review, [distribution-claim-review-v41516-version.md](../v4.15.16-handbooks/distribution-claim-review-v41516-version.md). Digests are computed over the file bytes with CRLF normalized to LF.

## Claims

The handbook explains installer-to-adapter translation, managed ownership, optional extension failure, and hidden subprocess behavior. It does not quote the installer version, so every existing claim stays accurate. No model section, source.md content, figure or generated output changed.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
