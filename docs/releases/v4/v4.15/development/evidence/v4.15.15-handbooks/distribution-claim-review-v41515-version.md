# Distribution Handbook Claim Review, v4.15.15 Release Version Delta

This review re-binds the unchanged distribution handbook to the v4.15.15 release commit after two inputs changed: `scripts/installer.ps1` and `scripts/installer.sh`.

## Delta

Each installer changed in one line only, the version constant:

- `scripts/installer.ps1` (70dc6a9bd13d20690b54872c2b93e2e840f1592b9c71a078f43078ff05c3eb19 to 4c6827f05618abee43b6f6c9e49257bb2449ffd8f28c21262f9b0459bab25f05): `$script:NexusHubVersion` moved from "4.15.14" to "4.15.15".
- `scripts/installer.sh` (3eff6d0f7b4c88b3b59bc6aae462b192a222bd6e48615ef885898324c9165471 to 79bb95fb92f3d2f2ebfb12b449cdc15eea2d7d4beaf2d0f90495ac1c17af8f28): `NEXUS_HUB_VERSION` moved from "4.15.14" to "4.15.15".

The starting digests are the ones recorded by the v4.15.14 version delta, reviewed in [distribution-claim-review-v41514-version.md](../v4.15.14-handbooks/distribution-claim-review-v41514-version.md). Digests are computed over the committed (LF) bytes, and `scripts/installer.ps1` keeps its UTF-8 byte order mark. No installer step, adapter dispatch, ownership rule, or hidden-subprocess behavior changed in the installers.

The release range also changes `scripts/lib/integrations/antigravity.py` and adds `scripts/lib/integrations/_antigravity_editor.py`. Neither file is a recorded input of this handbook, and the handbook makes no claim about Antigravity editor settings, so that change needs no handbook edit.

## Claims

The handbook explains installer-to-adapter translation, managed ownership, optional extension failure, and hidden subprocess behavior. It does not quote the installer version, so every existing claim stays accurate. No model section, source.md content, figure, anchor, slide, theme, or output changes.

## Proof

The release pre-version gate re-reads the retained output and its recorded digest (output sha256 244be8bb60f452da3ff8d1d705bc53afa33e0c9e224aae38a5463727f855ee65). The recorded build and browser evidence for that exact output remain valid.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
