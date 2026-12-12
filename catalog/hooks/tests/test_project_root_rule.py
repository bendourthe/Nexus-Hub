"""Hooks never write `.nexus/` into the home folder or a settings folder (v4.15.28 T013).

A session opened with no project runs in the home folder, and learning-capture and
session-summary used to create `~/.nexus/` there. Both now ask one shared rule
(`_project_root.py`, the same rule as the console-window guard's `not_a_project`). Every hook
case runs both siblings, so the suite is also the .sh/.ps1 parity check.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_HOOKS = Path(__file__).resolve().parent.parent
_HELPER = _HOOKS / "_project_root.py"
_HIDDEN = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _env(home: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("NEXUS_LEARNING_CAPTURE", "NEXUS_SESSION_DIGEST",
                                                            "NEXUS_LEARNING_PATH", "NEXUS_SESSION_DIGEST_PATH")}
    env["HOME"] = env["USERPROFILE"] = str(home)
    env["NEXUS_HOME"] = str(home / ".nexus-hub")
    return env


def _verdict(folder: Path, home: Path) -> int:
    return subprocess.run([sys.executable, "-B", str(_HELPER), str(folder)], env=_env(home), capture_output=True,
                          timeout=60, check=False, **_HIDDEN).returncode


@pytest.fixture()
def home(tmp_path: Path) -> Path:
    h = tmp_path / "home"
    (h / ".nexus-hub").mkdir(parents=True)
    return h


def test_the_helper_names_the_home_and_settings_folders(home: Path, tmp_path: Path) -> None:
    (home / ".claude" / "projects").mkdir(parents=True)
    repo = home / ".config" / "tool"
    (repo / ".git").mkdir(parents=True)
    project = tmp_path / "project"
    project.mkdir()
    assert _verdict(home, home) == 1
    assert _verdict(home / ".claude" / "projects", home) == 1
    assert _verdict(repo, home) == 0, "a git repository is always a project"
    assert _verdict(project, home) == 0
    assert subprocess.run([sys.executable, "-B", str(_HELPER)], capture_output=True, timeout=60,
                          check=False, **_HIDDEN).returncode == 2


def test_the_console_guard_keeps_the_same_rule() -> None:
    helper = _load("project_root_rule", _HELPER)
    guard = _load("console_window_guard_rule", _HOOKS / "console-window-guard.py")
    assert guard.SETTINGS_FOLDERS == helper.SETTINGS_FOLDERS
    home = Path(os.path.expanduser("~")).resolve()
    for folder in (home, home / ".claude", home / ".codex" / "x", home / "Documents", Path(home.anchor)):
        assert guard.not_a_project(folder) == helper.not_a_project(folder), folder


@pytest.fixture(params=["sh", "ps1"])
def hook(request):
    def _run(name: str, cwd: Path, home: Path, payload: dict) -> int:
        if request.param == "sh":
            prefix = [request.getfixturevalue("bash_bin"), str(_HOOKS / f"{name}.sh")]
        else:
            prefix = [request.getfixturevalue("powershell_bin"), "-NoProfile", "-File", str(_HOOKS / f"{name}.ps1")]
        return subprocess.run(prefix, input=json.dumps(payload), text=True, capture_output=True, cwd=str(cwd),
                              env=_env(home), timeout=120, check=False, **_HIDDEN).returncode

    return _run


@pytest.mark.parametrize("name", ["learning-capture", "session-summary"])
def test_a_session_in_the_home_folder_writes_no_nexus_folder(hook, home: Path, name: str) -> None:
    payload = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "hello"}
    assert hook(name, home, home, payload) == 0
    assert not (home / ".nexus").exists()


@pytest.mark.parametrize("name", ["learning-capture", "session-summary"])
def test_a_project_folder_still_gets_its_nexus_folder(hook, home: Path, tmp_path: Path, name: str) -> None:
    project = tmp_path / "project"
    (project / ".git").mkdir(parents=True)
    payload = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "hello"}
    assert hook(name, project, home, payload) == 0
    assert (project / ".nexus").is_dir()
