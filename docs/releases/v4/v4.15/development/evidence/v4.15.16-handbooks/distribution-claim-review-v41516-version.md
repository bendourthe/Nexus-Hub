# Distribution Handbook Claim Review, v4.15.16 Release Version Delta

This review re-binds the unchanged distribution handbook to the v4.15.16 release commit after two inputs changed: `scripts/installer.ps1` and `scripts/installer.sh`.

## Delta

Each installer changed in one line only, the version constant:

- `scripts/installer.ps1` (4dc608287fc2a4c12b12d3f75fcb9638cdf801f25829c9ba5b394d67756b2242 to 7970f957dd68bdf3d066b2b0295ebd44beb2f76fc5077fe7929ef6ed5aacacaa): `$script:NexusHubVersion` moved from "4.15.10" to "4.15.16".
- `scripts/installer.sh` (52145c46f1da2799648b0ff64a8a55ae89b7cd8283f1d7a4a07591b5c44377b7 to a85564f40315d12ef7f33b5ae0af75c038714bc3717fe6d975ac749521098750): `NEXUS_HUB_VERSION` moved from "4.15.10" to "4.15.16".

The starting digests are the ones recorded by the installer auto follow-ups review, [distribution-claim-review-installer-auto-followups.md](../installer-auto-followups-handbooks/distribution-claim-review-installer-auto-followups.md). Digests are computed over the committed (LF) bytes, and `scripts/installer.ps1` keeps its UTF-8 byte order mark. No installer step, adapter dispatch, ownership rule, or hidden-subprocess behavior changed in the installers.

## Claims

The handbook explains installer-to-adapter translation, managed ownership, optional extension failure, and hidden subprocess behavior. It does not quote the installer version, so every existing claim stays accurate. No model section, source.md content, figure, anchor, slide, theme, or output changes.

## Proof

The release pre-version gate re-reads the retained output and its recorded digest (output sha256 244be8bb60f452da3ff8d1d705bc53afa33e0c9e224aae38a5463727f855ee65). The recorded build and browser evidence for that exact output remain valid.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
