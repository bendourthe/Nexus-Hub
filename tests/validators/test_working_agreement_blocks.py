"""Coverage for the working-agreement rules on the instruction templates (v4.17.2).

Each rule lives in one section of every substantive template. The parity guard
sees only the five lockstep files, so this module asserts the rest of the roster.
Rules whose whole section is covered elsewhere (Keyword Style, Testing
Discipline, Autonomous Operation) keep their tests in their own modules.

Run from the repo root:

    python -m pytest tests/validators/test_working_agreement_blocks.py -v
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.check_base_template_parity import instruction_section_body, template_roster
from scripts.evaluate_harness_pairings import validate_manifest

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
        path
        for path in _SKILLS.rglob("SKILL.md")
        if "behavioral post-condition" in path.read_text(encoding="utf-8").lower()
    ]
    assert owners == [_EVIDENCE_OWNER], owners


@pytest.mark.parametrize(
    "heading", ["### Behavioral Post-Condition", "### Request Reconciliation"]
)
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


# --- Paired-evaluation fixtures and record -----------------------------------

_FIXTURES = (
    _REPO_ROOT / "tests" / "fixtures" / "harness_pairings" / "v4.17.2-working-agreement"
)
# Case id to the text that only the with-rule instruction file may hold.
_CASES = {
    "wa-dictation-excel": "Read a dictated prompt",
    "wa-reconcile-third-correction": "### Request Reconciliation",
    "wa-anticipate-fires": "a missing step the work is unusable without",
    "wa-anticipate-holds": "a missing step the work is unusable without",
    "wa-delegation-unverified": "#### Responsibility Split",
}
_RULES_WITHOUT_AN_EVAL = (
    "Operator identity and tooling placeholders",
    "Selection over generation",
)


def _lf(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def _tree_hash(root: Path, skip: str | None = None) -> str:
    """The evaluator's tree hash over LF bytes, so a CRLF checkout matches the manifest."""
    digest = hashlib.sha256()
    for path in sorted(
        p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts
    ):
        rel = path.relative_to(root).as_posix()
        if skip and rel.startswith(skip + "/"):
            continue
        digest.update(rel.encode("utf-8") + b"\0" + _lf(path) + b"\0")
    return "sha256:" + digest.hexdigest()


def _manifest(case: str) -> dict:
    return json.loads((_FIXTURES / f"{case}.manifest.json").read_text(encoding="utf-8"))


def test_the_case_file_and_the_manifests_name_the_same_cases():
    cases = json.loads((_FIXTURES / "cases.json").read_text(encoding="utf-8"))
    manifests = {
        p.name.removesuffix(".manifest.json") for p in _FIXTURES.glob("*.manifest.json")
    }
    assert {c["id"] for c in cases} == manifests == set(_CASES)
    assert all(c["assertions"] for c in cases)


@pytest.mark.parametrize("case", sorted(_CASES))
def test_each_manifest_is_valid_and_bound_to_its_workload(case: str):
    manifest = _manifest(case)
    workload = _FIXTURES / "workloads" / case
    assert validate_manifest(manifest) == []
    assert _tree_hash(workload, "evaluator") == manifest["workload"]["hash"]
    assert _tree_hash(workload / "evaluator") == manifest["workload"]["evaluator_hash"]


@pytest.mark.parametrize("case", sorted(_CASES))
def test_each_pair_differs_by_the_rule_under_test(case: str):
    paths = {
        p["id"]: _REPO_ROOT / p["instruction"]["path"]
        for p in _manifest(case)["pairings"]
    }
    assert set(paths) == {"baseline", "with-rule"}
    assert _CASES[case] in paths["with-rule"].read_text(encoding="utf-8")
    assert _CASES[case] not in paths["baseline"].read_text(encoding="utf-8")


def test_the_evaluation_record_covers_every_case_and_every_rule_without_one():
    """The record moves with its release, so look in the active tree and the archive."""
    records = list(
        (_REPO_ROOT / "docs").glob("*/v4/v4.17/development/v4.17.2-rule-evaluation.md")
    )
    assert len(records) == 1, records
    record = records[0].read_text(encoding="utf-8")
    missing = [
        name for name in (*_CASES, *_RULES_WITHOUT_AN_EVAL) if name not in record
    ]
    assert missing == [], missing
