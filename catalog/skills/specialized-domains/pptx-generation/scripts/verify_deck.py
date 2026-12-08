#!/usr/bin/env python3
"""Render, grade and record one slide deck: the render-and-grade loop's single command.

    python ~/.nexus-hub/skills/specialized-domains/pptx-generation/scripts/verify_deck.py <deck>

Steps: check every effective font size (check_font_sizes.py --json), render
every slide to PNG (PowerPoint on Windows, else LibreOffice), grade layout and
content (grade_deck.py), then write a record keyed by the deck's SHA-256:

    <nexus home>/deck-grades/<sha256>.json      the grade record
    <nexus home>/deck-grades/<sha256>/sNN.png   the slide images

The turn-end deck gate trusts only records this script writes from its
installed location, so a copy run from a working tree refuses to write one
unless --dev is given, and a --dev run writes no record at all. A deck with
macros or external links is not rendered (its record is unverified).

Exit codes: 0 pass, 1 fail, 2 unverified (report it as unverified, never as done).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCHEMA_VERSION = 1
VERIFIER_VERSION = "1"
CAPTURE_PX = 1500  # the cap catalog/rules/html/visual-self-verification.md sets for rendered captures
FONT_TIMEOUT = 60
POWERPOINT_TIMEOUT = 420
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
sys.path.insert(0, str(HERE))

import check_font_sizes
import grade_deck


def nexus_home() -> Path:
    return Path(os.environ.get("NEXUS_HUB_HOME") or Path.home() / ".nexus-hub").expanduser()


def installed() -> bool:
    try:
        HERE.relative_to((nexus_home() / "skills").resolve())
    except ValueError:
        return False
    return True


def rules_hash() -> str:
    rules = (SKILL / "references" / "slide-rules.md").read_bytes()
    return hashlib.sha256(rules + repr(check_font_sizes.SLIDE_SIZES).encode()).hexdigest()


def unsafe_reason(deck: Path) -> str | None:
    with zipfile.ZipFile(deck) as archive:
        names = archive.namelist()
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            return "the deck carries macros"
        for name in (n for n in names if n.endswith(".rels")):
            if b'TargetMode="External"' in archive.read(name):
                return f"the deck links to external content ({name})"
    return None


def font_report(deck: Path, allow: list[float]) -> dict:
    command = [sys.executable, str(HERE / "check_font_sizes.py"), str(deck), "--json"]
    for size in allow:
        command += ["--allow", str(size)]
    done = None
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=FONT_TIMEOUT,
                              creationflags=NO_WINDOW, stdin=subprocess.DEVNULL, check=False)
        return json.loads(done.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        reason = (done.stderr.strip() if done is not None and done.stderr else str(exc)) or "no output"
        return {"runs": [], "findings": [{"kind": "unverified", "slide": 0, "shape": "deck",
                                          "message": f"font check could not read the deck: {reason[:200]}"}]}


def powerpoint_available() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application\CurVer").Close()
    except OSError:
        return False
    return True


def render(deck: Path, out: Path) -> tuple[dict | None, str]:
    """Audit dict and renderer note; (None, reason) when no renderer could run."""
    reasons = []
    if powerpoint_available():
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                   str(HERE / "render_powerpoint.ps1"), "-Path", str(deck), "-OutDir", str(out), "-Width", str(CAPTURE_PX)]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=POWERPOINT_TIMEOUT,
                                  creationflags=NO_WINDOW, stdin=subprocess.DEVNULL, check=False)
            if done.returncode == 0:
                return json.loads((out / "audit.json").read_text(encoding="utf-8-sig")), "powerpoint"
            reasons.append(f"PowerPoint: {done.stderr.strip()[-200:]}")
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            reasons.append(f"PowerPoint: {exc}")
    import render_libreoffice
    if render_libreoffice.find_soffice():
        try:
            target = render_libreoffice.render(deck, out, CAPTURE_PX)
            return json.loads(target.read_text(encoding="utf-8")), "libreoffice"
        except (render_libreoffice.RenderError, OSError, ValueError) as exc:
            reasons.append(f"LibreOffice: {exc}")
    else:
        reasons.append("LibreOffice: not installed")
    return None, "; ".join(reasons)


def build_record(deck: Path, digest: str, allow: list[float], dev: bool, out: Path) -> dict:
    font = font_report(deck, allow)
    unsafe = unsafe_reason(deck)
    audit, renderer = (None, unsafe) if unsafe else render(deck, out)
    if audit is None:
        graded = grade_deck.grade({"schema_version": 1, "renderer": "libreoffice", "slide_width": 1,
                                   "slide_height": 1, "slides": []}, font, deck)
        graded["unverified_checks"].append(f"slides not rendered: {renderer}")
        if graded["result"] == "pass":
            graded["result"] = "unverified"
        renderer, pngs = "none", []
    else:
        graded = grade_deck.grade(audit, font, deck)
        pngs = [s["png"] for s in audit["slides"] if s.get("png")]
    return {"schema_version": SCHEMA_VERSION, "sha256": digest, "deck_path": str(deck), "renderer": renderer,
            "rules_hash": rules_hash(), "allow": allow, "result": graded["result"],
            "unverified_checks": graded["unverified_checks"], "findings": graded["findings"],
            "warnings": graded["warnings"], "pngs": pngs, "verifier_version": VERIFIER_VERSION,
            "dev": dev, "graded_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}


def write_record(record: dict, grades: Path) -> Path:
    grades.mkdir(parents=True, exist_ok=True)
    target = grades / f"{record['sha256']}.json"
    fd, tmp = tempfile.mkstemp(dir=grades, prefix=".record-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
    os.replace(tmp, target)
    return target


def print_report(record: dict, target: Path | None) -> None:
    print(f"result: {record['result']} (renderer: {record['renderer']})")
    for finding in record["findings"]:
        print(f"FAIL  {finding}")
    for check in record["unverified_checks"]:
        print(f"UNVERIFIED  {check}")
    for warning in record["warnings"]:
        print(f"WARN  {warning}")
    if record["pngs"]:
        print("View every image and describe each slide in your report:")
        for png in record["pngs"]:
            print(f"  {png}")
    print(f"record: {target}" if target else "record: not written (--dev)")
    if record["result"] == "unverified":
        print("Report this deck as unverified, name the checks that did not run, and do not call it done.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("deck", type=Path)
    parser.add_argument("--allow", type=float, action="append", default=[],
                        help="a size in points the user explicitly asked for (repeatable)")
    parser.add_argument("--dev", action="store_true", help="run from a working tree; writes no record")
    args = parser.parse_args(argv)
    if not args.dev and not installed():
        print(f"verify_deck: run the installed copy under {nexus_home() / 'skills'}, or pass --dev "
              "(a --dev run writes no record, so the deck gate will not accept it)", file=sys.stderr)
        return 2
    deck = args.deck.resolve()
    if deck.suffix.lower() not in check_font_sizes.DECK_SUFFIXES or not deck.is_file():
        print(f"verify_deck: not a slide deck: {deck}", file=sys.stderr)
        return 2
    digest = hashlib.sha256(deck.read_bytes()).hexdigest()
    grades = nexus_home() / "deck-grades"
    out = Path(tempfile.mkdtemp(prefix="nexus-deck-")) if args.dev else grades / digest
    if not args.dev and out.exists():
        shutil.rmtree(out)
    record = build_record(deck, digest, args.allow, args.dev, out)
    target = None if args.dev else write_record(record, grades)
    print_report(record, target)
    return {"pass": 0, "fail": 1}.get(record["result"], 2)


if __name__ == "__main__":
    raise SystemExit(main())
