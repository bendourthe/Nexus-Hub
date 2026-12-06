"""Repo-level pytest fixtures for the `tests/` tree.

Resolves shell interpreters on Windows and isolates Git configuration for each test; the hook-test root carries the same fixtures.

Why this is duplicated rather than shared: `catalog/hooks/tests/` and `tests/` are
deliberately SEPARATE pytest roots. `.github/workflows/ci.yml` runs them as
distinct invocations and documents why (a single invocation makes pytest adopt a
nested `pyproject.toml` as rootdir and breaks module discovery). A module importable
from both would have to live outside both roots and be put on `sys.path` by each
conftest anyway, which is more machinery than the ~20 lines it would save. Keep the
two copies in step.

The problem: on Windows, `shutil.which("bash")` commonly resolves to
`C:\\Windows\\System32\\bash.exe`, the WSL launcher stub. Handed a Windows-style
script path it cannot resolve, that stub exits 127 before running a line, so every
bash-invoking test fails for an environmental reason that looks like a real failure.
`tests/validators/test_session_query_extract.py` and
`tests/installer/test_branch_flag.py` are the affected files here.

The fix: prepend a bash that can actually execute a script, at import time, before
pytest imports any test module. No-op on POSIX hosts and on any Windows host whose
PATH already puts Git Bash ahead of the stub.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

# Any hook that exits 0 on empty stdin works as an interpreter probe.
_PROBE_SCRIPT = REPO_ROOT / "catalog" / "hooks" / "escalation-trigger.sh"

_GIT_BASH_CANDIDATES = (
    r"C:\Program Files\Git\bin\bash.exe",
    r"C:\Program Files (x86)\Git\bin\bash.exe",
    r"C:\Program Files\Git\usr\bin\bash.exe",
)


def _can_run_script(interpreter: str, script: Path) -> bool:
    """True when `interpreter script` executes rather than failing to resolve it."""
    if not script.is_file():
        return False
    try:
        proc = subprocess.run(
            [interpreter, str(script)],
            input="",
            text=True,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def _repair_bash_on_path() -> str | None:
    """Prepend a working bash to PATH when the one already there cannot run a script."""
    on_path = shutil.which("bash")
    if on_path and _can_run_script(on_path, _PROBE_SCRIPT):
        return None

    for candidate in _GIT_BASH_CANDIDATES:
        path = Path(candidate)
        if not path.is_file() or not _can_run_script(candidate, _PROBE_SCRIPT):
            continue
        bin_dir = str(path.parent)
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
        return bin_dir
    return None


import runpy as _process_runpy
from pathlib import Path as _ProcessPath

# CREATE_NO_WINDOW is installed by the shared policy below.
_PROCESS_POLICY = _process_runpy.run_path(str(_ProcessPath(__file__).resolve().parents[1] / "scripts" / "nexus_process.py"))
CHILD_CONSOLES_HIDDEN = _PROCESS_POLICY["install_no_window_default"]()


# Executed at collection time, before any test module is imported.
BASH_PATH_REPAIRED_WITH = _repair_bash_on_path()


@pytest.fixture
def render_gate():
    """Turn a browser-dependent test's runtime skip into a FAILURE when the
    environment promised a browser (v3.16.5 Phase 3).

    The problem this solves: three browser-dependent checks in `tests/skills/`
    skipped silently for four minor versions (v3.15 known-gap MT-1), because a
    skip on a missing browser is correct locally and indistinguishable from a
    pass in aggregate output. A job that deliberately INSTALLED a browser and
    then skipped the checks anyway told nobody.

    Local behavior is unchanged - skip-with-note, never a hard fail on a missing
    browser. A caller that guarantees a browser sets `NEXUS_REQUIRE_RENDER=1`
    (the CI render job does), and then the same condition fails loudly instead.

    Usage: take `render_gate` as a parameter and call it in place of
    `pytest.skip(reason)`.
    """
    def gate(reason: str):
        if os.environ.get("NEXUS_REQUIRE_RENDER") == "1":
            pytest.fail(
                f"NEXUS_REQUIRE_RENDER=1 promised a headless browser, but {reason}"
            )
        pytest.skip(reason)

    return gate


def pytest_configure(config):
    """Register the `slow` marker (v3.16.1 Phase 6.5).

    The install-selection parity suite ends with two end-to-end tests that run a
    real installer into a temp dir; each takes minutes. They are marked `slow` so
    a routine `pytest tests/installer` can deselect them with `-m "not slow"`
    while CI still runs the full set. Registered here rather than in a new root
    pytest.ini, because this repo deliberately runs several separate pytest roots
    and a root config would apply to invocations that never asked for it.
    """
    config.addinivalue_line(
        "markers", "slow: end-to-end test that runs a real installer (minutes, not seconds)"
    )


# --------------------------------------------------------------------------- #
# Real-home write guard (v4.13.11, BG-2-v4131). Keep in step with the copy in
# catalog/hooks/tests/conftest.py.
#
# Twice a full-profile run rewrote files in the real user's ~/.nexus-hub because
# a test ran an installer with the inherited home. This guard snapshots the
# install targets a test must never touch, at session start and finish, and
# fails the session when any changed. It records (size, mtime) rather than a
# content hash on purpose: the observed leaks rewrote files with IDENTICAL bytes,
# which a hash comparison cannot see. Scope is limited to installer-owned paths,
# because live agent hooks legitimately write other parts of ~/.nexus-hub (for
# example state/usage-guard and cache/) while the suite runs. The home is read
# from the environment at import time, before any test redirects it.
# NEXUS_REAL_HOME_GUARD=0 disables it (for a run alongside a deliberate real
# install in another terminal).
# --------------------------------------------------------------------------- #

_GUARDED_NEXUS_PATHS = (
    "VERSION", "MANIFEST.sha256", "install-manifest.json", "permissions-manifest.json",
    "bin", "scripts", "hooks", "git-hooks", "style-guides", "templates",
    "state/backups", "state/locks", "state/legacy-candidates",
)
_GUARDED_HOME_FILES = (
    ".claude/CLAUDE.md", ".codex/AGENTS.md", ".gemini/GEMINI.md",
    ".config/opencode/AGENTS.md", ".qwen/QWEN.md", ".kimi-code/AGENTS.md",
)


def _real_home_targets() -> list[Path]:
    homes = {Path(v) for v in (os.environ.get("USERPROFILE"), os.environ.get("HOME")) if v}
    nexus_homes = {h / ".nexus-hub" for h in homes}
    if os.environ.get("NEXUS_HUB_HOME"):
        nexus_homes.add(Path(os.environ["NEXUS_HUB_HOME"]).expanduser())
    targets = [n / p for n in nexus_homes for p in _GUARDED_NEXUS_PATHS]
    targets += [h / f for h in homes for f in _GUARDED_HOME_FILES]
    return targets


_REAL_HOME_TARGETS = _real_home_targets()


def _snapshot_real_home() -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    for target in _REAL_HOME_TARGETS:
        paths = [target] if target.is_file() else (p for p in target.rglob("*") if p.is_file())
        for path in paths:
            try:
                st = path.stat()
            except OSError:
                continue
            snap[str(path)] = (st.st_size, st.st_mtime_ns)
    return snap


def _real_home_guard_enabled() -> bool:
    return os.environ.get("NEXUS_REAL_HOME_GUARD", "1") != "0"


# User PATH guard (BG-PATH-LEAK). The Windows user PATH (HKCU\Environment\Path) is
# shared by the whole account, so a test that runs a real installer under a
# redirected home must never persist that home's bin directory there. Past runs
# left 81 pytest-of-*/nxw*/nhq-* entries and pushed the combined PATH past the
# 8,191-character cmd.exe limit. The installers skip the PATH write when
# NEXUS_HUB_NO_MODIFY_PATH=1 (set below for the whole session and every child
# process) or when USERPROFILE is not the real profile folder; this guard
# snapshots the registry value and fails the session if it still changed.
# Keep in step with the copy in tests/conftest.py and catalog/hooks/tests/conftest.py.


def _read_user_path() -> str | None:
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            return str(winreg.QueryValueEx(key, "Path")[0])
    except (ImportError, OSError):
        return None


def _check_user_path(session) -> None:
    before = getattr(session.config, "_nexus_user_path", None)
    after = _read_user_path()
    if before is None or after is None or before == after:
        return
    old = {e.lower() for e in before.split(";") if e}
    added = [e for e in after.split(";") if e and e.lower() not in old]
    lines = [
        "USER PATH MODIFIED: a test run changed HKCU\\Environment\\Path "
        f"({len(added)} entry(ies) added; set NEXUS_HUB_NO_MODIFY_PATH=1 for any "
        "installer launch):"
    ]
    lines += [f"  {entry}" for entry in added[:20]]
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    for line in lines:
        if reporter is not None:
            reporter.write_line(line, red=True)
        else:
            print(line)
    session.exitstatus = pytest.ExitCode.TESTS_FAILED



def pytest_sessionstart(session):
    os.environ["NEXUS_HUB_NO_MODIFY_PATH"] = "1"
    session.config._nexus_user_path = _read_user_path()
    if _real_home_guard_enabled():
        session.config._nexus_real_home = _snapshot_real_home()


@pytest.hookimpl(tryfirst=True)
def pytest_sessionfinish(session, exitstatus):
    _check_user_path(session)
    before = getattr(session.config, "_nexus_real_home", None)
    if before is None:
        return
    after = _snapshot_real_home()
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if not changed:
        return
    lines = [f"REAL HOME MODIFIED: {len(changed)} install-target file(s) changed during this run "
             "(a test wrote outside its temporary home; isolate HOME, USERPROFILE, APPDATA, "
             "LOCALAPPDATA and NEXUS_HUB_HOME):"]
    lines += [f"  {path}" for path in changed[:20]]
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    for line in lines:
        if reporter is not None:
            reporter.write_line(line, red=True)
        else:
            print(line)
    session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(autouse=True)
def no_pilot_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    """A real pilot key in the developer's shell never reaches a test process."""
    for key in tuple(os.environ):
        if key.startswith("NEXUS_PILOT_"):
            monkeypatch.delenv(key, raising=False)


@pytest.fixture(autouse=True)
def isolated_git_configuration(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Keep synthetic repositories independent of machine Git configuration."""
    config = tmp_path_factory.mktemp("git-config") / "config"
    config.write_text(
        "[user]\n    name = Test User\n    email = test@example.invalid\n"
        "[init]\n    defaultBranch = main\n",
        encoding="utf-8",
    )
    for key in tuple(os.environ):
        if key == "GIT_CONFIG" or key.startswith("GIT_CONFIG_"):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
