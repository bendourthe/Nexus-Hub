#!/usr/bin/env python3
"""Report font sizes in a slide deck or .docx that break the standard-size rule.

Slides (.pptx, .pptm, .ppsx, .ppsm, .potx, .potm) must use the slide list with
a 16 pt minimum and no shrink-on-overflow; documents (.docx) must use Word's
standard list without half sizes, with a 10 pt minimum. The rules are owned by
the pptx-generation and docx-generation SKILL.md files; this script measures.

Slides: every visible text run is checked at its EFFECTIVE size, the size
PowerPoint renders. The chains below were observed with PowerPoint 16 on the
fixtures in tests/skills/fixtures/decks/ (2026-12-07), not taken from the spec:

- run size, then the paragraph's defRPr, then the shape's lstStyle level;
- title and body placeholders: then the matching layout and master
  placeholders' lstStyle, the master titleStyle or bodyStyle, the presentation
  defaultTextStyle, and finally 18 pt;
- date, footer and slide-number placeholders: the layout and master
  placeholders, then defaultTextStyle (never the master's otherStyle), then 18;
- text boxes and grouped text: defaultTextStyle, then 18;
- table cells: 18 (defaultTextStyle does not apply);
- chart titles: the title's own text properties, then 18; other chart text
  (axes, legend, data labels): its own txPr, the chart-wide txPr, then 10.

Chrome counts only where it renders: a slide shows the layout's and master's
non-placeholder text unless showMasterSp="0" hides it, and shows a footer,
date or slide number only through its own placeholder copy. normAutofit
(shrink-on-overflow) is a violation by itself and scales the reported size by
its fontScale. Diagram text without an explicit size and slides whose only
content is pictures are reported as unverified, never as clean.

Documents: every run size in the body, headers, footers, footnotes and
endnotes, plus the effective size of each style those parts reference
(following basedOn).

Exit codes: 0 clean, 1 at least one violation, 2 unverified, unreadable,
unsafe or usage error. Standard library only (zipfile + ElementTree).
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import sys
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

SLIDE_SIZES = (16, 18, 20, 24, 28, 32, 36, 40, 44, 48, 54, 60, 66, 72, 80, 88, 96)
DOCUMENT_SIZES = (10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72)
DECK_SUFFIXES = {".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm"}
MAX_PART_BYTES = 50 * 1024 * 1024
MAX_TOTAL_BYTES = 500 * 1024 * 1024
DEFAULT_TEXT_PT = 18.0
CHART_TEXT_PT = 10.0
CHART_TITLE_PT = 18.0

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{" + W_NS + "}"
DOCX_PARTS = re.compile(r"^word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml$")
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "dsp": "http://schemas.microsoft.com/office/drawing/2008/diagram",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
def _q(prefix: str, local: str) -> str:
    """Clark-notation tag name, for iter() and attribute lookups."""
    return "{" + NS[prefix] + "}" + local


R_ID = _q("r", "id")
TITLE_TYPES = {"title", "ctrTitle"}
CHROME_TYPES = {"dt", "ftr", "sldNum", "hdr"}


class UnsafeDeck(ValueError):
    """The package is unreadable, too large or carries a DOCTYPE."""


@dataclass
class Run:
    """One visible run at its effective size."""

    slide: int
    shape: str
    role: str
    text: str
    size: float
    source: str
    part: str


@dataclass
class Finding:
    kind: str  # "size", "shrink" or "unverified"
    slide: int
    shape: str
    message: str


@dataclass
class DeckReport:
    runs: list[Run] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _pt(element: ET.Element | None) -> float | None:
    """The `sz` attribute of a run-property element, in points."""
    if element is None or element.get("sz") is None:
        return None
    return int(element.get("sz")) / 100


class Package:
    """Size-checked, DOCTYPE-free access to the parts of one deck."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        total = 0
        for info in archive.infolist():
            total += info.file_size
            if info.file_size > MAX_PART_BYTES or total > MAX_TOTAL_BYTES:
                raise UnsafeDeck(f"{info.filename} exceeds the size limit for a deck part")
        self.archive = archive
        self.names = set(archive.namelist())
        self._cache: dict[str, ET.Element] = {}

    def xml(self, name: str) -> ET.Element:
        if name not in self._cache:
            data = self.archive.read(name)
            # External entities and entity-expansion bombs both need a DOCTYPE, so
            # refusing one before parsing makes the stdlib parser safe here.
            if b"<!DOCTYPE" in data:
                raise UnsafeDeck(f"{name} carries a DOCTYPE, which a deck part never needs")
            self._cache[name] = ET.fromstring(data)
        return self._cache[name]

    def rels(self, part: str) -> dict[str, tuple[str, str]]:
        """Map relationship id to (type suffix, resolved target part)."""
        folder, base = posixpath.split(part)
        rels_name = posixpath.join(folder, "_rels", base + ".rels")
        if rels_name not in self.names:
            return {}
        found = {}
        for rel in self.xml(rels_name).iter(_q("rel", "Relationship")):
            if rel.get("TargetMode") == "External":
                continue
            target = rel.get("Target", "")
            resolved = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
            found[rel.get("Id", "")] = (rel.get("Type", "").rsplit("/", 1)[-1], resolved)
        return found

    def related(self, part: str, kind: str) -> str | None:
        return next((target for k, target in self.rels(part).values() if k == kind), None)


def _level_size(styles: ET.Element | None, level: int) -> float | None:
    """Size from a list style (lstStyle, txStyles child or defaultTextStyle) at a level."""
    if styles is None:
        return None
    for path in (f"a:lvl{level + 1}pPr/a:defRPr", "a:defPPr/a:defRPr"):
        size = _pt(styles.find(path, NS))
        if size is not None:
            return size
    return None


def _placeholder(shape: ET.Element) -> tuple[str, str | None] | None:
    ph = shape.find("p:nvSpPr/p:nvPr/p:ph", NS)
    return None if ph is None else (ph.get("type", "body"), ph.get("idx"))


def _match(tree: ET.Element, ph: tuple[str, str | None]) -> ET.Element | None:
    """The layout or master placeholder a slide placeholder inherits from."""
    kind, idx = ph
    family = {"ctrTitle": "title", "subTitle": "body", "obj": "body"}
    candidates = [(s, _placeholder(s)) for s in tree.iter(_q("p", "sp")) if _placeholder(s)]
    if idx is not None:
        hit = next((s for s, p in candidates if p[1] == idx), None)
        if hit is not None:
            return hit
    for wanted in (kind, family.get(kind, kind)):
        hit = next((s for s, p in candidates if family.get(p[0], p[0]) == wanted or p[0] == wanted), None)
        if hit is not None:
            return hit
    return None


@dataclass
class Context:
    """The parts a slide's text inherits from."""

    package: Package
    slide_no: int
    slide_part: str
    layout_part: str | None
    master_part: str | None

    def tree(self, part: str | None) -> ET.Element | None:
        return None if part is None else self.package.xml(part)

    def default_style(self) -> ET.Element | None:
        return self.package.xml("ppt/presentation.xml").find("p:defaultTextStyle", NS)

    def master_style(self, kind: str) -> ET.Element | None:
        master = self.tree(self.master_part)
        if master is None or kind in CHROME_TYPES:
            return None
        name = "titleStyle" if kind in TITLE_TYPES else "bodyStyle"
        return master.find(f"p:txStyles/p:{name}", NS)


def _inherited_chain(ctx: Context, shape: ET.Element, owner_part: str) -> list[tuple[str, ET.Element | None]]:
    """List styles after the shape's own, in PowerPoint's order, labeled by source."""
    ph = _placeholder(shape)
    default = [("presentation default", ctx.default_style())]
    if ph is None:
        return default
    chain = []
    for label, part in (("slideLayout", ctx.layout_part), ("slideMaster", ctx.master_part)):
        if part is None or part == owner_part:
            continue
        match = _match(ctx.package.xml(part), ph)
        if match is not None:
            chain.append((f"inherited from {posixpath.basename(part)[:-4]}", match.find("p:txBody/a:lstStyle", NS)))
    chain.append(("master text style", ctx.master_style(ph[0])))
    return chain + default


def _autofit(ctx: Context, shape: ET.Element, owner_part: str) -> ET.Element | None:
    """The shape's bodyPr autofit choice, inherited from its layout or master placeholder."""
    body = shape.find("p:txBody/a:bodyPr", NS)
    if body is not None and len(body):
        return body
    ph = _placeholder(shape)
    if ph is None:
        return body
    for part in (ctx.layout_part, ctx.master_part):
        if part is None or part == owner_part:
            continue
        match = _match(ctx.package.xml(part), ph)
        inherited = None if match is None else match.find("p:txBody/a:bodyPr", NS)
        if inherited is not None and len(inherited):
            return inherited
    return body


def _scale(body: ET.Element | None) -> float | None:
    """The shrink-on-overflow scale (1.0 when enabled without a stored scale), or None."""
    fit = None if body is None else body.find("a:normAutofit", NS)
    if fit is None:
        return None
    return int(fit.get("fontScale", "100000")) / 100000


def _runs_of(tx_body: ET.Element) -> list[tuple[str, ET.Element | None, ET.Element | None, int]]:
    """(text, run properties, paragraph defRPr, level) for every non-blank run or field."""
    found = []
    for para in tx_body.findall("a:p", NS):
        ppr = para.find("a:pPr", NS)
        level = int(ppr.get("lvl", "0")) if ppr is not None else 0
        para_default = None if ppr is None else ppr.find("a:defRPr", NS)
        for run in list(para.findall("a:r", NS)) + list(para.findall("a:fld", NS)):
            text = "".join(t.text or "" for t in run.findall("a:t", NS)).strip()
            if text:
                found.append((text, run.find("a:rPr", NS), para_default, level))
    return found


def _resolve(own: list[tuple[str, float | None]], chain: list[tuple[str, ET.Element | None]],
             level: int, fallback: float) -> tuple[float, str]:
    for label, size in own:
        if size is not None:
            return size, label
    for label, styles in chain:
        size = _level_size(styles, level)
        if size is not None:
            return size, label
    return fallback, "PowerPoint default"


def _text_runs(ctx: Context, shape: ET.Element, owner_part: str, role: str, report: DeckReport) -> None:
    """Resolve every run of one sp (slide, layout or master) and record shrink-on-overflow."""
    tx_body = shape.find("p:txBody", NS)
    if tx_body is None:
        return
    name = shape.find("p:nvSpPr/p:cNvPr", NS)
    label = name.get("name", "?") if name is not None else "?"
    chain = _inherited_chain(ctx, shape, owner_part)
    scale = _scale(_autofit(ctx, shape, owner_part))
    runs = _runs_of(tx_body)
    if scale is not None and runs:
        report.findings.append(Finding("shrink", ctx.slide_no, label, f"slide {ctx.slide_no}, '{label}': "
                                       "shrink-on-overflow is on; size the box to the text instead"))
    for text, rpr, para_default, level in runs:
        own = [("explicit", _pt(rpr)), ("paragraph default", _pt(para_default)),
               ("shape list style", _level_size(tx_body.find("a:lstStyle", NS), level))]
        size, source = _resolve(own, chain, level, DEFAULT_TEXT_PT)
        if scale is not None and scale != 1.0:
            size, source = round(size * scale, 2), f"{source}, scaled by shrink-on-overflow"
        report.runs.append(Run(ctx.slide_no, label, role, text, size, source, owner_part))


def _table_runs(ctx: Context, frame: ET.Element, label: str, report: DeckReport) -> None:
    for cell in frame.iter(_q("a", "tc")):
        tx_body = cell.find("a:txBody", NS)
        if tx_body is None:
            continue
        for text, rpr, para_default, level in _runs_of(tx_body):
            own = [("explicit", _pt(rpr)), ("paragraph default", _pt(para_default)),
                   ("cell list style", _level_size(tx_body.find("a:lstStyle", NS), level))]
            size, source = _resolve(own, [], level, DEFAULT_TEXT_PT)
            report.runs.append(Run(ctx.slide_no, label, "table-cell", text, size, source, ctx.slide_part))


def _chart_size(element: ET.Element | None) -> float | None:
    return None if element is None else _pt(element.find("c:txPr/a:p/a:pPr/a:defRPr", NS))


def _chart_runs(ctx: Context, part: str, label: str, report: DeckReport) -> None:
    space = ctx.package.xml(part)
    base = _chart_size(space)
    title = space.find("c:chart/c:title", NS)
    if title is not None:
        rich = title.find("c:tx/c:rich", NS)
        for text, rpr, para_default, _level in ([] if rich is None else _runs_of(rich)):
            own = [("explicit", _pt(rpr)), ("paragraph default", _pt(para_default)), ("title text style", _chart_size(title))]
            size, source = _resolve(own, [], 0, CHART_TITLE_PT)
            report.runs.append(Run(ctx.slide_no, label, "chart-title", text, size, source, part))
    for tag, role in (("catAx", "chart-axis"), ("valAx", "chart-axis"), ("dateAx", "chart-axis"),
                      ("serAx", "chart-axis"), ("legend", "chart-legend"), ("dLbls", "chart-labels")):
        for element in space.iter(_q("c", tag)):
            deleted = element.find("c:delete", NS)
            if deleted is not None and deleted.get("val") in {"1", "true"}:
                continue
            own = [("explicit", _chart_size(element)), ("chart text style", base)]
            size, source = _resolve(own, [], 0, CHART_TEXT_PT)
            report.runs.append(Run(ctx.slide_no, label, role, tag, size, source, part))


def _diagram_runs(ctx: Context, part: str, report: DeckReport) -> None:
    for shape in ctx.package.xml(part).iter(_q("dsp", "sp")):
        tx_body = shape.find("dsp:txBody", NS)
        for text, rpr, para_default, _level in ([] if tx_body is None else _runs_of(tx_body)):
            size = _pt(rpr) or _pt(para_default)
            if size is None:
                report.findings.append(Finding("unverified", ctx.slide_no, "diagram", f"slide {ctx.slide_no}, diagram "
                                               f"text {text[:30]!r}: size not set in the file, so it cannot be measured"))
            else:
                report.runs.append(Run(ctx.slide_no, "diagram", "diagram", text, size, "explicit", part))


def _walk(ctx: Context, tree: ET.Element, owner_part: str, report: DeckReport, chrome: bool) -> None:
    """Visit every text-bearing shape under a spTree, recursing into groups."""
    for child in tree:
        tag = _local(child.tag)
        if tag == "grpSp":
            _walk(ctx, child, owner_part, report, chrome)
        elif tag == "sp":
            ph = _placeholder(child)
            if chrome and ph is not None:
                continue  # layout and master placeholders render only through a slide copy
            role = ("layout-text" if owner_part == ctx.layout_part else "master-text") if chrome else \
                (ph[0] if ph is not None else "text-box")
            _text_runs(ctx, child, owner_part, role, report)
        elif tag == "graphicFrame" and not chrome:
            name = child.find("p:nvGraphicFramePr/p:cNvPr", NS)
            label = name.get("name", "?") if name is not None else "?"
            if child.find(".//a:tbl", NS) is not None:
                _table_runs(ctx, child, label, report)
            chart = child.find(".//c:chart", NS)
            target = None if chart is None else ctx.package.rels(ctx.slide_part).get(chart.get(R_ID, ""), (None, None))[1]
            if target in ctx.package.names:
                _chart_runs(ctx, target, label, report)


def _shows_master_shapes(tree: ET.Element | None) -> bool:
    return tree is None or tree.get("showMasterSp", "1") not in {"0", "false"}


def _slide(package: Package, number: int, part: str, report: DeckReport) -> None:
    layout = package.related(part, "slideLayout")
    master = None if layout is None else package.related(layout, "slideMaster")
    ctx = Context(package, number, part, layout, master)
    slide = package.xml(part)
    before = len(report.runs)
    _walk(ctx, slide.find("p:cSld/p:spTree", NS), part, report, chrome=False)
    for kind, target in package.rels(part).values():
        if kind == "diagramDrawing" and target in package.names:
            _diagram_runs(ctx, target, report)
    if _shows_master_shapes(slide):
        layout_tree = ctx.tree(layout)
        if layout_tree is not None:
            _walk(ctx, layout_tree.find("p:cSld/p:spTree", NS), layout, report, chrome=True)
        if master is not None and _shows_master_shapes(layout_tree):
            _walk(ctx, package.xml(master).find("p:cSld/p:spTree", NS), master, report, chrome=True)
    has_picture = slide.find(".//p:pic", NS) is not None
    own_text = any(r.role not in {"layout-text", "master-text"} for r in report.runs[before:])
    if has_picture and not own_text:
        report.findings.append(Finding("unverified", number, "slide", f"slide {number}: only pictures carry content, "
                                       "so any text in them cannot be measured"))


def _slide_parts(package: Package) -> list[str]:
    presentation = package.xml("ppt/presentation.xml")
    rels = package.rels("ppt/presentation.xml")
    parts = []
    for slide_id in presentation.findall("p:sldIdLst/p:sldId", NS):
        kind, target = rels.get(slide_id.get(R_ID, ""), (None, None))
        if kind == "slide" and target in package.names:
            parts.append(target)
    return parts


def check_deck(path: Path, extra: tuple[float, ...] = ()) -> DeckReport:
    """Resolve every visible run of a deck and report size, shrink and unverified findings."""
    report = DeckReport()
    with zipfile.ZipFile(path) as archive:
        package = Package(archive)
        if "ppt/presentation.xml" not in package.names:
            raise UnsafeDeck("not a presentation package: ppt/presentation.xml is missing")
        for number, part in enumerate(_slide_parts(package), 1):
            _slide(package, number, part, report)
    allowed = SLIDE_SIZES + tuple(extra)
    for run in report.runs:
        if run.size in allowed:
            continue
        reason = f"below the {SLIDE_SIZES[0]} pt minimum" if run.size < SLIDE_SIZES[0] else "not a standard size"
        report.findings.append(Finding("size", run.slide, run.shape, f"slide {run.slide}, '{run.shape}' ({run.role}): "
                                       f"{run.size:g} pt is {reason} ({run.source}): {run.text[:40]!r}"))
    if not report.runs and not report.findings:
        report.findings.append(Finding("unverified", 0, "deck", "no visible text was found, so nothing was measured"))
    return report


def _style_sizes(archive: zipfile.ZipFile) -> dict[str, float]:
    """Map each style id to its effective size in points, following basedOn."""
    if "word/styles.xml" not in archive.namelist():
        return {}
    root = ET.fromstring(archive.read("word/styles.xml"))
    own: dict[str, float] = {}
    parent: dict[str, str] = {}
    for style in root.iter(W + "style"):
        style_id = style.get(W + "styleId", "")
        size = style.find(f"{W}rPr/{W}sz")
        if size is not None:
            own[style_id] = int(size.get(W + "val", "0")) / 2
        based = style.find(W + "basedOn")
        if based is not None:
            parent[style_id] = based.get(W + "val", "")
    resolved: dict[str, float] = {}
    for style_id in set(own) | set(parent):
        current, seen = style_id, set()
        while current and current not in own and current not in seen:
            seen.add(current)
            current = parent.get(current, "")
        if current in own:
            resolved[style_id] = own[current]
    return resolved


def _docx_sizes(archive: zipfile.ZipFile) -> list[tuple[str, float]]:
    styles = _style_sizes(archive)
    found: list[tuple[str, float]] = []
    used: set[str] = set()
    for name in sorted(n for n in archive.namelist() if DOCX_PARTS.match(n)):
        for element in ET.fromstring(archive.read(name)).iter():
            tag = _local(element.tag)
            if tag == "sz" and element.get(W + "val") is not None:
                found.append((f"{name} <w:sz>", int(element.get(W + "val")) / 2))
            elif tag in {"pStyle", "rStyle"} and element.get(W + "val"):
                used.add(element.get(W + "val"))
    found.extend((f"word/styles.xml style '{s}'", styles[s]) for s in sorted(used) if s in styles)
    return found


def check(path: Path, extra: tuple[float, ...] = ()) -> list[str]:
    """Return one message per violation (size or shrink); an empty list means clean.

    Unverified slide findings are not violations; use check_deck() to see them.
    """
    suffix = path.suffix.lower()
    if suffix in DECK_SUFFIXES:
        return [f.message for f in check_deck(path, extra).findings if f.kind != "unverified"]
    if suffix != ".docx":
        raise ValueError(f"unsupported file type {suffix!r}: expected a slide deck or .docx")
    with zipfile.ZipFile(path) as archive:
        sizes = _docx_sizes(archive)
    allowed = DOCUMENT_SIZES + tuple(extra)
    problems = []
    for where, points in sizes:
        if points in allowed:
            continue
        reason = f"below the {DOCUMENT_SIZES[0]} pt minimum" if points < DOCUMENT_SIZES[0] else "not a standard size"
        problems.append(f"{where}: {points:g} pt is {reason}")
    return problems


def _report_deck(path: Path, allow: list[float], as_json: bool) -> int:
    report = check_deck(path, tuple(allow))
    violations = [f for f in report.findings if f.kind != "unverified"]
    unverified = [f for f in report.findings if f.kind == "unverified"]
    if as_json:
        print(json.dumps({"file": str(path), "allow": allow, "allowed_sizes": list(SLIDE_SIZES),
                          "runs": [asdict(r) for r in report.runs],
                          "findings": [asdict(f) for f in report.findings]}, indent=2))
    else:
        for finding in violations + unverified:
            print(("UNVERIFIED " if finding.kind == "unverified" else "") + finding.message)
    if violations:
        print(f"{len(violations)} font size violation(s) in {path}", file=sys.stderr)
        return 1
    if unverified:
        print(f"{len(unverified)} unverified item(s) in {path}: not a clean result", file=sys.stderr)
        return 2
    if not as_json:
        print(f"OK: every visible run in {path} is a standard size at or above {SLIDE_SIZES[0]} pt")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path, help="generated slide deck or .docx to check")
    parser.add_argument(
        "--allow", type=float, action="append", default=[],
        help="extra size in points the user explicitly asked for (repeatable)",
    )
    parser.add_argument("--json", action="store_true", help="slide decks: print every run and finding as JSON")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    try:
        if args.file.suffix.lower() in DECK_SUFFIXES:
            return _report_deck(args.file, args.allow, args.json)
        problems = check(args.file, tuple(args.allow))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for problem in problems:
        print(problem)
    if problems:
        print(f"{len(problems)} font size violation(s) in {args.file}", file=sys.stderr)
        return 1
    print(f"OK: every font size in {args.file} is standard and at or above the minimum")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
