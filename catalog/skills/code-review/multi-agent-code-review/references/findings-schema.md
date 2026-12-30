# Findings Schema

The structured contract every persona agent returns and the merge stage consumes. It is the operational form of the field table in [confidence-anchored-scoring](../../code-quality/references/confidence-anchored-scoring.md) section 6. Keeping every persona on one schema is what makes fingerprint dedup and cross-reviewer promotion possible.

## Shape

Each agent returns a JSON array of finding objects. An agent with nothing to report returns `[]`. No prose around the array.

```json
[
  {
    "title": "Off-by-one in pagination offset",
    "severity": "P1",
    "file": "src/api/list.ts",
    "line": 47,
    "confidence": 75,
    "persona": "correctness",
    "requires_verification": false,
    "pre_existing": false,
    "autofix_class": "assisted",
    "suggested_fix": "Use (page - 1) * size; the current page * size skips the first page of results."
  }
]
```

## Fields

| Field | Type | Rule |
|---|---|---|
| `title` | string | Short, specific. Feeds the dedup fingerprint, so name the *issue*, not the file. |
| `severity` | enum | `P0` / `P1` / `P2` / `P3`. Impact, not evidence. |
| `file` | string | Repo-relative POSIX path. Feeds the fingerprint. |
| `line` | integer | Best-known line in the changed file. Feeds the fingerprint (bucketed +/-3). |
| `confidence` | enum | Exactly one of `0 / 25 / 50 / 75 / 100`. Never interpolate. Anchor 0 means "do not emit". |
| `persona` | string | The persona name from [persona-selection.md](persona-selection.md) (e.g. `correctness`, `security`). Drives attribution, demotion, and promotion provenance. |
| `requires_verification` | boolean | `true` when confidence < 100 and the finding should get an independent validation pass before it blocks a merge. |
| `pre_existing` | boolean | `true` when the issue predates the diff (reported but not attributed to the change). |
| `autofix_class` | enum | `safe` (mechanical, auto-appliable) / `assisted` (human confirms) / `manual` (needs design judgment). |
| `suggested_fix` | string | The concrete remediation, specific enough to act on. |

## Validity rules

- `confidence` MUST be one of the five anchors. A finding with an interpolated value (e.g. 60) is malformed - reject it back to the agent.
- `severity` and evidence (`confidence`) are independent: a `P0` may sit at `confidence: 50` (a critical claim the producer has not yet confirmed) and a `P3` at `confidence: 100` (proven nit). The anchors, and the gate that reads them, are owned by [confidence-anchored-scoring](../../code-quality/references/confidence-anchored-scoring.md).
- An agent that emits a finding it would score at anchor 0 is malformed - anchor-0 findings are dropped at the source, not emitted.
- `file` must be repo-relative (no absolute or personal paths) so the fingerprint is stable across machines.

## Merged-finding extension (post-Stage-5)

After the merge stage, a surviving finding additionally carries provenance the agents do not set:

| Field | Set by | Meaning |
|---|---|---|
| `agreed_by` | promotion | List of personas that independently produced this fingerprint. |
| `promoted_from` | promotion | The pre-promotion confidence, when a step was applied. |
| `demoted` | demotion | `true` when mode-aware demotion lowered it one step. |
| `validation` | Stage 6 | One of `confirmed` / `unrefuted` / `refuted`, and the validator's one-line rationale. Absent when Stage 6 did not run. |
| `derivation` | persona or Stage 6 | The chain of links supporting the finding (below). |
| `suppressed_reason` | gate / validation | Why a finding was moved to the appendix tier (below gate, or refuted). |

Suppressed findings keep all their fields and move to the verbose/appendix tier; they are never deleted.

## Validation states and derivation

`validation` is a choice primitive, one value from a closed set, in the sense of the vocabulary owned by [[tool-design]].

| State | Meaning |
|---|---|
| `confirmed` | Every link of at least one derivation is verified, and the validator found no disconfirming evidence. |
| `unrefuted` | A concrete derivation exists, but at least one link is unverified. The validator could not disprove it and could not prove it. |
| `refuted` | The validator found disconfirming evidence, or could build no concrete derivation. |

A derivation is an ordered list of links, each citing its evidence:

```json
"derivation": [
  { "claim": "The request body reaches build_query unchanged", "file": "src/api/list.py", "line": 41, "verified": true },
  { "claim": "build_query interpolates it into the statement", "file": "src/db/query.py", "line": 12, "verified": false }
]
```

`verified` is a boolean primitive whose default is `false`. Cite a file and line wherever that reference alone is enough; add a `quote` only when the line cannot be read from the reviewed commit, for example command output.

Rules:

- One unverifiable link makes the whole finding `unrefuted`, never `confirmed`.
- A chain with zero links is not a chain: the finding is unsupported and is rejected, not admitted at low confidence.
- When two chains contradict each other, report both and name the contradiction. Neither silently wins; the finding is `unrefuted`.

## Verdict rule per mode

The review's pass or fail result depends on whether Stage 6 ran. The gate severity is `P1` unless the caller sets another.

| Mode | What fails the review |
|---|---|
| interactive | Stage 6 does not run, so `validation` is absent. The late confidence gate (Stage 5) stays the sole review severity gate, and the human decides. |
| autofix, report-only, headless | Any `confirmed` finding at or above the gate severity. A finding that skipped Stage 6 because it carries confidence 100 counts as confirmed. |

An `unrefuted` finding does not fail the review on its own, and is never worded or counted as confirmed. List it under its own heading so the reader can verify the open link.

## Security evidence extension

A finding projected from a normalized security envelope by [`project-review-findings.py`](../../security-review/scripts/project-review-findings.py) carries the extension below. Ownership of validation, health, coverage, receipts and dispositions stays with the security-review skill; this schema only carries them through. See the [generic review projection](../../security-review/references/generic-review-projection.md) for the field mapping. A finding without the extension follows the legacy fields above unchanged.

| Field | Meaning |
|---|---|
| `fingerprint_key` | `security:` plus the envelope finding id. Dedup uses this key, never file and line. |
| `locationless` | `true` when the source has no location. `file` and `line` are then `null`, never a placeholder value. |
| `review_state` | `confirmed`, `pending`, `corrected` or `rejected`. `pending` is the source `needs-live-validation`. |
| `source_severity`, `source_confidence`, `source_disposition`, `release_blocking` | Evaluator-owned values, unchanged. `severity` and `confidence` above are display mappings only. |
| `security.evidence_receipt_ids` | References into the envelope, never a second ledger. |
| `security.unavailable` | Fields the source schema cannot supply (proof class, reproducer, environment, duplicate links, expected and observed). They stay unavailable and are never inferred. |

Rules:

- Every association of an extension finding or its coverage with the current review checks the independently supplied expected review context. A projection that is not `bound` to it, or whose submitted bindings differ from it, is refused and the review reports no completeness claim.
- Reviewer agreement never upgrades `source_confidence`, the projected `confidence`, or the source health.
- Two records with the same `fingerprint_key` and identical `security` metadata merge and keep their evidence ids. Records with the same key and conflicting metadata stay separate and carry a caveat; neither wins.
- `validation` stays unset for an extension finding. A generic refutation pass does not apply to it, and a failure to reproduce is not a security rejection.
