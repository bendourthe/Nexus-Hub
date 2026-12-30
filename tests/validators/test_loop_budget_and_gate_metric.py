"""v4.17.1 Phase 5: budget feedback, supersede-rather-than-fold, and the prevented-incident metric.

Each rule has exactly one owner. The metric's default tier must give the same
number to anyone counting the same history and must never touch the network.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SKILLS = _ROOT / "catalog" / "skills"
_LOOP = _SKILLS / "workflow" / "loop-engineering" / "SKILL.md"
_SCHEMA = _SKILLS / "workflow" / "loop-engineering" / "references" / "loop-schema.md"
_EVAL = _SKILLS / "workflow" / "skill-eval-loop" / "SKILL.md"
_SCRIPT = (
    _SKILLS / "workflow" / "skill-eval-loop" / "scripts" / "prevented-incidents.py"
)
_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_spec = importlib.util.spec_from_file_location("prevented_incidents", _SCRIPT)
metric = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(metric)


def owners(phrase: str) -> list[Path]:
    return [p for p in _SKILLS.rglob("*.md") if phrase in p.read_text(encoding="utf-8")]


@pytest.mark.parametrize(
    "phrase,owner",
    [
        ("Feed consumption back into each iteration's prompt.", _LOOP),
        ("## Superseding Inputs", _LOOP),
        ("## Prevented-incident metric", _EVAL),
    ],
    ids=["budget-feedback", "supersede", "metric"],
)
def test_each_rule_has_exactly_one_owner(phrase: str, owner: Path) -> None:
    assert owners(phrase) == [owner]


def test_supersede_rule_states_its_reason_and_fallbacks() -> None:
    section = (
        _LOOP.read_text(encoding="utf-8")
        .split("## Superseding Inputs", 1)[1]
        .split("\n## ", 1)[0]
    )
    assert "Folding looks cheaper" in section and "usually slower" in section
    for fallback in ("discard its result", "nothing to cancel", "were skipped"):
        assert fallback in section, fallback


def test_budget_feedback_uses_declared_fields_only() -> None:
    """The feedback adds no definition field, so the schema table stays valid."""
    schema = _SCHEMA.read_text(encoding="utf-8")
    fields = schema.split("## Fields", 1)[1].split("\n## ", 1)[0]
    assert "`per_iteration_budget`" in fields and "`budgets`" in fields
    assert "It adds no field to a definition." in fields


def test_metric_documents_two_tiers_and_an_offline_default() -> None:
    section = (
        _EVAL.read_text(encoding="utf-8")
        .split("## Prevented-incident metric", 1)[1]
        .split("\n## ", 1)[0]
    )
    assert "**Default tier: Git only, offline.**" in section
    assert "**Enriched tier: opt in" in section and "api.github.com" in section
    for condition in ("absent", "not signed in", "read scope", "rate-limited"):
        assert condition in section, condition
    assert "findings volume" in section and "UNMEASURED" in section


def test_default_tier_runs_only_local_git_commands() -> None:
    tree = ast.parse(_SCRIPT.read_text(encoding="utf-8"))
    imported = {
        a.name.split(".")[0]
        for n in ast.walk(tree)
        if isinstance(n, (ast.Import, ast.ImportFrom))
        for a in n.names
    }
    assert not imported & {"urllib", "http", "socket", "requests", "httpx"}
    subcommands = {
        n.args[1].value
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and getattr(n.func, "id", "") == "_git"
        and isinstance(n.args[1], ast.Constant)
    }
    assert subcommands == {"rev-parse", "show", "rev-list", "log"}


class Repo:
    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        self.root.mkdir()
        config = tmp_path / "gitconfig"
        config.write_text(
            "[user]\nname = t\nemail = t@example.invalid\n", encoding="utf-8"
        )
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": str(config),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.git("init", "-q", "-b", "main")

    def git(self, *args: str, date: int | None = None) -> str:
        env = dict(self.env)
        if date is not None:
            env["GIT_COMMITTER_DATE"] = env["GIT_AUTHOR_DATE"] = f"{date} +0000"
        done = subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True,
            text=True,
            env=env,
            check=True,
            creationflags=_HIDDEN,
            timeout=60,
        )
        return done.stdout.strip()

    def commit(self, message: str, date: int = 1_800_000_000) -> str:
        self.git("commit", "-q", "--allow-empty", "-m", message, date=date)
        return self.git("rev-parse", "HEAD")


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    fixture = Repo(tmp_path)
    for key, value in fixture.env.items():
        if key.startswith("GIT_"):
            monkeypatch.setenv(key, value)
    return fixture


def test_a_history_without_any_record_is_unmeasured(repo: Repo) -> None:
    repo.commit("feat: work")
    result = metric.measure(repo.root)
    assert (result["status"], result["count"]) == ("UNMEASURED", 0)
    assert "not evidence" in result["reason"]


def test_merged_records_are_counted_and_the_rest_are_excluded(repo: Repo) -> None:
    repo.commit("base")
    repo.git("switch", "-q", "-c", "work")
    repo.commit("fix: one\n\nGate-Cleared: review F1")
    noted = repo.commit("fix: two")
    repo.git("notes", "--ref=gates", "add", "-m", "Gate-Cleared: ci F2", noted)
    repo.commit("fix: again\n\nGate-Cleared: review F1")
    repo.commit("fix: vague\n\nGate-Cleared: review")
    repo.git("switch", "-q", "main")
    repo.git(
        "merge",
        "-q",
        "--no-ff",
        "-m",
        "merge work\n\nGate-Cleared: review F9",
        "work",
        date=1_800_000_000,
    )
    repo.git("switch", "-q", "-c", "abandoned")
    repo.commit("fix: never merged\n\nGate-Cleared: review F3")
    repo.git("switch", "-q", "main")
    repo.commit("fix: ancient\n\nGate-Cleared: review F4", date=1_700_000_000)
    repo.commit("tip")

    result = metric.measure(repo.root, "main")

    assert result["status"] == "MEASURED"
    assert result["count"] == 2
    assert sorted((e["gate"], e["flag"]) for e in result["events"]) == [
        ("ci", "F2"),
        ("review", "F1"),
    ]
    assert result["excluded"] == {
        "unmerged": 1,
        "merge_commit": 1,
        "outside_window": 1,
        "unattributed": 1,
        "duplicate": 1,
    }


def test_the_same_history_gives_the_same_number_twice(repo: Repo) -> None:
    repo.commit("fix\n\nGate-Cleared: review F1")
    assert metric.measure(repo.root) == metric.measure(repo.root)


def test_a_shallow_clone_is_unmeasured(repo: Repo, tmp_path: Path) -> None:
    repo.commit("one\n\nGate-Cleared: review F1")
    repo.commit("two")
    clone = tmp_path / "shallow"
    subprocess.run(
        ["git", "clone", "-q", "--depth", "1", repo.root.as_uri(), str(clone)],
        capture_output=True,
        env=repo.env,
        check=True,
        creationflags=_HIDDEN,
        timeout=60,
    )
    result = metric.measure(clone)
    assert result["status"] == "UNMEASURED" and "shallow" in result["reason"]


def test_a_missing_branch_reports_unmeasured_rather_than_a_number(
    repo: Repo, capsys: pytest.CaptureFixture
) -> None:
    repo.commit("one")
    assert metric.main(["--repo", str(repo.root), "--branch", "absent"]) == 1
    assert '"UNMEASURED"' in capsys.readouterr().out
