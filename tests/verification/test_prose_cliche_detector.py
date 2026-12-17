"""Tests for the anti-slop-editing offline prose-cliche detector (v4.5.0 Phase 4).

Three fixtures drive the suite: prose seeded with known counts per pattern, clean
human prose that must produce zero findings (with deliberately tricky cases), and a
document carrying one chatbot leftover. The detector is run as a subprocess, the way
an agent or a hook would run it, following the precedent in
test_visual_defect_detector.py.

Run from the repo root:

    python -m pytest tests/verification/test_prose_cliche_detector.py -v
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (
    REPO_ROOT
    / "catalog"
    / "skills"
    / "developer-experience"
    / "anti-slop-editing"
    / "scripts"
    / "detect_prose_cliches.py"
)
FIXTURES = Path(__file__).parent / "fixtures" / "prose"

# Expected counts in seeded.md, by pattern id. Exact, so a regex that widens or
# narrows shows up as a count change rather than a silent drift.
SEEDED_COUNTS = {
    "chatbot-leftover": 5,
    "dwelling-instruction": 1,
    "naming-ceremony": 1,
    "understated-significance": 1,
    "presumed-knowledge": 1,
    "isolated-part": 1,
    "lone-trusted-source": 1,
    "mock-humility": 1,
    "announced-punchline": 1,
    "discovery-frame": 1,
    "retroactive-significance": 1,
    "obituary": 1,
    "head-sized-praise": 1,
    "negation-chain": 2,
    "verb-reversal": 1,
    "totality-claim": 1,
    "performative-honesty": 3,
    "throat-clearing-opener": 1,
    "faux-insight-setup": 1,
    "importance-puffery": 1,
    "weasel-attribution": 1,
    "binary-contrast": 1,
    "echoing-run": 1,
    "repeated-opener": 1,
    "stacked-questions": 1,
    "em-dash": 1,
    "curly-quote": 2,
    "spaced-hyphen-connector": 2,
    "ellipsis-character": 1,
    "closing-summary-marker": 2,
}


def _run(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        input=stdin,
        cwd=REPO_ROOT,
        check=False,
    )


def _payload(result: subprocess.CompletedProcess[str]) -> dict[str, object]:
    return json.loads(result.stdout)


def _counts_by_id(payload: dict[str, object]) -> dict[str, int]:
    out: dict[str, int] = {}
    for f in payload["findings"]:  # type: ignore[index]
        out[f["id"]] = out.get(f["id"], 0) + 1  # type: ignore[index]
    return out


@pytest.fixture(scope="module")
def seeded() -> dict[str, object]:
    result = _run(str(FIXTURES / "seeded.md"), "--json")
    assert result.returncode == 0, result.stderr
    return _payload(result)


@pytest.mark.parametrize(("pattern_id", "expected"), sorted(SEEDED_COUNTS.items()))
def test_seeded_fixture_counts_each_pattern_exactly(
    seeded: dict[str, object], pattern_id: str, expected: int
) -> None:
    assert _counts_by_id(seeded).get(pattern_id, 0) == expected


def test_seeded_fixture_has_no_unexpected_pattern_ids(
    seeded: dict[str, object],
) -> None:
    unexpected = set(_counts_by_id(seeded)) - set(SEEDED_COUNTS)
    assert not unexpected, (
        f"detector emitted ids the fixture did not plant: {sorted(unexpected)}"
    )


def test_clean_prose_produces_zero_findings() -> None:
    """The false-positive test, which is the one that matters."""
    result = _run(str(FIXTURES / "clean.md"), "--json")
    assert result.returncode == 0, result.stderr
    payload = _payload(result)
    assert payload["findings"] == [], payload["findings"]
    assert payload["counts"] == {"advisory": 0, "defect": 0}


def test_chatbot_leftover_is_a_defect() -> None:
    result = _run(str(FIXTURES / "leftover.md"), "--json")
    payload = _payload(result)
    ids = {(f["id"], f["class"]) for f in payload["findings"]}  # type: ignore[index]
    assert ids == {("chatbot-leftover", "defect")}
    assert payload["counts"] == {"advisory": 0, "defect": 1}


def test_exit_code_is_zero_by_default_even_with_findings() -> None:
    assert _run(str(FIXTURES / "seeded.md")).returncode == 0


@pytest.mark.parametrize(
    ("fixture", "fail_on", "expected_code"),
    [
        ("leftover.md", "defect", 1),
        ("clean.md", "defect", 0),
        ("seeded.md", "advisory", 1),
        ("leftover.md", "advisory", 0),
        ("clean.md", "any", 0),
        ("leftover.md", "any", 1),
    ],
)
def test_fail_on_gates_only_the_named_class(
    fixture: str, fail_on: str, expected_code: int
) -> None:
    assert (
        _run(str(FIXTURES / fixture), "--fail-on", fail_on).returncode == expected_code
    )


def test_human_output_names_class_id_line_and_column() -> None:
    result = _run(str(FIXTURES / "leftover.md"))
    assert result.returncode == 0
    assert "[defect] chatbot-leftover: I hope this helps" in result.stdout
    assert ":7:1:" in result.stdout, result.stdout
    assert result.stdout.strip().endswith("1 defect, 0 advisory")


def test_json_findings_carry_line_column_span_and_rule() -> None:
    payload = _payload(_run(str(FIXTURES / "leftover.md"), "--json"))
    (finding,) = payload["findings"]  # type: ignore[misc]
    assert finding == {
        "class": "defect",
        "col": 1,
        "id": "chatbot-leftover",
        "line": 7,
        "rule": "lexical",
        "span": "I hope this helps",
    }


def test_structural_findings_state_their_rule_and_threshold(
    seeded: dict[str, object],
) -> None:
    rules = {f["id"]: f["rule"] for f in seeded["findings"] if f["rule"] != "lexical"}  # type: ignore[index]
    assert rules["echoing-run"].startswith(
        "rhythm rule 1: 3 consecutive sentences share the skeleton"
    )
    assert rules["repeated-opener"].startswith(
        "rhythm rule 2: 3 consecutive sentences open on 'tests'"
    )
    assert (
        rules["stacked-questions"] == "rhythm rule 3: 3 consecutive question sentences"
    )


def test_reads_stdin_when_source_is_dash() -> None:
    result = _run("-", "--json", stdin="Turns out, the cache was never enabled.\n")
    payload = _payload(result)
    assert payload["source"] == "<stdin>"
    assert [f["id"] for f in payload["findings"]] == ["discovery-frame"]  # type: ignore[index]


def test_quoted_mention_of_a_pattern_is_not_a_finding() -> None:
    """A review that quotes a leftover, or the catalog that names one, is not committing it."""
    quoted = 'The draft ended with "I hope this helps", which the review flagged.\n'
    inline = "The draft ended with `I hope this helps`, which the review flagged.\n"
    committed = "The draft ended well. I hope this helps.\n"
    assert _payload(_run("-", "--json", stdin=quoted))["findings"] == []
    assert _payload(_run("-", "--json", stdin=inline))["findings"] == []
    ids = [f["id"] for f in _payload(_run("-", "--json", stdin=committed))["findings"]]  # type: ignore[index]
    assert ids == ["chatbot-leftover"]


# --- engineering-slang advisory family (v4.14.8) ------------------------------------
# One realistic sentence per encoded term. The list and its exemptions are owned by
# references/slop-wordlist.md, section "Agent and engineering slang".
SLANG_SENTENCES = {
    "load-bearing": "This change is load-bearing for the release.",
    "load bearing": "This change is load bearing for the release.",
    "cutover": "The cutover happens on Friday.",
    "cut-over": "The cut-over happens on Friday.",
    "blast radius": "The blast radius is three services.",
    "footgun": "That default is a footgun for new users.",
    "de-risk": "We should de-risk the migration first.",
    "derisk": "We should derisk the migration first.",
    "sanity check": "Run a sanity check before you merge.",
    "net-new": "This is net-new behavior.",
    "bespoke": "They wrote a bespoke parser for it.",
    "orthogonal": "That concern is orthogonal to this change.",
    "TL;DR": "TL;DR the cache was never enabled.",
    "spin up": "Please spin up a scratch project for the test.",
    "spun up": "I spun up a scratch project for the test.",
    "wire up": "Please wire up the new hook in the settings file.",
    "wired up": "The new hook is wired up in the settings file.",
    "thread through": "Please thread through the flag to the child process.",
    "threaded through": "The flag is threaded through to the child process.",
}


def _slang_findings(text: str) -> list[dict[str, object]]:
    payload = _payload(_run("-", "--json", stdin=text))
    return [f for f in payload["findings"] if f["id"] == "engineering-slang"]  # type: ignore[index]


@pytest.mark.parametrize(("term", "sentence"), sorted(SLANG_SENTENCES.items()))
def test_each_slang_term_flags_once_as_advisory(term: str, sentence: str) -> None:
    findings = _slang_findings(sentence + "\n")
    assert len(findings) == 1, (term, findings)
    assert findings[0]["class"] == "advisory"
    assert findings[0]["span"].lower() == term.lower()  # type: ignore[union-attr]


@pytest.mark.parametrize(("term", "sentence"), sorted(SLANG_SENTENCES.items()))
def test_slang_term_in_backticks_or_straight_quotes_is_exempt(
    term: str, sentence: str
) -> None:
    """The accepted advisory bypass: a quoted or backticked term is a name or a
    quotation, not a committed slang word, so the detector does not flag it. Because
    the family is advisory and nothing gates on it, this bypass is documented rather
    than closed."""
    backticked = sentence.replace(term, f"`{term}`")
    quoted = sentence.replace(term, f'"{term}"')
    assert backticked != sentence and quoted != sentence
    assert _slang_findings(backticked + "\n") == []
    assert _slang_findings(quoted + "\n") == []


@pytest.mark.parametrize(
    "sentence",
    [
        "Test the happy path first, then the error cases.",
        "The orchestrator will fan out one brief per worker.",
        "We cut over to the new host last night.",  # two words: a plain verb phrase
        "The ship sailed and we parked the car at the gate.",
    ],
)
def test_judgment_only_terms_are_not_encoded(sentence: str) -> None:
    assert _slang_findings(sentence + "\n") == []


def test_slang_only_document_passes_a_defect_gate() -> None:
    text = "\n".join(SLANG_SENTENCES.values()) + "\n"
    result = _run("-", "--fail-on", "defect", stdin=text)
    assert result.returncode == 0, result.stdout
    assert _run("-", "--fail-on", "advisory", stdin=text).returncode == 1


def test_missing_file_exits_two() -> None:
    result = _run(str(FIXTURES / "does-not-exist.md"))
    assert result.returncode == 2
    assert "no such file" in result.stderr


def test_detector_imports_only_the_standard_library() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    imports = {
        line.split()[1].split(".")[0]
        for line in text.splitlines()
        if line.startswith(("import ", "from ")) and "__future__" not in line
    }
    assert imports <= {"argparse", "json", "re", "sys", "dataclasses", "pathlib"}, (
        imports
    )


# --- document style rules 3 and 4 (catalog/rules/documents/document-style.md) -------


def _ids(text: str) -> list[str]:
    result = _run("-", "--json", stdin=text)
    assert result.returncode == 0, result.stderr
    return [f["id"] for f in _payload(result)["findings"]]  # type: ignore[index]


@pytest.mark.parametrize(
    ("text", "pattern_id"),
    [
        (
            "The product passes through three phases: exploration (stages 0 to 2), "
            "development (stages 3 to 5), and launch (stage 6).\n",
            "inline-enumeration",
        ),
        ("Choose a format: Word, PowerPoint, or HTML.\n", "inline-enumeration"),
        ("The device is class II. Quality system: ISO 13485 certified.\n", "trailing-label-fact"),
        ("**Released device (PMA)**: approved in 2024.\n", "lead-in-format-boundary"),
        ("**Released device (PMA): **approved in 2024.\n", "lead-in-format-boundary"),
        ("<strong>Released device: </strong>approved.\n", "lead-in-format-boundary"),
    ],
)
def test_document_style_pattern_flags_once_as_advisory(text: str, pattern_id: str) -> None:
    result = _run("-", "--json", stdin=text)
    findings = _payload(result)["findings"]  # type: ignore[index]
    hits = [f for f in findings if f["id"] == pattern_id]
    assert len(hits) == 1, findings
    assert hits[0]["class"] == "advisory"


@pytest.mark.parametrize(
    "text",
    [
        "**Released device (PMA):** approved in 2024.\n",
        "The product passes through three phases:\n\n- Phase 1: exploration (stages 0 to 2)\n- Phase 2: development\n- Phase 3: launch\n",
        "We support two platforms: Windows and Linux.\n",
        "The release is ready. Here is the thing: nothing else changed.\n",
        "Quality system: ISO 13485 certified.\n",
    ],
)
def test_document_style_correct_forms_are_not_flagged(text: str) -> None:
    ids = _ids(text)
    assert not {"inline-enumeration", "trailing-label-fact", "lead-in-format-boundary"} & set(ids), ids


def test_document_style_findings_pass_a_defect_gate() -> None:
    text = "Choose a format: Word, PowerPoint, or HTML. Owner: docs team.\n"
    assert _run("-", "--fail-on", "defect", stdin=text).returncode == 0


# --- v4.16.5 description-only mode ---------------------------------------------

ESCALATOR_PHRASES = [
    "make sure to use this skill",
    "even if they don't ask for it",
    "even if the user do not name it",
    "if in doubt, load it",
    "when in doubt use it",
    "when uncertain load it",
    "when unsure load it",
    "default to using this skill",
]


def _skill(root: Path, name: str, frontmatter_description: str | None) -> None:
    folder = root / "category" / name
    folder.mkdir(parents=True)
    head = "---\nname: " + name + "\n"
    if frontmatter_description is not None:
        head += "description: " + frontmatter_description + "\n"
    (folder / "SKILL.md").write_text(head + "---\n\n# Body\n", encoding="utf-8")


def _descriptions(root: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--descriptions", str(root), *extra],
        capture_output=True,
        text=True,
        encoding="utf-8",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


@pytest.mark.parametrize("phrase", ESCALATOR_PHRASES)
@pytest.mark.parametrize("quote", ['"', "'", ""])
def test_each_escalator_family_flags_in_every_quoting(tmp_path: Path, phrase: str, quote: str) -> None:
    _skill(tmp_path, "demo", f"{quote}Does a thing. {phrase.capitalize()}.{quote}")
    result = _descriptions(tmp_path, "--json")
    report = json.loads(result.stdout)
    assert [f["id"] for f in report["findings"]] == ["escalator-phrasing"]
    assert report["findings"][0]["class"] == "advisory"


def test_one_finding_per_description_not_per_match(tmp_path: Path) -> None:
    _skill(tmp_path, "demo", '"Make sure to use it. If in doubt, default to using it."')
    report = json.loads(_descriptions(tmp_path, "--json").stdout)
    assert len(report["findings"]) == 1


def test_a_calm_description_and_body_prose_are_not_flagged(tmp_path: Path) -> None:
    _skill(tmp_path, "calm", '"Use when the user asks for a dashboard. SKIP: exports."')
    body_only = tmp_path / "category" / "calm" / "SKILL.md"
    body_only.write_text(
        body_only.read_text(encoding="utf-8") + "\nMake sure to use the checklist; if in doubt, ask.\n",
        encoding="utf-8",
    )
    report = json.loads(_descriptions(tmp_path, "--json").stdout)
    assert report["findings"] == []
    assert report["skipped"] == []


def test_a_file_without_a_description_is_reported_as_skipped(tmp_path: Path) -> None:
    _skill(tmp_path, "bare", None)
    report = json.loads(_descriptions(tmp_path, "--json").stdout)
    assert report["findings"] == []
    assert [s["reason"] for s in report["skipped"]] == ["no frontmatter description"]
    assert "skipped" in _descriptions(tmp_path).stdout


def test_description_mode_exit_code_is_unchanged_by_findings(tmp_path: Path) -> None:
    _skill(tmp_path, "demo", '"Make sure to use it."')
    assert _descriptions(tmp_path).returncode == 0
    assert _descriptions(tmp_path, "--fail-on", "defect").returncode == 0
    assert _descriptions(tmp_path, "--fail-on", "advisory").returncode == 1


def test_description_mode_needs_a_directory(tmp_path: Path) -> None:
    result = _descriptions(tmp_path / "missing")
    assert result.returncode == 2


def test_catalog_scan_reports_the_recorded_baseline() -> None:
    report = json.loads(_descriptions(REPO_ROOT / "catalog" / "skills", "--json").stdout)
    assert report["skipped"] == []
    assert all(f["id"] == "escalator-phrasing" for f in report["findings"])
    assert "skill-description-authoring" not in " ".join(f["file"] for f in report["findings"])


@pytest.mark.parametrize(
    "frontmatter",
    [
        '"Does a thing. Make sure to use it."',
        "'Does a thing. Make sure to use it.'",
        "Does a thing. Make sure to use it.",
        ">\n  Does a thing across\n  two lines. Make sure to use it.",
        ">-\n  Make sure to use it.",
    ],
    ids=["double", "single", "bare", "block-second-line", "block-first-line"],
)
def test_description_finding_column_is_exact_within_the_file_line(tmp_path: Path, frontmatter: str) -> None:
    _skill(tmp_path, "demo", frontmatter)
    finding = json.loads(_descriptions(tmp_path, "--json").stdout)["findings"][0]
    file_lines = (tmp_path / "category" / "demo" / "SKILL.md").read_text(encoding="utf-8").splitlines()
    at = file_lines[finding["line"] - 1][finding["col"] - 1 :]
    assert at.lower().startswith(finding["span"].lower())
    assert at.startswith(finding["span"])
