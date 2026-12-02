# Distribution Handbook Claim Review, Installer Follow-ups

This review re-binds the distribution handbook after three inputs changed: `scripts/installer.ps1`, `scripts/installer.sh` and `scripts/lib/integrations/runner.py`.

## Delta

- `scripts/installer.ps1` (1474ecd3f4fa94d9a4774c602709b59413b37604ed173b11f5118b8c0561499d to 849a5c157374ec74c8003de35e2ddbd0d17c2997433aa162575605d5bec45c1e): a Python dependency step before the platform adapters, Antigravity launcher fallback and a shared VSIX install helper, removal of stale `*.vsix` files before packaging, and an end-of-install follow-up section for the legacy instruction report and a stale Codex desktop path warning.
- `scripts/installer.sh` (a09387d379cf6c49539a6bd6d3f0af02fe8d6a27ff7043846f55084a5d26e3bf to fb67664bb128198e2645a83c7fb8a884c7d8902643676a14df681c8debdefffb): the same behaviors, except the bundled-CLI search, which applies only to Windows launchers.
- `scripts/lib/integrations/runner.py` (ccaace954cc159155e97a31ed44c14a6f55c31daa913d968581afd18c02b0cb8 to f5405835264d971ecb6248fa2a3df31755a43bcb56b009ebe5bacc41adea2a7f): the `legacy-report` command prints a read-only review command, a full removal command and a total, and accepts `--installer`.

Digests are computed over the committed (LF) bytes, and `scripts/installer.ps1` keeps its UTF-8 byte order mark. Two new helpers, `scripts/lib/installer/auto_pip.py` and `scripts/lib/installer/codex_stale_paths.py`, are not handbook inputs.

## Claims

The handbook explains installer-to-adapter translation, managed ownership, optional extension failure, and hidden subprocess behavior. Each claim was checked against the diff:

- Installer-to-adapter translation: the adapter dispatch order and every adapter call are unchanged. The only addition before the adapters is a Python package check, which does not alter what an adapter writes.
- Managed ownership: no file ownership rule, marker block or manifest list changed. The legacy report still removes nothing without a consent token; only its wording and position changed.
- Optional extension failure: an editor install failure still prints one line and lets the rest of the install continue. The line now carries the exit code, the last editor output line and the exact manual command.
- Hidden subprocess behavior: the new pip child, the PowerShell appx query and the Windows extension installs all start without a console window; the pip and editor calls have time limits.

The handbook does not mention the Python packages, the Antigravity launcher probe, the VSIX file selection, the legacy report position or the Codex desktop paths, so no claim becomes false. No model section, source.md content, figure, anchor, slide, theme, or output changes.

## Proof

The release pre-version gate re-reads the retained output and its recorded digest (output sha256 244be8bb60f452da3ff8d1d705bc53afa33e0c9e224aae38a5463727f855ee65). The recorded build and browser evidence for that exact output remain valid because the output is unchanged.

## Limits

This is a private, unsigned documentation attestation. It does not establish installed provider behavior, publication, or release qualification.
