"""Pin check_font_sizes.py's effective-size resolution for slide decks.

Every expected size below is what PowerPoint 16 reported for the same fixture
through COM on 2026-12-07 (TextRange.Runs(k).Font.Size, chart title and axis
tick-label sizes, Slide.DisplayMasterShapes). The fixtures are built by
tests/skills/fixtures/decks/build_fixtures.py with the standard library only.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHECKER = ROOT / "catalog/skills/specialized-domains/pptx-generation/scripts/check_font_sizes.py"
DECKS = ROOT / "tests/skills/fixtures/decks"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


checker = _load("check_font_sizes_effective", CHECKER)
builder = _load("build_deck_fixtures", DECKS / "build_fixtures.py")


def _sizes(name: str) -> dict[str, tuple[float, str]]:
    """Map 'shape/text' to (effective size, source) for one fixture."""
    report = checker.check_deck(DECKS / name)
    return {f"{r.shape}/{r.text}": (r.size, r.source) for r in report.runs}


@pytest.mark.parametrize(
    ("fixture", "key", "size", "source"),
    [
        ("clean.pptx", "Footer Placeholder 3/Company confidential", 18, "explicit"),
        ("clean.pptx", "Title 1/Results", 44, "master text style"),
        ("inherited-footer.pptx", "Footer Placeholder 3/Company confidential", 14, "inherited from slideMaster1"),
        ("layout-footer-12.pptx", "Footer Placeholder 3/Company confidential", 12, "inherited from slideLayout1"),
        ("footer-ignores-other-style.pptx", "Footer Placeholder 3/Company confidential", 18, "PowerPoint default"),
        ("footer-default-36.pptx", "Footer Placeholder 3/Company confidential", 36, "presentation default"),
        ("master-textbox.pptx", "Source line/Source: internal data", 14, "explicit"),
        ("layout-body-12.pptx", "Content Placeholder 2/Revenue grew", 12, "master text style"),
        ("para-default-40.pptx", "Para default/Paragraph size only", 40, "paragraph default"),
        ("textbox-default-36.pptx", "Plain box/No size anywhere", 36, "presentation default"),
        ("group-14.pptx", "Grouped text/Inside a group", 14, "explicit"),
        ("group-default-36.pptx", "Grouped text/Inside a group", 36, "presentation default"),
        ("table-12.pptx", "Table 8/Cell", 12, "explicit"),
        ("table-default-18.pptx", "Table 8/Cell", 18, "PowerPoint default"),
        ("chart-unsized.pptx", "Chart 5/Sales", 18, "PowerPoint default"),
        ("chart-unsized.pptx", "Chart 5/catAx", 10, "PowerPoint default"),
        ("chart-label-12.pptx", "Chart 5/catAx", 12, "explicit"),
        ("chart-space-16.pptx", "Chart 5/valAx", 16, "chart text style"),
        ("chart-space-16.pptx", "Chart 5/Sales", 18, "PowerPoint default"),
        ("odd-size.pptx", "Content Placeholder 2/Revenue grew", 21, "explicit"),
    ],
)
def test_effective_size_matches_powerpoint(fixture, key, size, source):
    resolved = _sizes(fixture)
    assert key in resolved, f"{key} not found in {fixture}: {sorted(resolved)}"
    assert resolved[key] == (size, source)


@pytest.mark.parametrize(
    ("fixture", "absent"),
    [
        ("hidden-layout-footer.pptx", "Footer Placeholder 3"),  # layout footer without a slide copy never renders
        ("master-textbox-hidden.pptx", "Source line"),  # showMasterSp="0" hides master text
    ],
)
def test_chrome_that_does_not_render_is_not_checked(fixture, absent):
    assert not any(key.startswith(absent + "/") for key in _sizes(fixture))


def test_shrink_on_overflow_is_a_violation_and_scales_the_size():
    report = checker.check_deck(DECKS / "shrink.pptx")
    kinds = [f.kind for f in report.findings]
    assert "shrink" in kinds and "size" in kinds
    body = next(r for r in report.runs if r.shape == "Content Placeholder 2")
    assert body.size == pytest.approx(18.6)
    assert "scaled by shrink-on-overflow" in body.source


@pytest.mark.parametrize(
    ("fixture", "code"),
    [
        ("clean.pptx", 0), ("footer-ignores-other-style.pptx", 0), ("hidden-layout-footer.pptx", 0),
        ("master-textbox-hidden.pptx", 0), ("chart-space-16.pptx", 0), ("table-default-18.pptx", 0),
        ("inherited-footer.pptx", 1), ("layout-footer-12.pptx", 1), ("master-textbox.pptx", 1),
        ("layout-body-12.pptx", 1), ("group-14.pptx", 1), ("table-12.pptx", 1), ("chart-unsized.pptx", 1),
        ("chart-label-12.pptx", 1), ("shrink.pptx", 1), ("odd-size.pptx", 1),
        ("picture-only.pptx", 2), ("doctype.pptx", 2),
    ],
)
def test_exit_codes(fixture, code, capsys):
    assert checker.main([str(DECKS / fixture)]) == code


def test_json_lists_runs_findings_and_the_allow_echo(capsys):
    assert checker.main([str(DECKS / "inherited-footer.pptx"), "--json", "--allow", "14"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["allow"] == [14.0]
    assert data["allowed_sizes"][0] == 16
    footer = next(r for r in data["runs"] if r["role"] == "ftr")
    assert footer["size"] == 14 and footer["slide"] == 1 and footer["part"].startswith("ppt/slides/")
    assert data["findings"] == []


@pytest.mark.parametrize("suffix", [".pptm", ".ppsx", ".ppsm", ".potx", ".POTM"])
def test_every_deck_extension_is_checked(tmp_path, suffix):
    target = tmp_path / ("deck" + suffix)
    shutil.copyfile(DECKS / "inherited-footer.pptx", target)
    assert checker.main([str(target)]) == 1


def test_an_oversized_part_is_refused(monkeypatch, capsys):
    monkeypatch.setattr(checker, "MAX_PART_BYTES", 100)
    assert checker.main([str(DECKS / "clean.pptx")]) == 2
    assert "exceeds the size limit" in capsys.readouterr().err


def test_a_doctype_is_refused_before_parsing(capsys):
    assert checker.main([str(DECKS / "doctype.pptx")]) == 2
    assert "DOCTYPE" in capsys.readouterr().err


def test_a_zip_without_a_presentation_is_unreadable(tmp_path, capsys):
    target = tmp_path / "empty.pptx"
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("readme.txt", "not a deck")
    assert checker.main([str(target)]) == 2


def test_picture_only_slide_is_unverified_not_clean(capsys):
    report = checker.check_deck(DECKS / "picture-only.pptx")
    assert [f.kind for f in report.findings] == ["unverified"]
    assert checker.check(DECKS / "picture-only.pptx") == []  # not a violation, and not a pass either


def test_committed_fixtures_match_the_builder(tmp_path):
    builder.main(["build_fixtures.py", str(tmp_path)])
    built = sorted(p.name for p in tmp_path.glob("*.pptx"))
    assert built == sorted(p.name for p in DECKS.glob("*.pptx"))
    for name in built:
        assert (tmp_path / name).read_bytes() == (DECKS / name).read_bytes(), f"{name} drifted from build_fixtures.py"
