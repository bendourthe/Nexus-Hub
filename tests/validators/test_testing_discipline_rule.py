"""Tests for the Testing Discipline block's template coverage (v4.17.2 Phase 2).

The block decides when a test is written and at what boundary, so it is
always-loaded text rather than a trigger-gated skill. The parity guard pins the
five lockstep templates; this module covers every substantive template, derives
the roster from the templates directory, and allows exactly one variation: the
guardrails-only templates omit the clause that names a skill.

Run from the repo root:

    python -m pytest tests/validators/test_testing_discipline_rule.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_base_template_parity import (
    INVARIANT_SECTIONS,
    REQUIRED_HEADINGS,
    instruction_section_body,
    template_roster,
)

_REPO_ROOT = Path(__file__).resolve().parents[2]
_HEADING = "## Testing Discipline"
_OWNER_CLAUSE = "; `functional-verification` owns what counts as evidence"
_GUARDRAILS = {
    "base-aider.md",
    "base-kimi.md",
    "base-openclaw.md",
    "base-qwen.md",
    "base-windsurf.md",
}
_SUBSTANTIVE, _SHIMS = template_roster(_REPO_ROOT)


def _body(path: Path) -> list[str]:
    return instruction_section_body(
        path.read_text(encoding="utf-8").replace("\r\n", "\n"), _HEADING
    )


@pytest.mark.parametrize("path", _SUBSTANTIVE, ids=lambda p: p.name)
def test_every_substantive_template_carries_three_bullets(path: Path):
    body = _body(path)
    assert len(body) == 3 and all(
        line.startswith("- ") for line in body
    ), f"{path.name}: {body}"


def test_the_body_differs_only_by_the_skill_owner_clause():
    full = {tuple(_body(p)) for p in _SUBSTANTIVE if p.name not in _GUARDRAILS}
    plain = {tuple(_body(p)) for p in _SUBSTANTIVE if p.name in _GUARDRAILS}
    assert len(full) == 1 and len(plain) == 1, (full, plain)
    full_body = "\n".join(next(iter(full)))
    assert _OWNER_CLAUSE in full_body
    assert full_body.replace(_OWNER_CLAUSE, "") == "\n".join(next(iter(plain)))


@pytest.mark.parametrize("path", _SHIMS, ids=lambda p: p.name)
def test_include_only_shims_do_not_duplicate_the_block(path: Path):
    assert _HEADING not in path.read_text(encoding="utf-8")


def test_parity_guard_enforces_the_block_on_the_lockstep_five():
    heading = _HEADING.removeprefix("## ")
    assert heading in REQUIRED_HEADINGS
    assert heading in INVARIANT_SECTIONS
