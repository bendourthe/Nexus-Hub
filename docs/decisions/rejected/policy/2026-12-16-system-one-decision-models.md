# Decision: Hosted and local decision models for compaction and browsing

Status: rejected - hosted decision or text models and a local decision-model tier violate the MCP Registry Policy and the zero-model-download guarantee; the `type: function` hook is deferred, not rejected.

## Problem

The seeding comparison ([`v4.16.0-comparison-system-one-decision-models.md`](../../../releases/v4/v4.16/comparisons/v4.16.0-comparison-system-one-decision-models.md)) found a small decision model useful for scoring what to keep during compaction and for choosing browser actions. Should Nexus-Hub adopt one? The grounds for each declined item are in that comparison's `## Not recommended for adoption` table and are not restated here.

## Decision

Declined:

- The hosted decision model as a compaction scorer. It would send the whole session transcript to a third party (classification as a service, a hard-no in `AGENTS.md`).
- The hosted browser decision and text models. Same policy grounds, with page content that may include logged-in account data.
- A local decision-model tier (CLM-8B or Laya). It needs a model download, which the zero-model-download guarantee in `AGENTS.md` "Dependency ceiling rationale" rules out.

Deferred, not rejected: a `type: function` compaction hook. The official hooks reference (`https://code.claude.com/docs/en/hooks`, fetched 2026-09-28 and again 2026-12-16) lists five handler types (`command`, `http`, `mcp_tool`, `prompt`, `agent`) and no function type. Recheck trigger: `[[platform-contract-verification]]` finds a function hook type in official documentation.

Related: `v4.17.1` plans its own System One rejection for the same policy reasons; this record is the compaction and browsing counterpart.

## Alternatives considered

- Adopted instead: the `pinned-rules` hook pair (pins survive `/compact` deterministically), prune-not-summarize guidance with a hash-only omission ledger in `context-compression`, and the read-only handoff digest generator.
- Hosted scorer behind an opt-in flag: rejected, because opt-in does not change that the payload is the transcript.
- Local model behind an opt-in download: rejected, because it adds a hardware requirement and breaks the zero-download guarantee for a prose-only gain.
- Doing nothing: leaves the user re-explaining rules after every `/compact`, which the hook fixes without any model.
