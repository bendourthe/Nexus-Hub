#!/usr/bin/env python3
"""Find cliche patterns in prose deterministically, offline, with the standard library only.

The detector is a floor, not a ceiling: it catches the patterns it encodes and the
model still owns the rest. It is advisory by default (exit 0 whatever it finds) so
that it informs an edit rather than blocking one; callers that want a gate pass
`--fail-on defect`.

Findings carry one of two classes, matching `references/cliche-patterns.md`:

- ``defect``: text with no legitimate place in a shipped document. Chatbot
  leftovers ("as an AI language model", "I hope this helps") and the Unicode
  punctuation the Writing Discipline block forbids (em-dashes, en-dashes, curly
  quotes, the ellipsis character), which the repository's unicode gate also rejects.
- ``advisory``: a register or move a writer may legitimately intend, or a rule whose
  legacy footprint is too large to fail a document on. The reflective register, the
  faux reveal, emphatic negation, performative honesty, the stranded auxiliary, the
  high-frequency body-catalog patterns, the three countable rhythm rules from the
  skill's ``Robotic rhythm`` entry, the clause-joining spaced hyphen, and the 13
  unambiguous agent and engineering slang terms (``engineering-slang``; the list and
  its exemptions live in ``references/slop-wordlist.md``, section "Agent and
  engineering slang"). The spaced hyphen is advisory rather than defect on purpose:
  it was the sanctioned ASCII replacement for an em-dash in this project's own prose
  for years, so a first scan of any existing document finds hundreds, and a defect
  class that fires hundreds of times on legitimate history is a class nobody gates on.
  Slang is advisory because a backticked real name or a quoted warning is exempt by
  the quote-skipping rule below, and that exemption is an accepted bypass only
  because nothing gates on it. The document style rules
  (``catalog/rules/documents/document-style.md``) add three advisory findings:
  ``inline-enumeration`` (a list packed into a sentence after a colon),
  ``trailing-label-fact`` (a "Label: value" fact appended after a sentence), and
  ``lead-in-format-boundary`` (emphasis that does not end exactly at a lead-in's
  colon). They are advisory because ``**Field**: value`` metadata is common legacy.

Mannered prose is deliberately not attempted: it has no reliable lexical
signature, and a regex that guessed at metaphor would fire on legitimate voice.
That class stays with the model's judgment.

Markdown awareness is minimal on purpose. Fenced code blocks, headings, and table
rows are skipped entirely, and a lexical match that sits inside straight double
quotes or backticks is ignored, because a document that quotes a pattern (this
skill's own catalog, a review that names a finding) is not committing it. List items are scanned lexically but excluded from the
three rhythm rules, because consecutive bullets are parallel by design and would
otherwise read as a run of same-opener sentences. Rhythm runs also reset at a blank
line, so two paragraphs never combine into one run. Sentences are split on ``.``,
``!`` and ``?`` followed by whitespace, which is good enough for the rhythm rules.

Usage:
    python detect_prose_cliches.py FILE
    python detect_prose_cliches.py - < FILE
    python detect_prose_cliches.py FILE --json
    python detect_prose_cliches.py FILE --fail-on defect

Description-only mode (skill descriptions, not prose):
    python detect_prose_cliches.py --descriptions catalog/skills [--json]
walks ``*/*/SKILL.md`` under the directory, extracts each frontmatter ``description``
(outer quotes removed) and applies only the advisory ``escalator-phrasing`` rule: it
reports one finding per description, never per match. A file with no frontmatter or
no description is listed as skipped, not passed. The exit code stays 0 unless
``--fail-on advisory`` or ``any`` is given.

Exit codes:
    0  Ran to completion. The default regardless of findings.
    1  A finding of the class named by ``--fail-on`` was present.
    2  Invalid input or arguments (missing file, undecodable bytes).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

DEFECT = "defect"
ADVISORY = "advisory"

# --- lexical patterns -------------------------------------------------------------
# Each entry: (pattern id, class, compiled regex). Every regex here was written for
# this skill from the behavior each pattern describes; none is copied from any tool.
_FLAGS = re.IGNORECASE
LEXICAL: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    # defect: chatbot leftovers
    (
        "chatbot-leftover",
        DEFECT,
        re.compile(r"\bas an AI(?: language model)?\b", _FLAGS),
    ),
    (
        "chatbot-leftover",
        DEFECT,
        re.compile(
            r"\bhere(?:'s| is) (?:the|your) (?:revised|updated|corrected) (?:version|draft|text)\b",
            _FLAGS,
        ),
    ),
    ("chatbot-leftover", DEFECT, re.compile(r"\bI hope (?:this|that) helps\b", _FLAGS)),
    ("chatbot-leftover", DEFECT, re.compile(r"(?:^|(?<=[.!?]\s))Certainly!", _FLAGS)),
    ("chatbot-leftover", DEFECT, re.compile(r"\bgreat question\b", _FLAGS)),
    (
        "chatbot-leftover",
        DEFECT,
        re.compile(r"\blet me know if you (?:need|have|want)\b", _FLAGS),
    ),
    # defect: Unicode punctuation the Writing Discipline block forbids
    ("em-dash", DEFECT, re.compile("\u2014")),
    ("en-dash", DEFECT, re.compile("\u2013")),
    ("curly-quote", DEFECT, re.compile("[\u2018\u2019\u201c\u201d]")),
    ("ellipsis-character", DEFECT, re.compile("\u2026")),
    # advisory: the clause-joining spaced hyphen (see the module docstring for why)
    ("spaced-hyphen-connector", ADVISORY, re.compile(r"(?<=\w) - (?=\w)")),
    # advisory: labeled closing-summary markers (slop-wordlist.md, closing-summary family; v4.7.0)
    (
        "closing-summary-marker",
        ADVISORY,
        re.compile(r"^\W{0,4}(?:bottom line|in short)\s*:", _FLAGS | re.MULTILINE),
    ),
    # advisory: the reflective register (cliche-patterns.md cluster 1)
    (
        "dwelling-instruction",
        ADVISORY,
        re.compile(
            r"\b(?:sit with (?:that|this|it)|let that (?:land|sink in))\b", _FLAGS
        ),
    ),
    (
        "naming-ceremony",
        ADVISORY,
        re.compile(r"\b(?:worth naming|deserves to be (?:said|named))\b", _FLAGS),
    ),
    (
        "understated-significance",
        ADVISORY,
        re.compile(
            r"\b(?:is|was|that's|that is) (?:not nothing|no small thing)\b", _FLAGS
        ),
    ),
    ("presumed-knowledge", ADVISORY, re.compile(r"\byou already know\b", _FLAGS)),
    (
        "isolated-part",
        ADVISORY,
        re.compile(r"\b(?:that|this) is the part (?:that|people|most)\b", _FLAGS),
    ),
    (
        "lone-trusted-source",
        ADVISORY,
        re.compile(r"\bthe only \w+(?: \w+){0,3} I trust\b", _FLAGS),
    ),
    (
        "mock-humility",
        ADVISORY,
        re.compile(r"\bdo(?:n't| not) (?:just )?take my word\b", _FLAGS),
    ),
    # advisory: the faux reveal (cluster 2)
    (
        "announced-punchline",
        ADVISORY,
        re.compile(r"\b(?:the punchline is|here(?:'s| is) the twist)\b", _FLAGS),
    ),
    (
        "discovery-frame",
        ADVISORY,
        re.compile(r"(?:^|(?<=[.!?]\s))(?:Turns out|As it happens),", _FLAGS),
    ),
    (
        "retroactive-significance",
        ADVISORY,
        re.compile(r"\bthat(?:'s| is) why \w+(?: \w+){0,5} mattered\b", _FLAGS),
    ),
    ("obituary", ADVISORY, re.compile(r"\b[A-Z][\w-]*(?: [\w-]+){0,2} is dead\.", 0)),
    ("head-sized-praise", ADVISORY, re.compile(r"\bfits? in your head\b", _FLAGS)),
    # advisory: emphatic negation and totality (cluster 3)
    (
        "negation-chain",
        ADVISORY,
        re.compile(r"\bno \w+(?: \w+)?,\s*no \w+(?: \w+)?,\s*no \w+", _FLAGS),
    ),
    (
        "negation-chain",
        ADVISORY,
        re.compile(
            r"\bdid(?:n't| not) \w+(?: \w+)?,\s*did(?:n't| not) \w+(?: \w+)?,\s*did(?:n't| not) \w+",
            _FLAGS,
        ),
    ),
    (
        "verb-reversal",
        ADVISORY,
        re.compile(
            r"(?i:\bdo(?:n't| not)) \w+ (?:the |your |a |an )?\w+\.\s+[A-Z]\w+ (?:it|them)\.",
            0,
        ),
    ),
    (
        "totality-claim",
        ADVISORY,
        re.compile(
            r"\bis the (?:whole|entire) (?:game|point|product|story|thing|job)\b",
            _FLAGS,
        ),
    ),
    # advisory: performative honesty (cluster 4)
    (
        "performative-honesty",
        ADVISORY,
        re.compile(
            r"\b(?:I(?:'ll| will) be honest|let(?:'s| us) be real|to be honest|if I(?:'m| am) being honest)\b",
            _FLAGS,
        ),
    ),
    (
        "performative-honesty",
        ADVISORY,
        re.compile(r"(?:^|(?<=[.!?]\s))(?:Honestly|Look),", 0),
    ),
    # advisory: high-frequency body-catalog patterns
    (
        "throat-clearing-opener",
        ADVISORY,
        re.compile(
            r"\b(?:in today's (?:fast-paced )?world|when it comes to|at its core),",
            _FLAGS,
        ),
    ),
    (
        "faux-insight-setup",
        ADVISORY,
        re.compile(
            r"\b(?:here(?:'s| is) the thing|the truth is|what most people miss)\b",
            _FLAGS,
        ),
    ),
    (
        "importance-puffery",
        ADVISORY,
        re.compile(
            r"\bit(?:'s| is) (?:important|worth) (?:to note|noting|to remember)\b",
            _FLAGS,
        ),
    ),
    (
        "weasel-attribution",
        ADVISORY,
        re.compile(
            r"\b(?:experts say|studies show|many believe|it is widely (?:known|believed))\b",
            _FLAGS,
        ),
    ),
    (
        "binary-contrast",
        ADVISORY,
        re.compile(
            r"\bnot (?:just|only|merely) \w+(?: \w+){0,6}, (?:but|it's|it is) \b",
            _FLAGS,
        ),
    ),
    # advisory: agent and engineering slang (v4.14.8). The list, its plain
    # replacements, and its exemptions are owned by references/slop-wordlist.md,
    # section "Agent and engineering slang"; this family encodes only the 13 terms
    # whose slang reading is unambiguous. Not encoded on purpose: happy path, fan out,
    # surface, land, ship, gate, park, plumbing, nit, punt, and first-class, because
    # each has a literal meaning ("the ship sailed", "park the car", "the gate is
    # locked") or is the name of a real technique (67 files use "happy path" and 50
    # use "fan out" as names on 2026-10-30). Those stay with the editor's judgment.
    # Backtick and straight-quote skipping applies here unchanged: `load-bearing` as
    # a quoted name is not a finding.
    ("engineering-slang", ADVISORY, re.compile(r"\bload[- ]bearing\b", _FLAGS)),
    # noun only: "cutover" or "cut-over"; "cut over" as two words is a plain verb phrase
    ("engineering-slang", ADVISORY, re.compile(r"\bcut-?over\b", _FLAGS)),
    ("engineering-slang", ADVISORY, re.compile(r"\bblast radius\b", _FLAGS)),
    ("engineering-slang", ADVISORY, re.compile(r"\bfootguns?\b", _FLAGS)),
    ("engineering-slang", ADVISORY, re.compile(r"\bde-?risk(?:s|ed|ing)?\b", _FLAGS)),
    ("engineering-slang", ADVISORY, re.compile(r"\bsanity[- ]checks?\b", _FLAGS)),
    ("engineering-slang", ADVISORY, re.compile(r"\bnet-new\b", _FLAGS)),
    ("engineering-slang", ADVISORY, re.compile(r"\bbespoke\b", _FLAGS)),
    ("engineering-slang", ADVISORY, re.compile(r"\borthogonal\b", _FLAGS)),
    ("engineering-slang", ADVISORY, re.compile(r"\bTL;DR\b", _FLAGS)),
    (
        "engineering-slang",
        ADVISORY,
        re.compile(r"\b(?:spin|spins|spinning|spun) up\b", _FLAGS),
    ),
    (
        "engineering-slang",
        ADVISORY,
        re.compile(r"\b(?:wire|wires|wiring|wired) up\b", _FLAGS),
    ),
    (
        "engineering-slang",
        ADVISORY,
        re.compile(r"\b(?:thread|threads|threading|threaded) through\b", _FLAGS),
    ),
    # advisory: document style rules 3 and 4 (catalog/rules/documents/document-style.md).
    # A "Label: value" fact appended after a finished sentence belongs on its own line.
    # A label is a noun phrase: a lead-in that opens on a pronoun or connector, or
    # holds a finite verb ("Here is the thing:"), is a clause and is not matched.
    (
        "trailing-label-fact",
        ADVISORY,
        re.compile(
            r"(?<=[.!?]) +(?!(?:\*\*)?(?:Here|There|This|That|These|Those|It|What|Why|How|So|But|And|Then)\b)"
            r"(?![^:\n]*\b(?:is|are|was|were|has|have|had|does|did|will|can)\b[^:\n]*:)"
            r"(?:\*\*)?[A-Z][A-Za-z-]*(?: [A-Za-z()-]+){0,3}:(?:\*\*)?(?= +\S)"
        ),
    ),
    # A highlighted lead-in must end its formatting exactly at the colon: flag a
    # colon left outside the emphasis, or a space pulled inside it.
    (
        "lead-in-format-boundary",
        ADVISORY,
        re.compile(
            r"\*\*[^*\n]+\*\*:|\*\*[^*\n]*:\s+\*\*|__[^_\n]+__:|__[^_\n]*:\s+__"
            r"|<(b|strong|mark|em|span)\b[^>]*>[^<\n]*:\s+</\1>|<(b|strong|mark|em)>[^<\n]*</\2>:",
            _FLAGS,
        ),
    ),
)

# Inline enumeration (document style rule 3): a colon followed by three or more
# comma-separated items closed by "and" or "or" is a list packed into a sentence.
INLINE_ENUMERATION_MIN_ITEMS = 3
_ENUM_INTRO = re.compile(r":\s+")
_ENUM_CLOSER = re.compile(r"^(?:and|or)\s+\S", re.IGNORECASE)

# --- structural rules ---------------------------------------------------------------
ECHO_RUN_MIN = 2  # consecutive sentences sharing a four-word skeleton
OPENER_RUN_MIN = 3  # consecutive sentences opening on the same non-function word
QUESTION_RUN_MIN = 2  # consecutive question sentences
SKELETON_LEN = 4
_ARTICLES = {"a", "an", "the"}
_FUNCTION_WORDS = {
    "a",
    "an",
    "the",
    "and",
    "but",
    "or",
    "so",
    "it",
    "this",
    "that",
    "there",
    "we",
    "i",
    "you",
    "they",
    "he",
    "she",
}

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_WORD = re.compile(r"[A-Za-z][A-Za-z'-]*")
_FENCE = re.compile(r"^\s*(```|~~~)")
_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


@dataclass(frozen=True)
class Finding:
    id: str
    cls: str
    line: int
    col: int
    span: str
    rule: str

    def as_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["class"] = d.pop("cls")
        return d


@dataclass(frozen=True)
class Sentence:
    text: str
    line: int
    col: int


_BREAK = Sentence(
    "", -1, -1
)  # sentinel: a run boundary (paragraph break, list item, end of input)


def _prose_lines(text: str) -> list[tuple[int, str]]:
    """Return (1-based line number, line) for prose lines, skipping code fences, headings, tables.

    Blank lines are returned as ("", n) markers so the structural pass can reset runs at
    paragraph boundaries; the lexical pass ignores them.
    """
    out: list[tuple[int, str]] = []
    in_fence = False
    for i, line in enumerate(text.splitlines(), 1):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        stripped = line.lstrip()
        if not stripped:
            out.append((i, ""))
            continue
        if stripped.startswith(("#", "|")):
            continue
        out.append((i, line))
    return out


_QUOTED = re.compile(r'"[^"\n]*"|`[^`\n]*`')


def _quoted_spans(line: str) -> list[tuple[int, int]]:
    """Ranges inside straight double quotes or backticks: a document that QUOTES a pattern is not committing it."""
    return [(m.start(), m.end()) for m in _QUOTED.finditer(line)]


def _inside(spans: list[tuple[int, int]], start: int, end: int) -> bool:
    return any(a <= start and end <= b for a, b in spans)


def _lexical_findings(lines: list[tuple[int, str]]) -> list[Finding]:
    findings: list[Finding] = []
    for lineno, line in lines:
        if not line:
            continue
        quoted = _quoted_spans(line)
        for pid, cls, rx in LEXICAL:
            for m in rx.finditer(line):
                if _inside(quoted, m.start(), m.end()):
                    continue
                findings.append(
                    Finding(pid, cls, lineno, m.start() + 1, m.group(0), "lexical")
                )
    return findings


def _sentences(lines: list[tuple[int, str]]) -> list[Sentence]:
    """Split prose into sentences, inserting a run boundary at blank lines and around list items."""
    sentences: list[Sentence] = []
    for lineno, line in lines:
        if not line or _LIST_ITEM.match(line):
            sentences.append(_BREAK)
            continue
        pos = 0
        for chunk in _SENTENCE_END.split(line.strip()):
            chunk = chunk.strip()
            if not chunk:
                continue
            col = line.find(chunk, pos) + 1 if chunk in line else 1
            pos = max(pos, col)
            sentences.append(Sentence(chunk, lineno, col))
    sentences.append(_BREAK)
    return sentences


def _skeleton(sentence: str) -> tuple[str, ...]:
    words = [w.lower() for w in _WORD.findall(sentence) if w.lower() not in _ARTICLES]
    return tuple(words[:SKELETON_LEN])


def _opener(sentence: str) -> str | None:
    words = _WORD.findall(sentence)
    if not words:
        return None
    first = words[0].lower()
    return None if first in _FUNCTION_WORDS else first


def _structural_findings(lines: list[tuple[int, str]]) -> list[Finding]:
    sentences = _sentences(lines)
    findings: list[Finding] = []

    # Rule 1: echoing sentence runs. Only sentences that carry a full skeleton count.
    run: list[Sentence] = []
    prev_skel: tuple[str, ...] | None = None
    for s in sentences:
        skel = _skeleton(s.text) if s is not _BREAK else None
        if skel is not None and len(skel) == SKELETON_LEN and skel == prev_skel:
            run.append(s)
        else:
            if len(run) >= ECHO_RUN_MIN:
                findings.append(
                    Finding(
                        "echoing-run",
                        ADVISORY,
                        run[0].line,
                        run[0].col,
                        " | ".join(x.text for x in run),
                        f"rhythm rule 1: {len(run)} consecutive sentences share the skeleton {' '.join(prev_skel or ())!r}",
                    )
                )
            run = [s] if skel is not None else []
            prev_skel = skel

    # Rule 2: repeated sentence openers on a non-function word.
    run = []
    prev_open: str | None = None
    for s in sentences:
        op = _opener(s.text) if s is not _BREAK else None
        if op is not None and op == prev_open:
            run.append(s)
        else:
            if len(run) >= OPENER_RUN_MIN:
                findings.append(
                    Finding(
                        "repeated-opener",
                        ADVISORY,
                        run[0].line,
                        run[0].col,
                        " | ".join(x.text for x in run),
                        f"rhythm rule 2: {len(run)} consecutive sentences open on {prev_open!r}",
                    )
                )
            run = [s] if op is not None else []
            prev_open = op

    # Rule 3: stacked rhetorical questions.
    run = []
    for s in sentences:
        if s is not _BREAK and s.text.endswith("?"):
            run.append(s)
        else:
            if len(run) >= QUESTION_RUN_MIN:
                findings.append(
                    Finding(
                        "stacked-questions",
                        ADVISORY,
                        run[0].line,
                        run[0].col,
                        " | ".join(x.text for x in run),
                        f"rhythm rule 3: {len(run)} consecutive question sentences",
                    )
                )
            run = []
    return findings


def _top_level_items(tail: str) -> list[str]:
    """Split on commas that sit outside parentheses and brackets, stopping at sentence end."""
    items, depth, current = [], 0, []
    for i, ch in enumerate(tail):
        if ch in "([":
            depth += 1
        elif ch in ")]" and depth:
            depth -= 1
        elif depth == 0 and ch in ".;" and (i + 1 == len(tail) or tail[i + 1].isspace()):
            break
        if ch == "," and depth == 0:
            items.append("".join(current).strip())
            current = []
            continue
        current.append(ch)
    items.append("".join(current).strip())
    return [item for item in items if item]


def _inline_enumeration_findings(lines: list[tuple[int, str]]) -> list[Finding]:
    findings: list[Finding] = []
    for lineno, line in lines:
        if not line or _LIST_ITEM.match(line):
            continue
        quoted = _quoted_spans(line)
        for m in _ENUM_INTRO.finditer(line):
            if _inside(quoted, m.start(), m.end()):
                continue
            items = _top_level_items(line[m.end() :])
            if len(items) >= INLINE_ENUMERATION_MIN_ITEMS and _ENUM_CLOSER.match(items[-1]):
                findings.append(
                    Finding(
                        "inline-enumeration",
                        ADVISORY,
                        lineno,
                        m.start() + 1,
                        line[m.start() :].strip(),
                        f"document style rule 3: {len(items)} items packed after a colon; use one bullet per item",
                    )
                )
                break
    return findings


# --- description-only mode ----------------------------------------------------------
# Escalator phrasing: emphatic trigger wording that over-triggers current models.
ESCALATOR = re.compile(
    r"\bmake sure to use\b"
    r"|\beven if (?:they|the user) (?:don't|do not)\b"
    r"|\bif in doubt\b"
    r"|\bwhen (?:in doubt|uncertain|unsure)\b"
    r"|\bdefault to using\b",
    _FLAGS,
)
_BLOCK_SCALARS = (">", "|", ">-", "|-", ">+", "|+")


Segment = tuple[int, int, int]  # (start offset in the value, 1-based file line, 0-based file column)


def extract_description(text: str) -> tuple[int, str, list[Segment]] | None:
    """The frontmatter ``description`` as (line number, value, segments), outer quotes removed.

    ``segments`` maps a position in ``value`` back to the file: each entry is where one
    source line's text starts in ``value`` and where that text starts in the file, so
    ``locate`` gives an exact ``line:col`` for a match, also inside a block scalar.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == "---":
            return None
        if not line.startswith("description:"):
            continue
        after = line[len("description:") :]
        value = after.strip()
        segments: list[Segment] = []
        if value in _BLOCK_SCALARS:
            parts: list[str] = []
            joined = 0
            for number, follow in enumerate(lines[index + 1 :], start=index + 2):
                if follow.strip() == "---" or (follow and not follow[0].isspace()):
                    break
                stripped = follow.strip()
                if not stripped:
                    continue
                segments.append((joined, number, len(follow) - len(follow.lstrip())))
                parts.append(stripped)
                joined += len(stripped) + 1
            value = " ".join(parts)
        else:
            segments.append((0, index + 1, len("description:") + len(after) - len(after.lstrip())))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
            segments = [
                (start - (1 if n else 0), ln, col + (1 if n == 0 else 0))
                for n, (start, ln, col) in enumerate(segments)
            ]
        return (index + 1, value, segments) if value else None
    return None


def locate(segments: list[Segment], offset: int) -> tuple[int, int]:
    """The 1-based (line, column) in the file for ``offset`` into the description value."""
    start, line, col = [s for s in segments if s[0] <= offset][-1]
    return line, col + (offset - start) + 1


def detect_descriptions(root: Path) -> tuple[list[tuple[str, Finding]], list[tuple[str, str]]]:
    """Scan ``root/*/*/SKILL.md``; return (path, finding) pairs and (path, reason) skips."""
    findings: list[tuple[str, Finding]] = []
    skipped: list[tuple[str, str]] = []
    for path in sorted(root.glob("*/*/SKILL.md")):
        shown = path.as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            skipped.append((shown, f"unreadable: {e.__class__.__name__}"))
            continue
        found = extract_description(text)
        if found is None:
            skipped.append((shown, "no frontmatter description"))
            continue
        _, value, segments = found
        match = ESCALATOR.search(value)
        if match:
            line, col = locate(segments, match.start())
            findings.append(
                (
                    shown,
                    Finding(
                        "escalator-phrasing",
                        ADVISORY,
                        line,
                        col,
                        match.group(0),
                        "description",
                    ),
                )
            )
    return findings, skipped


def _run_descriptions(root: Path, as_json: bool) -> tuple[int, int]:
    """Print the description-only report; return (advisory findings, skipped files)."""
    findings, skipped = detect_descriptions(root)
    if as_json:
        print(
            json.dumps(
                {
                    "source": root.as_posix(),
                    "counts": {DEFECT: 0, ADVISORY: len(findings)},
                    "findings": [{"file": p, **f.as_dict()} for p, f in findings],
                    "skipped": [{"file": p, "reason": r} for p, r in skipped],
                },
                indent=2,
                sort_keys=True,
            )
        )
    else:
        for path, f in findings:
            print(f"{path}:{f.line}:{f.col}: [{f.cls}] {f.id}: {f.span}")
        for path, reason in skipped:
            print(f"{path}: skipped ({reason})")
        print(f"{root.as_posix()}: 0 defect, {len(findings)} advisory, {len(skipped)} skipped")
    return len(findings), len(skipped)


def detect(text: str) -> list[Finding]:
    """Return every finding in reading order (line, then column)."""
    lines = _prose_lines(text)
    found = (
        _lexical_findings(lines)
        + _structural_findings(lines)
        + _inline_enumeration_findings(lines)
    )
    return sorted(found, key=lambda f: (f.line, f.col, f.id))


def _read_input(arg: str) -> tuple[str, str]:
    if arg == "-":
        return "<stdin>", sys.stdin.read()
    path = Path(arg)
    if not path.is_file():
        raise FileNotFoundError(arg)
    return str(path), path.read_text(encoding="utf-8")


def _counts(findings: list[Finding]) -> dict[str, int]:
    return {
        DEFECT: sum(f.cls == DEFECT for f in findings),
        ADVISORY: sum(f.cls == ADVISORY for f in findings),
    }


def _render_human(source: str, findings: list[Finding]) -> str:
    if not findings:
        return f"{source}: no findings"
    out = [
        f"{source}:{f.line}:{f.col}: [{f.cls}] {f.id}: {f.span}"
        + (f"  ({f.rule})" if f.rule != "lexical" else "")
        for f in findings
    ]
    counts = _counts(findings)
    out.append(f"{source}: {counts[DEFECT]} defect, {counts[ADVISORY]} advisory")
    return "\n".join(out)


def _configure_utf8_stdio() -> None:
    """Keep redirected CLI output decodable across Windows code pages."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="strict")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Detect prose cliche patterns offline (stdlib only, advisory by default)."
    )
    parser.add_argument("source", nargs="?", help="file to scan, or - for stdin")
    parser.add_argument(
        "--descriptions",
        metavar="DIR",
        help="description-only mode: scan DIR/*/*/SKILL.md frontmatter descriptions "
        "for escalator phrasing (advisory)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit one JSON document on stdout instead of the human list",
    )
    parser.add_argument(
        "--fail-on",
        choices=(DEFECT, ADVISORY, "any"),
        default=None,
        help="exit 1 when a finding of this class is present (default: never)",
    )
    args = parser.parse_args(argv)
    if args.descriptions is not None:
        root = Path(args.descriptions)
        if args.source is not None or not root.is_dir():
            print(
                "detect_prose_cliches: --descriptions takes one directory and no file",
                file=sys.stderr,
            )
            return 2
        advisory, _ = _run_descriptions(root, args.json)
        return 1 if advisory and args.fail_on in (ADVISORY, "any") else 0
    if args.source is None:
        parser.error("a file (or -) or --descriptions DIR is required")
    try:
        source, text = _read_input(args.source)
    except FileNotFoundError as e:
        print(f"detect_prose_cliches: no such file: {e}", file=sys.stderr)
        return 2
    except UnicodeDecodeError as e:
        print(
            f"detect_prose_cliches: cannot decode input as UTF-8: {e}", file=sys.stderr
        )
        return 2
    findings = detect(text)
    counts = _counts(findings)
    if args.json:
        print(
            json.dumps(
                {
                    "source": source,
                    "counts": counts,
                    "findings": [f.as_dict() for f in findings],
                },
                indent=2,
                sort_keys=True,
            )
        )
    else:
        print(_render_human(source, findings))
    if args.fail_on == "any" and findings:
        return 1
    if args.fail_on in (DEFECT, ADVISORY) and counts[args.fail_on]:
        return 1
    return 0


if __name__ == "__main__":
    _configure_utf8_stdio()
    sys.exit(main())
