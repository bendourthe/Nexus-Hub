# Nexus-Hub Domain Glossary

Ubiquitous language for Nexus-Hub design discussions, plans, and reviews. Each term carries a definition, the synonyms the project does not use for it, and its relationships. Architecture lives elsewhere; this file names the language only.

## Workflow Record

**Definition**: A scoped description linking a business operation's actor, trigger, state changes, implementation path and outcome to revision-bound code evidence and explicit unknowns.

**Avoid**: execution trace, product requirement, complete repository map

**Relationships**: Uses a report-local workflow ID shared by description, path coverage and risk views; source inspection alone does not establish runtime behavior.

## Path Coverage

**Definition**: The declared evidence state for each applicable normal, denied, duplicate, concurrent, uncertain, partial-failure or recovery path within a selected workflow.

**Avoid**: code coverage percentage, proof of safety, test count

**Relationships**: Connects source inspection, existing tests, executed checks and runtime observations without treating those states as interchangeable.

## Unknown Effect

**Definition**: A dispatched action whose authoritative outcome is unavailable, so a missing response cannot establish whether the action changed anything.

**Avoid**: failed write, safe retry, completed action

**Relationships**: Requires status reconciliation or established service idempotency before a mutating retry; separate from a confirmed pre-dispatch failure or completed effect.

## Maintenance Job

**Definition**: One bounded investigation of a scoped problem with a named owner, stable identity, verification evidence, and terminal disposition.

**Avoid**: trigger, pull request, worker session

**Relationships**: Multiple triggers can refer to one active job; a job can finish without a pull request, and a changed problem can require an explicit reopen.

## Problem Signature

**Definition**: A non-secret identity for a problem within its repository, environment, and work-class scope, used to compare related maintenance triggers.

**Avoid**: raw error text, event ID, universal deduplication key

**Relationships**: A source event identifies one trigger; a problem signature groups relevant triggers without proving concurrency ownership or permission.

## Scoped Decision

**Definition**: Provenance-backed owner advice whose applicability depends on its named scope, context, and supersession conditions.

**Avoid**: cached consent, standing approval, permanent authorization

**Relationships**: Can guide a maintenance job while applicable; native authorization still controls consequential actions and private-data access.

## Outcome Population

**Definition**: The explicitly defined set of jobs or pull requests included in a reported metric, with pending records and exclusions counted separately.

**Avoid**: all activity, success rate without a denominator, PR count as job count

**Relationships**: Job disposition and pull-request outcome use different populations; human review time and human code-edit time are separate measures.

## Worktree Root

**Definition**: The configured local parent directory for linked worktrees across repositories, proposed for standardized use by the v4.15.6 plan.

**Avoid**: main repository, clone root, vendor cache

**Relationships**: Contains repository-identity namespaces and their linked worktrees; main checkouts and installed Nexus-Hub files have separate locations.

## Repository Identity

**Definition**: A local identity that ties a worktree namespace to one proven Git common directory and distinguishes separate clones even when they share a basename or remote.

**Avoid**: repository basename, remote URL, branch name

**Relationships**: Owns a worktree namespace; each linked worktree also has its own identity and working directory.

## Worktree Migration Manifest

**Definition**: A reviewed local list of exact worktree operations with bound source/destination identities, preservation evidence, authorization, and state preconditions.

**Avoid**: approval record, cleanup verdict, branch list

**Relationships**: Describes proposed operations; execution receipts prove outcomes, and the applicable native authority remains separate.

## Keyword Style

**Definition**: A title or heading form that names a topic, category, or object as a noun phrase, with no finite verb, no clause, no stated conclusion, and no terminal punctuation (for example "Revenue by Region").

**Avoid**: topic sentence, label sentence, headline

**Relationships**: Required form for every generated title and heading (requirement S1). Not the same as sentence case, which governs capitalization only; "Revenue by region" is Keyword Style in sentence case. Opposite of Full Sentence Style.

## Full Sentence Style

**Definition**: A title or heading form that states an action or an assertion as a sentence (for example "Revenue grew 12% in EMEA" or "Configure database connections").

**Avoid**: action title, assertion title, takeaway title (use Full Sentence Style as the single name)

**Relationships**: Disallowed for generated titles and headings under requirement S1. Covers both imperative action titles and declarative assertion titles. Opposite of Keyword Style.

## Coverage Backfill

**Definition**: Writing tests after the implementation for the purpose of raising a coverage number, rather than to specify or protect a named behavior.

**Avoid**: test hardening, coverage improvement

**Relationships**: The behavior the Testing Discipline rule removes. Not the same as a characterization test (written before a refactor against the pre-refactor revision) or a regression test (fails on the pre-fix revision), both of which remain legitimate. Detected after the fact by `false-confidence-test-audit`.

## Legacy Instruction Block

**Definition**: The contiguous run of lines in an installed instruction file, outside the `NEXUS_HUB_START` / `NEXUS_HUB_END` markers, whose every line exactly matches a line some past Nexus-Hub release shipped; any line the user edited or added is not part of it.

**Avoid**: old install, stale section, pre-marker region (the region may also hold user content)

**Relationships**: Detected by the shared legacy-block detector and removable only by hash-bound consent. Not the same as the managed block (inside the markers) or user content (outside the markers, not fingerprint-matched).

## Skill-Index Pointer

**Definition**: The short block rendered in place of the embedded `{{SKILL_INDEX}}` table, stating that skills are installed natively and where the full index file lives.

**Avoid**: index stub, lazy index, index removal

**Relationships**: Opt-in via `NEXUS_HUB_SKILL_INDEX=pointer`; rendered only where Native Skill Enumeration holds. The full embedded index remains the default.

## Native Skill Enumeration

**Definition**: A platform lists installed skills to the model on its own, from a skills directory Nexus-Hub actually writes for the current install scope.

**Avoid**: skill support, skill-capable (both blur read support with an installed tree)

**Relationships**: Requires both a VERIFIED read path in `docs/policy/platform-read-contracts.json` and a matching Nexus-Hub skill destination for the scope. Gate for the Skill-Index Pointer.

## Tracer Bullet

**Definition**: The thinnest production-quality path that takes real input through every layer a piece of work touches to real output, built first and kept, so later phases widen it rather than add layers it never reached.

**Avoid**: golden path (means an internal-developer-platform paved road in `platform-engineer`), prototype, spike, stub path, hello world (when the work is a multi-layer feature)

**Relationships**: Alias: walking skeleton. Not the same as a spike, which is thrown away. Narrower than an MVP, which is judged by user value rather than by layer coverage. Required as Phase 1 of multi-layer plans by `implementation-plan` (plan v4.19.1).

## Leading Word

**Definition**: A compact, pretraining-anchored term the model already treats as a unit, used in place of a paragraph that describes the same concept.

**Avoid**: magic word, keyword, buzzword, prompt shortcut

**Relationships**: Two kinds: catalog-internal (`SKIP`, `Verification`) and borrowed canonical (tracer bullet, strangler fig). Owned for skill authoring by `agent-writing-theory.md` and for prompts and briefs by `prompt-engineering` (plan v4.19.1). Not the same as Keyword Style, which governs heading form.

## Tier Line

**Definition**: The closing line of a `/visualize` answer that names the output tier used, the observable reason a lower or higher rung was or was not used, whether redaction ran and how many values it changed, and whether host capability was assumed.

**Avoid**: render note, output footer, fallback notice

**Relationships**: Required by `inline-visualization` (plan v4.13.9). Reports a choice made on the `html-output-conventions` ladder; it is not the ladder itself. Exists so a terminal host that cannot draw a chart never implies that it did.

## Cut Phase

**Definition**: A plan phase declared independently droppable in the plan itself, so that omitting it is recorded as a known gap with a reason and never blocks the final phase.

**Avoid**: optional phase, stretch phase, bonus phase (none of these require the cut to be recorded)

**Relationships**: Distinct from a nice-to-have task, which is a single cuttable task inside a phase. Every cut is recorded by `known-gaps-tracker`. The final phase never depends on a Cut Phase (plan v4.13.9).

## Refactor-First

**Definition**: The rule that a change landing in scattered, duplicated, or tangled code is preceded by a behavior-preserving refactor proven by a green test run, and that the refactor and the change are never verified as one step.

**Avoid**: cleanup-first, prep refactor, refactor-and-change (the last names the violation, not the rule)

**Relationships**: Owned by `refactoring-expert` (plan v4.14.2). Sequencing only; what structure to aim for is owned by `code-simplification`'s design invariants. Composes with one local commit per phase: two verified steps inside one phase commit, not two commits.

## Anchor Clause

**Definition**: A distinctive clause of a rule, recorded in a rule-ownership test, whose presence marks the owner file and whose absence from non-owner files is checked as a copy-paste tripwire.

**Avoid**: anchor phrase, rule title, keyword (a title is what a handoff legitimately repeats)

**Relationships**: Used by `tests/skills/test_rule_ownership.py` (plan v4.14.2). Narrower than rule ownership: absence of the clause does not prove a paraphrased restatement is absent.

## UNGATED

**Definition**: A quality-gate outcome meaning the gate could not judge the work, because it has no required criteria, or a required criterion has no evidence. For an automatic criterion, no evidence means no measured value or a zero denominator; for a manual criterion, no recorded judgment.

**Avoid**: skipped, N/A, pass-by-default, inconclusive (the last is `verification-before-completion`'s word for a review that ran without a verdict)

**Relationships**: One of the outcomes in `quality-gate-definitions` (plan v4.14.4), beside PASS, PARTIAL, FAIL (fixable), and FAIL (blocking). Never a kind of PASS. The user-facing "not verified" report it leads to is owned by `verification-before-completion`.

## Harness-Native Index

**Definition**: A memory file the agent itself writes during its turn with ordinary file tools, holding pointers into the `nexus-memory` substrate and harness-only preferences, which the agent repairs when it disagrees with the substrate (Claude Code's `MEMORY.md` is one).

**Avoid**: host memory, native store, second store

**Relationships**: Defined in `docs/policy/memory-substrate-contract.md`. Not the same as a Host-Generated Store, which the agent never writes or repairs (plan v4.14.5).

## Host-Generated Store

**Definition**: A memory store the host platform fills outside the agent's turn, by background extraction or consolidation, and that the vendor documents as generated state not to be edited; Codex Memories under `~/.codex/memories/` is the first instance.

**Avoid**: harness-native index, host index, memory file, platform memory (ambiguous between the two classes)

**Relationships**: Proposed for `docs/policy/memory-substrate-contract.md` by plan v4.14.5. Not the same as a Harness-Native Index. Its content reaches the agent only when the host injects it, and is treated as untrusted data.

## Settings Control

**Definition**: One user-facing default in Nexus-Hub Settings (for example default effort) that maps to one documented key per tool and is offered only after its effect was observed in a fresh session of each tool it writes.

**Avoid**: toggle, switch, preference, option (each suggests a setting with no proof behind it)

**Relationships**: Defined in `scripts/lib/settings_control/catalog.json` (plan v4.14.6). Broader than a vendor key; a control fans out to one key per tool. A control's per-tool cell is either backed by a Proof Record or marked Not-Settable.

## Proof Record

**Definition**: The dated observation, in a fresh session of the real tool, that a settings write changed what the tool did, quoting the observed output or naming the manual observation steps.

**Avoid**: test result, verification, evidence (too broad), docs check

**Relationships**: Required for every Settings Control write (plan v4.14.6, Phase 1). Not the same as a vendor source URL, which proves a key is documented, not that it takes effect.

## Override Layer

**Definition**: Any place that can beat a user-level default in a tool's documented precedence order: an environment variable, a project or repository settings file, a managed or organization policy, a launch flag, or a choice the tool's own UI remembers.

**Avoid**: higher scope, conflict, overwrite

**Relationships**: Reported by `nexus-hub settings show` as `overridden-by <layer>` with a fix line (plan v4.14.6). Read by Nexus-Hub Settings, never written.

## Not-Settable

**Definition**: The catalog state of a tool cell for which no vendor-documented user-level key exists or no Proof Record could be produced, always shown with its reason instead of a control.

**Avoid**: unsupported, disabled, grayed out, coming soon

**Relationships**: Opposite of an admitted Settings Control cell (plan v4.14.6). Each Not-Settable cell a vendor could later make settable is recorded as a known gap.

## Test-Integrity Finding

**Definition**: A change-set pattern that can turn a red check green without fixing the code under test, such as a deleted test, an added skip marker, a loosened assertion, a narrowed test selection or a lowered coverage threshold, reported with its rule and location.

**Avoid**: test cheating, reward hack (for a single finding), false positive (for an unjustified finding)

**Relationships**: Detected by the change-set mode of `false-confidence-test-audit` (plan v4.22.3). A finding passes the implement-phase gate only with a waiver: a written justification, plus recorded human approval for a deleted test file or a lowered threshold. Narrower than reward hacking, which `loop-engineering` defines for any proxy metric. Not the same as a false-confidence test, which passes regardless of correctness without any change.

## Check Receipt

**Definition**: A record that the maintainer-declared check command exited 0 on one exact content tree, written and judged by the installed receipt core, never edited by hand.

**Avoid**: proof, attestation, certificate, green build

**Relationships**: Read by the opt-in publication tripwire hook (plan v4.22.3). Keyed by content tree, so a commit whose tree matches an already checked tree reuses it. Narrower than evidence: a receipt shows that a command ran and passed, not that the change is correct, and an agent with shell access can defeat it.

## Eyebrow

**Definition**: A small label set above a heading, often uppercase or monospace; it is earned when it carries information the heading lacks (a category, a step in a real sequence, a status, a date) and decorative otherwise.

**Avoid**: kicker (for an earned label), overline, tagline, subtitle

**Relationships**: Judged by the `hallmark-design` earned-eyebrow gate (plan v4.22.6), with its size and weight deferred to `web-typography`. A decorative eyebrow is one instance of the default attractor `document-to-interactive-html` warns about. Not the same as a section number in a document's own outline, which is navigation rather than decoration.

## High-Frequency Surface

**Definition**: An interface element a user triggers many times a day, such as a context menu, command palette, menu-item hover or tab switch, where any animation is paid on every use.

**Avoid**: frequent component, hot path (for UI)

**Relationships**: Governs the frequency-of-use rule in `hallmark-design` gate 25 (plan v4.22.6): no entrance animation and at most a short exit. Reduced-motion requirements stay with `accessibility-engineering`. Not the same as a performance hot path, which concerns compute rather than perceived time.

## Critical-Path Job

**Definition**: The non-aggregate CI job whose finish time sets when the required aggregate check (`ci-required`) can resolve, measured from the run's creation by `ci_latency_audit.py` (plan v4.15.7).

**Avoid**: slowest job (when it is an aggregate such as `report`), bottleneck step, long pole

**Relationships**: Determined by the `needs` graph, not by which job finishes last; aggregate jobs always finish last and are excluded. Shortening any other job does not shorten the run.

## Partition Proof

**Definition**: A test that collects pytest node IDs once unsharded and once per shard and asserts the shard sets are pairwise disjoint and their union equals the unsharded set (plan v4.15.7).

**Avoid**: shard check, coverage test (for this purpose), glob match test

**Relationships**: Stronger than a file-name glob check, which models `--ignore-glob` rather than running pytest. Complements `tests/workflows/test_ci_runs_every_repo_test.py`, which proves every test root is selected by some CI job.

## Keep-Working Case

**Definition**: A case in an instruction-file eval set that checks an existing behavior the edit must not change, run in both the baseline and the after arm (plan v4.15.11).

**Avoid**: regression test (too broad), negative case, control case

**Relationships**: Narrower than a regression set. Not the same as a negative case, which checks that the new rule does not fire where it should not.

## Isolation Canary

**Definition**: A case run before any instruction-file eval that proves the test session loads only the instruction text under test and none of the operator's installed instruction files (plan v4.15.11).

**Avoid**: smoke test, sanity case, clean-room check

**Relationships**: A failed canary turns every case in that run into "not run". Complements the isolation and model-pin contract in `skill-eval-loop/references/cli-adapter.md`.

## Tier Direction

**Definition**: The rule that component source references semantic design tokens (named by purpose) and never primitive tokens (raw palette or scale values), so a theme or rebrand changes only the semantic layer.

**Avoid**: token layering, token hierarchy rule, alias direction

**Relationships**: Owned by the agent-readable design-system reference in `frontend-ui-engineering` (plan v4.22.11); enforced where possible by the lint contract in `interface-review`, which defers to that owner. Role naming and theme behavior for color stay with `color-systems`. Not the same as tier placement in the model map, which ranks models.

## Hotspot Triage

**Definition**: The step that lists the measured top hotspots of a profile (five, extended to cover at least 80 percent of self time, capped at ten) and matches each to exactly one case before any code changes.

**Avoid**: perf review list, bottleneck sweep, optimization pass

**Relationships**: Case table owned by `performance-review`; always run first by `code-optimizer`, which stops for approval on review requests (plan v4.22.11). Narrower than a performance review, which also covers caching correctness and boundary conditions. Not the same as a UI hot path, which concerns perceived time.

## Accepted Outcome

**Definition**: The observable result the user has agreed the task must achieve, with its proving action and preserved constraints.

**Avoid**: stretch target, model score, best effort

**Relationships**: Required for task completion; distinct from an optional stretch outcome and governed by the existing completion contract.

## Stretch Outcome

**Definition**: An optional stronger result explored on the same problem axis without replacing the accepted outcome or expanding task authority.

**Avoid**: new acceptance threshold, automatic scope increase, promised speedup

**Relationships**: May guide exploration; failing to achieve it does not alter whether the separately accepted outcome was met.

## Preserved Constraint

**Definition**: A named behavior or boundary that remains true while the agent pursues the accepted or stretch outcome.

**Avoid**: suggested check, optional safeguard, subjective quality score

**Relationships**: Expressed in independently selected acceptance cases; cannot be weakened to claim success.

## Feature Path

**Definition**: One way a control can reach one host on the running build, described by its source, its timing and a one-sentence reason.

**Avoid**: capability flag, supported, works

**Relationships**: A control and host hold a list of feature paths; the headline shown to the user is the fastest working timing among them.

## Effective Value

**Definition**: The value a session's own vendor process reports it is using, read after any change inside the session.

**Avoid**: applied value, saved value, confirmed value

**Relationships**: Not the same as the requested value or a session acknowledgment; display data only, never a security fact.

## Session Acknowledgment

**Definition**: A vendor process's answer that it accepted a value the relay sent, recorded once at the time of the answer.

**Avoid**: in effect, applied, success

**Relationships**: Earlier and weaker than an effective value: a later pick inside the session changes the effective value and leaves the acknowledgment as it was.

## Brittle Test

**Definition**: A test that fails on a behavior-preserving change because it asserts implementation detail such as markup, private calls or exact copy instead of observable behavior.

**Avoid**: flaky test, fragile test, snapshot test (as a synonym)

**Relationships**: Opposite failure direction to a false-confidence test, which passes when the code is wrong; not the same as a flaky test, which fails intermittently without a code change.

## Exemplar Test

**Definition**: An existing test in the area an agent is about to write tests for, which the agent is likely to imitate.

**Avoid**: reference test, golden test, template test

**Relationships**: The exemplar step audits exemplar tests before new tests are generated; an exemplar test can be REAL, WEAK, FALSE-CONFIDENCE or BRITTLE.
