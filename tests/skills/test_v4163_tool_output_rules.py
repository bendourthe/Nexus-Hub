"""v4.16.3 rule ownership and distribution boundary (tool-output containment).

Separate, clearly named functions so the coordinator can merge them beside v4.16.1's
``test_rule_ownership_and_distribution.py``. Each phase that edits distributed text
appends its files to ``DISTRIBUTED`` and its anchors to ``ANCHORS``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SK = ROOT / "catalog" / "skills"
HOOKS = ROOT / "catalog" / "hooks"
PTO = SK / "orchestration" / "prompt-token-optimization" / "SKILL.md"
DEGRADATION = SK / "orchestration" / "context-degradation" / "SKILL.md"

# Every distributed file this plan edits or adds.
DISTRIBUTED = (
    ROOT / "catalog" / "commands" / "usage.md",
    PTO,
    DEGRADATION,
    HOOKS / "_transcript_reader.py",
    HOOKS / "_context_report.py",
    SK / "workflow" / "session-query" / "SKILL.md",
)
FORBIDDEN_NAMES = ("context-mode", "mksglu", "turn-inspector", "claude-code-templates")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", DISTRIBUTED, ids=lambda p: p.name)
def test_v4163_distributed_files_name_neither_source_project(path: Path) -> None:
    body = _text(path).lower()
    assert not [name for name in FORBIDDEN_NAMES if name in body]


@pytest.mark.parametrize("path", DISTRIBUTED, ids=lambda p: p.name)
def test_v4163_distributed_files_do_not_name_the_repository_instruction_file(path: Path) -> None:
    assert "AGENTS.md" not in _text(path)


def test_v4163_measurement_rule_has_one_owner_and_one_handoff() -> None:
    owner = _text(PTO)
    assert "`/usage context`" in owner
    handoff = _text(DEGRADATION)
    assert "`/usage context`" in handoff and "[[prompt-token-optimization]]" in handoff
    others = [
        p for p in SK.glob("*/*/SKILL.md")
        if p not in (PTO, DEGRADATION) and "/usage context" in _text(p)
    ]
    assert not others, [p.parent.name for p in others]


def test_v4163_usage_command_declares_the_context_scope_and_unsupported_platforms() -> None:
    body = _text(ROOT / "catalog" / "commands" / "usage.md")
    assert "/usage context" in body and "_context_report.py --current" in body
    assert re.search(r"only Claude Code transcripts are supported", body, re.I)


def test_v4163_compute_dont_read_rule_has_one_owner() -> None:
    anchor = "whose output is the answer"
    assert anchor in _text(PTO)
    others = [p.parent.name for p in SK.glob("*/*/SKILL.md") if p != PTO and anchor in _text(p)]
    assert not others, others


def test_v4163_moved_eval_parses_and_is_referenced_from_the_skill() -> None:
    import json

    evals = PTO.parent / "evals" / "evals.json"
    cases = json.loads(evals.read_text(encoding="utf-8"))
    assert len(cases) >= 6
    for case in cases:
        assert case["id"] and case["query"] and isinstance(case["should_trigger"], bool)
        assert case["assertions"] and all(a["text"] for a in case["assertions"])
    assert "evals/evals.json" in _text(PTO)
