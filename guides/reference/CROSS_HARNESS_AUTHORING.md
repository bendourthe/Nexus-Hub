# Cross-Harness Authoring

Summary: the authoring rule for skills that ship to every harness, why it exists, and the test an author applies. Read it when writing or reviewing a `SKILL.md` or reference file. The one-paragraph rule is in `AGENTS.md`; this page holds the evidence and examples.

## Rule

A skill distributed across harnesses must encode general procedure, not a workaround for one model's failure mode. Three forms to avoid:

- Single-line command forms chosen because one model mishandles multi-line input.
- String-conversion rules that exist because one model's output needs coercing.
- Fragmented diagnostic steps that exist because one model cannot hold a longer procedure.

## Evidence

Negative transfer is measured. Skills evolved by a smaller model encoded exactly these workarounds and dropped a stronger model from 50.5 percent to 18.1 percent on the same benchmark. The workarounds blocked end-to-end scripts, and the fragmented steps exhausted the stronger model's interaction budget. Nexus-Hub distributes one catalog to every harness, which is the configuration where this bites. The result is one study; treat it as a reason to apply the test below, not as a rate to quote.

## Author test

Would this instruction still be correct on a model that does not have the problem it works around?

- If yes, it is general procedure and belongs in the skill body.
- If no, it is a workaround. Put it in a reference file marked model-specific, loaded only where that model is in use.

## Scope

This is guidance for skill authors, not runtime agent behavior, so it is not a `templates/ai-instructions/base-*.md` lockstep change.
