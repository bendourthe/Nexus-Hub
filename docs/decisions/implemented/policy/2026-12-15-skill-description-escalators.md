# Decision: skill descriptions drop escalator phrasing and keep trigger phrases and the SKIP fence

Status: implemented - the description rule forbids five escalator families, keeps verbatim trigger phrases and the SKIP clause, and a detector mode reports offenders; existing descriptions are not edited

## Problem

`AGENTS.md` and `skill-description-authoring` told authors to write "pushy" descriptions, with examples such as "Make sure to use this skill whenever ... even if they don't explicitly ask". That wording was written to counter under-triggering in earlier models. Anthropic's official prompting guidance now says current models are more responsive to the system prompt and that this style can over-trigger. 55 catalog descriptions carry the wording today.

No over-trigger has been observed in Nexus-Hub. The change is preventive, and no routing measurement exists that would justify editing the 55 descriptions.

## Decision

Descriptions keep verbatim trigger phrases, synonyms and adjacent intents, and an explicit `SKIP` clause (the v4.15.0 instruction-necessity verdicts R006 to R008 stand). They drop the five escalator families:

- "make sure to use"
- "even if they/the user don't/do not"
- "if in doubt"
- "when in doubt/uncertain/unsure"
- "default to using"

`skill-description-authoring` states the rule. `detect_prose_cliches.py --descriptions <dir>` reports one advisory `escalator-phrasing` finding per offending description and never changes the exit code. The 55 existing descriptions are listed for a later plan and are not edited here.

Evidence, from Anthropic's prompting best practices (https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices, fetched 2026-12-17):

- "If your prompts were designed to reduce undertriggering on tools or skills, these models might now overtrigger. The fix is to soften any aggressive language. Where you might have said 'CRITICAL: You MUST use this tool when...,' you can use more normal prompting such as 'Use this tool when...' instead."
- "Remove over-prompting. Tools that undertriggered in previous models are likely to trigger appropriately now. Instructions such as 'If in doubt, use [tool]' cause overtriggering."

## Alternatives considered

- **Keep the rule as written (v4.15.0 verdicts R006 to R008).** Declined: those verdicts kept trigger phrases and the SKIP clause, which stay; they did not address escalator wording, and the vendor guidance above now names it as a cause of over-triggering.
- **Edit all 55 descriptions now.** Declined by the maintainer on 2026-12-15: no routing measurement exists, so a rewrite could trade an unobserved over-trigger for an observed under-trigger. Recorded as a known gap with a next step of editing under the new rule with before and after routing evidence.
- **Remove trigger lists as well.** Declined: verbatim phrases are how a description reaches the matcher, and the SKIP clause is what stops look-alike requests.

## Consequences

- New and edited descriptions follow the calm rule; existing ones surface in the detector report until a later plan edits them.
- `AGENTS.md` still shows the older example; the coordinator applies the proposed delta in `docs/releases/v4/v4.16/development/v4.16.5/agents-md-delta.md`.
- The detector rule is advisory, so no gate fails on the 55 existing descriptions.
