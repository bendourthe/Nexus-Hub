# Durable Knowledge and Rejection Ledger

How a lesson survives the discarding of the artifact that produced it, and how a rejected approach is remembered without being banned forever. Read this cold: it assumes only the owning `SKILL.md`.

This extends [verified-improvement-loop.md](verified-improvement-loop.md). That loop restores the touched file byte for byte when a candidate is rejected. Restoring the file also removes anything the candidate wrote there, so the lesson must live somewhere the rollback does not reach. This file defines that place. It adds no second gating mechanism, no background observer, and no upload.

## Rule ownership

One owner per concern across the five skills that touch learned or recorded knowledge. A non-owner links to the owner and never restates the rule.

| Concern | Owner | What a non-owner does |
|---|---|---|
| Session observation capture | `continuous-learning` | Reads `.nexus/observations.jsonl` only through this skill |
| Durable learned knowledge in `.nexus/knowledge/` | `continuous-learning` | Does not write there |
| Proposal and rejection ledger in `.nexus/ledger/` | `continuous-learning` | Does not write there |
| Prune and retention of the `.nexus/` learned layer | `continuous-learning` | Applies the verdict vocabulary owned by `solution-refresh` |
| Prune and retention of `docs/solutions/` | `solution-refresh` | Never prunes a solution document |
| Cross-session fact recall | `agent-memory` | Asks `agent-memory` for facts; does not store them |
| Instinct-to-solution graduation | `solution-knowledge-base` | Hands over a high-confidence instinct; does not write the solution |
| Incident-to-solution promotion | `solution-knowledge-base` | Hands over the incident reference; does not write the solution |
| Open unfinished work per release | `known-gaps-tracker` | Files a gap there; never stores one as knowledge |

## Storage

Everything is project-scoped under `.nexus/` and stays local. Add `.nexus/` to `.gitignore` in the consuming project; these records derive from `observations.jsonl`, which captures `prompt_sample`.

| Path | Content | Lifecycle |
|---|---|---|
| `.nexus/ledger/proposals.jsonl` | Append-only event log: proposed, rejected, accepted, superseded, pruned | Never rewritten |
| `.nexus/ledger/rejected-index.json` | One compact entry per rejected approach, keyed by a normalized approach slug | Rewritten on reject and supersede |
| `.nexus/ledger/rollback/<id>/` | Byte copy of each target, taken before the edit | Kept so a restore can be verified |
| `.nexus/knowledge/<id>.json` | One knowledge entry per rejected proposal: approach, reason class, lesson, release | Removed only by a confirmed prune |

Every record carries a `schema` value (`nexus-ledger/1`, `nexus-ledger-index/1`, `nexus-knowledge/1`). A reader reports and skips a record with an unrecognized value. It never coerces or rewrites it, which is how "old shape" stays distinguishable from "malformed".

## The invariant

A knowledge entry is never removed as a side effect of an artifact rollback or rejection. It is removed only by an explicit, user-confirmed prune verdict.

The invariant is scoped to the trigger, not the file. A confirmed prune may delete an entry. A rollback may not. One exception: an entry that contains a secret is deleted on discovery, and the deletion is recorded as a ledger line without the secret.

## Redaction before write

Observations can carry user prompt text, and a durable store removes the bound the 1 MiB truncation gives the raw file. Redact secret-shaped strings before any write, following [[egress-redaction]]. `scripts/learning_ledger.py` applies a conservative pattern set to the approach, reason, and lesson fields. Treat that as a floor: read the text for names, tokens, and customer data the patterns cannot see before recording it.

## Rejection taxonomy

| Reason class | Meaning | Blocks re-proposal |
|---|---|---|
| `validated-worse` | The replay showed the approach lowered outcomes | Yes |
| `environment-failure` | A flaky test, a missing dependency, or an unrelated regression failed the gate | No |

A rejection comes from an automated gate that can fail for transient reasons, so a single environment failure never bans a correct approach.

## Appeal and expiry

- **Supersede.** A human files a supersede entry with a note. The index marks the rejection superseded and it stops blocking. Filing it is the legitimate path, not misbehavior.
- **Staleness.** A `validated-worse` rejection older than `--stale-after` minor releases (default 2) is advisory: it is reported, and it does not block.

## Reading before proposing

Before proposing, run the check, which is an index lookup and does not depend on log size:

```bash
python catalog/skills/workflow/continuous-learning/scripts/learning_ledger.py --release v4.16.2 check --approach "<approach>"
```

| Status | Meaning | Action |
|---|---|---|
| `clear` | No blocking rejection | Propose |
| `blocked` (exit 3) | A fresh `validated-worse` rejection matches | Do not re-propose; file a supersede if the reason no longer holds |
| `advisory` | A stale rejection matches | Propose, citing the stale rejection |
| `unverified` | Index absent or unreadable (partial) | Propose, flagged as unverified against history; never treat as "no prior rejection" |

## Worked sequence

```bash
L="python catalog/skills/workflow/continuous-learning/scripts/learning_ledger.py --release v4.16.2"
$L propose --id CAND-1 --approach "inline retries on every edit" --target .nexus/instincts/batched-tests.yaml
# ... edit the target, run the replay ...
$L reject --id CAND-1 --reason-class validated-worse --reason "replay lowered pass rate" --lesson "retry-per-edit hides the failing edit"
$L knowledge                                  # the lesson is still there
$L check --approach "inline retries on every edit"   # blocked
$L supersede --id CAND-1 --note "gate flake, rerun passed"
$L prune --id CAND-1 --confirm                # explicit, confirmed removal
```

Refusals (exit 2): an `--id` that does not match `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` (so no `..`, path separator, or absolute path); a `--target` that resolves outside `--root`; a `propose` while another open proposal targets the same file; a `reject` for an id that is already accepted or rejected. `--root` defaults to the git top-level, else the working directory, and a relative `--target` resolves against it, never the working directory. Before `reject` overwrites the target it saves the current bytes to `rollback/<id>/<name>.pre-restore` and records their SHA-256 in the `rejected` event. A damaged or future-schema index is kept as `rejected-index.json.bak` and rebuilt from the ledger. Mutating commands hold a lock file, and state files are written by temp file plus replace.

After `reject`, the target file is byte-identical to its state before `propose` (the command verifies the SHA-256 and exits 4 on a mismatch), while the knowledge entry and the ledger line remain.

## Storage-model alternatives priced

| Option | Cost | Verdict |
|---|---|---|
| Archive instead of delete on rollback, with `outcome: rejected` on the instinct | No new store, but the candidate may have touched that same file, and a byte-exact restore removes the note | Insufficient alone; the archived-instinct rule still applies to instincts |
| A third layer of knowledge and ledger files (this design) | Two small directories and one stdlib script | Chosen |
| Store rejections in `docs/solutions/` | Mixes a local, possibly sensitive layer with a committed one | Rejected |

## Verification

- [ ] After `reject`, the target's SHA-256 equals the value captured at `propose`
- [ ] The knowledge entry and a `rejected` ledger line remain after the rollback
- [ ] A `validated-worse` rejection blocks `check`; an `environment-failure` one does not
- [ ] A superseded or stale rejection does not block
- [ ] A record with an unrecognized `schema` is reported and skipped
- [ ] `prune` without `--confirm` refuses and removes nothing
- [ ] No secret-shaped string appears in `.nexus/ledger/` or `.nexus/knowledge/`
