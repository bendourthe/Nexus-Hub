# v4.16.5 Proposed AGENTS.md Delta

`AGENTS.md` is coordinator-owned and this plan did not edit it. The delta below replaces the paragraph at line 80 and the bullets and example at lines 81 to 90 ("Description style: combat undertriggering"). It follows [the decision record](../../../../../decisions/implemented/policy/2026-12-15-skill-description-escalators.md).

## Replacement text

```markdown
**Description style: complete trigger phrases, plain wording.** The `description` field above is what the AI agent scans when deciding whether to trigger this skill. A narrow, clean, or implicit description under-triggers; emphatic wording over-triggers current models. The fix is a complete description, not a louder one: list trigger phrases AND skip phrases explicitly, in plain wording. Rules:

- **List trigger phrases verbatim.** If the user is likely to say "build me a dashboard", "show internal metrics", "visualize the data", put those exact phrases in the description.
- **Add a SKIP clause.** Use `SKIP: ...` or `Do NOT use for: ...` to fence off look-alike requests the skill should not handle.
- **Cover synonyms and adjacent intents.** A description for a "dashboard" skill should also cover "internal metrics", "data visualization", "company data display" -- not just the literal word "dashboard".
- **Lead with the action, then the trigger surface.** First sentence states what the skill does; second sentence lists when to invoke it; third sentence (if needed) lists when to skip.
- **No escalator phrasing.** Do not write "make sure to use", "even if they/the user don't/do not ...", "if in doubt", "when in doubt/uncertain/unsure", or "default to using". `python catalog/skills/developer-experience/anti-slop-editing/scripts/detect_prose_cliches.py --descriptions catalog/skills` reports offenders (advisory).

Before / after example:

- **Before** (narrow, agent under-triggers): "How to build a dashboard."
- **After** (complete, plain): "How to build a dashboard. Use when the user mentions dashboards, data visualization, internal metrics, or wants to display company data. SKIP: standalone chart generation, one-off data exports, or read-only status pages without filtering controls."
```

The sentence after the example in the current file ("The 'After' form trades 6 words for 60 ...") stays; the `create-custom-command` cross-reference stays.

Owner: the coordinator, at the v4.16.5 merge.
