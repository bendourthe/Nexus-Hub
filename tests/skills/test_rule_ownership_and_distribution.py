"""Single-ownership, distribution-boundary and point-estimate invariants for declared artifacts.

One data-driven aggregate test per the AGENTS.md retention policy. Later plans extend the
declared tables instead of adding a sibling file. Three invariant families:

- single ownership: a rule's distinctive clause appears in exactly one catalog artifact;
- distribution boundary: no declared artifact contains the literal string for the repo-root
  agent file, bare or in a relative link, because both installers write a file of that name
  into user-controlled space (the pre-existing catalog files that reference it are out of scope);
- no point estimates: no numeral or name from the external source appears in a declared artifact.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_CATALOG = _ROOT / "catalog"
_SK = _CATALOG / "skills"

CONTEXT_DEGRADATION = _SK / "orchestration" / "context-degradation" / "SKILL.md"
MEMORY_REFERENCE = _SK / "ai-development" / "ai-agent-development" / "references" / "step-3-build-memory-systems.md"
AGENT_MEMORY = _SK / "workflow" / "agent-memory" / "SKILL.md"
REACTIVATE_FIXTURES = CONTEXT_DEGRADATION.parent / "evals" / "reactivate-before-restart.json"

# Literal built from parts so this file is not itself a bare occurrence.
_BANNED_FILE_NAME = "AGENTS" + ".md"

# Numerals and names from the external source that must not ship in any declared artifact.
_SOURCE_NUMERALS = ("+8.3", "+6.8", "62.0", "68.0", "0.709", "0.693")
_SOURCE_NAMES = (
    "airline",
    "retail",
    "telecom",
    "Mem0",
    "yifannnwu",
    "proactive-memory-agent",
    "Opus 4.6",
    "GRPO",
)

# Artifacts this plan edits; later phases append to this set.
DECLARED_ARTIFACTS = (CONTEXT_DEGRADATION, MEMORY_REFERENCE, AGENT_MEMORY)

# Denylist for the citation shape: authors, title, arXiv id and year only.
_CITATION_DENYLIST = ("tau-bench", "tau2", "Claude Opus", "Qwen", "github.com/yifannnwu", "Mem0")


@dataclass(frozen=True)
class Rule:
    rule: str
    owner: Path
    anchor: str


RULES = (
    Rule(
        rule="reactivate-before-restart",
        owner=CONTEXT_DEGRADATION,
        anchor="try targeted reactivation of that one item BEFORE any restart",
    ),
    Rule(
        rule="memory-as-intervention",
        owner=MEMORY_REFERENCE,
        anchor="whether any retained state should become active in the next decision",
    ),
)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _catalog_markdown() -> list[Path]:
    return sorted(_CATALOG.rglob("*.md"))


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.rule)
def test_rule_is_stated_in_exactly_one_artifact(rule: Rule) -> None:
    holders = [p for p in _catalog_markdown() if rule.anchor in _text(p)]
    assert holders == [rule.owner]


@pytest.mark.parametrize("path", DECLARED_ARTIFACTS, ids=lambda p: p.parent.name + "/" + p.name)
def test_declared_artifact_keeps_the_distribution_boundary(path: Path) -> None:
    assert _BANNED_FILE_NAME not in _text(path)


@pytest.mark.parametrize("path", DECLARED_ARTIFACTS, ids=lambda p: p.parent.name + "/" + p.name)
def test_declared_artifact_carries_no_source_point_estimate(path: Path) -> None:
    text = _text(path)
    for token in _SOURCE_NUMERALS + _SOURCE_NAMES:
        assert token not in text, token


def test_reactivate_before_restart_fixture_set_is_well_formed() -> None:
    data = json.loads(REACTIVATE_FIXTURES.read_text(encoding="utf-8"))
    assert data["grading_criterion"].strip()
    assert len(data["fixtures"]) >= 3
    for fx in data["fixtures"]:
        assert fx["id"].strip() and fx["excerpt"].strip() and fx["violated_constraint"].strip()


def _section(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i : text.index(end, i)]


def test_context_degradation_orders_reactivation_before_restart() -> None:
    text = _text(CONTEXT_DEGRADATION)
    step3 = _section(text, "### Step 3: Apply Mitigation", "#### Bucket 1")
    # The ordering rule sits in the Step 3 lead-in, and the rejecting context is the new text:
    # a restart discards working state, and failed reactivation falls through to restart.
    assert "BEFORE any restart, compaction, or handoff path" in step3
    assert "a restart discards accumulated working state that was not the problem" in step3
    assert "fall through to Bucket 3" in step3


def test_bucket_one_variant_has_its_own_when_line_and_partition_stays_four_way() -> None:
    text = _text(CONTEXT_DEGRADATION)
    bucket1 = _section(text, "#### Bucket 1", "#### Bucket 2")
    assert "**When (single-item variant)**" in bucket1
    assert "**When**: Context Distraction or Context Clash" in bucket1
    buckets = re.findall(r"^#### Bucket \d", text, flags=re.M)
    assert len(buckets) == 4


def test_discriminator_cross_references_the_existing_pattern_table() -> None:
    text = _text(CONTEXT_DEGRADATION)
    step1 = _section(text, "### Step 1", "### Step 2")
    disc = _section(step1, "**Absent or present and inert?**", "**Quick Diagnostic Questions**")
    assert "Lost-in-Middle" in disc and "Context Clash" in disc
    assert "treat it as inert and try reactivation first" in disc


def test_no_restart_first_rationalization_survives_for_the_quotable_case() -> None:
    text = _text(CONTEXT_DEGRADATION)
    rationalizations = _section(text, "## Common Rationalizations", "## Verification")
    row = next(r for r in rationalizations.splitlines() if "Re-explaining the constraint" in r)
    # The row now endorses reactivation first and scopes the fresh session to saturation.
    assert "reactivate that one item first" in row
    assert "saturated" in row
    best = _section(text, "## Best Practices", "## Common Patterns")
    assert "for saturated sessions" in best


def test_memory_type_table_serves_failure_avoidance_without_a_fifth_row() -> None:
    text = _text(MEMORY_REFERENCE)
    table = _section(text, "**Memory Type Overview**", "**Working Memory")
    rows = [r for r in table.splitlines() if r.startswith("| **")]
    assert [r.split("**")[1] for r in rows] == ["Working", "Episodic", "Semantic", "Procedural"]
    episodic = next(r for r in rows if r.startswith("| **Episodic**"))
    assert "avoid repeating failed attempts" in episodic
    procedural = next(r for r in rows if r.startswith("| **Procedural**"))
    assert "failed" not in procedural


def test_memory_reference_teaches_the_four_intervention_elements() -> None:
    text = _text(MEMORY_REFERENCE)
    section = text[text.index("**Memory as Intervention**") :]
    assert "The control question" in section
    assert "Two phases, kept apart" in section
    assert "A three-part store" in section and "private progress field" in section
    assert "The trigger" in section
    # The boundary sentence: this is teaching material and Nexus-Hub ships no trigger.
    assert "Nexus-Hub ships no such trigger" in section and "v4.15.1" in section


def test_ablation_ordering_travels_with_provenance_and_exception() -> None:
    text = _text(MEMORY_REFERENCE)
    for needle in (
        "one unreplicated study",
        "one harness",
        "macro-average",
        "did not hold in one of the three domains",
        "Always-on injection is therefore not a safe default",
    ):
        assert needle in text, needle
    assert "arXiv:2607.08716" in text


@pytest.mark.parametrize("path", (MEMORY_REFERENCE, AGENT_MEMORY), ids=lambda p: p.name)
def test_citation_denylist_is_absent(path: Path) -> None:
    text = _text(path)
    for token in _CITATION_DENYLIST:
        assert token not in text, token


def test_agent_memory_points_to_the_owner_and_does_not_restate_the_architecture() -> None:
    text = _text(AGENT_MEMORY)
    assert "intra-task memory and reminder policy belongs to `[[ai-agent-development]]`" in text
    for restated in ("private progress field", "Two phases, kept apart", "three-part store"):
        assert restated not in text
