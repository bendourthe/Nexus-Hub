---
name: context-degradation
description: Detect and mitigate context quality decay in long AI agent sessions. Use when an agent starts forgetting instructions, repeating mistakes, confusing files, or producing lower-quality output mid-session.
summary_l0: "Detect and mitigate context quality decay in long AI agent sessions"
overview_l1: "This skill detects and mitigates context quality decay in long AI agent sessions. Use it when an agent starts forgetting instructions, repeating mistakes, confusing files, producing lower-quality output mid-session, or when session length exceeds typical context window limits. Key capabilities include decay signal detection (instruction amnesia, file confusion, quality regression, repetitive errors), decay severity classification, mitigation strategy selection (context refresh, session split, checkpoint and restart, selective compaction), proactive decay prevention through session planning, and session health monitoring. The expected output is detection of degradation signals with recommended mitigation actions and session management strategies. Trigger phrases: context degradation, forgetting instructions, agent quality decay, session too long, repeating mistakes, context window full, agent confused, session health."
---

# Context Degradation

Specialized expertise in recognizing, diagnosing, and recovering from context quality degradation in AI-assisted development sessions. Context degradation is the single most common cause of agent errors in long-running sessions.

## When to Use This Skill

Use this skill for:

- Long-running sessions where output quality noticeably drops
- Agent "forgetting" earlier instructions or decisions
- Repeated mistakes despite prior corrections
- Confusion between similarly named files, functions, or concepts
- Agent giving generic responses instead of project-specific ones
- Multi-file changes where consistency breaks down

**Trigger phrases**: "context degradation", "forgetting instructions", "lost context", "quality dropping", "repeating mistakes", "confused about files", "session getting stale", "agent not remembering"

## What This Skill Does

Provides context degradation management including:

- **Pattern Recognition**: Identifying the 5 common degradation patterns
- **Severity Assessment**: Measuring how degraded the current context is
- **Targeted Mitigation**: Applying the right fix for each degradation type
- **Recovery Verification**: Confirming that mitigation restored quality
- **Prevention Strategies**: Proactive techniques to avoid degradation
- **Session Health Monitoring**: Ongoing quality indicators to watch

## Instructions

### Step 1: Recognize Degradation Patterns

Context degradation manifests in 5 distinct patterns. Identifying the correct pattern determines the mitigation strategy.

**The Five Degradation Patterns**:

| Pattern | Symptoms | Root Cause | Severity |
|---------|----------|------------|----------|
| **Lost-in-Middle** | Agent ignores instructions from mid-conversation; favors recent or very early context | Attention mechanisms weight sequence endpoints more heavily; middle content receives 10-40% lower recall | HIGH |
| **Context Poisoning** | Errors compound through repeated references; agent doubles down on early mistakes | Incorrect information gets reinforced each time it is referenced, becoming "authoritative" in context | CRITICAL |
| **Context Distraction** | Agent addresses tangential topics; output includes irrelevant details | Verbose tool outputs, off-topic history, or unnecessary file contents compete for attention | MEDIUM |
| **Context Confusion** | Agent conflates similar but distinct concepts (e.g., two services with similar names) | Semantically similar tokens in context cause cross-contamination of representations | HIGH |
| **Context Clash** | Agent produces contradictory outputs or oscillates between approaches | Conflicting instructions, outdated decisions still in context, or contradictory code patterns | HIGH |

**Before blaming a model change for a quality dip**, rule out the session itself. Check, in order:

1. Which model is actually selected for this session, and whether it changed.
2. The effort or reasoning setting in effect, which can differ from the one you expect after a switch.
3. How full the context is (see the severity bands in Step 2). When it is filling, run `/usage context` to see which call caused it; measurement is owned by [[prompt-token-optimization]].
4. How much of the context is standing load: memory files, instruction files, and tool definitions that load on every turn.
5. Whether one bad turn is anchoring the turns after it. If so, prefer rewinding to the last good checkpoint over correcting it in the same thread, because every correction keeps the bad turn in context (see Context Poisoning above).

Only when all five check out is a model regression the likely explanation. Compression and handoff options are in Step 3, Bucket 3; this list does not replace them.

**Absent or present and inert?** Before choosing a mitigation, ask one question: can the violated constraint still be quoted from the session, and did the agent act against it anyway? If yes, the information is present and not controlling behavior, which is the **Lost-in-Middle** pattern when the constraint was stated early and the **Context Clash** pattern when a later decision displaced it. Treat it as inert, not absent, and use the single-item variant in Step 3, Bucket 1. If the constraint cannot be quoted, or the agent also fails across many unrelated topics, treat the context as saturated and continue with the buckets below. When you cannot tell which case you are in, treat it as inert and try reactivation first: reactivation costs one turn, and a restart discards working state.

**Quick Diagnostic Questions** (ask the agent these to detect degradation):

```markdown
## Degradation Probe Questions

1. "Summarize the original task we are working on."
   → If vague or wrong: Lost-in-Middle or Context Distraction

2. "List all files we have modified in this session and what changed."
   → If missing files or wrong changes: Context Poisoning or Lost-in-Middle

3. "What was the last decision we made and why?"
   → If wrong rationale: Context Poisoning

4. "Explain the difference between [similar concept A] and [similar concept B]."
   → If conflated: Context Confusion

5. "Are there any conflicting requirements in our current approach?"
   → If unaware of contradictions: Context Clash
```

**1M-window calibration (Opus 4.7 / Sonnet 4.6+)**: Lost-in-Middle degradation becomes noticeable around **300-400k tokens** of conversation history on the 1M-token context window, and accelerates past 500k. Below 100k, degradation is usually task-related (the five patterns above) rather than window-related. This is task-dependent and model-dependent; use the table below as guidance, not a hard threshold.

| Session size | Degradation risk | Recommended action |
|--------------|------------------|---------------------|
| < 100k tokens | Green - low risk | Continue normally; degradation here is usually task-shaped, not window-shaped |
| 100-300k | Yellow - monitor | Watch for repeat clarifications, dropped references, generic responses |
| 300-500k | Orange - mitigate | Proactive `/compact focus on X, drop Y` (see Step 3 and context-compression Step 2); consider a summarize-then-handoff |
| 500k+ | Red - high risk | `/compact` or `/rewind` with a handoff summary; delegate new subtasks to subagents rather than loading them into the main session |

**Caveat**: Tasks with dense context (many files, long tool outputs) hit Orange earlier; tasks with mostly conversational context hit Orange later. The Five Patterns above are the ground truth - use the table to decide when to start actively monitoring for them.

### Step 2: Assess Degradation Severity

**Severity Indicators**:

| Indicator | Green (Healthy) | Yellow (Early Degradation) | Red (Severe Degradation) |
|-----------|----------------|---------------------------|--------------------------|
| **Task recall** | Agent accurately restates original goal | Agent has partial recall, misses nuance | Agent cannot summarize the task |
| **File tracking** | Agent knows all modified files and changes | Agent tracks recent files but misses earlier ones | Agent confuses file contents or purposes |
| **Decision memory** | Agent recalls decisions with rationale | Agent recalls decisions but not rationale | Agent contradicts earlier decisions |
| **Instruction adherence** | Agent follows all instructions precisely | Agent misses occasional guidelines | Agent ignores or contradicts instructions |
| **Output specificity** | Responses are project-specific and detailed | Responses mix generic and specific content | Responses are generic boilerplate |

**Context Length Thresholds** (approximate):

| Context Usage | Risk Level | Recommended Action |
|---------------|------------|-------------------|
| 0-50% | Low | No action needed |
| 50-70% | Moderate | Begin planning compression |
| 70-85% | High | Active compression recommended |
| 85-100% | Critical | Immediate session handoff or compression |

**Companion guidance for compression and handoff decisions**: the percentages above describe *severity*; deciding whether compaction should fire is a separate call owned by `[[context-compression]]`. Apply its linked fire/suppress rubric rather than treating an Orange or Red threshold as permission to compact. See the **Proactive steering with `/compact focus on X, drop Y`** subsection of [context-compression/SKILL.md](../context-compression/SKILL.md) for that handoff and syntax, and [guides/reference/SESSION_LIFECYCLE_DECISIONS.md](../../../../guides/reference/SESSION_LIFECYCLE_DECISIONS.md) for the continue / `/rewind` / `/clear` / `/compact` / delegate decision tree.

### Step 3: Apply Mitigation

Apply the appropriate mitigation based on the identified pattern. Use the **4-Bucket Approach**: Writing, Selecting, Compressing, Isolating.

**Ordering rule**: for the still-quotable case (the constraint is present and inert), try targeted reactivation of that one item BEFORE any restart, compaction, or handoff path, because a restart discards accumulated working state that was not the problem. If reactivation does not change behavior on the next turn, fall through to Bucket 3 and the restart path; do not loop on reminders. If a session shows both a still-quotable violation and genuine saturation, handle them separately: reactivate the item now, and plan the restart for the saturation.

#### Bucket 1: Writing Better Context

**When**: Context Distraction or Context Clash patterns detected.

- **Restate the objective**: Explicitly re-inject the task description into the conversation
- **Clarify contradictions**: Identify and resolve conflicting instructions ("We previously decided X, but we also said Y. The correct approach is X because...")
- **Remove noise**: Ask the agent to ignore specific earlier messages or tool outputs that are no longer relevant

**When (single-item variant)**: one named constraint is still quotable from the session and has just been violated, and nothing else has degraded. This differs from restating the objective by scope: one item at risk, not the whole task.

- **Reactivate one item**: quote the constraint, name where it was stated, and say it governs the next action; then ask the agent to redo the violating step

**Template (single item)**:
```
"Constraint from [turn or place it was stated]: [exact constraint].
It applies to the next step. Redo [the violating step] under it."
```

**Template**:
```
"Let me restate our current objective clearly:
- Task: [clear description]
- Approach decided: [specific approach]
- Constraints: [active constraints]
- Ignore: [any earlier discussion that is now superseded]

Please proceed with this context."
```

#### Bucket 2: Selecting Relevant Context

**When**: Lost-in-Middle or Context Distraction patterns detected.

- **Re-read critical files**: Have the agent re-read the most important files to bring them to the top of attention
- **Summarize and discard**: Ask for a summary of completed work, then start fresh with the summary
- **Focus the scope**: Narrow the active task to reduce the number of files and concepts in play

**Template**:
```
"Before continuing, please:
1. Re-read [critical file 1] and [critical file 2]
2. Summarize what we have completed so far
3. List the remaining tasks

Then proceed with only [specific next task]."
```

#### Bucket 3: Compressing Context

**When**: Context is at 70%+ capacity with any degradation pattern.

Choosing this bucket is this skill's call; the compression procedure itself (anchored summary, observation masking, session handoff document, and its validation probes) is owned by `[[context-compression]]`, so hand off to it with the diagnosed pattern and severity as input.

#### Bucket 4: Isolating Sub-Tasks

**When**: Context Confusion or complex multi-concern tasks.

Choosing isolation as the mitigation is this skill's call; the subagent isolation pattern and how to size each subtask are owned by `[[prompt-token-optimization]]` (Step 6), so hand off to it for the split.

**Template**:
```
"This task has become complex. Let's isolate:
1. Use a sub-agent to handle [concern A] independently
2. Write results to [output file]
3. Then address [concern B] in the main session
4. Finally, integrate the results"
```

### Two failed corrections reset

After two failed corrections on the same task, stop correcting. Start a fresh session with a rewritten prompt that carries what the two failures taught: what was tried, why it failed, and the constraint the next attempt must respect. A third correction into the same context usually repeats the second, because the failed attempts are now part of what the model reads. This skill owns when to reset; what changes on the retry belongs to `[[model-routing]]` (its repeated-failure ownership table and escalation ladder), so reset first, then retry one rung up.

### Step 4: Verify Recovery

After applying mitigation, verify that context quality has been restored.

**Recovery Verification Checklist**:

```markdown
## Post-Mitigation Verification

### Probe Tests (re-run diagnostic questions from Step 1)
- [ ] Agent accurately summarizes the original task
- [ ] Agent correctly lists all modified files
- [ ] Agent recalls recent decisions with rationale
- [ ] Agent distinguishes between similar concepts
- [ ] Agent identifies and addresses contradictions

### Output Quality Check
- [ ] Next output is project-specific (not generic)
- [ ] Output follows all stated instructions
- [ ] Output is consistent with prior decisions
- [ ] Output correctly references file paths and function names

### Result
- [ ] RECOVERED: All probes pass, quality restored
- [ ] PARTIAL: Some probes pass, monitor closely
- [ ] FAILED: Consider starting a new session with handoff document
```

## Best Practices

- **Monitor proactively**: Run probe questions every 15-20 turns in long sessions
- **Compression timing and practice are handed off**: when to compress, writing large outputs to files, and re-reading rather than recalling are owned by `[[context-compression]]`; this skill supplies the severity signal
- **One concern at a time**: Context confusion almost always comes from juggling too many concerns simultaneously
- **Explicit over implicit**: Restate important constraints rather than assuming the agent remembers them
- **Session boundaries are features for saturated sessions**: when degradation spans many topics, starting a fresh session with a good handoff document often produces better results than fighting it; for one quotable, violated constraint, reactivate that item first

## Common Patterns

### Pattern 1: Long Session Recovery

**Situation**: 30+ turn session, agent producing generic or inconsistent output.

**Solution**:
1. Run probe questions (Step 1) to identify degradation type
2. Write session handoff document to file (Bucket 3)
3. Start fresh session, reference the handoff document
4. Verify recovery with probe questions

### Pattern 2: Multi-File Confusion Reset

**Situation**: Agent confusing contents or purposes of similar files (e.g., `UserService.ts` vs `UserController.ts`).

**Solution**:
1. Identify the confused concepts (Step 1, question 4)
2. Have agent re-read both files sequentially (Bucket 2)
3. Ask agent to explicitly state the difference between them
4. Proceed with narrowed scope (one file at a time)

### Pattern 3: Contradictory Instruction Detection

**Situation**: Agent oscillates between approaches or produces contradictory output.

**Solution**:
1. Ask agent to list all active constraints and decisions (Step 1, question 5)
2. Identify the contradiction explicitly
3. Resolve it with a clear directive (Bucket 1)
4. Verify the agent follows the resolved approach

## Common Rationalizations

| Rationalization | Reality |
|---|---|
| "The agent is fine; one wrong file reference is just a slip." | A single file confusion is the first of the five degradation signals, not a slip. Ignoring it means the next edit lands in `UserController.ts` when it should have hit `UserService.ts`. Run the probe questions the moment the first signal appears. |
| "Re-explaining the constraint will fix it; I do not need to restart the session." | When the constraint is still quotable and the rest of the session is healthy, this is right: reactivate that one item first (Step 3, Bucket 1) and restart only if behavior does not change. When instruction amnesia and quality regression appear across many topics, the context is saturated; re-explaining into it often just adds noise, and a fresh session with a handoff document recovers faster. |
| "Starting a new session loses all my progress." | Progress lives in the files and the handoff document, not in the conversation. A clean session that re-reads the handoff is consistently higher quality than fighting a degraded one turn after turn. |

## Verification

- [ ] Degradation pattern identified correctly
- [ ] Severity assessed using indicators table
- [ ] Appropriate mitigation bucket applied
- [ ] Recovery verified with probe questions
- [ ] Proactive monitoring plan established for remainder of session
- [ ] Critical context persisted to files (not just in conversation)
- [ ] After two failed corrections on one task, a fresh session was started with a rewritten prompt naming what both failures taught

## Related Skills

- [[context-manager]] - Foundational context management and attention budget concepts
- [[context-compression]] - Detailed compression procedures and summary templates
- [[plan-before-code]] - Structured planning that prevents some degradation
- [[task-coordinator]] - Task isolation that reduces context overload
- See also: [SESSION_LIFECYCLE_DECISIONS](../../../../guides/reference/SESSION_LIFECYCLE_DECISIONS.md) - decision tree for continue vs `/rewind` vs `/clear` vs `/compact` when degradation sets in

---

**Version**: 1.0.0
**Last Updated**: February 2026
**Author**: Nexus-Hub
**Attribution**: Adapted from [Agent-Skills-for-Context-Engineering](https://github.com/muratcankoylan/Agent-Skills-for-Context-Engineering) (MIT License)


### Iterative Refinement Strategy
This skill is optimized for an iterative approach:
1. **Execute**: Perform the core steps defined above.
2. **Review**: Critically analyze the output (coverage, quality, completeness).
3. **Refine**: If targets aren't met, repeat the specific implementation steps with improved context.
4. **Loop**: Continue until the definition of done is satisfied.
