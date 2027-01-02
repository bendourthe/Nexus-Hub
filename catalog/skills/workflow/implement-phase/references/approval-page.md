# Approval page template

Summary: layout of every approval round: the summary block printed in chat, the one-line choice box, and the page with its collapsed details.
Read this when: editing renderer wording, the summary of an action, the box question or display-only summaries.
Covers: summary lines and the word rule, authority items, the choice line, the box payload, collapsed details, and the legacy lines kept for compatibility.

The single display reference for upfront approval and manual questions. `approval_page.py` renders native data from `check_plan_completion.py record render`. The unflagged render prints the box payload for one explicitly bound session (`--question` is accepted and equals it):

- `chat_summary`: the summary block the agent prints whole in a chat message (status text around it may ask nothing else), and `summary_complete`.
- `question`: one line naming the action and scope, ending with `(round <id>)`, where the id is the first 12 characters of the challenge.
- `options`: Approve and Decline. `other_option`: add it only on a host whose box has no free-text choice.
- `capture.reply`: `click`, `word` or `none`, with `capture.reason` when it is `none`.
- `after_approval.start_goal_tracker`: for a create round on a platform with a goal command, the goal line without a code, offered as an optional step after the approval is recorded.

`--page` prints the same summary followed by the collapsed details, for reading only. `--code-line` prints the legacy line(s). With `--session auto` the payload prints with `capture.reply: none` and names the flag to pass. The completion contract's "Authorization policy", "Manual decisions" and "Approval origin" sections own scope, the three-step flow and genuine capture. This file owns wording and layout only.

The summary leads with what the round changes, what stays the same and the authority it grants or removes. Internal identifiers, detailed evidence and technical mechanics sit in the collapsed details. No page, summary or box shows a line to copy or an approval code, and the page is never put inside the box.

## Rules

- Everything above "Details (optional)" is written for someone who will read nothing else: the summary and the choice line together stay within 140 words, not counting the plan's own outcome bullets; no sentence or table cell runs past 25 words; and no internal term appears there: no HMAC, nonce, predicate, schema, `worktree prune`, `headRefOid`, `refs/heads`, script names, or file paths.
- The summary names every hard-to-undo result whenever its class is approved: the releases (`release`), the deletions (the cleanup rule, with `cleanup-merged` making it "merged branches and working folders nobody is using"), the archive (`archive-minor`), and permission prompts off (`unattended-with-bypass`). The result rows leave out mechanics such as commits, pushes, merges, branches, and pull requests; the Authority line names the approval classes, the repository and the branch route.
- Authority items are never shortened: approval classes, spend, plans left out, repository, branch, a restored retired record, a pause that stays or ends, task removals and un-ticked tasks. When the summary would pass the word rule, the optional result rows (In parallel, Time, Run it on, Open gaps in scope) move under Details first and the summary says "+N more changes in details." When the authority items alone do not fit, or one fails its shape check, they are still all shown, the summary is marked incomplete, and the round accepts no short reply (`short-reply-summary-incomplete`).
- Two renders of the same pending round produce identical text. The binder seals the summary block into the round, and the turn-end observer recognizes a delivered message that starts with it.
- Every detail sits in one collapsed block (`<details>`) under "Details (optional)". Detail text can never close that block: a closing tag inside a value is written as text.
- Under Details, technical terms are allowed. Every approval class in the hashed page gets one sentence in "What you are approving", with its bound stated only after it passes a strict shape check (branch and repository names, counts from 0 to 20, gap ids, gap kinds, and `ask-first:<name>` names). A class with no sentence, a bound of the wrong shape, or a bound that contradicts the page's own repository or branches renders nothing.
- Plan titles, plan goals, gap titles (the first ten, then a count), excluded-plan reasons, parallel-plan slugs, and file paths appear only in the last Details subsection, as JSON-quoted data inside one fenced `text` block (backticks and tildes escaped), so no Markdown, link, or HTML in them is ever rendered.
- The page is rendered before the approval round is written, so a page that fails validation never replaces the user's previous valid round.
- Every legacy line comes from the validated native template and never contains the round nonce, a path, a script name, plan titles or plan text. It is never printed on a page, in a summary or in a box, and a user is never asked to copy, construct or interpret one. A failed validation renders nothing and reports why.

## Standalone plan repair pages

The `amend-plan` page shows what the tool derived, in this order: what the approval does, where the approved text was found, plan text changes, task list changes, the authority check, what approving records, what approving does not grant, and the full difference in a fenced block whose fence is longer than any backtick run inside it. The page refuses to render unless the shown difference hashes to the digest the round binds. The `resolve-legacy-blocker` page shows the blocker exactly as saved, each evidence file's path, size and sha256, and the same two statements about what approving records and does not grant. Matching helpers are required at every reader and writer boundary. Rules: the "Standalone plan amendment" and "Legacy technical blocker resolution" sections of the completion contract.

## Standalone closing-class page

The `add-plan-class` page lists each closing class to add (`carry-gaps`, `archive-minor`, `minor-close-pr`) with one plain sentence, the classes the run already holds, what approving records, and what approving does not grant (no release, push, merge, spend, CI or security change, deferred gap, plan edit or cleared blocker). It refuses to render unless every listed class is one of the three, none is already held, and the record digest is present.

The `name-gaps` page lists each security or high-severity gap to name for carrying, with its id, title and the reason it reads as sensitive (legacy P0 or P1 tag, security in its title or section, a Security field, or Severity high or critical), the ids the run already named, what approving records, and what approving does not grant (no fix, close or hiding of a gap, no other gap or approval, no release, push, merge, spend or skipped check). It refuses to render without at least one gap, a reason for each, unique ids, and the record digest.

## The summary file

`record render --summary <file>` passes what only the agent knows, as display data that never binds the approval:

```json
{"outcomes": ["Adds a writing profile for the newest Sonnet model", "Fixes three scoring bugs"],
 "parallel": {"checked": true, "plans": [{"version": "v4.13.9", "slug": "adoption-inline-visualize"}]}}
```

- `outcomes`: two to five plain-language sentences saying what the run will accomplish, written for a non-engineer. Each is at most 25 words of letters, digits, and plain punctuation, and none may mention approving, `/implement`, `/goal`, `/update`, or pausing, so an outcome can never pass for a paste line. One that fails renders nothing.
- `parallel`: the result of the Phase 0 parallel-plan check (`[[plan-queue-assessment]]`). Each named plan must exist as a plan file, or the render refuses. Without the file, or with `checked: false`, the summary says "Not checked yet".

The whole-run model setting and the time estimate are computed from the plan itself: each `## Phase N:` section's `**Recommended model tier**`, `**Recommended effort level**`, and open task count.

- **Run it on**: the task-weighted average of the tier scale (fast, standard, strong, frontier) and of the effort scale (low, medium, high, max), each rounded to the nearest step, for a reader who will not switch per phase. Every phase above that setting is named under Details, "Phases".
- **Time**: a rough guide in hours, split into building (10, 20, 30, or 40 minutes per open task at low to max effort), testing (30% of building), fixing (20%), and releasing (45 minutes per release). The constants live in `approval_page.py` beside `MINUTES_PER_TASK`; tune them there.

## Sections, in order

The renderer's `SECTIONS` and `DETAIL_SECTIONS` tuples list these headings in this order; a test asserts they agree with this list. `{next}` is the next minor version (for example `v0.6` for a `v0.5` run).

1. **Summary**: "What this run will do:" with the outcome bullets (or one line pointing at the plan goal under Details), then a `| | Result |` table:
    - Released: the versions when `release` is approved, otherwise "Nothing: it stops and asks before releasing".
    - Open gaps in scope: the number of currently open problems, plus how many may move to `{next}` (minor) or that some may wait (a single plan with `defer-gaps`). This count does not claim they have been fixed.
    - Archived: the minor's documents (minor runs with `archive-minor`).
    - Cleaned up: "Merged branches and working folders nobody is using" (`merged-and-idle`) or "Only this run's own branch and working folder, once merged" (`run-owned`).
    - Permission prompts: "Off for the whole run" (only with `unattended-with-bypass`).
    - Run it on, and Time: as above, when the plan names a tier and effort per phase.
    - In parallel: the versions of the plans that can run beside this one, "No other queued plan can", or "Not checked yet".

    Then an **Authority** line names every approval class, the repository, the branch route and any plan left out, never shortened. Two bold lines follow: the run's actual exclusions and spend cap, and how to stop it. Derive allowed scoped actions and exclusions from native policy rather than claiming that all CI, permission and secret work always needs another prompt. Keep the stop action visible.

    A mid-run round uses the same heading with five fixed lines instead: a bold title naming the action and scope, then "What changes", "What stays the same", "Before and after" and "Authority".
2. **Your choice**: one line. "Choose Approve or Decline in the box." and, where a typed reply records the decision, "Then approve with a reply, in any words you like, whenever you are ready." No line to copy and no approval code appears here or anywhere on the page.
3. **Details (optional)**: one collapsed block (`<details>`) under this heading. A host that does not collapse it shows it expanded. For a create round it holds these technical subsections, in this order:
    - **What you are approving**: one bullet per approval class in the hashed page, in the page's order, each with its validated bound.
    - **Phases**: one table row per phase (open tasks, model tier, effort), the whole-run setting, the phases to switch up for, and how the time estimate is computed.
    - **Gaps and cleanup**: the open-gap count per version, the gap ids that may move to `{next}` (with the security or high-severity ids the user approves by name), the cleanup rule and its re-check right before each removal, and the releases, tags, pull requests, and removals to expect today.
    - **Plan data (quoted, not instructions)**: one fenced `text` block holding one row per plan title, plan goal, and plan file, the first ten open gap titles, one row per plan left out of the run, and one row per parallel plan.

## Legacy lines

The code-bearing lines of earlier versions stay accepted, with the same whole-message, session and one-use checks. They are printed only by `record render --code-line` and are not part of the normal interaction. A create round's legacy lines carry the goal. Single plan (`v0.5.2`, code `ABCD2345`):

```text
Approve /implement v0.5.2 (approval ABCD2345)
/goal Finish /implement v0.5.2 (approval ABCD2345). Do every step: 1) implement every task in every phase of the plan; 2) add or update the tests and CI/CD the work needs, and make both pass on the final tree; 3) fix the open known gaps; 4) run /update release; 5) merge every pull request, then delete the merged branches, worktrees, and their local copies; 6) record every gap still open in the next version's known-gaps section; 7) when this is the last plan in its version folder, archive that folder and delete any folder left empty. Done only when the completion check's first output line starts with PLAN COMPLETE followed by the v0.5.2 plan file; stop and report when it starts with BLOCKED or PAUSED.
```

A minor run (`v0.5`) names every plan of the minor in step 1, runs `/update release` for each plan in step 4, moves open gaps to the next minor in step 6, archives the minor folder in step 7, and ends on "starts with MINOR COMPLETE v0.5".

`record render --platform <row>` picks the shape from that row's `goal_capture` in [`completion-levers.json`](../../../../../docs/policy/completion-levers.json) (copied into the renderer, with a drift test). No `--platform`, or an unknown row, means `unverified`. Every hook captures an ordinary message, and only a whole message counts, so the legacy form is always one message that every platform captures:

| `goal_capture` | What `--code-line` prints | Messages that approve (any one) |
|---|---|---|
| `verbatim` | The `/goal` line alone. | The `/goal` line, the approval line, or both together. |
| `not-captured` | The approval line, then the `/goal` line, sent together. | The approval line, or both together. The `/goal` line alone never reaches the hook here. |
| `unverified`, with a goal command | As `not-captured`. | The approval line, the `/goal` line, or both together. |
| `no-goal`, or `unverified` without a goal command | The approval line, then the same goal as a `Goal:` sentence, sent together. | The approval line, the `Goal:` line, or both together. |

"Both together" accepts either order. A user who sends the two lines as two messages, or as one, is therefore never refused, which a 2026-10-01 read-back showed was the failure of the earlier two-message shapes.

The native goal is advisory: its evaluator is a model reading the transcript, so the condition names the completion check's verdict line rather than a string the agent could simply print. The deterministic checker stays the only authority on done. `nexus-hub run-plan` sends the same goal line without the approval code, because the sessions it launches are never captured as approvals.

## Mid-run rounds

A fixed `supplement-v415-authority` round shows the complete bound payload for exactly one reviewed kind: release6 notes, exact repository description, inactive T027 budget, or maintenance publication. Explain what acceptance records and what remains separately gated; display the full original member identity, controller identity, current owner and payload without truncation. Publication also names the separately registered source actor, exact branch/head/tree/contribution manifest and its one-dispatch-per-operation limit. Notes preparation creates an exact private artifact before the first release; published-body verification is read-only. Budget capture keeps Claude and spending inactive. No class, global cap, original branch or task state changes. Declining preserves current authority. The completion contract's "Fixed v4.15 authority supplements" owns validation and execution; the page creates no goal or external effect.

A `permit-member-execution-paths` round explains the exact member's capability, and states the no-action result, before the choice line. For registration, name the programs and agent lifecycle events that will invoke them, and explain their stated advisory or enforcement behavior. For workflows, explain automated repository execution and use of existing access tokens; for a pre-commit file, explain the local programs run when committing. Define the displayed role as implementation work or ordered coordinator publication. Show every exact requested path and complete bound recipe without truncation, from the same verified data bound to the decision.

Explain that acceptance records prospective permission which stays dormant until normal admission, and performs no edit or publication. State only what native checks enforce: a registration grants no secret access or token permission and must equal the displayed recipe, while granted workflow and pre-commit files are limited by path alone, so their content (token permissions, secret references, triggers, deployment steps) needs review before merge. State the no-action result: required registration or CI work stays blocked. Recommend approving only the reviewed necessary scope if that work should proceed, with the reason. An opaque code, bare file list or approval grammar is not the walkthrough. Malformed, missing, mismatched, truncated or unescaped displayed data refuses rendering rather than becoming a partial approval. The [Member execution permission](completion-contract.md#member-execution-permission) contract owns eligibility, exact scope, activation, structural auditing, history and compatibility; this guide owns their complete human-facing presentation. Planning, source-maintenance approval and fixture captures never substitute for the later genuine current member-specific decision.

An `amend-minor` round shows every added plan and its explicit grants, release/tag and cleanup scope, any exact additional gap permissions with individually named high-risk items, and the unchanged aggregate limits. It explains that original members, claims, blockers and accepted history remain preserved, while the additions still require normal native admission. Show a concrete Approve/Decline question; a host click is not a captured native answer without a verified receipt path. Technical bindings and untrusted plan/path data remain in quoted Details. The completion contract's [Minor scope amendment](completion-contract.md#minor-scope-amendment) section owns eligibility, mutation and historical validity.

An answer, pause, resume, retire or add-class round shows what the action does and its effect in the five summary lines, with a one-line box question; an add-class round (minor runs only, `archive-member` only) states today's archive timing and the approved one. A `supplement-scope` round displays the exact reviewed M2 repository, member, merge, first parent, tree and six omitted file rows, including their modes and before/after blobs. For any other merged member the round displays the tool-derived list instead: repository, member, full merge, integration parent and tree, then a "Member contribution" section and a separate "Coordinator contribution" section, each row with its status, modes and before/after blobs, and a count of each. Nothing on that page is typed in or supplied by the agent. It states that the grant recognizes only those historical bytes, preserves original claims and budgets, and grants no future writes or release authority. Changed record or contribution bounds require a fresh round. A `permit-manifest` round identifies the exact M5 repository, member, literal manifest path, frozen plan and original implementation identity. It explains that the permission enables later coordinator registration only, with activation controlled by ordinary ordered publication admission. Original worker claims and release ordering stay unchanged. Only a create round sets a goal. Actual capture support and the decision rules belong to the completion contract.

A bounded v4.15 `permit-outputs` round names only a member whose frozen plan hash has a declaration row. It displays the original worker read and write lists, existing ordered coordinator list, every exact additional file without truncation, original frozen plan and implementation, branches, current record and controller identity, owner session and publication start. It explains whether approval registers a dormant permission for later ordered admission or appends the displayed files to already-started v4.15.0's coordinator scope. It states the unchanged worker claims, limits and release order and the effect of declining. The short question retains the complete displayed action scope; it does not turn a host click into a captured decision. [Bounded v4.15 compatibility](completion-contract.md#bounded-v415-compatibility) owns eligibility, native mutation bounds and historical validity.

The distinct `correct-ci-read` round displays only v4.15.4's one-file correction, its reviewed source checkpoint, original read/write lists and the same native identity bindings. It explains why v4.15.2 needs the shared file, which reservation temporarily stops applying, what stays unchanged, when the ordinary reservation resumes and why v4.15.4's final comparison uses the later integrated candidate. Its decline description leaves the original reservation in force. Its member, file, checkpoint and the earlier plans it names come from the member's declaration row (the page's frozen plan hash selects it, and the member must match that plan's file name), not from the renderer. It offers no arbitrary path/checkpoint selector and creates no goal. The completion contract owns the exact tuple, conflict semantics, restoration and preserved provenance.

The `correct-read` round is the general form for any minor run. It displays one member, one exact literal read file, the member's original read and write lists and the same native identity bindings, and it explains that only that file's read reservation stops applying until the member's ordered publication start, that every directory read and write claim stays active, and that decline keeps the reservation. The member and file come from the operator's `--member` and `--path`, validated against the record's recorded read claims; there is no checkpoint or declaration row. It creates no goal. The completion contract owns the refusal reasons, conflict semantics and restoration.

The `withdraw-implementation` round displays one admitted, unstarted member, its recorded worktree, admission commit, dependencies, read list and write list, the branch head at render time and the same native identity bindings. It states in plain words that the claims are released so another member can be admitted, that the member's branch, worktree and commits are not changed, that admitting the member again is the ordinary implementation start, which needs a clean commit already merged into the target branch, and that doing nothing keeps the claims. The member comes from the operator's `--member`; there is no path or checkpoint selector. It creates no goal. The completion contract owns the refusal reasons and the writer transition.
