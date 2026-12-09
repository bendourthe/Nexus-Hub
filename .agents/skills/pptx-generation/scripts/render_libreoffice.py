#!/usr/bin/env python3
"""Render every slide of a deck to PNG with LibreOffice and write audit.json.

The cross-platform counterpart of render_powerpoint.ps1, writing the same
references/audit-schema.json shape. LibreOffice converts the deck to PDF; each
page becomes a PNG through `pdftoppm` when it is on PATH, else `pypdfium2`
with Pillow (both optional; install with `pip install pypdfium2 pillow`).

Shape boxes, roles, fills and text come from the slide XML (placeholder
geometry inherited from the layout or master when the slide sets none; group
transforms applied). Text bounds are NOT measured here: LibreOffice lays text
out with its own metrics and substitutes missing fonts, so every shape reports
`measured: false` and the grader marks bounds-based checks unverified (owner
decision D2, 2026-12-07).

Exit codes: 0 audit written, 2 could not render (reason on stderr).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
EMU_PER_PT = 12700
TIMEOUT_SECONDS = 180
SOFFICE_CANDIDATES = (
    "soffice", "libreoffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    "/usr/bin/soffice", "/usr/lib/libreoffice/program/soffice",
)
ROLES = {"title": "title", "ctrTitle": "title", "body": "body", "subTitle": "body", "obj": "body",
         "ftr": "footer", "sldNum": "slide-number", "dt": "date"}
FILLS = ("a:solidFill", "a:gradFill", "a:pattFill", "a:blipFill")


def _checker():
    spec = importlib.util.spec_from_file_location("check_font_sizes_for_render", HERE / "check_font_sizes.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CFS = _checker()
NS = CFS.NS


class RenderError(RuntimeError):
    """LibreOffice or the page rasterizer could not produce the slides."""


def find_soffice() -> str | None:
    for candidate in SOFFICE_CANDIDATES:
        found = shutil.which(candidate) or (candidate if Path(candidate).is_file() else None)
        if found:
            return found
    return None


def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=timeout, creationflags=flags, check=False)


def to_pdf(soffice: str, deck: Path, work: Path) -> Path:
    profile = (work / "profile").resolve().as_uri()
    command = [soffice, f"-env:UserInstallation={profile}", "--headless", "--norestore",
               "--convert-to", "pdf", "--outdir", str(work), str(deck)]
    try:
        result = _run(command, TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        raise RenderError(f"LibreOffice did not finish within {TIMEOUT_SECONDS} seconds") from exc
    pdf = work / (deck.stem + ".pdf")
    if result.returncode != 0 or not pdf.is_file():
        raise RenderError(f"LibreOffice could not convert the deck: {(result.stderr or result.stdout)[-400:]}")
    return pdf


def to_pngs(pdf: Path, out: Path, width: int) -> list[Path]:
    """One PNG per page, named s01.png, s02.png, ..."""
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        result = _run([pdftoppm, "-png", "-scale-to-x", str(width), "-scale-to-y", "-1", str(pdf), str(out / "page")], 120)
        pages = sorted(out.glob("page-*.png"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))
        if result.returncode == 0 and pages:
            return [page.replace(out / f"s{i:02d}.png") for i, page in enumerate(pages, 1)]
    try:
        import pypdfium2
    except ImportError as exc:
        raise RenderError("no page rasterizer: install poppler (pdftoppm) or run: pip install pypdfium2 pillow") from exc
    document = pypdfium2.PdfDocument(str(pdf))
    pngs = []
    try:
        for i in range(len(document)):
            page = document[i]
            image = page.render(scale=width / page.get_width()).to_pil()
            target = out / f"s{i + 1:02d}.png"
            image.save(target)
            pngs.append(target)
    finally:
        document.close()
    return pngs


def _box(element: ET.Element, transform) -> list[float] | None:
    xfrm = element.find("p:spPr/a:xfrm", NS)
    if xfrm is None:
        xfrm = element.find("p:xfrm", NS)
    if xfrm is None:
        xfrm = element.find("p:grpSpPr/a:xfrm", NS)
    off, ext = (None, None) if xfrm is None else (xfrm.find("a:off", NS), xfrm.find("a:ext", NS))
    if off is None or ext is None:
        return None
    x, y = transform(int(off.get("x", 0)), int(off.get("y", 0)))
    sx, sy = transform.scale
    return [x / EMU_PER_PT, y / EMU_PER_PT, int(ext.get("cx", 0)) * sx / EMU_PER_PT, int(ext.get("cy", 0)) * sy / EMU_PER_PT]


class Transform:
    """Maps a group's child coordinates to slide coordinates."""

    def __init__(self, parent: Transform | None = None, group: ET.Element | None = None) -> None:
        self.parent, self.ratio, self.offset, self.child_offset = parent, (1.0, 1.0), (0, 0), (0, 0)
        xfrm = None if group is None else group.find("p:grpSpPr/a:xfrm", NS)
        if xfrm is not None and None not in (xfrm.find(t, NS) for t in ("a:off", "a:ext", "a:chOff", "a:chExt")):
            off, ext = xfrm.find("a:off", NS), xfrm.find("a:ext", NS)
            ch_off, ch_ext = xfrm.find("a:chOff", NS), xfrm.find("a:chExt", NS)
            self.ratio = (int(ext.get("cx", 1)) / max(int(ch_ext.get("cx", 1)), 1),
                          int(ext.get("cy", 1)) / max(int(ch_ext.get("cy", 1)), 1))
            self.offset = (int(off.get("x", 0)), int(off.get("y", 0)))
            self.child_offset = (int(ch_off.get("x", 0)), int(ch_off.get("y", 0)))
        parent_scale = parent.scale if parent is not None else (1.0, 1.0)
        self.scale = (self.ratio[0] * parent_scale[0], self.ratio[1] * parent_scale[1])

    def __call__(self, x: float, y: float) -> tuple[float, float]:
        local = (self.offset[0] + (x - self.child_offset[0]) * self.ratio[0],
                 self.offset[1] + (y - self.child_offset[1]) * self.ratio[1])
        return self.parent(*local) if self.parent is not None else local


def _shape_entry(ctx, element: ET.Element, transform: Transform) -> dict | None:
    tag = CFS._local(element.tag)
    ph = CFS._placeholder(element) if tag == "sp" else None
    box = _box(element, transform)
    if box is None and ph is not None:
        for part in (ctx.layout_part, ctx.master_part):
            match = None if part is None else CFS._match(ctx.package.xml(part), ph)
            box = None if match is None else _box(match, Transform())
            if box is not None:
                break
    if box is None:
        return None
    name = element.find(".//p:cNvPr", NS)
    sppr = element.find("p:spPr", NS)
    text = " ".join("".join(t.text or "" for t in p.iter(CFS._q("a", "t"))) for p in element.iter(CFS._q("a", "p"))).strip()
    autofit = CFS._scale(CFS._autofit(ctx, element, ctx.slide_part)) if tag == "sp" else None
    body = element.find("p:txBody/a:bodyPr", NS)
    auto = "shrink" if autofit is not None else ("shape-to-fit" if body is not None and body.find("a:spAutoFit", NS) is not None else "none")
    return {"name": name.get("name", "?") if name is not None else "?", "role": ROLES.get(ph[0], "body") if ph else "other",
            "left": box[0], "top": box[1], "width": box[2], "height": box[3],
            "filled": sppr is not None and any(sppr.find(f, NS) is not None for f in FILLS),
            "picture": tag == "pic", "text": text, "measured": False, "text_bounds": None, "autosize": auto}


def _collect(ctx, tree: ET.Element, transform: Transform, shapes: list[dict]) -> None:
    for child in tree:
        tag = CFS._local(child.tag)
        if tag == "grpSp":
            _collect(ctx, child, Transform(transform, child), shapes)
        elif tag in {"sp", "pic", "graphicFrame", "cxnSp"}:
            entry = _shape_entry(ctx, child, transform)
            if entry is not None:
                shapes.append(entry)


def shapes_from_xml(deck: Path) -> tuple[float, float, list[list[dict]]]:
    with zipfile.ZipFile(deck) as archive:
        package = CFS.Package(archive)
        size = package.xml("ppt/presentation.xml").find("p:sldSz", NS)
        width, height = int(size.get("cx")) / EMU_PER_PT, int(size.get("cy")) / EMU_PER_PT
        slides = []
        for number, part in enumerate(CFS._slide_parts(package), 1):
            layout = package.related(part, "slideLayout")
            master = None if layout is None else package.related(layout, "slideMaster")
            ctx = CFS.Context(package, number, part, layout, master)
            shapes: list[dict] = []
            _collect(ctx, package.xml(part).find("p:cSld/p:spTree", NS), Transform(), shapes)
            slides.append(shapes)
    return width, height, slides


def render(deck: Path, out: Path, width: int, soffice: str | None = None) -> Path:
    soffice = soffice or find_soffice()
    if soffice is None:
        raise RenderError("LibreOffice (soffice) was not found")
    out.mkdir(parents=True, exist_ok=True)
    slide_w, slide_h, slides = shapes_from_xml(deck)
    with tempfile.TemporaryDirectory(prefix="nexus-deck-") as tmp:
        pngs = to_pngs(to_pdf(soffice, deck, Path(tmp)), out, width)
    audit = {"schema_version": 1, "renderer": "libreoffice", "slide_width": slide_w, "slide_height": slide_h,
             "slides": [{"index": i, "png": str(pngs[i - 1]) if i <= len(pngs) else None, "shapes": shapes}
                        for i, shapes in enumerate(slides, 1)]}
    target = out / "audit.json"
    target.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("deck", type=Path)
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--width", type=int, default=1500)
    args = parser.parse_args(argv)
    try:
        target = render(args.deck, args.out_dir, args.width)
    except (RenderError, OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        print(f"render_libreoffice: {exc}", file=sys.stderr)
        return 2
    print(f"audited {len(json.loads(target.read_text(encoding='utf-8'))['slides'])} slide(s)")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("SAL_USE_VCLPLUGIN", "svp")
    raise SystemExit(main())
