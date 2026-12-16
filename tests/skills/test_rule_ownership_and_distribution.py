"""Single-ownership, distribution-boundary and point-estimate invariants for declared artifacts.

One data-driven aggregate test per the AGENTS.md retention policy. Later plans extend the
declared tables instead of adding a sibling file.
"""

from __future__ import annotations

import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_SK = _ROOT / "catalog" / "skills"

REACTIVATE_FIXTURES = (
    _SK / "orchestration" / "context-degradation" / "evals" / "reactivate-before-restart.json"
)


def test_reactivate_before_restart_fixture_set_is_well_formed() -> None:
    data = json.loads(REACTIVATE_FIXTURES.read_text(encoding="utf-8"))
    assert data["grading_criterion"].strip()
    assert len(data["fixtures"]) >= 3
    for fx in data["fixtures"]:
        assert fx["id"].strip() and fx["excerpt"].strip() and fx["violated_constraint"].strip()
