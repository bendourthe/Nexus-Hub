# Distribution Handbook Claim Review, v4.15.14 Release Version Delta

This review re-binds the unchanged distribution handbook to the v4.15.14 release commit after two inputs changed: `scripts/installer.ps1` and `scripts/installer.sh`.

## Delta

Each installer changed in one line only, the version constant:

- `scripts/installer.ps1` (22f289910db25d5131af6b8547239d5b917f195cb48d4fd1ad0b0c6ada867faf to 70dc6a9bd13d20690b54872c2b93e2e840f1592b9c71a078f43078ff05c3eb19): `$script:NexusHubVersion` moved from "4.15.8" to "4.15.14".
- `scripts/installer.sh` (35956d76834959a296fdadfa7486b7a5cebefe6476db54514588a5da80761b3f to 3eff6d0f7b4c88b3b59bc6aae462b192a222bd6e48615ef885898324c9165471): `NEXUS_HUB_VERSION` moved from "4.15.8" to "4.15.14".

The starting digests are the ones recorded by the v4.15.8 version delta, reviewed in [distribution-claim-review-v4158-version.md](../v4.15.8-handbooks/distribution-claim-review-v4158-version.md). Digests are computed over the committed (LF) bytes, and `scripts/installer.ps1` keeps its UTF-8 byte order mark. No installer step, adapter dispatch, ownership rule, or hidden-subprocess behavior changed, and no line moved. The rest of the release range changes `scripts/check_plan_completion.py`, two validator test modules and a known-gaps ledger, none of which is a handbook input.

## Claims

The handbook explains installer-to-adapter translation, managed ownership, optional extension failure, and hidden subprocess behavior. It does not quote the installer version, so every existing claim stays accurate. No model section, source.md content, figure, anchor, slide, theme, or output changes.

## Proof

The release pre-version gate re-reads the retained output and its recorded digest (output sha256 244be8bb60f452da3ff8d1d705bc53afa33e0c9e224aae38a5463727f855ee65). The recorded build and browser evidence for that exact output remain valid.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
