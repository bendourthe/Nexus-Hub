# Distribution Handbook Claim Review

This review covers the v4.15.20 progress command added to the Nexus-Hub CLI.

## Evidence

- The only changed handbook input is `scripts/nexus_hub_cli.py`. Its normalized SHA-256 changed from `531e8b84a76f9dc42026e82b17a2974b6bace6159ce5c97fb95e304b456bc776` to `c6b43b39eec0a9ddcf94e5465c4eab64f1af047b2935887d8fb4fac12d921ffe`.
- The handbook's installation routing, adapter delivery, ownership, Git attribution, and usage recovery claims still match the code. The new progress command reads task observations and renders a Markdown report. It starts no implementation or approval operation.
- The progress command was run from the source checkout. The watcher refreshed the report when a fixture decision changed. An Edge preview showed the action heading and separate choices. This verifies the progress surface, independently of the handbook's rendering evidence.
- The handbook's mapped inputs other than the CLI and its generated output are byte-identical to the retained build and browser evidence.

## Scope

This content review re-binds the unchanged handbook. Native chat delivery and release qualification are separate checks.
