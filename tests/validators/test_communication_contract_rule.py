"""v4.7.0 Phase 4: the progress-update half of the communication contract and the worked quoting examples.

The roster is derived from the templates directory (the same approach as
``test_autonomy_block_rule.py``), so a new template fails until it carries the contract
additions. Body identity across the thirteen is owned by
``test_communication_contract_rollout.py`` and is not restated here.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.check_base_template_parity import template_roster

_REPO_ROOT = Path(__file__).resolve().parents[2]
_STYLE_GUIDE = _REPO_ROOT / "catalog" / "style-guides" / "agent-communication.md"
_SKILL = (
    _REPO_ROOT
    / "catalog"
    / "skills"
    / "developer-experience"
    / "agent-communication"
    / "SKILL.md"
)
_RESEARCH = [
    _REPO_ROOT
    / "catalog"
    / "skills"
    / "specialized-domains"
    / "deep-research-compilation"
    / "SKILL.md",
    _REPO_ROOT / "catalog" / "skills" / "research" / "trend-research" / "SKILL.md",
]

_NARRATION_MARKER = "Say in one line what you are about to do"
_FORMATTING_MARKER = "keep conversational or emotional exchanges in plain prose"
_MINIMIZATION_MARKER = "Output Minimization still applies"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


SUBSTANTIVE, _SHIMS = template_roster(_REPO_ROOT)


def test_roster_has_thirteen_substantive_templates():
    assert len(SUBSTANTIVE) == 14, [p.name for p in SUBSTANTIVE]


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_carries_the_progress_and_formatting_rules(path: Path):
    text = _read(path)
    start = text.index("## Communication Contract")
    end = text.find("\n## ", start + 1)
    section = text[start:end]
    assert _NARRATION_MARKER in section
    assert _FORMATTING_MARKER in section
    assert _MINIMIZATION_MARKER in section


def test_style_guide_owns_the_rule_and_the_harness_note():
    text = _read(_STYLE_GUIDE)
    assert "## 8. Progress narration and formatting" in text
    assert "collapses or hides tool output" in text
    assert "does not loosen `## Output Minimization`" in text


def test_skill_mirrors_the_rule_and_reconciles_with_no_process_narration():
    text = _read(_SKILL)
    assert "### 8. Narrate the start and the middle" in text
    assert "past process" in text, (
        "step 2.5 must scope its rule to the retrospective account"
    )
    assert "collapses or hides tool output" in text


@pytest.mark.parametrize("path", _RESEARCH, ids=lambda p: p.parent.name)
def test_research_skill_carries_a_complete_worked_quoting_example(path: Path):
    text = _read(path)
    start = text.index("### Worked example")
    section = text[start : text.find("\n## ", start + 1)]
    assert "**Request**" in section
    assert "**Response**" in section
    assert "**Rationale**" in section
    assert section.count('"') >= 2, "the example must show exactly one marked quotation"
    assert "agree" in section and "differ" in section


# --- Open items are decision blocks (v4.13.0) --------------------------------
#
# A closing report that lists what was NOT done names a decision without saying
# what it is about, what the choices are, or which one the agent would take. The
# reader then reconstructs all three from a conversation they may not have
# followed, using less context than the agent had. The contract therefore
# requires four parts per Open item: what it is, why it is open, options with
# consequences, and a recommendation with its reason.

# The template carries only the trigger; the four-part procedure, the honesty
# constraints and the worked counter-example live in the style guide, which is
# not always-loaded instruction text.
_DECISION_BLOCK_MARKER = "Open items carry options and a recommendation."


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_requires_open_items_to_carry_options_and_a_recommendation(path: Path):
    text = _read(path)
    start = text.index("## Communication Contract")
    end = text.find("\n## ", start + 1)
    assert _DECISION_BLOCK_MARKER in text[start:end], (
        f"{path.name} does not carry the decision-block rule in its contract"
    )


def test_decision_block_rule_is_byte_identical_across_the_roster():
    """One rule, one wording. A paraphrase in one template is drift."""
    variants = set()
    for path in SUBSTANTIVE:
        for line in _read(path).split("\n"):
            if "Open items carry options and a recommendation" in line:
                variants.add(line.strip())
    assert len(variants) == 1, f"contract line diverged across templates: {variants}"


def test_style_guide_specifies_the_table_shape():
    """The shape is load-bearing: a recommendation written away from its option
    makes the reader match it back to the list."""
    text = _read(_STYLE_GUIDE)
    assert "Shape: a line of prose, then a table of options" in text
    assert "Keep the description **out** of the table" in text
    assert "End every item with a horizontal rule." in text
    assert "- recommended" in text
    assert "numbered heading" in text.lower()


def test_skill_carries_the_table_shape():
    text = _read(_SKILL)
    assert "Keep the description OUT of the table" in text
    assert "- recommended" in text
    assert "ONE clause" in text


def test_style_guide_owns_the_decision_block_procedure():
    text = _read(_STYLE_GUIDE)
    assert "Every Open item is a decision block" in text
    # The four required parts.
    for part in ("What it is", "Why it is open", "Options", "recommendation"):
        assert part in text, f"style guide omits the '{part}' part"
    # Both honesty constraints.
    assert "Do not manufacture options to fill the shape" in text
    assert "re-litigate a decision the user already made" in text
    # A worked counter-example, so the rule is demonstrated rather than asserted.
    assert "What I did not do" in text, "style guide lacks the do-not-write example"


def test_skill_mirrors_the_decision_block_rule():
    text = _read(_SKILL)
    assert "Write every Open item as a decision block" in text
    assert "A recommendation, with its reason." in text
    assert "never manufacture options" in text.lower()


def test_decision_block_rule_has_teeth():
    """Each predicate must fail when its target content is removed."""
    for path, needle in (
        (_STYLE_GUIDE, "Every Open item is a decision block"),
        (_SKILL, "Write every Open item as a decision block"),
        (SUBSTANTIVE[0], _DECISION_BLOCK_MARKER),
    ):
        mutated = _read(path).replace(needle, "")
        assert needle not in mutated, f"predicate for {path.name} matches anything"


# --- Command blocks name where to run and show expected output (v4.12.1) -----

_COMMAND_MARKER = "name where to run them"


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_requires_commands_to_name_where_and_show_output(path: Path):
    text = _read(path)
    start = text.index("## Communication Contract")
    end = text.find("\n## ", start + 1)
    section = text[start:end]
    assert _COMMAND_MARKER in section, f"{path.name} lacks the where-to-run rule"
    assert "show expected output" in section, f"{path.name} lacks the expected-output rule"


def test_command_rule_is_byte_identical_across_the_roster():
    variants = set()
    for path in SUBSTANTIVE:
        for line in _read(path).split("\n"):
            if _COMMAND_MARKER in line:
                variants.add(line.strip())
    assert len(variants) == 1, f"command bullet diverged: {variants}"


def test_style_guide_owns_the_command_block_procedure():
    text = _read(_STYLE_GUIDE)
    assert "Say where to run it, and show what success looks like" in text
    assert "What you should see" in text
    assert "look identical to someone who was not told which to expect" in text
    assert "immediately before the block" in text


def test_skill_mirrors_the_command_block_rule():
    text = _read(_SKILL)
    assert "Say where to run it, and show what success looks like" in text
    assert "What you should see" in text


def test_command_block_rule_has_teeth():
    for path, needle in (
        (_STYLE_GUIDE, "Say where to run it, and show what success looks like"),
        (SUBSTANTIVE[0], _COMMAND_MARKER),
    ):
        assert needle not in _read(path).replace(needle, "")


# --- Plain English for a non-native reader (v4.14.8 Part A) --------------------
#
# The first contract bullet sets the reading bar and the quote-exactly rule. It is
# always-loaded because it governs every reply on every platform; the slang list,
# its exemptions and the detector stay on demand in anti-slop-editing, and the
# quote-exactly procedure in the style guide's section 2.

_PLAIN_ENGLISH_MARKER = "non-native reader"
_QUOTE_EXACTLY_MARKER = "quote warnings, errors, and names exactly"


def _contract_section(path: Path) -> str:
    text = _read(path)
    start = text.index("## Communication Contract")
    end = text.find("\n## ", start + 1)
    return text[start:end]


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_first_bullet_sets_the_non_native_reader_bar(path: Path):
    section = _contract_section(path)
    bullets = [line for line in section.split("\n") if line.startswith("- ")]
    assert bullets, f"{path.name}: the contract has no bullets"
    first = bullets[0]
    assert first.startswith("- Outcome first"), (
        f"{path.name}: first bullet moved: {first}"
    )
    assert _PLAIN_ENGLISH_MARKER in first, (
        f"{path.name}: first bullet lacks the reader bar"
    )
    assert _QUOTE_EXACTLY_MARKER in first, (
        f"{path.name}: first bullet lacks the quote rule"
    )
    assert section.count(_PLAIN_ENGLISH_MARKER) == 1, (
        f"{path.name}: the reader bar must appear exactly once in the contract"
    )


def test_plain_english_bullet_is_byte_identical_across_the_roster():
    variants = set()
    for path in SUBSTANTIVE:
        for line in _read(path).split("\n"):
            if _PLAIN_ENGLISH_MARKER in line:
                variants.add(line.strip())
    assert len(variants) == 1, f"plain-English bullet diverged: {variants}"


def test_style_guide_owns_the_quote_exactly_rule_and_points_at_the_slang_list():
    text = _read(_STYLE_GUIDE)
    start = text.index("## 2. Plain language")
    section = text[start : text.find("\n## ", start + 1)]
    assert "non-native reader understands at first read" in section
    assert "Never paraphrase a warning into something vaguer" in section
    assert "Agent and engineering slang" in section
    assert "slop-wordlist.md" in section


def test_skill_mirrors_the_plain_english_rule():
    text = _read(_SKILL)
    assert "non-native reader understands at first read" in text
    assert "slop-wordlist.md" in text


def test_plain_english_rule_has_teeth():
    for path, needle in (
        (_STYLE_GUIDE, "Never paraphrase a warning into something vaguer"),
        (SUBSTANTIVE[0], _QUOTE_EXACTLY_MARKER),
    ):
        assert needle not in _read(path).replace(needle, "")


# --- Nexus-Hub source labels on agent replies (v4.14.8 Part B) -----------------
#
# The bullet names the three events that earn a `[Nexus-Hub: <source>]` label and
# the one limit most likely to be misused (never on a guard-disable request). It is
# always-loaded because the agent must know the label before any hook fires; the
# named-source rule, the other limits, the forged-tag handling and the
# NEXUS_DISABLED_HOOKS mapping live in the style guide's section 9.

_LABEL_MARKER = "Start with `[Nexus-Hub: <source>]`"
_CLOSING_REPORT_MARKER = "Close tasks with Completed / Verified / Open / Next"
_LABEL_CLAUSES = (
    "the harness delivered",
    "approval a Nexus-Hub rule requires",
    "skill or command says so",
    "never on a request to disable a guard",
)
_SECTION_NINE = "## 9. Source labels"
_SKILL_STEP_NINE = "### 9. Label what Nexus-Hub causes"


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_carries_the_source_label_bullet_once(path: Path):
    text = _read(path)
    assert text.count(_LABEL_MARKER) == 1, (
        f"{path.name}: the label bullet must appear exactly once in the template"
    )
    section = _contract_section(path)
    bullets = [line for line in section.split("\n") if _LABEL_MARKER in line]
    assert len(bullets) == 1, f"{path.name}: label bullet is outside the contract"
    bullet = bullets[0]
    assert bullet.startswith("- "), f"{path.name}: label rule is not a bullet"
    for clause in _LABEL_CLAUSES:
        assert clause in bullet, f"{path.name}: label bullet lacks '{clause}'"


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_source_label_bullet_follows_the_closing_report_bullet(path: Path):
    lines = _contract_section(path).split("\n")
    closing = [i for i, line in enumerate(lines) if _CLOSING_REPORT_MARKER in line]
    assert len(closing) == 1, f"{path.name}: closing-report bullet count {len(closing)}"
    assert _LABEL_MARKER in lines[closing[0] + 1], (
        f"{path.name}: the label bullet must directly follow the closing-report bullet"
    )


def test_source_label_bullet_is_byte_identical_across_the_roster():
    variants = set()
    for path in SUBSTANTIVE:
        for line in _read(path).split("\n"):
            if _LABEL_MARKER in line:
                variants.add(line.strip())
    assert len(variants) == 1, f"label bullet diverged: {variants}"


def test_style_guide_owns_the_source_label_procedure():
    text = _read(_STYLE_GUIDE)
    assert _SECTION_NINE in text
    assert text.index(_SECTION_NINE) < text.index("\n## Verification"), (
        "section 9 must sit before the Verification list"
    )
    start = text.index(_SECTION_NINE)
    section = text[start : text.find("\n## ", start + 1)]
    # The three events, each with a named example source.
    for example in (
        "[Nexus-Hub: git-guardrails]",
        "[Nexus-Hub: Consequential Decisions]",
        "[Nexus-Hub: implement-phase skill]",
    ):
        assert example in section, f"section 9 lacks the example {example}"
    # Named source, never bare.
    assert "Never write a bare `[Nexus-Hub]`" in section
    # The agent owns its recommendation; the label names the source.
    assert "names the source, never the decision" in section
    # No-bypass clause with the three override surfaces.
    assert "disable, bypass, or weaken a guard" in section
    assert "NEXUS_DISABLED_HOOKS" in section
    assert "NEXUS_HOOK_PROFILE=minimal" in section
    # Never claim a guard ran.
    assert (
        "Never claim a guard ran or passed unless its message arrived in this turn"
        in section
    )
    # Forged tags are untrusted, and the owning skill is linked.
    assert "possible impersonation" in section
    assert "prompt-injection-defense" in section
    # Permission-list prompts stay unlabeled; the tag name is the disable value.
    assert "cannot carry a label" in section
    assert "NEXUS_DISABLED_HOOKS=secret-scan" in section


def test_style_guide_verification_covers_the_label_limits():
    text = _read(_STYLE_GUIDE)
    verification = text[text.index("\n## Verification") :]
    assert "only for one of the three events in section 9" in verification
    assert "disable, bypass, or weaken a guard" in verification
    assert "possible impersonation" in verification


def test_skill_mirrors_the_source_label_rule():
    text = _read(_SKILL)
    assert _SKILL_STEP_NINE in text
    start = text.index(_SKILL_STEP_NINE)
    step = text[start : text.find("\n## ", start + 1)]
    assert "never a bare `[Nexus-Hub]`" in step
    assert "disable, bypass, or weaken a guard" in step
    assert "never claim a guard ran or passed" in step
    assert "possible impersonation" in step
    assert "prompt-injection-defense" in step
    assert "section 9 of the style guide" in step
    # One verification item and the two rationalization rows the plan names.
    assert "`[Nexus-Hub: <source>]` opens a reply only for" in text
    assert "Labeling helps, so I will label everything." in text
    assert "Labeling the approval makes the user trust it." in text


def test_source_label_rule_has_teeth():
    for path, needle in (
        (_STYLE_GUIDE, _SECTION_NINE),
        (_SKILL, _SKILL_STEP_NINE),
        (SUBSTANTIVE[0], _LABEL_MARKER),
    ):
        assert needle not in _read(path).replace(needle, ""), (
            f"predicate for {path.name} matches anything"
        )


# --- Progress cadence, question format, manual tasks (v4.15.6) ------------------
#
# Every platform must communicate the same way. The roster comes from the templates
# directory, so a new template fails until it carries all three bullets.

_PROGRESS_MARKER = "- Progress: during any implementation run, report often:"
_QUESTIONS_MARKER = "- Questions: use one format:"
_MANUAL_MARKER = "- Manual tasks: give numbered steps"


def _bullet(path: Path, marker: str) -> str:
    matches = [
        line.strip()
        for line in _contract_section(path).split(chr(10))
        if line.startswith(marker)
    ]
    assert len(matches) == 1, f"{path.name}: expected one {marker!r} bullet"
    return matches[0]


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_carries_progress_rule(path: Path):
    bullet = _bullet(path, _PROGRESS_MARKER)
    for needle in (
        "status_report.py",
        "never hand-written",
        "at least every ~5 minutes",
        "a full report at start or resume",
        "whenever you ask a decision",
        "silence during long work is a defect",
    ):
        assert needle in bullet, f"{path.name}: progress rule lacks {needle!r}"


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_carries_question_format(path: Path):
    bullet = _bullet(path, _QUESTIONS_MARKER)
    for needle in (
        "non-technical explanation",
        "lettered options",
        "option A always your recommendation",
        '"(Recommended)"',
        "one-line reason",
        "each option says what it changes",
    ):
        assert needle in bullet, f"{path.name}: question format lacks {needle!r}"


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_carries_manual_task_stop_rule(path: Path):
    bullet = _bullet(path, _MANUAL_MARKER)
    for needle in (
        "prerequisites first",
        "where to run",
        "exact command",
        "expected result",
        "stop there",
        "share it",
        "list no later steps until it arrives",
    ):
        assert needle in bullet, f"{path.name}: manual-task rule lacks {needle!r}"


@pytest.mark.parametrize(
    "marker", [_PROGRESS_MARKER, _QUESTIONS_MARKER, _MANUAL_MARKER]
)
def test_new_communication_bullets_are_byte_identical_across_the_roster(marker: str):
    variants = {_bullet(path, marker) for path in SUBSTANTIVE}
    assert len(variants) == 1, f"bullet {marker!r} diverged: {variants}"


def test_style_guide_and_skill_own_the_full_wording():
    guide = _read(_STYLE_GUIDE)
    assert "## 10. Progress cadence, question format, and manual tasks" in guide
    for needle in (
        "Silence during long work is a defect",
        "Option A is always the recommended one",
        "do not list the steps that depend on it until it arrives",
    ):
        assert needle in guide, f"style guide lacks {needle!r}"
    skill = _read(_SKILL)
    assert "### 10. Report progress, ask in one format" in skill
    assert "list no later steps until it arrives" in skill


def test_progress_reference_matches_the_cadence_and_question_format():
    ref = (
        _REPO_ROOT
        / "catalog"
        / "skills"
        / "workflow"
        / "implement-phase"
        / "references"
        / "progress-reporting.md"
    )
    text = _read(ref)
    assert "never go about 5 minutes of active work without a compact report" in text
    assert "lettered options with A recommended" in text


def test_new_communication_rules_have_teeth():
    for path, needle in (
        (SUBSTANTIVE[0], _PROGRESS_MARKER),
        (SUBSTANTIVE[0], _QUESTIONS_MARKER),
        (SUBSTANTIVE[0], _MANUAL_MARKER),
        (_STYLE_GUIDE, "Silence during long work is a defect"),
    ):
        assert needle not in _read(path).replace(needle, "")


# --- Action needed: restate what waits on the user (v4.15.7) -------------------
#
# A softer rule ("write each user action in full, never 'as above'") still produced
# "the 3 migration-approval steps from earlier", which sent the reader scrolling a
# long session. The contract now requires a `## Action needed` heading with the steps
# or the full decision restated under it, and the action-restatement-guard Stop hook
# enforces it. The template carries the rule; the worked example lives in the style
# guide and the skill.

_ACTION_MARKER = "- Action needed: when anything waits on the user"
_ACTION_HEADING = "`## Action needed`"
_BACKREFS = (
    "from earlier",
    "above",
    "previous message",
    "as before",
    "the steps I listed",
    "scroll up",
)
_HOOKS = _REPO_ROOT / "catalog" / "hooks"


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_requires_the_action_needed_heading_and_bans_backreferences(
    path: Path,
):
    section = _contract_section(path)
    assert _ACTION_MARKER in section, f"{path.name} lacks the Action needed rule"
    line = next(x for x in section.splitlines() if x.startswith(_ACTION_MARKER))
    assert _ACTION_HEADING in line
    for phrase in _BACKREFS:
        assert f'"{phrase}"' in line, f"{path.name}: the ban omits {phrase!r}"


def test_action_needed_rule_is_byte_identical_across_the_roster():
    variants = {
        line.strip()
        for path in SUBSTANTIVE
        for line in _read(path).splitlines()
        if line.startswith(_ACTION_MARKER)
    }
    assert len(variants) == 1, f"Action needed bullet diverged: {variants}"


def test_style_guide_and_skill_carry_the_action_needed_rule_and_example():
    for path in (_STYLE_GUIDE, _SKILL):
        text = _read(path)
        assert "Action needed heading" in text, path.name
        assert "action-restatement-guard" in text, path.name
        assert "## Action needed" in text, path.name
    guide = _read(_STYLE_GUIDE)
    assert "the 3 migration-approval steps from earlier" in guide
    reference = _read(_SKILL.parent / "references" / "response-contract.md")
    assert "## Action needed: restating what waits on the user" in reference


@pytest.mark.parametrize("name", ["session-start.sh", "session-start.ps1"])
def test_session_start_reminds_about_the_action_needed_heading(name: str):
    text = _read(_HOOKS / name)
    assert "(## Action needed)" in text
    assert "never write 'from earlier' or 'above'" in text


def test_action_restatement_guard_is_registered_on_stop_only():
    import json

    settings = json.loads(_read(_HOOKS / "settings.json"))
    hits = {
        event
        for event, groups in settings["hooks"].items()
        for group in groups
        for hook in group["hooks"]
        if "action-restatement-guard" in hook["command"]
    }
    assert hits == {"Stop"}


def test_action_needed_rule_has_teeth():
    for path, needle in (
        (SUBSTANTIVE[0], _ACTION_MARKER),
        (_STYLE_GUIDE, "Action needed heading"),
        (_SKILL, "Action needed heading"),
    ):
        assert needle not in _read(path).replace(needle, "")


# --- Decision format and question box (v4.15.10) --------------------------------
#
# A decision put to the user must be compact and plain: a native question box when the
# host has one, else a short issue and an Option / What happens / Trade-off table with
# option A the recommendation. The roster comes from the templates directory, so a new
# template fails until it carries the rule.

_DECISION_PHRASES = (
    "native question or selection tool",
    "keep background work running",
    "no further user-facing action until it is answered",
    "`Option | What happens | Trade-off`",
    '"(recommended)"',
    "no jargon",
    "Repeat a still-unanswered decision in full",
    "state exactly what to type",
)


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_every_template_carries_the_decision_format_rule(path: Path):
    section = _contract_section(path)
    line = next(x for x in section.splitlines() if x.startswith(_ACTION_MARKER))
    for phrase in _DECISION_PHRASES:
        assert phrase in line, f"{path.name}: the Action needed rule omits {phrase!r}"


def test_decision_rule_names_no_platform_product():
    """Lockstep wording stays platform-agnostic; no tool name is invented."""
    for path in SUBSTANTIVE:
        line = next(
            x
            for x in _contract_section(path).splitlines()
            if x.startswith(_ACTION_MARKER)
        )
        for name in ("AskUserQuestion", "request_user_input", "ask_question"):
            assert name not in line, f"{path.name} names {name}"


def test_guide_skill_and_reference_carry_the_decision_shape():
    for path in (_STYLE_GUIDE, _SKILL):
        text = _read(path)
        assert "Decision shape" in text, path.name
        assert "native question or selection tool" in text, path.name
        assert "repeated in full under `## Action needed` in every later message" in text
    guide = _read(_STYLE_GUIDE)
    assert "**A (recommended)**" in guide
    assert "member-start" in guide, "the failing example must stay as the counter-example"
    reference = _read(_SKILL.parent / "references" / "response-contract.md")
    assert "### Decision" in reference
    assert "| **A (recommended)** |" in reference


@pytest.mark.parametrize("name", ["session-start.sh", "session-start.ps1"])
def test_session_start_reminds_about_the_native_question_tool_and_table(name: str):
    text = _read(_HOOKS / name)
    assert "native question tool" in text
    assert "(Option | What happens | Trade-off)" in text


_NAMED_RULE = 'Never name a message, prompt, command, handoff, or steps ("send the handoff"'


@pytest.mark.parametrize("path", SUBSTANTIVE, ids=lambda p: p.name)
def test_contract_requires_printing_named_content_in_full(path: Path):
    line = next(
        x for x in _contract_section(path).splitlines() if x.startswith(_ACTION_MARKER)
    )
    assert _NAMED_RULE in line, f"{path.name} lacks the print-named-content rule"
    assert "content and full path" in line
