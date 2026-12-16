### Step 3: Build Memory Systems

Agents need memory to maintain context across turns, learn from past interactions, and recall relevant information.

**Memory Type Overview**:

| Type | Scope | Storage | Use Case | Choose it to |
|------|-------|---------|----------|--------------|
| **Working** | Current conversation | Message history | Immediate context | keep the current task coherent |
| **Episodic** | Past interactions: what was tried and how it ended | Database | Recall similar tasks; avoid repeating failed attempts | stop the agent retrying a command or hypothesis that already failed |
| **Semantic** | Domain knowledge | Vector store | Fact retrieval | look up stable facts |
| **Procedural** | Learned workflows | Key-value store | Skill reuse | reuse a known-good procedure |

A store that stops failure loops is an Episodic store whose records name the attempt and its outcome, as `record_episode` below does. Procedural memory is for reusing a procedure that worked, not for remembering what did not.

**Working Memory (Conversation Buffer with Summarization)**:

```python
from dataclasses import dataclass


@dataclass
class WorkingMemory:
    messages: list[dict]
    max_tokens: int = 100_000
    summary: str = ""

    def add(self, role: str, content: str):
        self.messages.append({"role": role, "content": content})
        if self.estimate_tokens() > self.max_tokens * 0.8:
            self.compact()

    def compact(self):
        """Summarize older messages to free context space."""
        # Keep the most recent messages intact
        keep_recent = 6
        old_messages = self.messages[:-keep_recent]
        recent_messages = self.messages[-keep_recent:]

        summary_prompt = (
            f"Previous summary: {self.summary}\n\n"
            f"New messages to summarize:\n"
            f"{format_messages(old_messages)}\n\n"
            "Produce a concise summary preserving key decisions, "
            "findings, and action items."
        )
        self.summary = call_llm_for_summary(summary_prompt)
        self.messages = recent_messages

    def get_context(self) -> list[dict]:
        """Return messages with summary prepended if available."""
        if self.summary:
            summary_msg = {
                "role": "user",
                "content": f"[Context from earlier in this conversation]\n{self.summary}"
            }
            return [summary_msg] + self.messages
        return self.messages

    def estimate_tokens(self) -> int:
        return sum(len(m["content"]) // 4 for m in self.messages)
```

**Long-Term Episodic Memory**:

```python
import hashlib
from datetime import datetime


class EpisodicMemory:
    """Store and recall past agent interactions by similarity."""

    def __init__(self, vector_store, embedding_model):
        self.store = vector_store
        self.embedder = embedding_model

    def record_episode(self, task: str, trajectory: list[dict], outcome: str):
        """Save a completed task episode for future recall."""
        episode = {
            "task": task,
            "trajectory_summary": summarize_trajectory(trajectory),
            "outcome": outcome,
            "timestamp": datetime.utcnow().isoformat(),
            "id": hashlib.sha256(f"{task}{datetime.utcnow()}".encode()).hexdigest()[:16],
        }
        embedding = self.embedder.embed(f"{task} {outcome}")
        self.store.upsert(id=episode["id"], vector=embedding, metadata=episode)

    def recall(self, current_task: str, top_k: int = 3) -> list[dict]:
        """Recall past episodes similar to the current task."""
        query_embedding = self.embedder.embed(current_task)
        results = self.store.query(vector=query_embedding, top_k=top_k)
        return [
            {
                "task": r.metadata["task"],
                "approach": r.metadata["trajectory_summary"],
                "outcome": r.metadata["outcome"],
                "similarity": r.score,
            }
            for r in results
        ]
```

**Memory as Intervention**

Storage and retrieval answer what to remember. A developer building their own agent also has to decide when remembered state should re-enter the loop. This section is teaching material for an agent the reader builds; Nexus-Hub does not provide this as a runtime.

1. **The control question.** A summarizer asks what to retain. An intervention policy asks whether any retained state should become active in the next decision. State can sit in the transcript, or inside the window, and still not control behavior.
2. **Two phases, kept apart.** First maintain the store from the recent trajectory. Then, separately, decide whether anything should surface now. Fusing the two produces either constant reminders or none.
3. **A three-part store.** Stable facts (requirements, constraints), attempts and outcomes (commands that failed, hypotheses ruled out), and a private progress field (open issues, unresolved risks) that the acting agent never sees. Keeping the working model private means maintaining it does not consume the acting agent's context.
4. **The trigger.** A fixed interval is the simplest and makes the policy's effect legible. Event triggers (a tool error, a failed test, a repeated command, a large context shift) are cheaper and riskier, because they only fire after the symptom. This is trigger-design guidance for an agent the reader builds; Nexus-Hub ships no such trigger, and whether it should is decided by the v4.15.1 model-adaptive harness evaluation.

Calibration matters more than frequency. In one published ablation, selective intervention beat always-on injection, which beat exposing the whole store, which beat generic retrieval. Treat that ordering with its provenance: one unreplicated study, one harness, one action-model and memory-model pairing, reported as a macro-average over three domains, and the ordering did not hold in one of the three domains, where injection without a store scored below running with no memory at all. Always-on injection is therefore not a safe default, and more reminders is not strictly better. Silence is a valid output of the intervention step.

Source: Wu, Zhang, Zhou, Wang, Peng, Li, Fan, Zhao, "Remember When It Matters: Proactive Memory Agent for Long-Horizon Agents", arXiv:2607.08716, 2026.
