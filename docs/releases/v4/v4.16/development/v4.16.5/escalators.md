# v4.16.5 Escalator Descriptions and AGENTS.md Trim Target

Records for the coordinator. This plan edits no description and no ledger.

## Detector output on the baseline commit

Command, run on `782aa3e8a245e27c6d3dc5906d8d8a4843e5ac7a` plus this plan's detector change (no description was edited, so the output equals the baseline commit's descriptions):

```text
python catalog/skills/developer-experience/anti-slop-editing/scripts/detect_prose_cliches.py --descriptions catalog/skills
```

Result: 0 defect, 55 advisory, 0 skipped. This matches the 55 the plan recorded; there is no difference to explain. The list below is one line per file with the matched phrase.

- `ai-development/eval-pipeline-audit/SKILL.md`: Make sure to use
- `ai-development/google-antigravity-sdk/SKILL.md`: Make sure to use
- `ai-development/rag-implementation/SKILL.md`: Make sure to use
- `architecture/architecture-decision-record/SKILL.md`: Make sure to use
- `business-product/product-pulse/SKILL.md`: Make sure to use
- `code-cleanup/lint-repair-loop/SKILL.md`: Make sure to use
- `code-review/implementation-convergence/SKILL.md`: Make sure to use
- `code-review/multi-agent-code-review/SKILL.md`: Make sure to use
- `code-review/over-engineering-review/SKILL.md`: even if they do not
- `code-review/plan-review/SKILL.md`: Make sure to use
- `developer-experience/helper-script-authoring/SKILL.md`: Make sure to use
- `infrastructure/incident-postmortem/SKILL.md`: Make sure to use
- `infrastructure/oncall-runbook/SKILL.md`: Make sure to use
- `infrastructure/runbook-writer/SKILL.md`: Make sure to use
- `orchestration/agent-orchestration-primitives/SKILL.md`: Make sure to use
- `orchestration/label-gated-agent-pipelines/SKILL.md`: Make sure to use
- `security/ai-attack-patterns/SKILL.md`: Make sure to use
- `security/egress-redaction/SKILL.md`: Make sure to use
- `security/pentest-reporting/SKILL.md`: Make sure to use
- `security/prompt-injection-defense/SKILL.md`: Make sure to use
- `security/skill-security-scan/SKILL.md`: Make sure to use
- `security-operations/cloud-audit-log-detection/SKILL.md`: Make sure to use
- `security-operations/cloud-security-posture-detection/SKILL.md`: Make sure to use
- `security-operations/container-runtime-detection/SKILL.md`: Make sure to use
- `security-operations/disk-artifact-forensics/SKILL.md`: Make sure to use
- `security-operations/endpoint-edr-detection/SKILL.md`: Make sure to use
- `security-operations/hunting-credential-dumping/SKILL.md`: Make sure to use
- `security-operations/identity-threat-detection/SKILL.md`: Make sure to use
- `security-operations/lateral-movement-detection/SKILL.md`: Make sure to use
- `security-operations/log-threat-hunting/SKILL.md`: Make sure to use
- `security-operations/malware-triage-analysis/SKILL.md`: Make sure to use
- `security-operations/memory-forensics/SKILL.md`: Make sure to use
- `security-operations/persistence-mechanism-hunting/SKILL.md`: Make sure to use
- `security-operations/phishing-analysis-and-defense/SKILL.md`: Make sure to use
- `security-operations/ransomware-incident-response/SKILL.md`: Make sure to use
- `security-operations/siem-detection-engineering/SKILL.md`: Make sure to use
- `specialized-domains/generative-art/SKILL.md`: even if they don't
- `testing/visual-regression-testing/SKILL.md`: Make sure to use
- `tests-generation/false-confidence-test-audit/SKILL.md`: Make sure to use
- `tests-generation/performance-regression-gate/SKILL.md`: Make sure to use
- `tests-generation/test-strategy-doc/SKILL.md`: Make sure to use
- `workflow/agent-memory/SKILL.md`: Make sure to use
- `workflow/commit-sweep/SKILL.md`: Make sure to use
- `workflow/context-modes/SKILL.md`: Make sure to use
- `workflow/context-pack-builder/SKILL.md`: Make sure to use
- `workflow/demo-capture/SKILL.md`: Make sure to use
- `workflow/doc-coauthoring/SKILL.md`: even if they don't
- `workflow/end-of-shift-validation/SKILL.md`: Make sure to use
- `workflow/git-branching-workflow/SKILL.md`: Make sure to use
- `workflow/plan-queue-assessment/SKILL.md`: Make sure to use
- `workflow/pr-description-writer/SKILL.md`: Make sure to use
- `workflow/session-handoff/SKILL.md`: Make sure to use
- `workflow/session-teach-back/SKILL.md`: Make sure to use
- `workflow/solution-knowledge-base/SKILL.md`: Make sure to use
- `workflow/solution-refresh/SKILL.md`: Make sure to use

## Proposed known-gap entry

- **Source phase**: v4.16.5 Phase 3
- **Plan reference**: `docs/releases/v4/v4.16/plans/v4.16.5-adoption-context-longrun-prompting-simplification.md`
- **Title**: 55 catalog descriptions carry escalator phrasing
- **Reason**: the maintainer declined editing them on 2026-12-15 because no routing measurement exists; the rule and detector landed instead.
- **Owner**: the next plan that adds a routing check.
- **Suggested next step**: edit the descriptions listed above under the new rule, with before and after routing evidence (for example `run_trigger_evals.py`), and confirm `detect_prose_cliches.py --descriptions catalog/skills` reports none.

## Proposed docs/todos.md entry

- [ ] Next instruction-necessity review: reduce `AGENTS.md` by at least 30% from the Phase 1 baseline of 68960 B (16301 estimated tokens), to 48272 B or fewer, keeping every safety rail. Measure with the same command as the baseline (`wc -c AGENTS.md` and the repository token estimator). Owner: the recurrence owner of the v4.15.0 instruction-necessity review.
