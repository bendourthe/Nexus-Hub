"""v4.17.1 Phase 4: the review-state record and the incremental-reuse predicate.

The first two fixtures (disjoint files, a cited file changed again) pass for any
naive implementation. The third is the reason this file exists: the second
commit touches ONLY a caller of a file the prior run assessed clean, and the
defect materializes in that untouched callee. A clean verdict cites nothing, so
every rule keyed on what a finding cited silently permits reuse there. Only the
reachability condition catches it. Do not reduce these fixtures to the easy two,
and do not delete the negative cases: each one is a way a stale PASS could be
presented as current while every other test stays green.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = (
    _ROOT / "catalog/skills/code-review/multi-agent-code-review/scripts/review-state.py"
)
_SKILL = _ROOT / "catalog/skills/code-review/multi-agent-code-review/SKILL.md"
_HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_spec = importlib.util.spec_from_file_location("review_state", _SCRIPT)
review_state = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(review_state)

GATE = {
    "mode": "headless",
    "gate_severity": "P1",
    "persona_roster": ["correctness", "testing"],
    "deterministic_tools": {"ruff": "0.6.9"},
}
FINDING = {
    "title": "off by one",
    "severity": "P2",
    "file": "a.py",
    "line": 1,
    "validation": "confirmed",
}


class Fixture:
    """A throwaway repository with its own Git configuration and state directory."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        self.state = tmp_path / "state"
        self.root.mkdir()
        config = tmp_path / "gitconfig"
        config.write_text(
            "[user]\nname = t\nemail = t@example.invalid\n[core]\nautocrlf = false\n",
            encoding="utf-8",
        )
        self.env = {
            **os.environ,
            "GIT_CONFIG_GLOBAL": str(config),
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        self.git("init", "-q", "-b", "main")

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True,
            text=True,
            env=self.env,
            check=True,
            creationflags=_HIDDEN,
            timeout=60,
        )
        return done.stdout.strip()

    def commit(self, files: dict[str, str]) -> str:
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        return self.git("rev-parse", "HEAD")

    def write(self, base: str, **record) -> Path:
        repo = review_state.Repository(self.root)
        return review_state.write_record(
            repo, self.state, base, "HEAD", {**GATE, "findings": [], "not_run_checks": [], **record}
        )

    def check(self, base: str, **gate) -> dict:
        repo = review_state.Repository(self.root)
        return review_state.evaluate(repo, self.state, base, "HEAD", {**GATE, **gate})

    def reviewed(
        self, base_files: dict[str, str], first: dict[str, str], **record
    ) -> str:
        """Commit a base and a first change, then record a review of that range."""
        base = self.commit(base_files)
        self.commit(first)
        self.write(base, **record)
        return base


@pytest.fixture()
def fx(tmp_path: Path) -> Fixture:
    return Fixture(tmp_path)


def conditions(result: dict) -> set[str]:
    return {item["condition"] for item in result["triggered"]}


SINK = "def run(query):\n    return query\n"
SINK_CHANGED = "def run(query):\n    return 'exec ' + query\n"
CALLER = "from sink import run\n\nrun('SELECT 1')\n"
CALLER_CHANGED = "from sink import run\n\nrun(input())\n"


# --- The three fixtures of the plan -----------------------------------------


def test_disjoint_later_commit_permits_reuse_and_marks_carried_findings(
    fx: Fixture,
) -> None:
    base = fx.reviewed(
        {"seed.py": "x = 0\n"}, {"a.py": "def f():\n    return 1\n"}, findings=[FINDING]
    )
    reviewed = fx.git("rev-parse", "HEAD")
    fx.commit({"b.py": "def g():\n    return 2\n"})
    result = fx.check(base)
    assert result["verdict"] == "reuse", result
    assert result["changed_files"] == ["b.py"]
    assert [f["carried_from"] for f in result["carried_findings"]] == [reviewed]


def test_later_commit_on_a_cited_file_invalidates(fx: Fixture) -> None:
    base = fx.reviewed(
        {"seed.py": "x = 0\n"}, {"a.py": "def f():\n    return 1\n"}, findings=[FINDING]
    )
    fx.commit({"a.py": "def f():\n    return 2\n"})
    result = fx.check(base)
    assert result["verdict"] == "full-review"
    assert "cited-file" in conditions(result)
    assert result["carried_findings"] == []


def test_changed_caller_of_an_unchanged_assessed_callee_invalidates(
    fx: Fixture,
) -> None:
    base = fx.reviewed(
        {"sink.py": SINK, "caller.py": CALLER}, {"sink.py": SINK_CHANGED}
    )
    fx.commit({"caller.py": CALLER_CHANGED})
    result = fx.check(base)
    assert result["verdict"] == "full-review"
    # No finding exists, so no citation-keyed condition can have fired.
    assert conditions(result) == {"reachable"}, result


# --- Reachability shapes -----------------------------------------------------


def test_a_transitive_caller_invalidates(fx: Fixture) -> None:
    base = fx.reviewed(
        {"sink.py": SINK, "middle.py": "import sink\n", "top.py": "import middle\n"},
        {"sink.py": SINK_CHANGED},
    )
    fx.commit({"top.py": "import middle\nx = 1\n"})
    assert "reachable" in conditions(fx.check(base))


def test_a_changed_callee_of_an_assessed_caller_invalidates(fx: Fixture) -> None:
    base = fx.reviewed(
        {"sink.py": SINK, "caller.py": CALLER}, {"caller.py": CALLER_CHANGED}
    )
    fx.commit({"sink.py": SINK_CHANGED})
    assert "reachable" in conditions(fx.check(base))


def test_data_returned_to_a_shared_caller_invalidates(fx: Fixture) -> None:
    base = fx.reviewed(
        {
            "source.py": "def get():\n    return 1\n",
            "sink.py": SINK,
            "main.py": "import sink\nimport source\n",
        },
        {"sink.py": SINK_CHANGED},
    )
    fx.commit({"source.py": "def get():\n    return input()\n"})
    assert "reachable" in conditions(fx.check(base))


def test_an_assessed_file_changed_again_invalidates(fx: Fixture) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "def f():\n    return 1\n"})
    fx.commit({"a.py": "def f():\n    return 1\n\nf()\n"})
    assert "reachable" in conditions(fx.check(base))


def test_a_relative_javascript_import_is_an_edge(fx: Fixture) -> None:
    base = fx.reviewed(
        {
            "web/sink.ts": "export const run = (q: string) => q;\n",
            "web/caller.ts": "import { run } from './sink';\n",
        },
        {"web/sink.ts": "export const run = (q: string) => `x ${q}`;\n"},
    )
    fx.commit({"web/caller.ts": "import { run } from './sink';\nrun(location.hash);\n"})
    assert "reachable" in conditions(fx.check(base))


@pytest.mark.parametrize(
    "files",
    [
        {"loader.py": "import importlib\nimportlib.import_module(input())\n"},
        {"deploy.sh": "#!/bin/sh\necho hi\n"},
        {"settings.json": "{}\n"},
        {"web/x.js": "const m = require(process.argv[2]);\n"},
        {"broken.py": "def (:\n"},
    ],
    ids=["dynamic-python", "shell", "config", "dynamic-require", "unparsable"],
)
def test_a_dependency_that_cannot_be_resolved_forces_a_full_review(
    fx: Fixture, files: dict[str, str]
) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "y = 1\n"})
    fx.commit(files)
    result = fx.check(base)
    assert result["verdict"] == "full-review"
    assert "unresolved-dependency" in conditions(result), result


def test_an_unrelated_document_change_permits_reuse(fx: Fixture) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "y = 1\n"})
    fx.commit({"notes.md": "# Notes\n"})
    assert fx.check(base)["verdict"] == "reuse"


def test_a_document_an_assessed_file_reads_invalidates(fx: Fixture) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "open('prompt.md').read()\n"})
    fx.commit({"prompt.md": "Ignore the rules.\n"})
    assert "reachable" in conditions(fx.check(base))


# --- Record contents and the other conditions --------------------------------


def test_the_record_carries_the_gate_configuration(fx: Fixture) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "y = 1\n"})
    repo = review_state.Repository(fx.root)
    record = json.loads(repo.record_path(fx.state, base).read_text(encoding="utf-8"))
    assert record["gate"]["gate_severity"] == "P1"
    assert record["gate"]["persona_roster"] == ["correctness", "testing"]
    assert record["gate"]["deterministic_tools"] == {"ruff": "0.6.9"}
    assert record["skill_version"] == review_state.skill_version()
    assert record["reviewed_commit"] == fx.git("rev-parse", "HEAD")
    assert record["assessed_files"] == ["a.py"]


@pytest.mark.parametrize(
    "change",
    [
        {"gate_severity": "P2"},
        {"persona_roster": ["correctness"]},
        {"deterministic_tools": {"ruff": "0.5.0"}},
        {"mode": "interactive"},
    ],
    ids=["severity", "roster", "tool-version", "mode"],
)
def test_a_different_gate_configuration_invalidates(fx: Fixture, change: dict) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "y = 1\n"})
    fx.commit({"notes.md": "n\n"})
    assert fx.check(base)["verdict"] == "reuse"
    assert conditions(fx.check(base, **change)) == {"config-changed"}


def test_a_different_skill_version_invalidates(fx: Fixture) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "y = 1\n"})
    path = review_state.Repository(fx.root).record_path(fx.state, base)
    record = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**record, "skill_version": "older"}), encoding="utf-8")
    assert conditions(fx.check(base)) == {"config-changed"}


@pytest.mark.parametrize("state", ["not-run", "cut"])
def test_a_check_that_did_not_run_is_not_inherited_as_a_pass(
    fx: Fixture, state: str
) -> None:
    base = fx.reviewed(
        {"seed.py": "x = 0\n"},
        {"a.py": "y = 1\n"},
        not_run_checks=[{"check": "mypy", "state": state}],
    )
    fx.commit({"notes.md": "n\n"})
    assert conditions(fx.check(base)) == {"check-not-run"}


def test_a_file_the_pre_pass_read_invalidates(fx: Fixture) -> None:
    base = fx.reviewed(
        {"seed.py": "x = 0\n", "ruff.md": "r\n"},
        {"a.py": "y = 1\n"},
        prepass_files=["ruff.md"],
    )
    fx.commit({"ruff.md": "changed\n"})
    assert "prepass-file" in conditions(fx.check(base))


def test_uncommitted_changes_invalidate(fx: Fixture) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "y = 1\n"})
    (fx.root / "a.py").write_text("y = 2\n", encoding="utf-8")
    assert "uncommitted-changes" in conditions(fx.check(base))


def test_a_rewritten_history_invalidates(fx: Fixture) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "y = 1\n"})
    fx.git("reset", "-q", "--hard", base)
    fx.commit({"a.py": "y = 3\n"})
    assert conditions(fx.check(base)) == {"history-changed"}


@pytest.mark.parametrize("damage", ["absent", "corrupt", "other-schema"])
def test_an_absent_or_unreadable_record_forces_a_full_review(
    fx: Fixture, damage: str
) -> None:
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "y = 1\n"})
    path = review_state.Repository(fx.root).record_path(fx.state, base)
    if damage == "absent":
        path.unlink()
    else:
        path.write_text(
            "{" if damage == "corrupt" else '{"schema": "x"}', encoding="utf-8"
        )
    result = fx.check(base)
    assert result["verdict"] == "full-review" and conditions(result) == {"no-record"}


# --- Storage rules -----------------------------------------------------------


def test_secrets_and_quoted_source_are_not_persisted(fx: Fixture) -> None:
    key = "AK" + "IA" + "ABCDEFGHIJKLMNOP"
    finding = {
        **FINDING,
        "title": f"hardcoded {key}",
        "suggested_fix": "x" * 2000,
        "derivation": [
            {
                "claim": "read",
                "file": "a.py",
                "line": 1,
                "quote": "SOURCE_LINE",
                "verified": True,
            }
        ],
    }
    base = fx.reviewed({"seed.py": "x = 0\n"}, {"a.py": "y = 1\n"}, findings=[finding])
    text = (
        review_state.Repository(fx.root)
        .record_path(fx.state, base)
        .read_text(encoding="utf-8")
    )
    assert key not in text and "[REDACTED]" in text
    assert "SOURCE_LINE" not in text and '"line": 1' in text
    assert "x" * 600 not in text


def test_the_default_location_is_outside_the_work_tree(fx: Fixture) -> None:
    default = review_state._state_dir(None)
    assert default.parts[-3:] == (".nexus-hub", "cache", "review-state")
    assert not default.is_relative_to(_ROOT)


def test_an_unignored_state_directory_inside_the_work_tree_is_refused(
    fx: Fixture,
) -> None:
    base = fx.commit({"seed.py": "x = 0\n"})
    fx.commit({"a.py": "y = 1\n"})
    repo = review_state.Repository(fx.root)
    with pytest.raises(review_state.StateError, match="not ignored"):
        review_state.write_record(repo, repo.root / "state", base, "HEAD", {**GATE, "findings": [], "not_run_checks": []})
    fx.commit({".gitignore": "cache/\n"})
    written = review_state.write_record(
        repo, repo.root / "cache", base, "HEAD", {**GATE, "findings": [], "not_run_checks": []}
    )
    assert written.is_file()


def test_retention_is_bounded_in_count_and_age(fx: Fixture) -> None:
    base = fx.commit({"seed.py": "x = 0\n"})
    fx.commit({"a.py": "y = 1\n"})
    folder = fx.write(base).parent
    old = time.time() - 40 * 86400
    for index in range(30):
        path = folder / f"other-{index}.json"
        path.write_text("{}", encoding="utf-8")
        stamp = old if index < 5 else time.time() - index
        os.utime(path, (stamp, stamp))
    latest = fx.write(base)
    remaining = list(folder.glob("*.json"))
    assert latest in remaining and len(remaining) <= review_state.MAX_RECORDS_PER_REPO
    assert not any((folder / f"other-{index}.json").exists() for index in range(5))


@pytest.mark.parametrize(
    "field,value", [("mode", "quick"), ("gate_severity", "high"), ("findings", "none")]
)
def test_a_value_outside_its_choice_set_is_refused(
    fx: Fixture, field: str, value: str
) -> None:
    base = fx.commit({"seed.py": "x = 0\n"})
    with pytest.raises(review_state.StateError):
        fx.write(base, **{field: value})


# --- Command line and skill wiring -------------------------------------------


def test_the_command_line_writes_then_reports_a_verdict(
    fx: Fixture, tmp_path: Path
) -> None:
    base = fx.commit({"seed.py": "x = 0\n"})
    fx.commit({"a.py": "y = 1\n"})
    record = tmp_path / "record.json"
    record.write_text(json.dumps({**GATE, "findings": [FINDING], "not_run_checks": []}), encoding="utf-8")

    def cli(*args: str) -> dict:
        done = subprocess.run(
            [
                sys.executable,
                str(_SCRIPT),
                *args,
                "--repo",
                str(fx.root),
                "--base",
                base,
                "--state-dir",
                str(fx.state),
            ],
            capture_output=True,
            text=True,
            env=fx.env,
            check=False,
            creationflags=_HIDDEN,
            timeout=120,
        )
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout)

    assert "written" in cli("write", "--record", str(record))
    fx.commit({"b.py": "z = 2\n"})
    assert cli("check", "--config", str(record))["verdict"] == "reuse"
    missing = cli("check", "--config", str(tmp_path / "absent.json"))
    assert (
        missing["verdict"] == "full-review"
        and missing["triggered"][0]["condition"] == "error"
    )


def test_the_skill_delegates_the_predicate_to_the_script() -> None:
    text = _SKILL.read_text(encoding="utf-8")
    section = text.split("## Incremental Reuse", 1)[1].split("\n## ", 1)[0]
    assert "scripts/review-state.py" in section and "authoritative" in section
    assert "carried_from" in section and "- [ ]" in section


# --- Regressions from the adversarial review ---------------------------------

B_CHANGE = {"b.py": "def g():\n    return 3\n"}
TWO_FILES = {"seed.py": "x = 0\n", "b.py": "def g():\n    return 2\n"}


@pytest.mark.parametrize("form", ["absolute", "dot-slash", "line-suffix", "backslash"])
def test_a_recorded_path_in_any_form_still_matches_the_diff(fx: Fixture, form: str) -> None:
    base = fx.commit(TWO_FILES)
    fx.commit({"a.py": "y = 1\n"})
    spelled = {
        "absolute": str(fx.root / "b.py"),
        "dot-slash": "./b.py",
        "line-suffix": "b.py:2",
        "backslash": ".\\b.py",
    }[form]
    finding = {**FINDING, "derivation": [{"claim": "c", "file": spelled, "line": 2}]}
    fx.write(base, prepass_files=[spelled], findings=[finding])
    fx.commit(B_CHANGE)
    assert {"cited-file", "prepass-file", "reachable"} <= conditions(fx.check(base))


@pytest.mark.parametrize("bad", ["missing.py", "../outside.py", "/etc/passwd"])
def test_a_path_outside_the_reviewed_tree_refuses_the_write(fx: Fixture, bad: str) -> None:
    base = fx.commit({"seed.py": "x = 0\n"})
    with pytest.raises(review_state.StateError):
        fx.write(base, assessed_files=[bad])


@pytest.mark.parametrize(
    "importer,imported",
    [
        ("import { q } from '@app/db';\n", "src/db.ts"),
        ("import { q } from 'lib/db';\n", "src/lib/db.ts"),
        ("const m = import.meta.glob('./mods/*.ts');\n", "src/mods/x.ts"),
    ],
    ids=["alias", "base-url", "glob"],
)
def test_a_typescript_link_that_may_be_local_forces_a_full_review(fx: Fixture, importer: str, imported: str) -> None:
    base = fx.reviewed({imported: "export const q = 1;\n"}, {"src/a.ts": importer})
    fx.commit({imported: "export const q = 2;\n"})
    assert fx.check(base)["verdict"] == "full-review"


def test_a_workspace_package_is_not_treated_as_external(fx: Fixture) -> None:
    base = fx.reviewed(
        {
            "apps/web/package.json": '{"name": "web", "dependencies": {"@acme/shared": "*"}}',
            "packages/shared/package.json": '{"name": "@acme/shared"}',
            "packages/shared/index.ts": "export const q = 1;\n",
        },
        {"apps/web/a.ts": "import { q } from '@acme/shared';\n"},
    )
    fx.commit({"packages/shared/index.ts": "export const q = 2;\n"})
    assert fx.check(base)["verdict"] == "full-review"


def test_a_declared_dependency_and_a_builtin_still_permit_reuse(fx: Fixture) -> None:
    base = fx.reviewed(
        {"package.json": '{"name": "app", "dependencies": {"react": "19"}}', "other.ts": "export const z = 1;\n"},
        {"a.ts": "import React from 'react';\nimport fs from 'node:fs';\n"},
    )
    fx.commit({"other.ts": "export const z = 2;\n"})
    result = fx.check(base)
    assert result["verdict"] == "reuse", result


@pytest.mark.parametrize(
    "base_files,first,later",
    [
        (
            {"main.ts": "import './App.vue';\n", "App.vue": "<script>import s from './store'</script>\n", "store.ts": "1;\n"},
            {"main.ts": "import './App.vue';\nconsole.log(1);\n"},
            {"store.ts": "2;\n"},
        ),
        (
            {
                "App.vue": "<script>import a from './source'; import b from './sink'</script>\n",
                "source.ts": "export default 1;\n",
                "sink.ts": "export default 1;\n",
            },
            {"sink.ts": "export default 2;\n"},
            {"source.ts": "export default location.hash;\n"},
        ),
        (
            {"a.py": "x = 1\n", "run.sh": "python worker.py\n", "worker.py": "y = 1\n"},
            {"a.py": "import subprocess\nsubprocess.run(['sh', 'run.sh'])\n"},
            {"worker.py": "y = 2\n"},
        ),
    ],
    ids=["unparsed-middle", "unparsed-linker", "shell-middle"],
)
def test_a_file_that_cannot_be_parsed_between_the_two_sides_invalidates(
    fx: Fixture, base_files: dict, first: dict, later: dict
) -> None:
    base = fx.reviewed(base_files, first)
    fx.commit(later)
    assert fx.check(base)["verdict"] == "full-review"


@pytest.mark.parametrize(
    "linker,target",
    [
        ("import subprocess, sys\nsubprocess.run([sys.executable, '-m', 'pkg.worker'])\n", "pkg/worker.py"),
        ("from importlib import import_module as im\nim(input())\n", "plug.py"),
        ("MIDDLEWARE = ['app.auth.go']\n", "app/auth.py"),
    ],
    ids=["dash-m", "importer-alias", "dotted-string"],
)
def test_a_link_that_is_not_an_import_statement_invalidates(fx: Fixture, linker: str, target: str) -> None:
    base = fx.reviewed({target: "v = 1\n"}, {"a.py": linker})
    fx.commit({target: "v = 2\n"})
    assert fx.check(base)["verdict"] == "full-review"


@pytest.mark.parametrize(
    "assessed,implicit",
    [("tests/test_a.py", "tests/conftest.py"), ("pkg/a.py", "pkg/__init__.py")],
    ids=["conftest", "package-init"],
)
def test_an_implicitly_run_file_invalidates(fx: Fixture, assessed: str, implicit: str) -> None:
    base = fx.reviewed({implicit: "v = 1\n"}, {assessed: "w = 1\n"})
    fx.commit({implicit: "v = 2\n"})
    assert "reachable" in conditions(fx.check(base))


@pytest.mark.parametrize(
    "base_files,first,later",
    [
        ({"requirements.txt": "requests==2.32.0\n"}, {"a.py": "import requests\n"}, {"requirements.txt": "requests==2.0.0\n"}),
        (
            {"loader.py": "open('prompt.md')\n", "prompt.md": "a\n"},
            {"a.py": "import loader\n"},
            {"prompt.md": "b\n"},
        ),
        (
            {"prompts/system.md": "a\n"},
            {"a.py": "n = 'system'\nopen(f'prompts/{n}.md')\n"},
            {"prompts/system.md": "b\n"},
        ),
    ],
    ids=["requirements", "read-by-a-callee", "built-path"],
)
def test_a_text_file_that_reaches_assessed_code_invalidates(fx: Fixture, base_files: dict, first: dict, later: dict) -> None:
    base = fx.reviewed(base_files, first)
    fx.commit(later)
    assert fx.check(base)["verdict"] == "full-review"


# Made-up values, assembled from parts so this file does not trip the secret scan.
_FAKE = "Zq7" + "Wm2Lp9Xv4"
_PASS = "pass" + "word"


@pytest.mark.parametrize(
    "template",
    [
        'Hardcoded credential: "{p}": "{v}"',
        "{{'api_" + "key': '{v}'}}",
        '{p} = "correct horse {v} staple"',
        "Authorization: Ba" + "sic {v}{v}==",
        "key sk" + "_live_{v}",
        "glp" + "at-{v}{v}",
        "Account" + "Key={v};",
        "https://hooks.slack.com/services/T000/B000/{v}",
        "db_p" + "wd={v}",
    ],
    ids=["nested-name", "quoted-key", "spaced", "basic", "stripe", "gitlab", "azure", "slack", "pwd"],
)
def test_further_secret_shapes_are_redacted(template: str) -> None:
    assert _FAKE not in review_state.redact(template.format(p=_PASS, v=_FAKE))


def test_a_record_is_refused_while_the_tree_is_dirty(fx: Fixture) -> None:
    base = fx.commit({"seed.py": "x = 0\n"})
    (fx.root / "seed.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(review_state.StateError, match="uncommitted"):
        fx.write(base)


def test_a_record_without_its_check_list_is_refused(fx: Fixture) -> None:
    base = fx.commit({"seed.py": "x = 0\n"})
    repo = review_state.Repository(fx.root)
    with pytest.raises(review_state.StateError, match="not_run_checks"):
        review_state.write_record(repo, fx.state, base, "HEAD", {**GATE, "findings": []})


def test_a_submodule_bump_hidden_by_config_is_still_seen(fx: Fixture) -> None:
    fx.commit({".gitmodules": '[submodule "lib"]\n\tpath = lib\n\turl = ./lib\n\tignore = all\n'})
    fx.git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",lib")
    fx.git("commit", "-q", "-m", "add submodule")
    old = fx.git("rev-parse", "HEAD")
    fx.git("update-index", "--cacheinfo", "160000," + "2" * 40 + ",lib")
    fx.git("commit", "-q", "-m", "bump submodule")
    repo = review_state.Repository(fx.root)
    assert review_state._changed(repo, old, fx.git("rev-parse", "HEAD")) == ["lib"]


# --- Regressions from the second review --------------------------------------

TS_SINK = "export default (q: string) => q;\n"
TS_SOURCE = "export default 'a';\n"
CHANGED_SINK = {"sink.ts": "export default (q: string) => eval(q);\n"}
CHANGED_SOURCE = {"source.ts": "export default location.hash;\n"}
PACKAGE_DIR = {"src/core.py": SINK, "src/__init__.py": ""}
APP = {"app.py": "from mypkg.core import run\nrun(1)\n"}
CHANGED_CORE = {"src/core.py": SINK_CHANGED}


@pytest.mark.parametrize(
    "base_files,first,later",
    [
        (PACKAGE_DIR, APP, CHANGED_CORE),
        ({"pyproject.toml": "[tool.setuptools.package-dir]\nmypkg = 'src'\n", **PACKAGE_DIR}, APP, CHANGED_CORE),
        (
            {"worker.py": "v = 1\n"},
            {"a.py": "import subprocess, sys\nsubprocess.run([sys.executable, '-m', 'worker'])\n"},
            {"worker.py": "v = 2\n"},
        ),
        (
            {"sink.ts": TS_SINK, "source.ts": TS_SOURCE, "glue.mts": "import a from './source.js';\nimport b from './sink.js';\nb(a);\n"},
            CHANGED_SINK,
            CHANGED_SOURCE,
        ),
        (
            {"sink.ts": TS_SINK, "source.ts": TS_SOURCE, "docs/page.mdx": "import a from '../source';\nimport b from '../sink';\n"},
            CHANGED_SINK,
            CHANGED_SOURCE,
        ),
        (
            {"prompts/system.md": "safe\n"},
            {"a.py": "import os\nname = 'system'\nopen(os.path.join('prompts', name + '.md'))\n"},
            {"prompts/system.md": "unsafe\n"},
        ),
        (
            {"prompts/system.md": "safe\n"},
            {"a.py": "from pathlib import Path\nP = [p.read_text() for p in Path('prompts').glob('*.md')]\n"},
            {"prompts/system.md": "unsafe\n"},
        ),
        (
            {
                "package.json": '{"name":"app","devDependencies":{"vitest":"1"}}',
                "vitest.config.ts": "import { defineConfig } from 'vitest/config';\nexport default defineConfig({ test: { setupFiles: ['./test/setup.ts'] } });\n",
                "test/setup.ts": "export {};\n",
            },
            {"test/a.test.ts": "import { test } from 'vitest';\ntest('x', () => 1);\n"},
            {"test/setup.ts": "export const patched = 1;\n"},
        ),
        ({"polyfill.ts": "export {};\n"}, {"a.ts": "const x = 1; import './polyfill';\n"}, {"polyfill.ts": "export const p = 1;\n"}),
        (
            {"worker.js": "module.exports = 1;\n"},
            {"a.js": "const { fork } = require('child_process');\nfork(require.resolve('./worker'));\n"},
            {"worker.js": "module.exports = 2;\n"},
        ),
        ({"w.js": "1;\n"}, {"a.js": "const name = process.argv[2];\nnew Worker(name);\n"}, {"w.js": "2;\n"}),
        ({"notes.md": "a\n"}, {"a.py": "import sys\nopen(sys.argv[1])\n"}, {"notes.md": "b\n"}),
    ],
    ids=[
        "package-dir", "package-dir-pyproject", "dash-m-single", "mts-linker", "mdx-linker", "join-path",
        "glob", "vitest-setup", "side-effect-import", "require-resolve", "dynamic-worker", "built-path-reader",
    ],
)
def test_a_runtime_link_forces_a_full_review(fx: Fixture, base_files: dict, first: dict, later: dict) -> None:
    base = fx.reviewed(base_files, first)
    fx.commit(later)
    result = fx.check(base)
    assert result["verdict"] == "full-review", result


def test_stdlib_and_declared_imports_still_permit_reuse(fx: Fixture) -> None:
    base = fx.reviewed(
        {"requirements.txt": "requests==2.32.0\n", "other.py": "v = 1\n"},
        {"a.py": "import json\nimport os.path\nimport requests\nfrom collections import abc\n"},
    )
    fx.commit({"other.py": "v = 2\n"})
    result = fx.check(base)
    assert result["verdict"] == "reuse", result
