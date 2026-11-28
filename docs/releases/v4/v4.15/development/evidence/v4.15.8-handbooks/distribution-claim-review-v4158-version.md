# Distribution Handbook Claim Review, v4.15.8 Release Version Delta

This review re-binds the unchanged distribution handbook to the v4.15.8 release commit after two inputs changed: `scripts/installer.ps1` and `scripts/installer.sh`.

## Delta

Each installer changed in one line only, the version constant:

- `scripts/installer.ps1` (df51caa5cd477414ca7159a1135186409e4b2b5112ec7db4c51f73fc616af249 to 22f289910db25d5131af6b8547239d5b917f195cb48d4fd1ad0b0c6ada867faf): `$script:NexusHubVersion` moved from "4.15.12" to "4.15.8".
- `scripts/installer.sh` (0843b15a86d93aced7b0878eb6bed659d4514cb9032f4dcf7bea952c0812797e to 35956d76834959a296fdadfa7486b7a5cebefe6476db54514588a5da80761b3f): `NEXUS_HUB_VERSION` moved from "4.15.12" to "4.15.8".

The starting digests are the ones recorded by the v4.15.12 version delta, reviewed in [distribution-claim-review-v41512-version.md](../v4.15.12-handbooks/distribution-claim-review-v41512-version.md). The version moves to a lower number because v4.15.8 releases after v4.15.12 by queue order. Digests are computed over the committed (LF) bytes, and `scripts/installer.ps1` keeps its UTF-8 byte order mark. No installer step, adapter dispatch, ownership rule, or hidden-subprocess behavior changed, and no line moved. The `nexus-hub-settings` extension changed in this release, but the installers already build, package and force-install it by folder and the handbook does not describe its settings behavior.

## Claims

The handbook explains installer-to-adapter translation, managed ownership, optional extension failure, and hidden subprocess behavior. It does not quote the installer version, so every existing claim stays accurate. No model section, source.md content, figure, anchor, slide, theme, or output changes.

## Proof

The builder's read-only check reproduced the retained output byte for byte (output sha256 244be8bb60f452da3ff8d1d705bc53afa33e0c9e224aae38a5463727f855ee65). The recorded build and browser evidence for that exact output remain valid.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
