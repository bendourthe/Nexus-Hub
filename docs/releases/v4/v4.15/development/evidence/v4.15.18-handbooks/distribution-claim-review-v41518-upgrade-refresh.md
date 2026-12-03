# Distribution Handbook Claim Review, v4.15.18 Upgrade and Refresh Fix

This review re-binds the unchanged distribution handbook after three inputs changed: `scripts/installer.ps1`, `scripts/installer.sh` and `scripts/nexus_hub_cli.py`.

## Delta

- `scripts/installer.ps1` (54a78ce5e296f20d8a8a6f9a95517b44868fc6431f88c8015f699e06587386f8 to 0565ad9f97d69658841bd782373d4342a670bbed5bedbc37abd98d4bf241a919): `Initialize-PreviousManifest` reads the previous `~/.nexus-hub/MANIFEST.sha256` before the run replaces it, and `Safe-Copy` refreshes a differing managed file without a conflict when `Test-PreviouslyShipped` finds it still equals the previous release's copy. The regenerated manifest itself always refreshes. A file that matches no previous copy is still kept and listed for the single end-of-run confirmation.
- `scripts/installer.sh` (733fd818911034f0133ea1e337e914af902c92168c9e8bd49f6c054babf385c6 to eb427fd55b153288c3fa08a4a76a355672a8de5b159edd4f8064e1e707977b64): the same rule in `load_previous_manifest`, `file_sha256`, `is_previously_shipped` and `safe_copy`.
- `scripts/nexus_hub_cli.py` (5f7842f87f8e220023af80c27ef760cfcd71bb796bec9b60d48c8be2d1d15595 to 531e8b84a76f9dc42026e82b17a2974b6bace6159ce5c97fb95e304b456bc776): `nexus-hub upgrade` re-runs the bootstrap on the newest release tag for every install, including one with no lock marker, instead of the unverified `main` branch. `--ref <branch>` still installs a branch on request.

The starting digests are the ones recorded by the previous review, [distribution-claim-review-v41517-version.md](../v4.15.17-handbooks/distribution-claim-review-v41517-version.md). Digests are computed over the file bytes with CRLF normalized to LF.

## Claims

The handbook states that owned-file writing consults the installation manifest, repairs artifacts Nexus-Hub created, and preserves files the user authored, and that copy paths do not all share one overwrite behavior. The change keeps every one of those statements true: it narrows the confirmation prompt to files that differ from the previously shipped copy, and a user-edited file is still preserved until the user confirms. The handbook makes no claim about which ref `nexus-hub upgrade` downloads. No model section, source.md content, figure or generated output changed.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
