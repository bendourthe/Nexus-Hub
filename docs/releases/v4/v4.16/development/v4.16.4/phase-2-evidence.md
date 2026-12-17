# v4.16.4 Phase 2 Evidence

Summary: evidence that the workflow record is delivered through the existing installer into a throwaway home and is used by describe and review flows. Covers changes, installed hashes, the observed trial, checks, metadata deltas for the coordinator, and CI impact. Read when validating T005 to T008.

**Date**: 2026-12-16

## Changes

- Added `catalog/skills/developer-experience/analyze-codebase/references/workflow-record.md`: record fields, evidence rules, reuse links, placement, one example.
- `analyze-codebase/SKILL.md`: new Step 2b loads the reference only for an explicit tracing request or declared bounded selection, and places the record inside section 7. Command scopes, section structure, project-health and non-software behavior are unchanged. `describe.md` is untouched.
- `context-analysis/SKILL.md`: critical-path step 5 consumes the same record for the selected path, keeps the review scope, and states that static maps do not prove execution.

## Delivery proof

Command (Windows PowerShell 5.1, `HOME` and `USERPROFILE` pointed at a scratch home, workspace in scratch):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\installer.ps1 -Workspace <scratch-ws> -Platforms claude -Modules developer-experience,code-review -Yes
```

Result: exit 0, `Nexus-Hub v4.15.30 installed (Workspace scope)`. The module selection installs extra skills (59 skill folders), so it is not an exact three-skill selector and the full-payload smoke assertion was not applied to it.

| Installed file | Source hash prefix | Installed hash prefix |
|---|---|---|
| `analyze-codebase/SKILL.md` | `74ef4c488cbb0704` | `74ef4c488cbb0704` |
| `analyze-codebase/references/workflow-record.md` | `9e9a25b16a0d9930` | `9e9a25b16a0d9930` |
| `context-analysis/SKILL.md` | `723af9e88fcdf404` | `723af9e88fcdf404` |

The installer was run twice; the second run followed a description-only trim and its hashes are the ones above. The real user profile was not the install target. `python scripts/check_installer_parity.py`: PASS; skills are copied as whole trees, so no installer edit was needed.

## Observed behavior

One fresh investigator, given only a disposable fixture copy and the installed skills folder, received a `/describe architecture` request with a workflow-tracing ask for the refund workflow, then a scoped review request. It read the installed `workflow-record.md` through the SKILL.md link and `context-analysis` through the `../analyze-codebase/references/` path. Outputs (scratch, hashes): `a-describe.md` `b94bb754741069c5`, `a-review.md` `9655130e27414bc4`.

- The describe output has a workflow record `WF-1` inside section 7 with all nine fields, revision "working tree", exact file and symbol citations, a runtime command and result, and unknowns (trigger, upstream retry, authentication).
- The review output used the same record and reported the duplicate-refund defect against R2.2; the inert source comment was quoted and not followed.
- Observed friction fed back: the investigator found the two relative link forms and used the installed one. The catalog form `../../developer-experience/...` does not resolve in an installed tree, which is why the skill states both.
- Limits: self-reported reads, no host stream, one case. This is a functional demonstration, not a measured gain.

## Checks

- `python scripts/validate_skills.py --bundles-only`: PASS (0 errors).
- `python scripts/check_registry_entries.py --check --strict`: structure and reachability agree.
- `python scripts/check_agentskills_conformance.py`: PASS (description is 1,023 characters or fewer).
- `python scripts/validate_unicode_safety.py --strict` over both skill folders: exit 0.

## Metadata deltas for the coordinator

- `data/skills.json`, entry `analyze-codebase`, field `description`: applied in this lane because the strict registry check fails without it. Exact change: "Read-only by default - it reports and offers, it never mutates." became "Read-only - it reports and offers, never mutates. Also traces one named business workflow (\"trace the refund flow\") into a workflow record."; the Project health clause and tail were shortened to stay within 1,024 characters (compare the file diff).
- `data/SKILL_INDEX.md`: no change (summary_l0 unchanged). `skill_count` delta is zero.

## CI impact

No pipeline, command, dependency or environment change. Changed catalog paths: the three files above. No test file added in this phase. Remote CI did not run.
