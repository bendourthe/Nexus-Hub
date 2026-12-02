# Distribution Handbook Claim Review, v4.15.10 Release Delta

This review re-binds the unchanged distribution handbook to the v4.15.10 release commit after two inputs changed: `scripts/installer.ps1` and `scripts/installer.sh`.

## Delta

Both installers changed in the same two ways beyond the version constant (the constant moved from "4.15.15" to "4.15.10", the owner's chosen release number):

- Each copies `scripts/approval_mode.py` to `~/.nexus-hub/scripts/`, beside the other installed scripts.
- Each detects a brand-new install from install-state markers (`VERSION`, `scripts`, `bin`, `runs`, `templates`, `skills`, `hooks`) and only then runs `approval_mode.py init-default`, which seals the `auto` approval mode. Any other run writes no mode file, and a failure is reported as a note and does not stop the install.

The recorded digests move as follows (computed over the committed LF bytes; `scripts/installer.ps1` keeps its UTF-8 byte order mark):

- `scripts/installer.ps1` (1474ecd3f4fa94d9a4774c602709b59413b37604ed173b11f5118b8c0561499d to 033c004ea315d21dfff4e16750e8b0632061a05d782e2aa411e41111da8a8d60)
- `scripts/installer.sh` (a09387d379cf6c49539a6bd6d3f0af02fe8d6a27ff7043846f55084a5d26e3bf to 018ccd8585b6ce89498d195d07517daeff2280171224a9ebb69baeb627563054)
- `scripts/nexus_hub_cli.py` is also a recorded input. Its digest was already re-bound when the `settings` subcommand gained `set approvals`, so it does not move in this review, and the handbook makes no claim about the `settings` subcommand.

The release range also adds the settings-engine mapping code, the approval-mode store and guard hook, and the settings panel section. None of those files is a recorded input of this handbook.

## Claims

The handbook says that both installers prepare the bundle and invoke the integration runner, that the Bash installer reports a failed optional extension and continues, that both installers distribute `nexus_process.py` with its hidden-subprocess default, that owned-file writing consults the installation manifest, and that Claude core defaults are tracked in a separate record. Each statement stays accurate: the new steps sit beside the existing script copies, change no adapter dispatch, ownership rule or manifest handling, and leave the Claude core defaults record untouched. The seal call is one Python launch with its output discarded, made from the installer's own console. The handbook makes no claim about the approval mode, the fresh-install rule or the `settings` subcommand, so no sentence needs an edit and no model section, source.md content, figure, anchor, slide, theme or output changes.

## Proof

The release pre-version gate re-reads the retained output and its recorded digest (output sha256 244be8bb60f452da3ff8d1d705bc53afa33e0c9e224aae38a5463727f855ee65). The recorded build and browser evidence for that exact output remain valid.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
