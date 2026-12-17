# Agent-Behavior Disclosure Register

Register of reports about agent behavior that contradicts guidance Nexus-Hub itself distributes. One row per report; the count is auditable. The process, qualification criteria, lanes, and deadlines are owned by `catalog/skills/compliance/ai-agent-governance/references/agent-behavior-disclosure.md`. This is a project practice, not a regulatory obligation.

Statuses: `open`, `published` (resolution links the report), `deferred` (resolution records why and the new deadline), `closed-no-action` (resolution records why). Lanes: `ready`, `minor`, `larger`.

| Id | Date observed | Lane | Status | Resolution |
|---|---|---|---|---|
| DISC-0001 | 2026-10-31 | minor | published | A bundled profile claim told an agent to remove explicit verification instructions, contradicting `verification-before-completion`. The profile layer was audited and classified authoring and reference data, never runtime instruction: `docs/releases/v4/v4.15/development/profile-layer-trust-audit.md`. The v4.15.1 release note records the decision to build no runtime; it does not name the contradicting claim, so a release-note line is still owed under the already-distributed rule. |
