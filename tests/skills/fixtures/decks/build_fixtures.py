#!/usr/bin/env python3
"""Build the minimal fixture decks that pin check_font_sizes.py's size resolution.

Standard library only (zipfile), so CI needs no python-pptx. Every archive is
written with a fixed timestamp and member order, so a rebuild is byte-identical
and tests/skills/test_effective_font_sizes.py can prove the committed fixtures
have not drifted from this builder.

Usage: python build_fixtures.py [output-dir]   (default: this file's folder)
"""

from __future__ import annotations

import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

NS = (
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CT = "application/vnd.openxmlformats-officedocument.presentationml"
STAMP = (1980, 1, 1, 0, 0, 0)
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


def _sz(size: float | None) -> str:
    return "" if size is None else f' sz="{int(size * 100)}"'


def _lst(size: float | None) -> str:
    if size is None:
        return "<a:lstStyle/>"
    return f"<a:lstStyle><a:lvl1pPr><a:defRPr{_sz(size)}/></a:lvl1pPr></a:lstStyle>"


@dataclass
class Shape:
    """One text shape; every size is optional so a probe can omit it."""

    name: str
    text: str = ""
    run_size: float | None = None
    para_size: float | None = None
    lst_size: float | None = None
    ph: tuple[str, str | None] | None = None
    autofit: str | None = None
    box: tuple[float, float, float, float] | None = (1, 1, 6, 1)

    def xml(self, shape_id: int) -> str:
        ph = ""
        if self.ph is not None:
            kind, idx = self.ph
            ph = f'<p:ph type="{kind}"' + (f' idx="{idx}"' if idx else "") + "/>"
        nv = f'<p:nvSpPr><p:cNvPr id="{shape_id}" name="{self.name}"/><p:cNvSpPr/><p:nvPr>{ph}</p:nvPr></p:nvSpPr>'
        xfrm = ""
        if self.box is not None:
            x, y, w, h = (int(v * 914400) for v in self.box)
            xfrm = f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>'
        geom = "" if self.ph else '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        body = f"<a:bodyPr>{self.autofit or ''}</a:bodyPr>"
        para = f"<a:pPr><a:defRPr{_sz(self.para_size)}/></a:pPr>" if self.para_size else ""
        run = f'<a:r><a:rPr lang="en-US"{_sz(self.run_size)}/><a:t>{self.text}</a:t></a:r>' if self.text else ""
        return (f"<p:sp>{nv}<p:spPr>{xfrm}{geom}</p:spPr><p:txBody>{body}{_lst(self.lst_size)}"
                f"<a:p>{para}{run}</a:p></p:txBody></p:sp>")


@dataclass
class Deck:
    """A one-master, one-layout deck with a list of slides (each a list of shape XML strings)."""

    slides: list[list[str]]
    master_shapes: list[Shape] = field(default_factory=list)
    layout_shapes: list[Shape] = field(default_factory=list)
    title_style: float | None = 44
    body_style: float | None = 28
    other_style: float | None = None
    default_text: float | None = None
    master_footer: float | None = None
    layout_footer: float | None = None
    hide_master: bool = False
    charts: dict[int, str] = field(default_factory=dict)
    pictures: set[int] = field(default_factory=set)
    raw_slide: str | None = None


def _sptree(shapes: list[str]) -> str:
    return ('<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr/>' + "".join(shapes) + "</p:spTree></p:cSld>")


def _style(tag: str, size: float | None) -> str:
    inner = f"<a:lvl1pPr><a:defRPr{_sz(size)}/></a:lvl1pPr>" if size else ""
    return f"<p:{tag}>{inner}</p:{tag}>"


def _master(deck: Deck) -> str:
    base = [Shape("Title Placeholder 1", ph=("title", None)), Shape("Text Placeholder 2", ph=("body", "1")),
            Shape("Footer Placeholder 3", ph=("ftr", "11"), lst_size=deck.master_footer)]
    shapes = [s.xml(i + 2) for i, s in enumerate(base + deck.master_shapes)]
    styles = (_style("titleStyle", deck.title_style) + _style("bodyStyle", deck.body_style)
              + _style("otherStyle", deck.other_style))
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldMaster {NS}>{_sptree(shapes)}'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
            'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
            f"<p:txStyles>{styles}</p:txStyles></p:sldMaster>")


def _layout(deck: Deck) -> str:
    base = [Shape("Title 1", ph=("title", None)), Shape("Content Placeholder 2", ph=("body", "1")),
            Shape("Footer Placeholder 3", ph=("ftr", "11"), lst_size=deck.layout_footer)]
    shapes = [s.xml(i + 2) for i, s in enumerate(base + deck.layout_shapes)]
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldLayout {NS} type="obj" preserve="1">'
            f'{_sptree(shapes)}<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')


def _slide(shapes: list[str], hide_master: bool = False) -> str:
    hide = ' showMasterSp="0"' if hide_master else ""
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sld {NS}{hide}>{_sptree(shapes)}'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')


def _rels(items: list[tuple[str, str]]) -> str:
    body = "".join(f'<Relationship Id="rId{i + 1}" Type="{t}" Target="{target}"/>' for i, (t, target) in enumerate(items))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{body}</Relationships>')


def _presentation(deck: Deck) -> str:
    ids = "".join(f'<p:sldId id="{256 + i}" r:id="rId{i + 2}"/>' for i in range(len(deck.slides)))
    default = _style("defaultTextStyle", deck.default_text)
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presentation {NS}>'
            '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
            f'<p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/>'
            f"{default}</p:presentation>")


def _theme() -> str:
    accents = "".join(f"<a:accent{i}><a:srgbClr val=\"{c}\"/></a:accent{i}>" for i, c in
                      enumerate(("4472C4", "ED7D31", "A5A5A5", "FFC000", "5B9BD5", "70AD47"), 1))
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = '<a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
    effect = "<a:effectStyle><a:effectLst/></a:effectStyle>"
    font = '<a:latin typeface="{}"/><a:ea typeface=""/><a:cs typeface=""/>'
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Fixture"><a:themeElements>'
            '<a:clrScheme name="Fixture"><a:dk1><a:srgbClr val="000000"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
            '<a:dk2><a:srgbClr val="44546A"/></a:dk2><a:lt2><a:srgbClr val="E7E6E6"/></a:lt2>'
            f'{accents}<a:hlink><a:srgbClr val="0563C1"/></a:hlink><a:folHlink><a:srgbClr val="954F72"/></a:folHlink>'
            '</a:clrScheme><a:fontScheme name="Fixture">'
            f'<a:majorFont>{font.format("Calibri Light")}</a:majorFont><a:minorFont>{font.format("Calibri")}</a:minorFont>'
            f'</a:fontScheme><a:fmtScheme name="Fixture"><a:fillStyleLst>{fill * 3}</a:fillStyleLst>'
            f'<a:lnStyleLst>{line * 3}</a:lnStyleLst><a:effectStyleLst>{effect * 3}</a:effectStyleLst>'
            f'<a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')


def _chart(title_size: float | None, axis_size: float | None, space_size: float | None) -> str:
    def txpr(size: float | None) -> str:
        if size is None:
            return ""
        return f"<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr><a:defRPr{_sz(size)}/></a:pPr><a:endParaRPr lang=\"en-US\"/></a:p></c:txPr>"

    cat = ('<c:cat><c:strRef><c:f>Sheet1!$A$2:$A$3</c:f><c:strCache><c:ptCount val="2"/>'
           '<c:pt idx="0"><c:v>North</c:v></c:pt><c:pt idx="1"><c:v>South</c:v></c:pt></c:strCache></c:strRef></c:cat>')
    val = ('<c:val><c:numRef><c:f>Sheet1!$B$2:$B$3</c:f><c:numCache><c:formatCode>General</c:formatCode><c:ptCount val="2"/>'
           '<c:pt idx="0"><c:v>3</c:v></c:pt><c:pt idx="1"><c:v>5</c:v></c:pt></c:numCache></c:numRef></c:val>')
    title = (f'<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"{_sz(title_size)}/>'
             '<a:t>Sales</a:t></a:r></a:p></c:rich></c:tx><c:overlay val="0"/></c:title>')
    axis = '<c:delete val="0"/><c:axPos val="{pos}"/><c:tickLblPos val="nextTo"/>' + txpr(axis_size)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<c:chart>{title}<c:autoTitleDeleted val="0"/><c:plotArea><c:barChart><c:barDir val="col"/>'
            '<c:grouping val="clustered"/><c:ser><c:idx val="0"/><c:order val="0"/>'
            f'{cat}{val}</c:ser><c:axId val="1"/><c:axId val="2"/></c:barChart>'
            f'<c:catAx><c:axId val="1"/><c:scaling><c:orientation val="minMax"/></c:scaling>{axis.format(pos="b")}'
            '<c:crossAx val="2"/></c:catAx>'
            f'<c:valAx><c:axId val="2"/><c:scaling><c:orientation val="minMax"/></c:scaling>{axis.format(pos="l")}'
            '<c:crossAx val="1"/></c:valAx></c:plotArea><c:plotVisOnly val="1"/></c:chart>'
            f"{txpr(space_size)}</c:chartSpace>")


def chart_frame(shape_id: int, name: str, rid: str) -> str:
    return (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{shape_id}" name="{name}"/><p:cNvGraphicFramePr/><p:nvPr/>'
            '</p:nvGraphicFramePr><p:xfrm><a:off x="914400" y="914400"/><a:ext cx="6096000" cy="4064000"/></p:xfrm>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
            '<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            f'r:id="{rid}"/></a:graphicData></a:graphic></p:graphicFrame>')


def table_frame(shape_id: int, cell_size: float | None) -> str:
    cell = (f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US"{_sz(cell_size)}/><a:t>Cell</a:t>'
            '</a:r></a:p></a:txBody><a:tcPr/></a:tc>')
    return (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{shape_id}" name="Table {shape_id}"/><p:cNvGraphicFramePr/>'
            '<p:nvPr/></p:nvGraphicFramePr><p:xfrm><a:off x="914400" y="914400"/><a:ext cx="3657600" cy="370840"/></p:xfrm>'
            '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl>'
            '<a:tblPr/><a:tblGrid><a:gridCol w="3657600"/></a:tblGrid>'
            f'<a:tr h="370840">{cell}</a:tr></a:tbl></a:graphicData></a:graphic></p:graphicFrame>')


def group(shape_id: int, children: list[str]) -> str:
    return (f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{shape_id}" name="Group {shape_id}"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="914400" y="914400"/><a:ext cx="5486400" cy="914400"/>'
            '<a:chOff x="914400" y="914400"/><a:chExt cx="5486400" cy="914400"/></a:xfrm></p:grpSpPr>'
            + "".join(children) + "</p:grpSp>")


def picture(shape_id: int) -> str:
    return (f'<p:pic><p:nvPicPr><p:cNvPr id="{shape_id}" name="Picture {shape_id}"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
            '<p:blipFill><a:blip r:embed="rIdImg"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            '<p:spPr><a:xfrm><a:off x="914400" y="914400"/><a:ext cx="3657600" cy="2743200"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')


def _write(path: Path, parts: list[tuple[str, str | bytes]]) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts:
            info = zipfile.ZipInfo(name, STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            # zipfile records the host OS (0 on Windows, 3 elsewhere); pin it so the bytes match on every OS.
            info.create_system = 0
            archive.writestr(info, data.encode("utf-8") if isinstance(data, str) else data)


def build(deck: Deck, path: Path) -> None:
    overrides = [("/ppt/presentation.xml", f"{CT}.presentation.main+xml"),
                 ("/ppt/slideMasters/slideMaster1.xml", f"{CT}.slideMaster+xml"),
                 ("/ppt/slideLayouts/slideLayout1.xml", f"{CT}.slideLayout+xml"),
                 ("/ppt/theme/theme1.xml", "application/vnd.openxmlformats-officedocument.theme+xml")]
    overrides += [(f"/ppt/slides/slide{i + 1}.xml", f"{CT}.slide+xml") for i in range(len(deck.slides))]
    overrides += [(f"/ppt/charts/chart{i}.xml", "application/vnd.openxmlformats-officedocument.drawingml.chart+xml")
                  for i in sorted(deck.charts)]
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
             + "".join(f'<Override PartName="{n}" ContentType="{t}"/>' for n, t in overrides) + "</Types>")
    parts: list[tuple[str, str | bytes]] = [
        ("[Content_Types].xml", types),
        ("_rels/.rels", _rels([(f"{REL}/officeDocument", "ppt/presentation.xml")])),
        ("ppt/presentation.xml", _presentation(deck)),
        ("ppt/_rels/presentation.xml.rels", _rels([(f"{REL}/slideMaster", "slideMasters/slideMaster1.xml")]
                                                  + [(f"{REL}/slide", f"slides/slide{i + 1}.xml") for i in range(len(deck.slides))]
                                                  + [(f"{REL}/theme", "theme/theme1.xml")])),
        ("ppt/theme/theme1.xml", _theme()),
        ("ppt/slideMasters/slideMaster1.xml", _master(deck)),
        ("ppt/slideMasters/_rels/slideMaster1.xml.rels", _rels([(f"{REL}/slideLayout", "../slideLayouts/slideLayout1.xml"),
                                                                (f"{REL}/theme", "../theme/theme1.xml")])),
        ("ppt/slideLayouts/slideLayout1.xml", _layout(deck)),
        ("ppt/slideLayouts/_rels/slideLayout1.xml.rels", _rels([(f"{REL}/slideMaster", "../slideMasters/slideMaster1.xml")])),
    ]
    for i, shapes in enumerate(deck.slides, 1):
        rels = [(f"{REL}/slideLayout", "../slideLayouts/slideLayout1.xml")]
        if i in deck.charts:
            rels.append((f"{REL}/chart", f"../charts/chart{i}.xml"))
        body = _slide(shapes, deck.hide_master) if deck.raw_slide is None else deck.raw_slide
        parts.append((f"ppt/slides/slide{i}.xml", body))
        rel_xml = _rels(rels)
        if i in deck.pictures:
            rel_xml = rel_xml.replace("</Relationships>", f'<Relationship Id="rIdImg" Type="{REL}/image" '
                                      'Target="../media/image1.png"/></Relationships>')
        parts.append((f"ppt/slides/_rels/slide{i}.xml.rels", rel_xml))
    parts += [(f"ppt/charts/chart{i}.xml", xml) for i, xml in sorted(deck.charts.items())]
    if deck.pictures:
        parts.append(("ppt/media/image1.png", PNG))
    _write(path, parts)


def _body(text: str, size: float | None = None, **kw) -> str:
    return Shape("Content Placeholder 2", text, run_size=size, ph=("body", "1"), box=None, **kw).xml(3)


def _title(text: str = "Results", size: float | None = None) -> str:
    return Shape("Title 1", text, run_size=size, ph=("title", None), box=None).xml(2)


def _footer(text: str = "Company confidential", size: float | None = None) -> str:
    return Shape("Footer Placeholder 3", text, run_size=size, ph=("ftr", "11"), box=None).xml(4)


def fixtures() -> dict[str, Deck]:
    """Every committed fixture, by file name; the comment says what PowerPoint 16 renders."""
    body = _body("Revenue grew", 24)
    source = Shape("Source line", "Source: internal data", run_size=14, box=(0.5, 7.0, 6, 0.4))
    shrink = '<a:normAutofit fontScale="77500" lnSpcReduction="20000"/>'
    return {
        "clean.pptx": Deck([[_title(), body, _footer(size=18)]]),  # 44, 24, 18
        "inherited-footer.pptx": Deck([[_title(), body, _footer()]], master_footer=14),  # footer 14 from master
        "layout-footer-12.pptx": Deck([[_title(), body, _footer()]], layout_footer=12),  # footer 12 from layout
        "hidden-layout-footer.pptx": Deck([[_title(), body]], layout_footer=12),  # no slide footer: nothing renders
        "footer-ignores-other-style.pptx": Deck([[_title(), body, _footer()]], other_style=14),  # footer 18
        "footer-default-36.pptx": Deck([[_title(), body, _footer()]], default_text=36),  # footer 36
        "master-textbox.pptx": Deck([[_title(), body]], master_shapes=[source]),  # source line 14 renders
        "master-textbox-hidden.pptx": Deck([[_title(), body]], master_shapes=[source], hide_master=True),
        "layout-body-12.pptx": Deck([[_title(), _body("Revenue grew")]], body_style=12),  # body 12
        "para-default-40.pptx": Deck([[_title(), Shape("Para default", "Paragraph size only", para_size=40).xml(5)]]),
        "textbox-default-36.pptx": Deck([[_title(), Shape("Plain box", "No size anywhere").xml(5)]],
                                        other_style=32, default_text=36),  # 36, never otherStyle
        "group-14.pptx": Deck([[_title(), group(6, [Shape("Grouped text", "Inside a group", run_size=14).xml(7)])]]),
        "group-default-36.pptx": Deck([[_title(), group(6, [Shape("Grouped text", "Inside a group").xml(7)])]],
                                      default_text=36),
        "table-12.pptx": Deck([[_title(), table_frame(8, 12)]]),
        "table-default-18.pptx": Deck([[_title(), table_frame(8, None)]], default_text=36),  # 18, not 36
        "chart-unsized.pptx": Deck([[_title(), chart_frame(5, "Chart 5", "rId2")]],
                                   charts={1: _chart(None, None, None)}),  # title 18, axes 10
        "chart-label-12.pptx": Deck([[_title(), chart_frame(5, "Chart 5", "rId2")]], charts={1: _chart(20, 12, None)}),
        "chart-space-16.pptx": Deck([[_title(), chart_frame(5, "Chart 5", "rId2")]],
                                    charts={1: _chart(None, None, 16)}),  # title 18, axes 16
        "shrink.pptx": Deck([[_title(), _body("A long paragraph that overflows", 24, autofit=shrink)]]),  # 19 shown
        "odd-size.pptx": Deck([[_title(), _body("Revenue grew", 21)]]),
        "picture-only.pptx": Deck([[picture(9)]], pictures={1}),
        "doctype.pptx": Deck([[_title()]], raw_slide='<?xml version="1.0"?><!DOCTYPE p:sld [<!ENTITY x "y">]>'
                             f'<p:sld {NS}>{_sptree([])}</p:sld>'),
    }


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent
    out.mkdir(parents=True, exist_ok=True)
    for name, deck in fixtures().items():
        build(deck, out / name)
    print(f"wrote {len(fixtures())} fixture decks to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
