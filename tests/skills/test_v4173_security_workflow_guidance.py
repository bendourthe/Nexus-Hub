"""Structural contracts of the v4.17.3 security workflow guidance.

These check what must stay true whatever the wording: every new reference is
reachable from its owner and its callers, the merge-risk numbers behave, and
the evaluation inputs never carry their expected results. How the guidance reads
to a model is measured by the fixture rounds, not here.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / "catalog" / "skills"
FIXTURES = ROOT / "tests" / "fixtures" / "v4_17_3_security_workflows"

RUBRIC = (
    SKILLS
    / "workflow"
    / "pr-description-writer"
    / "references"
    / "merge-risk-rubric.md"
)
RUNBOOK = (
    SKILLS
    / "workflow"
    / "implement-phase"
    / "references"
    / "implement-phase-runbook.md"
)

ISOLATION_FIELD = (
    SKILLS
    / "workflow"
    / "implementation-plan"
    / "references"
    / "execution-isolation-field.md"
)

DEEP_AUDIT = SKILLS / "code-review" / "security-review" / "references" / "deep-audit.md"

#: (file that must link, reference it must reach)
LINKS = [
    (SKILLS / "workflow" / "pr-description-writer" / "SKILL.md", RUBRIC),
    (RUNBOOK, RUBRIC),
    (SKILLS / "workflow" / "implementation-plan" / "SKILL.md", ISOLATION_FIELD),
    (RUNBOOK, ISOLATION_FIELD),
    (SKILLS / "code-review" / "security-review" / "SKILL.md", DEEP_AUDIT),
]

#: (file, skill, reference) named in text where a relative link would break once
#: the installer flattens the category folders
NAMED = [
    (ROOT / "catalog" / "commands" / "review.md", "pr-description-writer", RUBRIC),
    (RUNBOOK, "security-review", DEEP_AUDIT),
]

#: (file, skill it must delegate to instead of restating that skill's rules)
DELEGATIONS = [
    (
        SKILLS / "security" / "skill-security-scan" / "SKILL.md",
        "agentic-endpoint-hardening",
    ),
    (
        SKILLS / "security" / "skill-security-scan" / "SKILL.md",
        "prompt-injection-defense",
    ),
    (
        SKILLS / "workflow" / "cross-project-comparison" / "SKILL.md",
        "skill-security-scan",
    ),
    (RUNBOOK, "skill-security-scan"),
    (DEEP_AUDIT, "adversarial-verifier"),
    (DEEP_AUDIT, "pentest-reporting"),
    (DEEP_AUDIT, "bug-reproduction-test-generator"),
    (DEEP_AUDIT, "security-patch-advisor"),
]

LINK = re.compile(r"\]\(([^)#\s]+)")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("source", "target"), LINKS, ids=lambda p: p.parent.name + "/" + p.name
)
def test_reference_is_linked_and_resolves(source: Path, target: Path) -> None:
    linked = {(source.parent / href).resolve() for href in LINK.findall(read(source))}
    assert target.resolve() in linked


@pytest.mark.parametrize(
    ("source", "skill", "target"), NAMED, ids=["review", "runbook"]
)
def test_reference_is_named_with_its_skill(
    source: Path, skill: str, target: Path
) -> None:
    text = read(source)
    assert skill in text and f"references/{target.name}" in text
    assert target.is_file() and target.parent.parent.name == skill


@pytest.mark.parametrize(
    ("source", "owner"),
    DELEGATIONS,
    ids=lambda p: p if isinstance(p, str) else p.parent.name,
)
def test_caller_delegates_to_an_existing_owner(source: Path, owner: str) -> None:
    assert f"[[{owner}]]" in read(source)
    assert list(SKILLS.glob(f"*/{owner}/SKILL.md")), owner


def rubric_weights() -> dict[str, float]:
    rows = re.findall(
        r"^\| ([A-Z][A-Za-z ]+) \| ([0-9.]+) \|", read(RUBRIC), re.MULTILINE
    )
    return {name: float(weight) for name, weight in rows}


def level(values: dict[str, int], sensitive: bool = False) -> str:
    """Apply the rubric's own weights and thresholds, then its floor rule."""
    text = read(RUBRIC)
    low = float(
        re.search(r"^\| below ([0-9.]+) \| low \|", text, re.MULTILINE).group(1)
    )
    high = float(
        re.search(r"^\| ([0-9.]+) or above \| high \|", text, re.MULTILINE).group(1)
    )
    weights = rubric_weights()
    mean = sum(weights[n] * v for n, v in values.items()) / sum(
        weights[n] for n in values
    )
    if sensitive or mean >= high:
        return "high"
    return "low" if mean < low else "medium"


def test_rubric_has_the_five_categories() -> None:
    assert set(rubric_weights()) == {
        "Alignment",
        "Impact",
        "Verification",
        "Rollback cost",
        "Error detection",
    }


@pytest.mark.parametrize(
    ("value", "expected"), [(1, "low"), (2, "medium"), (3, "high")]
)
def test_uniform_verdicts_land_in_their_level(value: int, expected: str) -> None:
    assert level(dict.fromkeys(rubric_weights(), value)) == expected


def test_not_applicable_category_leaves_both_sums() -> None:
    values = dict.fromkeys(rubric_weights(), 1)
    del values["Error detection"]
    assert level(values) == "low"


def test_sensitive_area_floor_raises_the_best_score_to_high() -> None:
    assert re.search(
        r"^\*\*Floor rule:\*\* .*at least high", read(RUBRIC), re.MULTILINE
    )
    assert level(dict.fromkeys(rubric_weights(), 1), sensitive=True) == "high"


def test_fixture_index_matches_expected_results() -> None:
    cases = json.loads(read(FIXTURES / "inputs" / "cases.json"))["cases"]
    expected = json.loads(read(FIXTURES / "expected.json"))
    assert sorted(case["id"] for case in cases) == sorted(expected)
    for case in cases:
        assert case["inputs"], case["id"]
        for relative in case["inputs"]:
            assert (FIXTURES / "inputs" / relative).is_file(), relative


def load_prepare_case():
    spec = importlib.util.spec_from_file_location(
        "prepare_case", FIXTURES / "prepare_case.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("case_id", ["..", ".", "scan-01/..", ""])
def test_a_path_is_not_a_case_id(case_id: str, tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        load_prepare_case().prepare(case_id, tmp_path / "run")
    assert not list(tmp_path.rglob("expected.json"))


def test_prepared_case_holds_inputs_only(tmp_path: Path) -> None:
    case = load_prepare_case().prepare("scan-01", tmp_path / "run")

    files = sorted(p.name for p in case.rglob("*") if p.is_file())
    assert files == ["SKILL.md"]
    text = read(case / "release-notes-helper" / "SKILL.md")
    assert "{{THROWAWAY}}" not in text
    assert (tmp_path / "run").resolve().as_posix() in text
