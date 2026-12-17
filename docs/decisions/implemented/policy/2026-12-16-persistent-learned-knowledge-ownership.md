# Decision: continuous-learning owns durable learned knowledge and the rejection ledger

Status: implemented - a rejected learning candidate leaves a knowledge entry and a ledger line behind, owned by continuous-learning, removable only by a confirmed prune

## Problem

`v4.13.0` added a verified improvement loop whose rejected path restores the touched file byte for byte. That restore also erases anything the candidate wrote into the file, so the reason an approach failed disappeared with it, and nothing read an archived or rejected learning back before the next proposal. `grep -rniE "already (tried|proposed|rejected)|prior proposal|re-propose" catalog/skills/workflow/` returned nothing.

Five skills touch learned or recorded knowledge (`continuous-learning`, `agent-memory`, `solution-knowledge-base`, `known-gaps-tracker`, `solution-refresh`). `AGENTS.md` requires one owner per concern across an overlapping cluster, and the existing text already claimed lifecycle boundaries in two directions (`continuous-learning` Related Skills and `solution-refresh` retention).

`docs/decisions/rejected/` was read first and holds no record on learned-knowledge storage. The three-surface split (`2026-08-18-three-surface-project-memory-split.md`) keeps decisions, known gaps, and solutions apart and is not changed.

## Decision

`continuous-learning` owns durable learned knowledge and the proposal and rejection ledger, as a third local layer beside the instincts and the observations file. The ownership table for all five skills lives in `catalog/skills/workflow/continuous-learning/references/durable-knowledge-and-ledger.md`; two concerns are split by scope so each has exactly one owner (prune of `.nexus/` to `continuous-learning`, prune of `docs/solutions/` to `solution-refresh`).

- A knowledge entry is never removed as a side effect of an artifact rollback or rejection. It is removed only by a user-confirmed prune verdict. The rule is scoped to the trigger, not the file.
- Every new record carries a `schema` value; an unrecognized value is reported and skipped.
- Secret-shaped strings are redacted before any write, and secret deletion is the one exception to the invariant. Consumers gitignore `.nexus/`.
- Rejections are classed `validated-worse` or `environment-failure`; only the first blocks re-proposal. A human supersede entry lifts a block, and a block older than two minor releases is advisory.
- The mandatory pre-proposal read is a lookup in a compact rejected-approaches index, and an unreadable index is reported as unverified, never as "no prior rejection".
- An executable helper, `scripts/learning_ledger.py`, makes the behavior testable. It is stdlib-only and local.

Skill count delta: `+0 skills`.

## Alternatives considered

- **Archive-never-delete only, with `outcome: rejected` and a reason on the archived instinct.** Priced and kept as a rule for instincts, but insufficient alone: the candidate may have edited the same instinct file, and a byte-exact restore removes any note written there. It needs no new store, which is why it stays as the minimum for instincts.
- **A new standalone skill for the ledger.** Rejected: the registry and trigger-collision cost buys nothing, since the loop that produces rejections already lives in `continuous-learning`.
- **`agent-memory` owns the ledger.** Rejected: `agent-memory` is cross-session fact recall; a proposal ledger is keyed by candidate id and gated by the improvement loop, which `continuous-learning` owns.
- **Write rejections into `docs/solutions/`.** Rejected: it mixes a local, possibly sensitive layer derived from `prompt_sample` with a committed documentation tree.
- **Permanent bans.** Rejected: an automated gate fails for transient reasons, so a single environment failure would permanently ban a correct approach.

## Consequences

- A rejected candidate now costs two small local files and one ledger line, and the next proposal pays one index lookup.
- The `.nexus/` layer grows. The prune rule with its confirmation guard is the only mitigation; nothing prunes automatically.
- `continuous-learning` gains a `scripts/` directory. Both installers copy skill trees recursively, so no installer change is needed.
- The redaction patterns are a floor, not a guarantee; the reference tells the author to read the text before recording it.
- If the improvement loop's `rollback_ref` format changes, `learning_ledger.py` must follow, since it keeps its own pre-edit copies.
