// =============================================================================
// review-fanout-workflow.js
//
// TEMPLATE TO ADAPT -- NOT a production script and NOT meant to run verbatim.
//
// An executable scaffold for the multi-agent-code-review pipeline: the
// dimensions -> find -> adversarially-verify shape. Each reviewer persona is a
// "dimension"; it returns structured findings; each surviving finding is then
// refuted by an independent agent before it reaches a human. This is the
// runnable form of Stages 3-6 of the parent SKILL.md -- copy it into a review
// flow and adapt the PERSONAS list, the two schemas, and the synthesis prompt.
//
// The two schemas below are the skill's own contracts:
//   - FINDINGS_SCHEMA mirrors references/findings-schema.md
//   - VERDICT_SCHEMA  mirrors references/validator-template.md
// Keep them in sync with those files; do not invent a parallel shape.
//
// -----------------------------------------------------------------------------
// GRACEFUL DEGRADATION (REQUIRED)
//
// Dynamic Workflows is a plan-gated research-preview capability that may be
// absent in the user's harness. NEVER hard-depend on it. When the Workflow
// runtime is unavailable, fall back, in order of decreasing surface:
//   1. dispatch the personas as a handful of isolated subagents (Stage 4 of the
//      SKILL.md run by hand), or
//   2. a single reviewer doing one sequential read-only pass (smallest surface).
// The decision guide for whether a fan-out is warranted at all is the
// agent-orchestration-primitives skill; this template does not duplicate it.
//
// -----------------------------------------------------------------------------
// SCOPE-FIRST TOKEN CAUTION (REQUIRED)
//
// A persona fan-out + per-finding verification carries a 5-15x token multiplier.
// Before running at full scale:
//   1. Calibrate on ONE module (or a <=800-line slice of the diff) first.
//   2. Review the execution plan on the FIRST trigger -- confirm the persona set
//      and the resolved diff base ref before fanning out.
//   3. Confirm with the user before reviewing the whole change set.
// Pair this with hard budget controls -- see the ai-billing-safeguards skill.
//
// -----------------------------------------------------------------------------
// SKILL-NATIVE: this template introduces no outbound call, no new dependency,
// and no credential. The subagents it spawns use only the harness's own local
// read tools over the local diff and the local agent definitions.
// =============================================================================

// The phase titles here must match the phase() strings used in the body below.
export const meta = {
  name: 'review-fanout-verify',
  description: 'Review a diff across reviewer-persona dimensions and refute each finding',
  phases: [
    { title: 'Review', detail: 'one reviewer persona per dimension, in parallel' },
    { title: 'Verify', detail: 'an independent agent tries to refute each finding' },
    { title: 'Synthesize', detail: 'merge confirmed findings into one ranked report' },
  ],
}

// ADAPT: the per-diff persona set. Stage 3 of the SKILL.md selects these from
// the diff's content -- always-on lenses plus conditional lenses. Trim this to
// what the diff actually touches; an irrelevant persona invents noise to look
// useful. Record which were skipped so coverage stays auditable.
const PERSONAS = [
  { key: 'correctness', prompt: 'logic errors, off-by-one, nil/None, wrong branches' },
  { key: 'maintainability', prompt: 'naming, duplication, dead code, structure' },
  { key: 'testing', prompt: 'untested branches, missing edge-case coverage' },
  { key: 'project-standards', prompt: 'does this do what its intent claims; house style' },
  // Conditional (include only when the diff matches the trigger):
  // { key: 'security', prompt: 'input handling, auth, crypto, secrets' },
  // { key: 'performance', prompt: 'loops over user-sized data, queries, hot paths' },
  // { key: 'api-contract', prompt: 'breaking changes to a consumed interface/schema' },
]

// ADAPT: forcing a schema makes each agent call a StructuredOutput tool, so
// agent() returns a validated object -- no brittle text parsing. This mirrors
// references/findings-schema.md; confidence is one of five anchors, never
// interpolated.
const FINDINGS_SCHEMA = {
  type: 'object',
  required: ['findings'],
  properties: {
    findings: {
      type: 'array',
      items: {
        type: 'object',
        required: ['title', 'severity', 'file', 'line', 'confidence', 'persona'],
        properties: {
          title: { type: 'string' },
          severity: { enum: ['P0', 'P1', 'P2', 'P3'] },
          file: { type: 'string' },
          line: { type: 'integer' },
          confidence: { enum: [0, 25, 50, 75, 100] },
          persona: { type: 'string' },
          requires_verification: { type: 'boolean' },
          suggested_fix: { type: 'string' },
        },
      },
    },
  },
}

// ADAPT: the refutation verdict, mirroring references/validator-template.md. The
// validator is adversarial by design -- it tries to prove the finding is NOT
// real, and defaults to refuted when it cannot substantiate it from the code.
const VERDICT_SCHEMA = {
  type: 'object',
  required: ['verdict', 'rationale', 'adjusted_confidence'],
  properties: {
    // `unrefuted`: a derivation exists but at least one link is unverified.
    verdict: { enum: ['confirmed', 'unrefuted', 'refuted'] },
    rationale: { type: 'string' },
    adjusted_confidence: { enum: [0, 25, 50, 75, 100] },
    derivation: {
      type: 'array',
      items: {
        type: 'object',
        required: ['claim', 'file', 'line', 'verified'],
        properties: {
          claim: { type: 'string' },
          file: { type: 'string' },
          line: { type: 'integer' },
          verified: { type: 'boolean' },
        },
      },
    },
  },
}

// ADAPT: how the diff base ref arrives. Workflow scripts have NO filesystem
// access, so scout the scope inline BEFORE calling Workflow (Stage 1 of the
// SKILL.md) and pass `{ base, intent }` in as `args`. This is the scope-first
// calibration path -- every persona must review the SAME lines.
const base = (args && args.base) || 'HEAD'
const intent = (args && args.intent) || 'unstated -- write a 1-3 sentence intent first'

// ---- security evidence: associate a projection only when bound ---------------
//
// `args.security_projection` is the output of security-review's
// project-review-findings.py; `args.expected_context` is the caller's own pinned
// revision, root/scope fingerprints and run identity (never read from the
// projection). Extension findings never enter the persona merge, the confidence
// gate or the refutation pass: their state and evidence belong to the evaluator
// (references/findings-schema.md, "Security evidence extension").
const CONTEXT_REQUIRED = ['revision', 'root_fingerprint', 'scope_fingerprint', 'input_run_fingerprint']
const REVIEW_STATES = ['confirmed', 'pending', 'corrected', 'rejected']
const caveats = []

function toGeneric(f) {
  return {
    id: f.id,
    fingerprint_key: f.fingerprint_key,
    title: f.title,
    severity: f.severity,
    file: f.file,
    line: f.line,
    locationless: f.locationless,
    confidence: f.confidence_band,
    persona: 'security',
    requires_verification: f.review_state === 'pending',
    review_state: f.review_state,
    source_severity: f.source_severity,
    source_confidence: f.source_confidence,
    source_disposition: f.source_disposition,
    release_blocking: f.release_blocking,
    security: f.security,
  }
}

function associateSecurity(proj, exp) {
  if (!proj) return { associated: false, items: [] }
  const submitted = proj.binding && proj.binding.submitted
  const bound =
    proj.binding && proj.binding.state === 'bound' && submitted && exp &&
    CONTEXT_REQUIRED.every((k) => k in exp) &&
    Object.keys(exp).every((k) => submitted[k] === exp[k])
  if (!bound) {
    caveats.push('security_projection_refused: not bound to the expected review context; no completeness claim')
    return { associated: false, items: [] }
  }
  // Fail closed: a finding the tiers cannot place would otherwise vanish.
  const placeable = (f) =>
    f && typeof f.id === 'string' && typeof f.fingerprint_key === 'string' &&
    REVIEW_STATES.includes(f.review_state)
  if (!Array.isArray(proj.findings) || !proj.findings.every(placeable)) {
    caveats.push('security_projection_refused: malformed projected finding; no completeness claim')
    return { associated: false, items: [] }
  }
  const byKey = new Map()
  for (const f of proj.findings.map(toGeneric)) {
    const group = byKey.get(f.fingerprint_key)
    if (!group) {
      byKey.set(f.fingerprint_key, [f])
    } else if (JSON.stringify(group[0].security) === JSON.stringify(f.security) && group[0].review_state === f.review_state) {
      group[0].duplicate_count = (group[0].duplicate_count || 1) + 1
    } else {
      group.push(f)
      caveats.push(`conflicting_security_duplicate: ${f.fingerprint_key}`)
    }
  }
  return { associated: true, items: [...byKey.values()].flat() }
}

const securityInput = associateSecurity(
  args && args.security_projection,
  (args && args.expected_context) || null,
)

// ---- find: one reviewer per dimension, dispatched in parallel ---------------
//
// parallel() is a BARRIER (it awaits all personas). A barrier is the CORRECT
// choice here -- the merge step below needs the FULL finding set at once to do
// cross-reviewer promotion (a fingerprint two personas independently land on is
// promoted one confidence step). That is the textbook justification for a
// barrier; do not "optimize" it into a pipeline.
phase('Review')
const reviews = await parallel(
  PERSONAS.map((p) => () =>
    agent(
      `You are the ${p.key} reviewer. Intent of the change: ${intent}. ` +
        `Review the diff at base ${base} through your lens only (${p.prompt}). ` +
        `Read-only. Return findings in the schema; persona = "${p.key}".`,
      { label: `review:${p.key}`, phase: 'Review', schema: FINDINGS_SCHEMA },
    ),
  ),
)

// Collect, then dedup + cross-reviewer promotion across the WHOLE set (Stage 5).
// This is plain deterministic code, not an agent -- the loop holds the merge.
const raw = reviews.filter(Boolean).flatMap((r) => r.findings || [])
const merged = new Map()
for (const f of raw) {
  // Fingerprint: file + line bucket (+/-3) + normalized title (SKILL.md Stage 5).
  const fp = `${f.file}|${Math.round(f.line / 3)}|${(f.title || '').toLowerCase().trim()}`
  const seen = merged.get(fp)
  if (!seen) {
    merged.set(fp, { ...f, agreed_by: [f.persona] })
  } else {
    seen.agreed_by.push(f.persona)
    // Cross-reviewer agreement promotes confidence one anchor step (cap 100).
    const anchors = [0, 25, 50, 75, 100]
    seen.confidence = anchors[Math.min(anchors.indexOf(seen.confidence) + 1, 4)]
  }
}
const deduped = [...merged.values()]
log(`${raw.length} raw finding(s) -> ${deduped.length} after dedup/promotion`)

// ---- adversarially verify: refute each finding that is not already proven ---
//
// Only findings below anchor 100 (or flagged requires_verification) need a
// refutation pass; a proof-backed 100 is kept as-is. The verifier is a FRESH
// agent that did not produce the finding (validator-template.md).
phase('Verify')
const toVerify = deduped.filter((f) => f.confidence < 100 || f.requires_verification)
const verdicts = await parallel(
  toVerify.map((f) => () =>
    agent(
      `Independently verify this code-review finding -- REFUTE it if you can. ` +
        `Default to skepticism. Title: "${f.title}". Persona: ${f.persona}. ` +
        `Location: ${f.file}:${f.line}. Diff base: ${base}. Read the actual ` +
        `code and decide if the defect is real and reachable. Answer unrefuted ` +
        `when you built a derivation but one link is unverified.`,
      { label: `verify:${f.file}:${f.line}`, phase: 'Verify', schema: VERDICT_SCHEMA },
    ).then((v) => ({ ...f, verdict: v })),
  ),
)

// Apply verdicts, then the deliberately-LATE confidence gate (Stage 5 step 4):
// suppress below anchor 75, except a P0 at 50+ which always surfaces. Suppressed
// findings are kept (appendix tier), never deleted.
const judged = verdicts.filter(Boolean)
const adjudicated = [
  ...deduped.filter((f) => f.confidence === 100 && !f.requires_verification),
  ...judged
    .filter((f) => f.verdict.verdict !== 'refuted')
    .map((f) => ({ ...f, confidence: f.verdict.adjusted_confidence, validation: f.verdict.verdict })),
]
const survivors = adjudicated.filter(
  (f) => f.confidence >= 75 || (f.severity === 'P0' && f.confidence >= 50),
)
// An unrefuted survivor is reported apart: it is never worded or counted as
// confirmed, and it does not fail the review on its own (findings-schema.md).
const headline = survivors.filter((f) => f.validation !== 'unrefuted')
const unrefuted = survivors.filter((f) => f.validation === 'unrefuted')
const appendix = [
  ...adjudicated.filter((f) => !survivors.includes(f)),
  // Refuted findings are kept with their rationale, never dropped.
  ...judged
    .filter((f) => f.verdict.verdict === 'refuted')
    .map((f) => ({ ...f, validation: 'refuted', suppressed_reason: f.verdict.rationale })),
]

// Security extension findings bypass the gate: confirmed ones headline, pending
// ones stay visibly pending, rejected/corrected ones go to the explicit appendix.
// Reviewer agreement and the gate never change their state or confidence.
const securityItems = securityInput.items
const securityHeadline = securityItems.filter((f) => f.review_state === 'confirmed')
const securityPending = securityItems.filter((f) => f.review_state === 'pending')
const securityAppendix = securityItems
  .filter((f) => f.review_state === 'rejected' || f.review_state === 'corrected')
  .map((f) => ({ ...f, suppressed_reason: `security-${f.review_state}` }))
const allHeadline = [...headline, ...securityHeadline]
const allAppendix = [...appendix, ...securityAppendix]
const projectionState = args && args.security_projection
const securityCoverage = projectionState
  ? {
      associated: securityInput.associated,
      computed_health: securityInput.associated ? projectionState.source.computed_health : null,
      complete_review: securityInput.associated && projectionState.claims.complete_review === true,
      reason_codes: securityInput.associated ? projectionState.source.reason_codes : [],
    }
  : null
log(`${allHeadline.length} headline finding(s), ${securityPending.length} pending, ${allAppendix.length} in appendix tier`)

// ---- synthesize: one agent ranks the confirmed survivors into a report ------
phase('Synthesize')
const report = await agent(
  `Synthesize these confirmed code-review findings into one report ranked by ` +
    `severity then confidence. Note which personas agreed on each (agreed_by). ` +
    `List the pending (needs live validation) security items and the appendix (suppressed) tier separately; ` +
    `never present a pending item as confirmed or a rejected item as a fix to apply. ` +
    `State the security coverage and caveats verbatim.\n` +
    `List unrefuted findings under their own heading with the unverified link; never present one as confirmed.\n` +
    `Headline: ${JSON.stringify(allHeadline, null, 2)}\n` +
    `Unrefuted: ${JSON.stringify(unrefuted, null, 2)}\n` +
    `Pending: ${JSON.stringify(securityPending, null, 2)}\n` +
    `Appendix: ${JSON.stringify(allAppendix, null, 2)}\n` +
    `Security coverage: ${JSON.stringify(securityCoverage)}\n` +
    `Caveats: ${JSON.stringify(caveats)}`,
)

// The return value is handed back to the caller, not shown to the user -- relay
// what matters from it yourself.
return {
  personaCount: PERSONAS.length,
  headline: allHeadline.length,
  unrefuted: unrefuted.length,
  pending: securityPending.length,
  appendix: allAppendix.length,
  findings: { headline: allHeadline, unrefuted, pending: securityPending, appendix: allAppendix },
  securityCoverage,
  caveats,
  report,
}
