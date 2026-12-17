"""Self-checks for the frozen workflow-analysis fixture (in-process, no children)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "workflow-analysis"


def _load():
    spec = importlib.util.spec_from_file_location("wf_selfcheck", FIXTURE / "selfcheck.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_frozen_hashes_match() -> None:
    module = _load()
    frozen = json.loads((FIXTURE / "hashes.json").read_text(encoding="utf-8"))
    assert module.compute_hashes() == frozen


def test_seeded_defect_and_healthy_control_behave_as_declared() -> None:
    module = _load()
    assert module.check_behavior() == []


def test_oracle_stays_outside_investigator_source() -> None:
    assert not list((FIXTURE / "source").rglob("oracle*"))
    oracle = json.loads((FIXTURE / "oracle.json").read_text(encoding="utf-8"))
    labels = {case["label"] for case in oracle["cases"]}
    assert labels == {"supported_defect", "healthy_control", "uncertain_untrusted_input"}
    for case in oracle["cases"]:
        assert set(case["paths"]) == set(oracle["path_categories"])
    text = "\n".join(p.read_text(encoding="utf-8") for p in (FIXTURE / "source").rglob("*") if p.is_file() and p.suffix in {".py", ".md"})
    assert "supported_defect" not in text and "R2.2" in text
