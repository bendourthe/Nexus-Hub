#!/usr/bin/env python3
"""Grade a rendered deck against the owner's slide rules (references/slide-rules.md).

Inputs: a renderer's audit.json (references/audit-schema.json) and the JSON
output of `check_font_sizes.py --json`, which owns every size, inheritance and
shrink-on-overflow finding; this grader merges those and adds the layout and
content rules. It never re-checks a font size.

Hard failures (result "fail"): any size or shrink finding, text overflowing its
box, a filled shape mostly empty of text, an empty band above the footer.
Warnings (never change the result, owner decision D5): alignment, spacing,
words per slide, a missing handout, inconsistent sizes per role, slop wording,
and table styling, which document-style.md owns and this grader does not cover.
A check that needs measured text bounds reports "unverified" when the renderer
could not measure them (LibreOffice).

Result precedence: fail, then unverified, then pass.
Exit codes: 0 pass, 1 fail, 2 unverified or unreadable input.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

INCH = 72.0
OVERFLOW_TOLERANCE = 3.0
TEXT_OVERLAP = 0.25  # share of the smaller text block that may collide before it fails
EMPTY_SHAPE_MIN_AREA = 1.2 * INCH * INCH
EMPTY_SHAPE_FILL = 0.65
EMPTY_SHAPE_GAP = 0.5 * INCH
EMPTY_BAND = 1.0 * INCH
FOOTER_FALLBACK = 0.92
FOOTER_ZONE = 0.80
FOOTER_TEXT_MAX_HEIGHT = 0.6 * INCH
COVER_TITLE_CENTER = 0.30
INTERIOR_GAP = 1.5 * INCH
EMPTY_SIDE = 1 / 3
ALIGN_TOLERANCE = 2.0
COLUMN_WINDOW = 12.0
SPACING_TOLERANCE = 4.0
WORD_LIMIT = 40
HANDOUT_PAGES = 2
CHROME_ROLES = {"footer", "slide-number", "date"}
NOT_BODY_RUNS = {"title", "ctrTitle", "ftr", "sldNum", "dt", "hdr", "layout-text", "master-text",
                 "chart-title", "chart-axis", "chart-legend", "chart-labels"}
CONSISTENT_ROLES = {"title", "ctrTitle", "ftr", "sldNum", "dt", "table-cell", "chart-axis", "chart-legend", "chart-labels"}
SHAPE_KEYS = ("name", "role", "left", "top", "width", "height", "filled", "picture", "text", "measured",
              "text_bounds", "autosize")
SHAPE_ROLES = {"title", "body", "footer", "slide-number", "date", "other"}
AUTOSIZE = {"none", "shape-to-fit", "shrink"}
HERE = Path(__file__).resolve().parent
SLOP_DETECTOR_CANDIDATES = (
    HERE.parent.parent.parent / "developer-experience/anti-slop-editing/scripts/detect_prose_cliches.py",
    HERE.parent.parent / "anti-slop-editing/scripts/detect_prose_cliches.py",
    Path.home() / ".claude/skills/anti-slop-editing/scripts/detect_prose_cliches.py",
    Path.home() / ".codex/skills/anti-slop-editing/scripts/detect_prose_cliches.py",
)


class AuditError(ValueError):
    """The audit does not match references/audit-schema.json."""


def validate_audit(audit: object) -> dict:
    """Check the fields the grader relies on; the JSON Schema file documents the same contract."""
    if not isinstance(audit, dict):
        raise AuditError("audit must be a JSON object")
    if audit.get("schema_version") != 1:
        raise AuditError(f"unsupported schema_version {audit.get('schema_version')!r}")
    if audit.get("renderer") not in {"powerpoint", "libreoffice"}:
        raise AuditError("renderer must be powerpoint or libreoffice")
    for key in ("slide_width", "slide_height"):
        if not isinstance(audit.get(key), (int, float)) or audit[key] <= 0:
            raise AuditError(f"{key} must be a positive number")
    if not isinstance(audit.get("slides"), list):
        raise AuditError("slides must be a list")
    for slide in audit["slides"]:
        for shape in slide.get("shapes", []) if isinstance(slide, dict) else [None]:
            if not isinstance(shape, dict) or any(k not in shape for k in SHAPE_KEYS):
                missing = [k for k in SHAPE_KEYS if not isinstance(shape, dict) or k not in shape]
                raise AuditError(f"slide shape is missing {missing}")
            if shape["role"] not in SHAPE_ROLES or shape["autosize"] not in AUTOSIZE:
                raise AuditError(f"shape {shape['name']!r} has an unknown role or autosize value")
    return audit


def _bottom(shape: dict) -> float:
    return shape["top"] + shape["height"]


def _text_bottom(shape: dict) -> float | None:
    bounds = shape["text_bounds"]
    return None if not shape["measured"] or bounds is None else bounds[1] + bounds[3]


def _overflow(shape: dict) -> bool:
    bounds = shape["text_bounds"]
    if not shape["text"].strip() or bounds is None or shape["autosize"] == "shape-to-fit":
        return False
    return (bounds[1] + bounds[3] > _bottom(shape) + OVERFLOW_TOLERANCE
            or bounds[2] > shape["width"] + OVERFLOW_TOLERANCE)


def _inside(bounds: list[float], shape: dict) -> bool:
    cx, cy = bounds[0] + bounds[2] / 2, bounds[1] + bounds[3] / 2
    return shape["left"] <= cx <= shape["left"] + shape["width"] and shape["top"] <= cy <= _bottom(shape)


def _empty_shape(shape: dict, shapes: list[dict]) -> str | None:
    """A message when a filled shape's text fills too little of it."""
    if not shape["filled"] or shape["picture"] or shape["width"] * shape["height"] <= EMPTY_SHAPE_MIN_AREA:
        return None
    inner = [s["text_bounds"] for s in shapes if s["text"].strip() and s["text_bounds"] is not None
             and (s is shape or _inside(s["text_bounds"], shape))]
    if not inner:
        return None
    top = min(b[1] for b in inner)
    bottom = max(b[1] + b[3] for b in inner)
    fill, gap = (bottom - top) / shape["height"], _bottom(shape) - bottom
    if fill < EMPTY_SHAPE_FILL and gap > EMPTY_SHAPE_GAP:
        return f"'{shape['name']}' is mostly empty: text fills {fill:.0%} of its height, {gap / INCH:.1f} in free below"
    return None


def _is_footer_text(shape: dict, height: float) -> bool:
    """Footer placeholders, and a short unfilled text line in the bottom zone (a source or note line)."""
    if shape["role"] in CHROME_ROLES:
        return True
    return (shape["role"] == "other" and bool(shape["text"].strip()) and not shape["filled"] and not shape["picture"]
            and shape["height"] <= FOOTER_TEXT_MAX_HEIGHT and shape["top"] >= FOOTER_ZONE * height)


def _footer_line(shapes: list[dict], height: float) -> float:
    tops = [s["top"] for s in shapes if _is_footer_text(s, height) and s["top"] > 0.7 * height]
    return min(tops) if tops else FOOTER_FALLBACK * height


def _is_background(shape: dict, width: float, height: float) -> bool:
    return shape["picture"] and shape["width"] * shape["height"] > 0.9 * width * height


def _content_bottom(shapes: list[dict], width: float, height: float) -> tuple[float, bool]:
    """Lowest content edge and whether it rests on measured text bounds only."""
    bottom, measured = 0.0, True
    for shape in shapes:
        if _is_footer_text(shape, height) or _is_background(shape, width, height):
            continue
        if not shape["text"].strip() and not shape["filled"] and not shape["picture"]:
            continue  # an empty placeholder renders nothing
        text_bottom = _text_bottom(shape)
        if shape["text"].strip() and not shape["filled"] and not shape["picture"]:
            if text_bottom is None:
                measured = False
                text_bottom = _bottom(shape)
            bottom = max(bottom, text_bottom)
        else:
            bottom = max(bottom, _bottom(shape))
    return bottom, measured


def _overlap_findings(shapes: list[dict], number: int) -> list[str]:
    """Laid-out text of one shape colliding with another's: never intended, so a hard failure."""
    measured = [s for s in shapes if s["text"].strip() and s["text_bounds"] is not None and s["measured"]]
    found = []
    for i, a in enumerate(measured):
        for b in measured[i + 1:]:
            (ax, ay, aw, ah), (bx, by, bw, bh) = a["text_bounds"], b["text_bounds"]
            width = min(ax + aw, bx + bw) - max(ax, bx)
            height = min(ay + ah, by + bh) - max(ay, by)
            smaller = min(aw * ah, bw * bh)
            if width > 0 and height > 0 and smaller > 0 and width * height > TEXT_OVERLAP * smaller:
                found.append(f"slide {number}: text in '{a['name']}' overlaps text in '{b['name']}'")
    return found


def _is_cover(shapes: list[dict], height: float, number: int) -> bool:
    """A cover or section divider: its title sits well below the top band (or slide 1 has no title)."""
    titles = [s for s in shapes if s["role"] == "title" and s["text"].strip()]
    if not titles:
        return number == 1
    return min(s["top"] + s["height"] / 2 for s in titles) > COVER_TITLE_CENTER * height


def _layout_findings(audit: dict, result: dict) -> None:
    width, height = audit["slide_width"], audit["slide_height"]
    unmeasured = set()
    for slide in audit["slides"]:
        shapes, number = slide["shapes"], slide["index"]
        for shape in shapes:
            if shape["text"].strip() and shape["text_bounds"] is None:
                unmeasured.add("text overflow")
            elif _overflow(shape):
                result["findings"].append(f"slide {number}: text overflows '{shape['name']}': {shape['text'][:40]!r}")
            if (shape["filled"] and shape["text"].strip() and not shape["measured"]
                    and shape["width"] * shape["height"] > EMPTY_SHAPE_MIN_AREA):
                unmeasured.add("mostly empty shapes")
            message = _empty_shape(shape, shapes)
            if message:
                result["findings"].append(f"slide {number}: {message}")
        result["findings"].extend(_overlap_findings(shapes, number))
        if any(s["text"].strip() and not s["measured"] for s in shapes):
            unmeasured.add("overlapping text")
        if not shapes or _is_cover(shapes, height, number):
            continue  # covers and section dividers center their content by design
        bottom, measured = _content_bottom(shapes, width, height)
        band = _footer_line(shapes, height) - bottom
        if bottom and band > EMPTY_BAND:
            result["findings"].append(f"slide {number}: empty band of {band / INCH:.1f} in above the footer")
        elif not measured:
            unmeasured.add("empty band above the footer")
    result["unverified_checks"].extend(sorted(unmeasured))


def _extent(shape: dict) -> tuple[float, float]:
    """Vertical extent: laid-out text for unfilled text shapes when measured, else the shape box."""
    bounds = shape["text_bounds"]
    if shape["text"].strip() and not shape["filled"] and not shape["picture"] and shape["measured"] and bounds:
        return bounds[1], bounds[1] + bounds[3]
    return shape["top"], _bottom(shape)


def _space_warnings(audit: dict, result: dict) -> None:
    """Empty gaps between content blocks and empty sides (uncalibrated, so warnings)."""
    width, height = audit["slide_width"], audit["slide_height"]
    for slide in audit["slides"]:
        shapes, number = slide["shapes"], slide["index"]
        if not shapes or _is_cover(shapes, height, number):
            continue
        content = [s for s in shapes if not _is_footer_text(s, height) and not _is_background(s, width, height)
                   and (s["text"].strip() or s["filled"] or s["picture"])]
        reach = max((_extent(s)[1] for s in content if s["role"] == "title"), default=0.0)
        for top, bottom in sorted(_extent(s) for s in content if s["role"] != "title"):
            if reach and top - reach > INTERIOR_GAP:
                result["warnings"].append(f"slide {number}: empty gap of {(top - reach) / INCH:.1f} in between content blocks")
                break
            reach = max(reach, bottom)
        body = [s for s in content if s["role"] != "title"]
        if body:
            left, right = min(s["left"] for s in body), max(s["left"] + s["width"] for s in body)
            side = max(left, width - right)
            if side > EMPTY_SIDE * width:
                result["warnings"].append(f"slide {number}: content leaves {side / INCH:.1f} in of the slide width empty")


def _alignment_warnings(audit: dict, result: dict) -> None:
    for slide in audit["slides"]:
        shapes = [s for s in slide["shapes"] if s["role"] not in CHROME_ROLES and s["width"] > 0]
        lefts = sorted(s["left"] for s in shapes)
        for a, b in pairwise(lefts):
            if ALIGN_TOLERANCE < b - a <= COLUMN_WINDOW:
                result["warnings"].append(f"slide {slide['index']}: left edges {a:.0f} pt and {b:.0f} pt nearly align")
                break
        columns: dict[int, list[dict]] = defaultdict(list)
        for shape in shapes:
            columns[round(shape["left"] / COLUMN_WINDOW)].append(shape)
        for column in columns.values():
            stack = sorted(column, key=lambda s: s["top"])
            gaps = [b["top"] - _bottom(a) for a, b in pairwise(stack) if b["top"] >= _bottom(a)]
            if len(gaps) >= 2 and max(gaps) - min(gaps) > SPACING_TOLERANCE:
                result["warnings"].append(f"slide {slide['index']}: uneven gaps between stacked shapes "
                                          f"({min(gaps):.0f} to {max(gaps):.0f} pt)")
                break


def _words(font: dict) -> dict[int, int]:
    counts: dict[int, int] = defaultdict(int)
    for run in font.get("runs", []):
        if run["role"] not in NOT_BODY_RUNS:
            counts[run["slide"]] += len(re.findall(r"\b\w[\w'-]*\b", run["text"]))
    return counts


def _pdf_pages(path: Path) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", path.read_bytes()))


def _content_warnings(font: dict, deck: Path | None, result: dict) -> None:
    long_slides = [n for n, words in sorted(_words(font).items()) if words > WORD_LIMIT]
    for number in long_slides:
        result["warnings"].append(f"slide {number}: more than {WORD_LIMIT} words; move detail to the handout")
    if long_slides and deck is not None:
        handouts = [p for p in deck.parent.glob("*") if p.suffix.lower() in {".docx", ".pdf"}
                    and (deck.stem.lower() in p.stem.lower() or "handout" in p.stem.lower())]
        if not handouts:
            result["warnings"].append("no handout (.docx or .pdf) beside the deck for the detail cut from slides")
        for pdf in (p for p in handouts if p.suffix.lower() == ".pdf"):
            if _pdf_pages(pdf) > HANDOUT_PAGES:
                result["warnings"].append(f"handout {pdf.name} is longer than {HANDOUT_PAGES} pages")
    sizes: dict[str, set[float]] = defaultdict(set)
    for run in font.get("runs", []):
        if run["role"] in CONSISTENT_ROLES:
            sizes[run["role"]].add(run["size"])
    for role, found in sorted(sizes.items()):
        if len(found) > 1:
            result["warnings"].append(f"role {role} uses {len(found)} sizes ({', '.join(f'{s:g}' for s in sorted(found))})")
    if any(run["role"] == "text-box" for run in font.get("runs", [])):
        result["warnings"].append("role-unverified: free text boxes have no role, so their type scale is not compared")
    if any(run["role"] == "table-cell" for run in font.get("runs", [])):
        result["warnings"].append("not covered: table styling is owned by catalog/rules/documents/document-style.md")


def _slop_warnings(font: dict, result: dict) -> None:
    detector = next((p for p in SLOP_DETECTOR_CANDIDATES if p.is_file()), None)
    text = "\n".join(run["text"] for run in font.get("runs", []) if not run["role"].startswith("chart"))
    if detector is None:
        result["warnings"].append("slop check not run: anti-slop-editing's detect_prose_cliches.py was not found")
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        done = subprocess.run([sys.executable, str(detector), "--json", "-"], input=text, capture_output=True,
                              text=True, timeout=60, creationflags=flags, check=False)
        findings = json.loads(done.stdout).get("findings", [])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        result["warnings"].append("slop check not run: the detector failed")
        return
    for finding in findings:
        result["warnings"].append(f"slop wording ({finding.get('id')}): {finding.get('span', '')[:50]!r}")


def grade(audit: dict, font: dict, deck: Path | None = None) -> dict:
    """Grade one deck. `font` is check_font_sizes.py --json output for the same bytes."""
    validate_audit(audit)
    result: dict = {"result": "pass", "findings": [], "warnings": [], "unverified_checks": []}
    for finding in font.get("findings", []):
        if finding["kind"] == "unverified":
            result["unverified_checks"].append(finding["message"])
        else:
            result["findings"].append(finding["message"])
    _layout_findings(audit, result)
    _space_warnings(audit, result)
    _alignment_warnings(audit, result)
    _content_warnings(font, deck, result)
    _slop_warnings(font, result)
    if result["findings"]:
        result["result"] = "fail"
    elif result["unverified_checks"]:
        result["result"] = "unverified"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("audit", type=Path, help="audit.json from a renderer")
    parser.add_argument("font", type=Path, help="check_font_sizes.py --json output for the same deck")
    parser.add_argument("--deck", type=Path, help="the deck, to look for a handout beside it")
    args = parser.parse_args(argv)
    try:
        audit = json.loads(args.audit.read_text(encoding="utf-8-sig"))
        font = json.loads(args.font.read_text(encoding="utf-8-sig"))
        outcome = grade(audit, font, args.deck)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"grade_deck: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(outcome, indent=2))
    return {"pass": 0, "fail": 1}.get(outcome["result"], 2)


if __name__ == "__main__":
    raise SystemExit(main())
