"""Grade and record slide decks: grade_deck.py and verify_deck.py.

The audits under tests/skills/fixtures/decks/real/ were produced on 2026-12-07
by render_powerpoint.ps1 and render_libreoffice.py from the same python-pptx
default-template deck (default-template.pptx beside them); image paths are
reduced to file names.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import zipfile
from dataclasses import asdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "catalog/skills/specialized-domains/pptx-generation"
REAL = ROOT / "tests/skills/fixtures/decks/real"
DECKS = ROOT / "tests/skills/fixtures/decks"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(SKILL / "scripts"))
grade_deck = _load("grade_deck", SKILL / "scripts/grade_deck.py")
check_font_sizes = _load("check_font_sizes", SKILL / "scripts/check_font_sizes.py")
verify_deck = _load("verify_deck_under_test", SKILL / "scripts/verify_deck.py")


def _audit(renderer: str) -> dict:
    return json.loads((REAL / f"audit-{renderer}.json").read_text(encoding="utf-8"))


def _font(deck: Path) -> dict:
    report = check_font_sizes.check_deck(deck)
    return {"runs": [asdict(r) for r in report.runs], "findings": [asdict(f) for f in report.findings]}


def _shape(**over) -> dict:
    base = {"name": "Box", "role": "other", "left": 36.0, "top": 100.0, "width": 300.0, "height": 200.0,
            "filled": False, "picture": False, "text": "", "measured": True, "text_bounds": None, "autosize": "none"}
    return base | over


def _deck(*slides: list[dict]) -> dict:
    return {"schema_version": 1, "renderer": "powerpoint", "slide_width": 720.0, "slide_height": 540.0,
            "slides": [{"index": i, "png": f"s{i:02d}.png", "shapes": s} for i, s in enumerate(slides, 1)]}


CLEAN_FONT = {"runs": [], "findings": []}
TITLE = _shape(name="Title", role="title", top=20, height=60, text="Results", text_bounds=[40, 30, 120, 40])


# --- schema ------------------------------------------------------------------

@pytest.mark.parametrize("renderer", ["powerpoint", "libreoffice"])
def test_stored_audits_match_the_schema_file(renderer):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((SKILL / "references/audit-schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(_audit(renderer), schema)
    grade_deck.validate_audit(_audit(renderer))


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda a: a.update(schema_version=2), "schema_version"),
        (lambda a: a.update(renderer="keynote"), "renderer"),
        (lambda a: a["slides"][0]["shapes"][0].pop("text_bounds"), "missing"),
        (lambda a: a["slides"][0]["shapes"][0].update(role="caption"), "unknown role"),
    ],
)
def test_validation_names_the_broken_field(mutate, message):
    audit = _audit("powerpoint")
    mutate(audit)
    with pytest.raises(grade_deck.AuditError, match=message):
        grade_deck.validate_audit(audit)


# --- real renders ------------------------------------------------------------

def test_powerpoint_audit_fails_on_shrink_and_the_measured_empty_band():
    outcome = grade_deck.grade(_audit("powerpoint"), _font(REAL / "default-template.pptx"))
    assert outcome["result"] == "fail"
    assert sum("shrink-on-overflow" in f for f in outcome["findings"]) == 4
    assert any(f.startswith("slide 1: empty band") for f in outcome["findings"])
    assert not any(f.startswith("slide 2: empty band") for f in outcome["findings"])  # cover exempt


def test_libreoffice_audit_marks_bounds_checks_unverified():
    outcome = grade_deck.grade(_audit("libreoffice"), CLEAN_FONT)
    assert outcome["result"] == "unverified"
    assert "text overflow" in outcome["unverified_checks"]
    assert "empty band above the footer" in outcome["unverified_checks"]


def test_a_size_failure_outranks_unverified_layout():
    outcome = grade_deck.grade(_audit("libreoffice"), _font(DECKS / "inherited-footer.pptx"))
    assert outcome["result"] == "fail"


# --- hard layout rules ---------------------------------------------------------

def test_overflow_is_a_hard_failure():
    body = _shape(name="Body", text="Too long", top=100, height=100, text_bounds=[40, 100, 200, 160])
    outcome = grade_deck.grade(_deck([TITLE, body]), CLEAN_FONT)
    assert any("overflows 'Body'" in f for f in outcome["findings"])


def test_mostly_empty_filled_shape_is_a_hard_failure():
    card = _shape(name="Card", filled=True, top=100, height=300, text="Short", text_bounds=[50, 110, 100, 30])
    outcome = grade_deck.grade(_deck([TITLE, card]), CLEAN_FONT)
    assert any("'Card' is mostly empty" in f for f in outcome["findings"])


def test_full_card_and_short_band_pass():
    card = _shape(name="Card", filled=True, top=100, height=380, text="Full", text_bounds=[50, 110, 200, 350])
    outcome = grade_deck.grade(_deck([TITLE, card]), CLEAN_FONT)
    assert outcome["result"] == "pass", outcome


def test_empty_band_uses_text_bounds_not_the_placeholder_box():
    body = _shape(name="Body", role="body", top=100, height=380, text="Two lines", text_bounds=[40, 100, 200, 60])
    outcome = grade_deck.grade(_deck([TITLE, body]), CLEAN_FONT)
    assert any("empty band of" in f for f in outcome["findings"])


@pytest.mark.parametrize(("title_top", "flagged"), [(20, True), (200, False)])
def test_centered_title_slides_are_exempt_from_the_band(title_top, flagged):
    title = _shape(name="Title", role="title", top=title_top, height=60, text="Cover", text_bounds=[40, title_top, 100, 40])
    outcome = grade_deck.grade(_deck([title]), CLEAN_FONT)
    assert any("empty band" in f for f in outcome["findings"]) is flagged


def test_a_source_line_near_the_bottom_does_not_hide_an_empty_band():
    """Regression: a small 18 pt source line at the bottom made a half-empty slide pass."""
    card = _shape(name="Card", filled=True, top=115, height=58, text="Revenue up", text_bounds=[60, 120, 200, 30])
    source = _shape(name="Source", top=497, height=29, text="Source: finance", text_bounds=[43, 500, 150, 22])
    outcome = grade_deck.grade(_deck([TITLE, card, source]), CLEAN_FONT)
    assert any("empty band of" in f for f in outcome["findings"])


def test_overlapping_text_is_a_hard_failure():
    """Regression: a live-check deck printed title, body and footer on top of each other and only
    failed on other rules; PowerPoint measured all three text blocks starting at the same point."""
    title = _shape(name="Title", role="title", top=20, height=60, text="Results", text_bounds=[79, 76, 159, 53])
    body = _shape(name="Body", role="body", top=20, height=60, text="Revenue grew", text_bounds=[79, 76, 162, 29])
    outcome = grade_deck.grade(_deck([title, body]), CLEAN_FONT)
    assert any("overlaps text in 'Body'" in f for f in outcome["findings"])


def test_overlap_is_unverified_without_measured_bounds():
    outcome = grade_deck.grade(_audit("libreoffice"), CLEAN_FONT)
    assert "overlapping text" in outcome["unverified_checks"]


def test_a_textless_filled_frame_is_not_unverified():
    """Regression: a chart frame (filled, no text, nothing to measure) made a clean deck unverified."""
    chart = _shape(name="Chart", filled=True, top=100, height=380, measured=False, text="")
    outcome = grade_deck.grade(_deck([TITLE, chart]), CLEAN_FONT)
    assert outcome["result"] == "pass", outcome


def test_interior_gaps_and_empty_sides_are_warnings():
    top = _shape(name="Top", top=100, height=40, width=200, text="a", text_bounds=[36, 100, 150, 40])
    low = _shape(name="Low", filled=True, top=330, height=150, width=200, text="b", text_bounds=[40, 340, 150, 120])
    outcome = grade_deck.grade(_deck([TITLE, top, low]), CLEAN_FONT)
    assert any("empty gap of" in w for w in outcome["warnings"])
    assert any("of the slide width empty" in w for w in outcome["warnings"])
    assert outcome["result"] == "pass"


# --- warnings never change the result -----------------------------------------

def test_alignment_and_spacing_are_warnings():
    a = _shape(name="A", left=36, top=100, height=40, text="a", text_bounds=[36, 100, 50, 40])
    b = _shape(name="B", left=42, top=150, height=40, text="b", text_bounds=[42, 150, 50, 40])
    c = _shape(name="C", left=36, top=230, height=250, text="c", text_bounds=[36, 230, 50, 250])
    outcome = grade_deck.grade(_deck([TITLE, a, b, c]), CLEAN_FONT)
    assert outcome["result"] == "pass"
    assert any("nearly align" in w for w in outcome["warnings"])
    assert any("uneven gaps" in w for w in outcome["warnings"])


def test_word_limit_and_missing_handout_are_warnings(tmp_path):
    words = " ".join(["word"] * 45)
    font = {"runs": [{"slide": 1, "shape": "Body", "role": "body", "text": words, "size": 20,
                      "source": "explicit", "part": "x"}], "findings": []}
    deck = tmp_path / "talk.pptx"
    deck.write_bytes(b"")
    outcome = grade_deck.grade(_deck([TITLE]), font, deck)
    assert any("more than 40 words" in w for w in outcome["warnings"])
    assert any("no handout" in w for w in outcome["warnings"])
    (tmp_path / "talk-handout.pdf").write_bytes(b"%PDF /Type /Page /Type /Page /Type /Page ")
    outcome = grade_deck.grade(_deck([TITLE]), font, deck)
    assert any("longer than 2 pages" in w for w in outcome["warnings"])


def test_role_consistency_and_table_coverage_are_warnings():
    runs = [{"slide": n, "shape": "Title", "role": "title", "text": "T", "size": s, "source": "explicit", "part": "x"}
            for n, s in ((1, 40), (2, 44))]
    runs.append({"slide": 1, "shape": "Table", "role": "table-cell", "text": "c", "size": 18, "source": "x", "part": "x"})
    full = _shape(name="Card", filled=True, top=100, height=380, text="Full", text_bounds=[50, 110, 200, 350])
    outcome = grade_deck.grade(_deck([TITLE, full]), {"runs": runs, "findings": []})
    assert any("role title uses 2 sizes" in w for w in outcome["warnings"])
    assert any("document-style.md" in w for w in outcome["warnings"])
    assert outcome["result"] == "pass"


def test_slop_wording_is_reported_and_a_missing_detector_says_so(monkeypatch):
    font = {"runs": [{"slide": 1, "shape": "Body", "role": "body", "text": "It is important to note that we grew.",
                      "size": 20, "source": "explicit", "part": "x"}], "findings": []}
    outcome = grade_deck.grade(_deck([TITLE]), font)
    assert any("importance-puffery" in w for w in outcome["warnings"])
    monkeypatch.setattr(grade_deck, "SLOP_DETECTOR_CANDIDATES", (Path("missing.py"),))
    outcome = grade_deck.grade(_deck([TITLE]), font)
    assert any("slop check not run" in w for w in outcome["warnings"])


# --- verify_deck ---------------------------------------------------------------

def test_verify_refuses_a_working_tree_copy_without_dev(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("NEXUS_HUB_HOME", str(tmp_path))
    assert verify_deck.main([str(DECKS / "clean.pptx")]) == 2
    assert "--dev" in capsys.readouterr().err


def _installed_copy(home: Path):
    target = home / "skills/specialized-domains/pptx-generation"
    shutil.copytree(SKILL, target, ignore=shutil.ignore_patterns("__pycache__"))
    return _load("verify_deck_installed", target / "scripts/verify_deck.py")


def test_installed_copy_writes_a_record_bound_to_the_bytes(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("NEXUS_HUB_HOME", str(tmp_path))
    installed = _installed_copy(tmp_path)
    monkeypatch.setattr(installed, "render", lambda deck, out: (_audit("powerpoint"), "powerpoint"))
    deck = tmp_path / "work" / "deck.pptx"
    deck.parent.mkdir()
    shutil.copyfile(REAL / "default-template.pptx", deck)
    assert installed.main([str(deck)]) == 1
    records = list((tmp_path / "deck-grades").glob("*.json"))
    assert len(records) == 1
    record = json.loads(records[0].read_text(encoding="utf-8"))
    assert record["sha256"] == records[0].stem
    assert record["result"] == "fail" and record["renderer"] == "powerpoint" and record["dev"] is False
    assert record["rules_hash"] == installed.rules_hash() and record["schema_version"] == 1
    assert "View every image" in capsys.readouterr().out


def test_dev_run_writes_no_record(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("NEXUS_HUB_HOME", str(tmp_path))
    monkeypatch.setattr(verify_deck, "render", lambda deck, out: (_audit("libreoffice"), "libreoffice"))
    assert verify_deck.main(["--dev", str(DECKS / "clean.pptx")]) == 2
    assert not (tmp_path / "deck-grades").exists()
    assert "Report this deck as unverified" in capsys.readouterr().out


def test_a_deck_with_macros_is_not_rendered(monkeypatch, tmp_path):
    deck = tmp_path / "macro.pptm"
    with zipfile.ZipFile(DECKS / "clean.pptx") as src, zipfile.ZipFile(deck, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item))
        dst.writestr("ppt/vbaProject.bin", b"\0")
    monkeypatch.setattr(verify_deck, "render", lambda *a: pytest.fail("a macro deck must not be rendered"))
    record = verify_deck.build_record(deck, "0" * 64, [], True, tmp_path)
    assert record["result"] == "unverified" and record["renderer"] == "none"
    assert any("macros" in c for c in record["unverified_checks"])


def test_no_renderer_is_unverified_but_size_failures_still_fail(monkeypatch, tmp_path):
    monkeypatch.setattr(verify_deck, "render", lambda deck, out: (None, "LibreOffice: not installed"))
    clean = verify_deck.build_record(DECKS / "clean.pptx", "0" * 64, [], True, tmp_path)
    dirty = verify_deck.build_record(DECKS / "inherited-footer.pptx", "1" * 64, [], True, tmp_path)
    assert clean["result"] == "unverified" and dirty["result"] == "fail"


def test_capture_width_matches_the_render_rule():
    rule = (ROOT / "catalog/rules/html/visual-self-verification.md").read_text(encoding="utf-8")
    assert str(verify_deck.CAPTURE_PX) in rule


@pytest.mark.skipif(not _load("render_libreoffice", SKILL / "scripts/render_libreoffice.py").find_soffice(),
                    reason="LibreOffice is not installed on this host")
def test_libreoffice_renders_one_png_per_slide(tmp_path):
    builder = _load("build_deck_fixtures_for_render", DECKS / "build_fixtures.py")
    deck = tmp_path / "three.pptx"
    builder.build(builder.Deck([[builder._title(f"Slide {n}")] for n in (1, 2, 3)]), deck)
    renderer = sys.modules["render_libreoffice"]
    audit = json.loads(renderer.render(deck, tmp_path / "out", 600).read_text(encoding="utf-8"))
    assert [Path(s["png"]).name for s in audit["slides"]] == ["s01.png", "s02.png", "s03.png"]
    assert all(Path(s["png"]).is_file() for s in audit["slides"])
    grade_deck.validate_audit(audit)
