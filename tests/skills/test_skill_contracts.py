"""Structural contracts for the model-routing skill (v4.16.2 Phase 1).

These assert shape, not wording: a harness concern exists, the body stays under
the hard cap, no numeric cost-ratio table ships, the advisory-role caution
appears once at Step 3, and every bundled reference is linked from SKILL.md.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SKILL_DIR = _ROOT / "catalog" / "skills" / "ai-development" / "model-routing"
_SKILL = _SKILL_DIR / "SKILL.md"

# A bare cost multiplier such as 3.50x or 5.09x; the superseded ratio table used these.
RATIO = re.compile(r"(?<![\w.])\d+\.\d{2}\s?x\b", re.IGNORECASE)
HARD_CAP = 800


def _body() -> str:
    return _SKILL.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    match = re.search(
        rf"^### {re.escape(heading)}.*?(?=^### |^## )", text, re.DOTALL | re.MULTILINE
    )
    assert match, f"missing section: {heading}"
    return match.group(0)


def test_harness_cost_concern_is_declared() -> None:
    assert "### Harness cost concern" in _body()


def test_body_within_hard_cap() -> None:
    assert len(_body().splitlines()) <= HARD_CAP


def test_no_numeric_ratio_table_ships() -> None:
    assert not RATIO.findall(_body())


@pytest.mark.parametrize(
    "reintroduced", ["| Opus | 3.50x |", "cost is 5.09x higher", "2.10X"]
)
def test_ratio_detector_rejects_a_reintroduced_table(reintroduced: str) -> None:
    # Negative control: the detector must flag what a regression would add.
    assert RATIO.findall(reintroduced)


def test_advisory_caution_appears_once_at_step_3() -> None:
    text = _body()
    step3 = _section(text, "Step 3")
    harness_at = text.index("### Harness cost concern")
    # The caution is a separate paragraph before the harness concern, inside Step 3.
    assert text.index("Advisory roles are not cheap-tier by default") < harness_at
    assert step3.count("Advisory roles are not cheap-tier by default") == 1
    assert text.count("Advisory roles are not cheap-tier by default") == 1


def test_advisory_premise_is_stated_once() -> None:
    text = _body().lower()
    # The premise: a poorly calibrated advisor reduces outcomes below no advisor.
    assert len(re.findall(r"below having no advisor", text)) == 1


def test_advisory_citation_shape_has_no_forbidden_detail() -> None:
    text = _body()
    # Trust boundary: no base-instruction filename and no repository URL in the caution.
    caution = text[text.index("Advisory roles are not cheap-tier") :]
    caution = caution[: caution.index("### Harness cost concern")]
    assert "AGENTS.md" not in caution
    assert "http" not in caution
    assert "arXiv:" in caution


def test_references_are_linked_from_skill() -> None:
    text = _body()
    refs = _SKILL_DIR / "references"
    for ref in refs.glob("*"):
        if ref.name == ".gitkeep":
            continue
        assert ref.name in text, f"orphan reference: {ref.name}"
