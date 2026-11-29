# Admission Scope

**Version**: v4.15.8
**Task**: T003

## Frozen claim comparison

The admitted claims file was compared with the plan's logical claims. The plan hash is unchanged (`cf83c90bb1ab2fa3637f5a8f74fcc4ba88b96dacd71e834b8958674958c3fc40`, git index bytes). The admitted claims file SHA-256 is `8feaf13136e153f796b253e02df7ecef53e77226f59021ffb9542cb161e6f0a2`. No plan prose or claim was changed.

Differences between the plan's logical `write_paths` and the admitted `write_paths`, recorded without any edit:

| Item | Plan | Admitted | Effect |
|---|---|---|---|
| Session history | `docs/releases/v4/v4.15/development/history/` named only in the coordinator list as `v4.15.8-extension-delivery-phase-N.md` | `docs/releases/v4/v4.15/development/history/v4.15.8/` | Worker history goes under the admitted directory as `phase-N.md` |
| Coordinator deltas file | not named | `docs/releases/v4/v4.15/development/v4.15.8-coordinator-deltas.md` is not claimed | Deltas are written outside the repository (see the final report) |
| `scripts/lib/settings_control/` | directory | five named files only | No new file may be added there; edits stay inside those five |
| `tests/installer/test_installer_smoke_postconditions.py`, installers, workflows, `data/`, `AGENTS.md`, `CHANGELOG.md`, `docs/todos.md`, known-gaps, handbooks, `MANIFEST.sha256` | coordinator outputs | not claimed | Proposed only, never edited |

## Bounds

- Installed and profile paths: none touched. All installs and upgrades are simulated in temporary directories with a sandboxed home.
- Native limits: no spend, no credentials, no model calls. The two-attempt counter for the Codex adapter investigation starts at 0 and is recorded in `codex-feasibility.md`.
- Workflow files: no workflow-write grant exists; none was edited.
- Drift: no claim was missing for the Phase 1 work. Later phases name any claim they needed but lacked in the final report.
