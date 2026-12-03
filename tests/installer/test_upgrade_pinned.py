"""`nexus-hub upgrade` on a release (tag) install, v4.7.0 revised in v4.15.17.

Plain `upgrade` moves a release install to the newest release tag. Only a version
chosen with `--ref` is a deliberate lock: unattended `--yes` refuses to move it,
while `--latest` or an answered prompt moves it. A branch install behaves as
before. Exercised through the CLI with the dry-run seam so no bootstrap runs.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CLI_PY = REPO_ROOT / "scripts" / "nexus_hub_cli.py"
_RUN_KW = {
    "capture_output": True,
    "text": True,
    "encoding": "utf-8",
    "errors": "replace",
}


def _remote(root: Path, version: str) -> str:
    (root / ".claude-plugin").mkdir(parents=True)
    (root / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"version": version}), encoding="utf-8"
    )
    (root / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [{version}] - 2026-09-05\n\n### Added\n\n- Things.\n",
        encoding="utf-8",
    )
    return root.as_uri()


def _run(
    args: list[str], env_extra: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("NEXUS_HUB_")}
    env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(CLI_PY), *args], env=env, input="", check=False, **_RUN_KW
    )  # type: ignore[arg-type]


def _home(tmp_path: Path, installed: str, pinned: str | None) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    (home / "VERSION").write_text(installed + "\n", encoding="utf-8")
    if pinned:
        (home / "PINNED_REF").write_text(pinned + "\n", encoding="utf-8")
    return home


def _env(home: Path, raw: str | None = None) -> dict[str, str]:
    env = {"NEXUS_HUB_HOME": str(home), "NEXUS_HUB_UPGRADE_DRY_RUN": "1"}
    if raw:
        env["NEXUS_HUB_RAW_BASE"] = raw
    return env


def test_release_install_upgrade_moves_to_the_newest_release_tag(tmp_path: Path) -> None:
    # A marker written by the bootstrap or by an earlier `--latest` (one line) is
    # not a deliberate lock: plain `upgrade` moves it, on the verified tag path.
    home = _home(tmp_path, "4.6.0", "v4.6.0")
    raw = _remote(tmp_path / "remote", "4.7.0")
    proc = _run(["upgrade", "--yes"], _env(home, raw))
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "locked to v4.6.0" in proc.stdout
    assert "NEXUS_HUB_REF=v4.7.0" in proc.stdout


def test_explicit_lock_refuses_unattended_upgrade(tmp_path: Path) -> None:
    home = _home(tmp_path, "4.6.0", "v4.6.0\nexplicit")
    raw = _remote(tmp_path / "remote", "4.7.0")
    proc = _run(["upgrade", "--yes"], _env(home, raw))
    assert proc.returncode == 3, (proc.stdout, proc.stderr)
    assert "on purpose" in proc.stderr and "--latest" in proc.stderr
    assert "dry-run" not in proc.stdout.lower(), "nothing may run on a refusal"


def test_explicit_lock_prompt_names_the_lock_and_moves_on_yes(tmp_path: Path) -> None:
    home = _home(tmp_path, "4.6.0", "v4.6.0\nexplicit")
    raw = _remote(tmp_path / "remote", "4.7.0")
    env = {k: v for k, v in os.environ.items() if not k.startswith("NEXUS_HUB_")}
    env.update(_env(home, raw))
    # The CLI asks only on a TTY, so drive the prompt function directly.
    code = (
        "import builtins, sys; sys.path.insert(0, sys.argv[1]);"
        "import nexus_hub_cli as c;"
        "c._confirm_upgrade = lambda y: (print('PROMPT'), True)[1];"
        "sys.exit(c.cmd_upgrade(False))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code, str(CLI_PY.parent)], env=env, check=False, **_RUN_KW
    )  # type: ignore[arg-type]
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    out = proc.stdout
    assert out.index("locked to v4.6.0 on purpose") < out.index("PROMPT")
    assert "NEXUS_HUB_REF=v4.7.0" in out


def test_explicit_lock_moves_with_latest(tmp_path: Path) -> None:
    home = _home(tmp_path, "4.6.0", "v4.6.0\nexplicit")
    raw = _remote(tmp_path / "remote", "4.7.0")
    proc = _run(["upgrade", "--yes", "--latest"], _env(home, raw))
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "NEXUS_HUB_REF=v4.7.0" in proc.stdout


def test_ref_marks_the_lock_as_chosen_on_purpose(tmp_path: Path) -> None:
    home = _home(tmp_path, "4.7.0", "v4.7.0")
    proc = _run(["upgrade", "--yes", "--ref", "v4.6.0"], _env(home))
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "would mark v4.6.0 as chosen on purpose" in proc.stdout


def test_ref_to_a_branch_marks_nothing(tmp_path: Path) -> None:
    home = _home(tmp_path, "4.7.0", "v4.7.0")
    proc = _run(["upgrade", "--yes", "--ref", "develop"], _env(home))
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "chosen on purpose" not in proc.stdout


def test_pinned_install_moves_to_the_newest_release_tag_with_latest(
    tmp_path: Path,
) -> None:
    home = _home(tmp_path, "4.6.0", "v4.6.0")
    raw = _remote(tmp_path / "remote", "4.7.0")
    proc = _run(
        ["upgrade", "--yes", "--latest"],
        {
            "NEXUS_HUB_HOME": str(home),
            "NEXUS_HUB_RAW_BASE": raw,
            "NEXUS_HUB_UPGRADE_DRY_RUN": "1",
        },
    )
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "NEXUS_HUB_REF=v4.7.0" in proc.stdout


def test_ref_moves_to_the_named_tag_which_is_also_rollback(tmp_path: Path) -> None:
    home = _home(tmp_path, "4.7.0", "v4.7.0")
    proc = _run(
        ["upgrade", "--yes", "--ref", "v4.6.0"],
        {"NEXUS_HUB_HOME": str(home), "NEXUS_HUB_UPGRADE_DRY_RUN": "1"},
    )
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "NEXUS_HUB_REF=v4.6.0" in proc.stdout


def test_unlocked_install_moves_to_the_verified_release_tag(tmp_path: Path) -> None:
    # An install with no lock marker used to re-download `main`, which has no
    # published checksum, and never gained a marker, so it stayed unverified.
    home = _home(tmp_path, "4.6.0", None)
    raw = _remote(tmp_path / "remote", "4.7.0")
    proc = _run(["upgrade", "--yes"], _env(home, raw))
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "NEXUS_HUB_REF=v4.7.0" in proc.stdout
    assert "NEXUS_HUB_REF=main" not in proc.stdout
    assert "locked" not in proc.stdout.lower()


def test_ref_to_a_branch_still_installs_the_branch(tmp_path: Path) -> None:
    home = _home(tmp_path, "4.7.0", None)
    proc = _run(["upgrade", "--yes", "--ref", "develop"], _env(home))
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "NEXUS_HUB_REF=develop" in proc.stdout
