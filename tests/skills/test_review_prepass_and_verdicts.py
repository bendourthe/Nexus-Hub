"""v4.17.1 Phase 3: deterministic pre-pass, the unrefuted state, and the judgment vocabulary.

The review pipeline is prose an agent executes, so these are text checks over the
skill files, plus one behavioral check of the optional workflow scaffold when node
is installed. They pin ordering, naming, the per-mode verdict rule, and single
ownership of the vocabulary.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SKILLS = _ROOT / "catalog" / "skills"
_REVIEW = _SKILLS / "code-review" / "multi-agent-code-review"
_SKILL = _REVIEW / "SKILL.md"
_SCHEMA = _REVIEW / "references" / "findings-schema.md"
_VALIDATOR = _REVIEW / "references" / "validator-template.md"
_WORKFLOW = _REVIEW / "scripts" / "review-fanout-workflow.js"
_TOOL_DESIGN = _SKILLS / "developer-experience" / "tool-design" / "SKILL.md"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, start: str, end: str) -> str:
    return text.split(start, 1)[1].split(end, 1)[0]


def test_pre_pass_is_emitted_before_any_persona_runs() -> None:
    text = _text(_SKILL)
    assert text.index("**Deterministic pre-pass") < text.index(
        "**Deterministic grouping"
    )
    assert text.index("**Deterministic pre-pass") < text.index(
        "### Stage 4 - Bounded parallel dispatch"
    )
    stage = _section(text, "### Stage 1", "### Stage 2")
    assert "before any persona runs" in stage
    assert (
        "established context" in stage and "neither re-derives nor re-reports" in stage
    )
    assert "the deterministic finding wins" in stage


def test_pre_pass_records_checks_that_did_not_run() -> None:
    stage = _section(_text(_SKILL), "### Stage 1", "### Stage 2")
    assert "`not-run`" in stage and "`cut`" in stage
    assert "never silently dropped" in stage
    assert "high-risk pattern starter list" in stage


def test_schema_documents_three_validation_states() -> None:
    schema = _text(_SCHEMA)
    states = _section(
        schema, "## Validation states and derivation", "## Verdict rule per mode"
    )
    for state in ("`confirmed`", "`unrefuted`", "`refuted`"):
        assert f"| {state} |" in states, state
    assert "zero links" in states and "contradict" in states
    assert "never `confirmed`" in states


@pytest.mark.parametrize(
    "path", [_SKILL, _SCHEMA, _VALIDATOR, _WORKFLOW], ids=lambda p: p.name
)
def test_plausible_is_no_longer_a_state_or_gloss(path: Path) -> None:
    assert "plausible" not in _text(path).lower()


def test_verdict_rule_names_both_interactive_and_externalizing_behavior() -> None:
    rule = _section(
        _text(_SCHEMA), "## Verdict rule per mode", "## Security evidence extension"
    )
    assert "| interactive |" in rule and "sole review severity gate" in rule
    assert (
        "autofix, report-only, headless" in rule
        and "`confirmed` finding at or above" in rule
    )
    skill = _section(_text(_SKILL), "### Stage 6", "### Stage 7")
    assert "interactive mode" in skill and "autofix, report-only, and headless" in skill


def test_validator_template_emits_the_unrefuted_state() -> None:
    template = _text(_VALIDATOR)
    assert '"confirmed" | "unrefuted" | "refuted"' in template
    assert "| `unrefuted` |" in template
    assert "'unrefuted'" in _text(_WORKFLOW)


def test_judgment_vocabulary_has_one_owner_and_both_consumers() -> None:
    owners = [
        path
        for path in _SKILLS.rglob("SKILL.md")
        if "## Judgment Primitives" in path.read_text(encoding="utf-8")
    ]
    assert owners == [_TOOL_DESIGN]
    section = _section(
        _text(_TOOL_DESIGN), "## Judgment Primitives", "## Best Practices"
    )
    for primitive in ("| Choice |", "| Boolean |", "| Score |"):
        assert primitive in section, primitive
    assert (
        "| Judgment primitive vocabulary (choice, boolean, score) | `tool-design` |"
        in section
    )
    assert "`validation` state" in section and "review run record" in section


def test_vocabulary_hands_confidence_to_its_owner() -> None:
    section = _section(
        _text(_TOOL_DESIGN), "## Judgment Primitives", "## Best Practices"
    )
    assert "confidence-anchored-scoring.md" in section
    for restated in ("0 / 25 / 50 / 75 / 100", "anchor 75", "below 75"):
        assert restated not in section, restated


@pytest.mark.skipif(
    shutil.which("node") is None, reason="optional workflow runtime needs node"
)
def test_workflow_keeps_unrefuted_apart_and_refuted_in_the_appendix(
    tmp_path: Path,
) -> None:
    findings = [
        {
            "title": t,
            "severity": "P1",
            "file": "a.py",
            "line": line,
            "confidence": 75,
            "persona": "correctness",
        }
        for t, line in (("proven", 10), ("open link", 40), ("disproven", 70))
    ]
    verdicts = {
        f"verify:a.py:{line}": {
            "verdict": verdict,
            "rationale": verdict,
            "adjusted_confidence": 75,
        }
        for line, verdict in ((10, "confirmed"), (40, "unrefuted"), (70, "refuted"))
    }
    harness = tmp_path / "harness.js"
    harness.write_text(
        "const fs = require('fs');\n"
        "const [, , scriptPath, inputPath] = process.argv;\n"
        "const input = JSON.parse(fs.readFileSync(inputPath, 'utf8'));\n"
        "const src = fs.readFileSync(scriptPath, 'utf8').replace('export const meta', 'const meta');\n"
        "const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;\n"
        "const agent = async (prompt, opts) => {\n"
        "  const label = (opts && opts.label) || 'synthesize';\n"
        "  if (label === 'review:correctness') return { findings: input.findings };\n"
        "  if (label.startsWith('review:')) return { findings: [] };\n"
        "  if (label.startsWith('verify:')) return input.verdicts[label];\n"
        "  return 'report';\n"
        "};\n"
        "const parallel = (fns) => Promise.all(fns.map((f) => f()));\n"
        "const run = new AsyncFunction('agent', 'parallel', 'phase', 'log', 'args', src);\n"
        "run(agent, parallel, () => {}, () => {}, {}).then((r) => process.stdout.write(JSON.stringify(r)));\n",
        encoding="utf-8",
    )
    payload = tmp_path / "input.json"
    payload.write_text(
        json.dumps({"findings": findings, "verdicts": verdicts}), encoding="utf-8"
    )
    done = subprocess.run(
        [shutil.which("node"), str(harness), str(_WORKFLOW), str(payload)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[:400]
    result = json.loads(done.stdout)["findings"]
    assert [f["title"] for f in result["headline"]] == ["proven"]
    assert [f["title"] for f in result["unrefuted"]] == ["open link"]
    assert [(f["title"], f["validation"]) for f in result["appendix"]] == [
        ("disproven", "refuted")
    ]
