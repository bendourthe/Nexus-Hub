"""Coverage for the working-agreement rules on the instruction templates (v4.17.2).

Each rule lives in one section of every substantive template. The parity guard
sees only the five lockstep files, so this module asserts the rest of the roster.
Rules whose whole section is covered elsewhere (Keyword Style, Testing
Discipline, Autonomous Operation) keep their tests in their own modules.

Run from the repo root:

    python -m pytest tests/validators/test_working_agreement_blocks.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_base_template_parity import instruction_section_body, template_roster

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SUBSTANTIVE, _ = template_roster(_REPO_ROOT)
_GUARDRAILS = {
    "base-aider.md",
    "base-kimi.md",
    "base-openclaw.md",
    "base-qwen.md",
    "base-windsurf.md",
}
_DICTATION_PREFIX = "- Read a dictated prompt"


def _section(path: Path, heading: str) -> list[str]:
    return instruction_section_body(
        path.read_text(encoding="utf-8").replace("\r\n", "\n"), heading
    )


def test_every_template_carries_one_identical_dictation_rule():
    variants = set()
    for path in _SUBSTANTIVE:
        lines = [
            line
            for line in _section(path, "## Communication Contract")
            if line.startswith(_DICTATION_PREFIX)
        ]
        assert (
            len(lines) == 1
        ), f"{path.name}: expected one dictation rule, found {len(lines)}"
        variants.add(lines[0])
    assert len(variants) == 1, f"dictation rule diverged: {variants}"


def test_the_dictation_rule_says_when_clarifying_questions_govern():
    rule = next(
        line
        for line in _section(_SUBSTANTIVE[0], "## Communication Contract")
        if line.startswith(_DICTATION_PREFIX)
    )
    assert "state the reading you adopted" in rule
    assert "batch clarifying questions" in rule


@pytest.mark.parametrize("path", _SUBSTANTIVE, ids=lambda p: p.name)
def test_every_template_carries_run_and_verify(path: Path):
    body = _section(path, "## Run and Verify")
    assert len(body) == 2, f"{path.name}: {body}"


def test_run_and_verify_has_one_skill_variant_and_one_plain_variant():
    """The guardrails-only templates state the rule without naming a skill."""
    full = {
        tuple(_section(p, "## Run and Verify"))
        for p in _SUBSTANTIVE
        if p.name not in _GUARDRAILS
    }
    plain = {
        tuple(_section(p, "## Run and Verify"))
        for p in _SUBSTANTIVE
        if p.name in _GUARDRAILS
    }
    assert len(full) == 1 and len(plain) == 1, (full, plain)
    assert "verification-before-completion" in "\n".join(next(iter(full)))
    assert "`" not in next(iter(plain))[1]


# --- Evidence checks owned by verification-before-completion ----------------

_SKILLS = _REPO_ROOT / "catalog" / "skills"
_EVIDENCE_OWNER = _SKILLS / "workflow" / "verification-before-completion" / "SKILL.md"


def test_the_post_condition_rule_has_exactly_one_owning_skill():
    owners = [
        path for path in _SKILLS.rglob("SKILL.md")
        if "behavioral post-condition" in path.read_text(encoding="utf-8").lower()
    ]
    assert owners == [_EVIDENCE_OWNER], owners


@pytest.mark.parametrize("heading", ["### Behavioral Post-Condition", "### Request Reconciliation"])
def test_both_halves_sit_together_in_the_owner(heading: str):
    body = _EVIDENCE_OWNER.read_text(encoding="utf-8").replace("\r\n", "\n")
    section = body.split("## Repair and Request Checks", 1)[1].split("\n## ", 1)[0]
    assert heading in section


# --- Single ownership of the boundary and the generation-scrap rule ----------

_ONE_OWNER = [
    ("## Autonomous Operation", "a missing step the work is unusable without"),
    ("## Construction Discipline", "your own output that missed the intent"),
]


@pytest.mark.parametrize(("heading", "phrase"), _ONE_OWNER)
def test_each_rule_is_stated_once_in_its_owning_section(heading: str, phrase: str):
    for path in _SUBSTANTIVE:
        assert path.read_text(encoding="utf-8").count(phrase) == 1, path.name
        assert phrase in "\n".join(_section(path, heading)), path.name


@pytest.mark.parametrize(("heading", "phrase"), _ONE_OWNER)
def test_no_skill_or_command_restates_an_always_loaded_rule(heading: str, phrase: str):
    catalog = _REPO_ROOT / "catalog"
    restated = [
        path.relative_to(_REPO_ROOT).as_posix()
        for folder in ("skills", "commands")
        for path in (catalog / folder).rglob("*.md")
        if phrase in path.read_text(encoding="utf-8")
    ]
    assert restated == [], f"{heading} owns this rule; restated in {restated}"
