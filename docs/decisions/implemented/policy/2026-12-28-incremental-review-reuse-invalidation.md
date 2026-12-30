# Decision: A review result is reused only when a script proves nothing reachable changed

Status: implemented - `multi-agent-code-review` reuses a prior run only on a `reuse` verdict from `scripts/review-state.py`; any trigger, or any doubt, forces a full review.

## Problem

Reviewing every commit of a branch from scratch is slow, but carrying a PASS forward is the one change in this pipeline whose failure is silent: a stale result drops a finding while every test stays green. A rule keyed on what findings cited cannot work, because a clean verdict on a file cites nothing, and the usual regression is a later commit that changes a caller so an unchanged function becomes reachable with hostile input.

## Decision

The run record is kept outside the work tree, redacted and bounded. The script reuses it only when the record exists, the history is a descendant, the skill and gate settings are unchanged, every prior check ran, the tree is clean, no later change touches a cited or pre-pass file, and static analysis shows no changed file is, calls, or is called by an assessed file. Callers and callees are followed transitively. A file the analysis cannot resolve forces a full review. The agent never overrides a `full-review` verdict.

## Alternatives considered

**Invalidate only on cited files.** Rejected. It passes the easy fixtures and misses the changed-caller case.

**A fixed closure depth.** Rejected. A depth of one misses a chain through a middle file.

**Undirected connectivity over the import graph.** Rejected. Shared utility modules connect almost everything, so reuse would never happen.

**Let the model judge reachability from the diff.** Rejected. The verdict could differ run to run and could not be tested.

**Store the record in the repository.** Rejected. It holds review findings, and a consumer repository without the ignore entry would commit them.

## Consequences

- Reuse is narrow: a fix commit that touches a reviewed file always gets a full review.
- The analysis covers Python and JavaScript/TypeScript. A change to shell, configuration, or another language forces a full review.
- Anything the analysis cannot resolve counts as unresolved, never as absent: an absolute Python import that is not local, standard library, or declared; a module name or path built at run time; a runner setup file it cannot find. Two hostile reviews found `reuse` answered wrongly wherever an unresolved link was treated as no link.
- Runtime channels between files (storage, environment variables, network, queues) are not seen.
