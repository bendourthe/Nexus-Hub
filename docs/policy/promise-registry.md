# Promise Registry

Summary: what Nexus-Hub promises its users, where each promise is stated, and which CI check proves it on which operating systems. Read it before adding or changing a claim in `README.md`, `README_zh.md` or `guides/website/nexus-hub-guide.html`, and before renaming or moving a test a promise points to. Key topics: promise markers, the machine-readable registry, per-OS collection, canary and needs-account promises, results artifact, pending groups.

## Sources

- Machine-readable registry: [`promise-registry.json`](promise-registry.json). It is the one owner; this page explains it.
- Guard: `scripts/check_promise_registry.py`, run by the `promises` group of the fast and full profiles and by CI's `validate` job.
- Marked documents: `README.md`, `README_zh.md` (mirrors every English marker) and `guides/website/nexus-hub-guide.html`.

## Markers

Each claim carries an invisible HTML comment next to it:

```html
<!-- promise:install-one-line -->
```

The guard fails when:

- a marker names no registry entry;
- a marker sits in a document its entry does not list;
- an entry lists a document that has no marker for it;
- a promise is marked in `README.md` but not in `README_zh.md`, or the reverse;
- two entries share an id.

## Checks and Operating Systems

Each promise names one check id. A check is either a `pytest` node (`file::test`) or a `command` (a command name from `scripts/ci/profiles.py`). The guard reads every workflow in `.github/workflows/`, expands each job across its matrix, resolves each `scripts/ci/run.py --profile P --only G` call to the profile groups, and keeps only commands that run on that runner's host class.

- A promise that names operating systems must be collected on each of them.
- A promise that names none must be collected on at least one.
- A workflow or profile the guard cannot read fails the run; it never passes by reading nothing.

The macOS runners run only the installer smoke scenarios (`bootstrap-smoke`, `registry-smoke`, `workspace-smoke`), so a promise that names macOS must be backed by one of them.

## Canary and Needs-Account

- `canary: true`: the check needs no vendor account and may run in the daily promise canary.
- `needs_account: true`: real proof needs a signed-in vendor session. The entry must carry a `known_gap` that says what CI proves instead. These checks are never run with stored credentials.

## Results

CI's `report` job runs `check_promise_registry.py --results reports/inputs --results-out reports/promise-results.json`. It maps each promise's check to the profile results of that run and records `pass`, `fail`, `not-run` or `inconclusive`. The file is part of the `ci-aggregate-reports` artifact. Results are never committed.

## Vendor Capability Matrix

The [vendor capability matrix](vendor-capability-matrix.md) has one marked promise for each provider, operating system and feature row. The daily canary runs the repository's Nexus-Hub Settings profile on Linux, macOS and Windows and records its coverage result. These tests exercise Nexus-Hub Settings and its fixtures. A signed-in editor session is still required to verify user-facing behavior against a live account. The canary also records latest CLI/VSIX install and credential-free discovery outcomes.

## Adding a Promise

1. Add the entry to `promise-registry.json` with its statement, kind (`placement` or `behavior`), platforms, operating systems, check id and documents.
2. Add the marker next to the claim in every listed document, in both READMEs when the English README is listed.
3. Run `python scripts/check_promise_registry.py` and confirm PASS.
