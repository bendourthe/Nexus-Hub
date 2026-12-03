"""The upgrade-path harness plans correctly and refuses to touch a real home (v4.15.21).

No test here runs an installer. The legs themselves run in CI's upgrade jobs;
these tests prove the planning, the sandbox guard, the assertion logic, the
hang handling and the skip rule that those jobs depend on.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.ci import upgrade_paths as harness  # noqa: E402

CHANGELOG = """# Changelog

## [Unreleased]

## [4.15.21] - 2026-12-04
## [4.15.19] - 2026-12-03
## [4.15.18] - 2026-12-02
## [4.15.17] - 2026-12-02
## [4.15.16] - 2026-12-01
## [4.7.0] - 2026-08-01
## [4.6.0] - 2026-07-01
"""


def _root(tmp_path: Path, version: str) -> Path:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/installer.sh").write_text(f'#!/usr/bin/env bash\nNEXUS_HUB_VERSION="{version}"\n', encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize(
    ("version", "published", "set_name", "expected"),
    [
        # Feature branch before the bump: the published current release is the newest start.
        ("4.15.19", True, "pr", ["4.15.19"]),
        ("4.15.19", True, "full", ["4.15.19", "4.15.18", "4.15.17", "4.7.0"]),
        # Release preparation after the bump: the candidate has no tag yet.
        ("4.15.21", False, "pr", ["4.15.19"]),
        ("4.15.21", False, "full", ["4.15.19", "4.15.18", "4.15.17", "4.7.0"]),
    ],
)
def test_starting_releases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str, published: bool,
                           set_name: str, expected: list[str]) -> None:
    root = _root(tmp_path, version)
    monkeypatch.setattr(harness, "is_published", lambda v, r=root: published)
    assert harness.starting_releases(set_name, root) == expected


def test_v4_7_0_is_not_listed_twice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path
    (root / "scripts").mkdir()
    (root / "scripts/installer.sh").write_text('NEXUS_HUB_VERSION="4.8.0"\n', encoding="utf-8")
    (root / "CHANGELOG.md").write_text("## [4.7.2] - x\n## [4.7.1] - x\n## [4.7.0] - x\n", encoding="utf-8")
    monkeypatch.setattr(harness, "is_published", lambda v, r=root: False)
    assert harness.starting_releases("full", root) == ["4.7.2", "4.7.1", "4.7.0"]


def test_a_slot_outside_the_set_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path, "4.15.21")
    monkeypatch.setattr(harness, "is_published", lambda v, r=root: False)
    assert harness.plan("full", 3, root)["starting_releases"] == ["4.7.0"]
    with pytest.raises(RuntimeError, match="slot 4 is outside"):
        harness.plan("full", 4, root)


def test_plan_names_assertions_and_what_it_does_not_cover(capsys: pytest.CaptureFixture[str]) -> None:
    assert harness.main(["--plan"]) == 0
    planned = json.loads(capsys.readouterr().out)
    assert planned["assertions"] == list(harness.ASSERTIONS)
    assert len(planned["starting_releases"]) == 1
    assert any("extension" in gap for gap in planned["not_covered"])


@pytest.mark.parametrize("key", harness.SANDBOX_KEYS)
def test_the_sandbox_refuses_a_real_home_location(tmp_path: Path, key: str) -> None:
    real = tmp_path / "real-home"
    real.mkdir()
    (tmp_path / "work").mkdir()
    env = harness.sandbox_environment(tmp_path / "work")
    redirected = {"XDG_CONFIG_HOME": real / ".config", "GIT_CONFIG_GLOBAL": real / ".gitconfig"}.get(key, real)
    env[key] = str(redirected)
    with pytest.raises(harness.SandboxError, match=key):
        harness.assert_sandboxed(env, {real.resolve()})


@pytest.mark.parametrize("key", harness.SANDBOX_KEYS)
def test_the_sandbox_refuses_a_missing_redirect(tmp_path: Path, key: str) -> None:
    (tmp_path / "work").mkdir()
    env = harness.sandbox_environment(tmp_path / "work")
    env.pop(key)
    with pytest.raises(harness.SandboxError, match="not redirected"):
        harness.assert_sandboxed(env, {(tmp_path / "real").resolve()})


def test_the_real_sandbox_passes_the_guard_and_disables_path_writes(tmp_path: Path) -> None:
    (tmp_path / "work").mkdir()
    env = harness.sandbox_environment(tmp_path / "work")
    harness.assert_sandboxed(env, harness.real_home_paths())
    assert env["NEXUS_HUB_NO_MODIFY_PATH"] == "1"
    assert env["NEXUS_HUB_FORCE_STANDALONE"] == "1"


def test_the_user_path_guard_leaves_an_unchanged_path_alone() -> None:
    with harness.UserPathGuard() as guard:
        pass
    assert guard.restored is False


def _leg() -> harness.Leg:
    return harness.Leg(start="4.15.18", installer="bash", host="linux")


def test_every_assertion_passes_on_a_clean_upgrade(tmp_path: Path) -> None:
    edited = harness.add_user_edit(tmp_path)
    leg = _leg()
    harness.evaluate(leg, "checksum OK (abc)\ndone", "abc", edited, (True, ""), True)
    assert leg.status == "pass"
    assert set(leg.assertions.values()) == {"pass"}


@pytest.mark.parametrize(
    ("output", "sha_ok", "keep_edit", "verify", "untouched", "failed"),
    [
        ("done", True, True, (True, ""), True, "download-verified"),
        ("checksum OK (abc)\n" + harness.OVERWRITE_QUESTION, True, True, (True, ""), True, "no-overwrite-question"),
        ("checksum OK (abc)\n" + harness.CUSTOMIZATIONS_LIST, True, True, (True, ""), True, "no-overwrite-question"),
        ("checksum OK (abc)", True, False, (True, ""), True, "user-edit-preserved"),
        ("checksum OK (abc)", True, True, (False, "[verify] NEEDS-ACTION x"), True, "verify-clean"),
        ("checksum OK (abc)", True, True, (True, ""), False, "real-home-untouched"),
    ],
)
def test_each_assertion_fails_on_its_own_defect(tmp_path: Path, output: str, sha_ok: bool, keep_edit: bool,
                                               verify: tuple[bool, str], untouched: bool, failed: str) -> None:
    edited = harness.add_user_edit(tmp_path)
    if not keep_edit:
        edited.write_text("<!-- NEXUS_HUB_START -->\n<!-- NEXUS_HUB_END -->\n", encoding="utf-8")
    leg = _leg()
    harness.evaluate(leg, output, "abc", edited, verify, untouched)
    assert leg.status == "fail"
    assert leg.assertions[failed] == "fail"
    assert [name for name, value in leg.assertions.items() if value == "fail"] == [failed]


def test_the_user_edit_lands_outside_the_managed_block(tmp_path: Path) -> None:
    target = tmp_path / ".claude" / "CLAUDE.md"
    target.parent.mkdir()
    target.write_text("<!-- NEXUS_HUB_START -->\nmanaged\n<!-- NEXUS_HUB_END -->\n", encoding="utf-8")
    harness.add_user_edit(tmp_path)
    text = target.read_text(encoding="utf-8")
    assert text.index(harness.USER_LINE) > text.index("<!-- NEXUS_HUB_END -->")


def test_a_hung_installer_is_killed_and_reported(tmp_path: Path) -> None:
    code, out = harness.run_unattended([sys.executable, "-c", "print('started', flush=True); import time; time.sleep(60)"],
                                       {**__import__("os").environ}, tmp_path, timeout=3)
    assert code == 124
    assert "started" in out and "killed after 3s" in out


def test_a_release_without_a_download_asset_is_skipped_with_its_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fake(argv, env, cwd, timeout):
        calls.append(argv)
        return 1, "Error: release v4.6.0 carries no SHA256SUMS at https://example.invalid"

    monkeypatch.setattr(harness, "run_unattended", fake)
    leg = harness.run_leg("4.6.0", "bash", Path("unused.tar.gz"), "abc", timeout=5)
    assert leg.status == "skipped"
    assert "v4.6.0 has no usable download asset" in leg.reason
    assert len(calls) == 1, "no upgrade is attempted after a skipped start"


def test_a_failed_start_that_is_not_a_missing_asset_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(harness, "run_unattended", lambda argv, env, cwd, timeout: (2, "boom"))
    leg = harness.run_leg("4.15.18", "bash", Path("unused.tar.gz"), "abc", timeout=5)
    assert leg.status == "fail" and leg.reason == "starting install exited 2"


def test_the_installer_commands_pin_the_start_and_select_one_platform() -> None:
    bash = harness.installer_command("bash", "4.15.18")
    assert bash[1].endswith("install.sh") and bash[2:] == ["--ref", "v4.15.18", "--platforms", "claude"]
    ps = harness.installer_command("powershell", None)
    assert ps[-3].endswith("install.ps1") and ps[-2:] == ["-Platforms", "claude"]


def test_issues_are_grouped_per_failing_starting_release(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name, legs in (("upgrade-paths-linux.json", [{"start": "4.7.0", "host": "linux", "installer": "bash", "status": "fail", "reason": "verify: x"}]),
                       ("upgrade-paths-windows.json", [{"start": "4.7.0", "host": "windows", "installer": "powershell", "status": "fail", "reason": "upgrade exited 1"},
                                                       {"start": "4.15.18", "host": "windows", "installer": "powershell", "status": "pass"}])):
        (tmp_path / name).write_text(json.dumps({"legs": legs}), encoding="utf-8")
    assert set(harness.failing_starts(tmp_path)) == {"4.7.0"}
    assert harness.main(["--file-issues", str(tmp_path), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert out.count("would file: Upgrade path from v4.7.0 fails") == 1
    assert "linux / bash: verify: x" in out and "windows / powershell: upgrade exited 1" in out
