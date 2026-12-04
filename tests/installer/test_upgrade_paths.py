"""The upgrade-path harness plans correctly and refuses to touch a real home (v4.15.21).

No test here runs an installer. The legs themselves run in CI's upgrade jobs;
these tests prove the planning, the sandbox guard, the assertion logic, the
hang handling and the skip rule that those jobs depend on.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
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


def _work(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    work = tmp_path / "work"
    work.mkdir()
    return work, harness.sandbox_environment(work)


@pytest.mark.parametrize("key", harness.SANDBOX_KEYS)
def test_the_sandbox_refuses_a_real_home_location(tmp_path: Path, key: str) -> None:
    real = tmp_path / "real-home"
    real.mkdir()
    work, env = _work(tmp_path)
    env[key] = str(real)
    with pytest.raises(harness.SandboxError, match=f"{key}=.*resolves to the real home"):
        harness.assert_sandboxed(env, {real.resolve()}, work)


@pytest.mark.parametrize("key", harness.SANDBOX_KEYS)
def test_review_p2b_every_redirect_must_stay_inside_the_work_folder(tmp_path: Path, key: str) -> None:
    """P2-b: not just equality with the real home; any location outside work is refused."""
    work, env = _work(tmp_path)
    outside = tmp_path / "elsewhere" / key.lower()
    env[key] = str(outside)
    with pytest.raises(harness.SandboxError, match=f"{key}=.*outside the sandbox"):
        harness.assert_sandboxed(env, {(tmp_path / "real").resolve()}, work)


@pytest.mark.parametrize("key", harness.SANDBOX_KEYS)
def test_the_sandbox_refuses_a_missing_redirect(tmp_path: Path, key: str) -> None:
    work, env = _work(tmp_path)
    env.pop(key)
    with pytest.raises(harness.SandboxError, match="not redirected"):
        harness.assert_sandboxed(env, {(tmp_path / "real").resolve()}, work)


def test_review_p2b_extra_tool_homes_are_redirected_into_the_sandbox(tmp_path: Path) -> None:
    work, env = _work(tmp_path)
    for key in ("ZDOTDIR", "CODEX_HOME", "COPILOT_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
        assert Path(env[key]).resolve().is_relative_to(work.resolve()), key
    harness.assert_sandboxed(env, harness.real_home_paths(), work)


def test_review_p2b_shell_profiles_and_extension_folders_are_sentinels(tmp_path: Path) -> None:
    for rel in (".bashrc", ".zshrc", ".profile", ".vscode/extensions", ".cursor/extensions"):
        assert rel in harness.SENTINELS
    home = tmp_path / "home"
    (home / ".vscode" / "extensions" / "a.ext").mkdir(parents=True)
    before = harness.sentinel_hashes({home})
    (home / ".vscode" / "extensions" / "b.ext").mkdir()
    (home / ".zshrc").write_text("export X=1\n", encoding="utf-8")
    after = harness.sentinel_hashes({home})
    changed = {Path(k).name for k in before if before[k] != after[k]}
    assert changed == {"extensions", ".zshrc"}


def test_the_real_sandbox_passes_the_guard_and_disables_path_writes(tmp_path: Path) -> None:
    work, env = _work(tmp_path)
    harness.assert_sandboxed(env, harness.real_home_paths(), work)
    assert env["NEXUS_HUB_NO_MODIFY_PATH"] == "1"
    assert env["NEXUS_HUB_FORCE_STANDALONE"] == "1"


def test_review_p1a_package_managers_resolve_to_inert_stubs(tmp_path: Path) -> None:
    """P1-a: brew, winget, sudo and apt-get must never reach the real machine."""
    _, env = _work(tmp_path)
    for tool in harness.PACKAGE_MANAGERS:
        found = shutil.which(tool, path=env["PATH"])
        assert found and Path(found).parent.name == "editor-boundary", tool
        proc = subprocess.run([found] if os.name != "nt" else ["cmd", "/c", found], capture_output=True,
                              stdin=subprocess.DEVNULL, check=False)
        assert proc.returncode == 1, tool


def test_review_p1a_a_sandbox_without_node_or_npm_is_refused(tmp_path: Path) -> None:
    _, env = _work(tmp_path)
    stubs = Path(shutil.which("brew", path=env["PATH"])).parent
    with pytest.raises(harness.SandboxError, match="requires preinstalled node, npm"):
        harness.require_toolchain(dict(env, PATH=str(stubs)))


def test_review_p1a_a_package_manager_outside_the_stub_folder_is_refused(tmp_path: Path) -> None:
    _, env = _work(tmp_path)
    tools = tmp_path / "real-tools"
    tools.mkdir()
    for name in ("node", "npm", "brew"):
        launcher = tools / (name + ".cmd" if os.name == "nt" else name)
        launcher.write_text("@exit /b 0\n" if os.name == "nt" else "#!/bin/sh\nexit 0\n", encoding="ascii")
        launcher.chmod(0o755)
    with pytest.raises(harness.SandboxError, match="outside the inert stub folder"):
        harness.require_toolchain(dict(env, PATH=str(tools)))


class FakeUserPath:
    """An in-memory stand-in for HKCU\\Environment Path."""

    def __init__(self, value: str | None, kind: int = 2) -> None:
        self.value, self.kind, self.writes = value, kind, 0

    def read(self) -> tuple[str | None, int]:
        return self.value, self.kind

    def write(self, value: str, kind: int) -> None:
        self.value, self.kind, self.writes = value, kind, self.writes + 1


def test_the_user_path_guard_leaves_an_unchanged_path_alone(tmp_path: Path) -> None:
    store = FakeUserPath(r"C:\a;%USERPROFILE%\b")
    with harness.UserPathGuard(store, tmp_path / "snap.json", enabled=True) as guard:
        pass
    assert guard.restored is False and store.writes == 0
    assert not (tmp_path / "snap.json").exists()


def test_review_p2a_the_snapshot_is_on_disk_before_the_installer_runs(tmp_path: Path) -> None:
    snap = tmp_path / "snap.json"
    store = FakeUserPath(r"C:\a")
    with harness.UserPathGuard(store, snap, enabled=True):
        assert json.loads(snap.read_text(encoding="utf-8")) == {"value": r"C:\a"}


def test_review_p2a_restore_removes_only_the_added_entries(tmp_path: Path) -> None:
    store = FakeUserPath(r"C:\a;%USERPROFILE%\b;C:\c")
    with harness.UserPathGuard(store, tmp_path / "snap.json", enabled=True) as guard:
        # The run adds a bin folder; meanwhile the user removes C:\c and adds C:\d.
        store.value = r"C:\a;%USERPROFILE%\b;C:\sandbox\.nexus-hub\bin;C:\d"
    assert guard.removed == [r"C:\sandbox\.nexus-hub\bin", r"C:\d"]
    assert store.value == r"C:\a;%USERPROFILE%\b"
    assert store.kind == 2, "the registry value type is preserved"


def test_review_p2a_a_leftover_snapshot_is_recovered_at_startup(tmp_path: Path) -> None:
    snap = tmp_path / "snap.json"
    snap.write_text(json.dumps({"value": r"C:\a"}), encoding="utf-8")
    store = FakeUserPath(r"C:\a;C:\left\behind")
    assert harness.recover_leftover_snapshot(store, snap) == [r"C:\left\behind"]
    assert store.value == r"C:\a" and not snap.exists()
    assert harness.recover_leftover_snapshot(store, snap) == []


@pytest.mark.parametrize(("before", "after", "added"), [
    (r"C:\a;C:\b", r"C:\a;C:\b", []),
    (r"C:\a", r"c:\A\;C:\new", [r"C:\new"]),
    ("", r"C:\new", [r"C:\new"]),
])
def test_added_entries_are_case_and_slash_insensitive(before: str, after: str, added: list[str]) -> None:
    assert harness.added_entries(before, after) == added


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


class RestoringGuard:
    """A guard that reports the real user PATH was changed during the leg."""

    removed = [r"C:\sandbox\.nexus-hub\bin"]
    restored = True

    def __enter__(self) -> "RestoringGuard":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class QuietGuard(RestoringGuard):
    removed: list[str] = []
    restored = False


@pytest.fixture
def no_real_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    """Leg tests run no installer, need no toolchain and never touch the real registry."""
    monkeypatch.setattr(harness, "require_toolchain", lambda env: None)
    monkeypatch.setattr(harness, "UserPathGuard", QuietGuard)


@pytest.mark.parametrize("message", [
    "Error: release v4.6.0 carries no SHA256SUMS at https://example.invalid",
    "Error: could not resolve release 'v4.6.0' at https://example.invalid: no Nexus-Hub-4.6.0.tar.gz",
])
def test_a_full_set_release_without_a_download_asset_is_skipped(no_real_effects, monkeypatch: pytest.MonkeyPatch, message: str) -> None:
    calls = []

    def fake(argv, env, cwd, timeout):
        calls.append(argv)
        return 1, message

    monkeypatch.setattr(harness, "run_unattended", fake)
    leg = harness.run_leg("4.6.0", "bash", Path("unused.tar.gz"), "abc", timeout=5, skip_allowed=True)
    assert leg.status == "skipped"
    assert "v4.6.0 has no usable download asset" in leg.reason
    assert len(calls) == 1, "no upgrade is attempted after a skipped start"


def test_review_p2c_the_required_pr_leg_never_skips(no_real_effects, monkeypatch: pytest.MonkeyPatch) -> None:
    """P2-c: in the pr set a missing asset (or a network failure that prints the same text) fails."""
    monkeypatch.setattr(harness, "run_unattended", lambda argv, env, cwd, timeout: (1, "could not resolve release 'v4.15.19'"))
    leg = harness.run_leg("4.15.19", "bash", Path("unused.tar.gz"), "abc", timeout=5)
    assert leg.status == "fail"
    assert "required starting release v4.15.19 could not be installed" in leg.reason


@pytest.mark.parametrize("skip_allowed", [True, False])
def test_review_p2c_a_checksum_failure_is_never_a_skip(no_real_effects, monkeypatch: pytest.MonkeyPatch, skip_allowed: bool) -> None:
    monkeypatch.setattr(harness, "run_unattended",
                        lambda argv, env, cwd, timeout: (1, "SHA256SUMS for release v4.7.0 has no entry for Nexus-Hub-4.7.0.tar.gz"))
    leg = harness.run_leg("4.7.0", "bash", Path("unused.tar.gz"), "abc", timeout=5, skip_allowed=skip_allowed)
    assert leg.status == "fail" and leg.reason == "starting install exited 1"


def test_a_failed_start_that_is_not_a_missing_asset_fails(no_real_effects, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(harness, "run_unattended", lambda argv, env, cwd, timeout: (2, "boom"))
    leg = harness.run_leg("4.15.18", "bash", Path("unused.tar.gz"), "abc", timeout=5)
    assert leg.status == "fail" and leg.reason == "starting install exited 2"


@pytest.mark.parametrize("start_output", [(1, "carries no SHA256SUMS"), (2, "boom")])
def test_review_p1b_a_changed_user_path_fails_the_leg_on_every_exit(no_real_effects, monkeypatch: pytest.MonkeyPatch,
                                                                      start_output: tuple[int, str]) -> None:
    """P1-b: a restored real HKCU PATH write is a failure, including on the early-return paths."""
    monkeypatch.setattr(harness, "UserPathGuard", RestoringGuard)
    monkeypatch.setattr(harness, "run_unattended", lambda argv, env, cwd, timeout: start_output)
    leg = harness.run_leg("4.7.0", "bash", Path("unused.tar.gz"), "abc", timeout=5, skip_allowed=True)
    assert leg.status == "fail"
    assert leg.assertions["real-home-untouched"] == "fail"
    assert "real Windows user PATH gained" in leg.reason


def test_review_p1b_a_changed_user_path_fails_an_otherwise_passing_leg(no_real_effects, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(harness, "UserPathGuard", RestoringGuard)

    def body(leg, *args):
        leg.status, leg.assertions = "pass", {name: "pass" for name in harness.ASSERTIONS}

    monkeypatch.setattr(harness, "_run_leg_body", body)
    leg = harness.run_leg("4.15.18", "bash", Path("unused.tar.gz"), "abc", timeout=5)
    assert leg.status == "fail" and leg.assertions["real-home-untouched"] == "fail"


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


def test_review_p2e_a_failed_job_without_a_leg_report_still_files_an_issue(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """P2-e: a job killed at its time limit writes no JSON; its failure must still be filed."""
    assert harness.issues_to_file(tmp_path, "success") == []
    assert harness.main(["--file-issues", str(tmp_path), "--dry-run", "--upgrade-result", "failure"]) == 0
    assert f"would file: {harness.NO_REPORT_TITLE}" in capsys.readouterr().out


def test_review_p2e_a_reported_failing_leg_is_filed_by_release_not_as_a_missing_report(tmp_path: Path) -> None:
    (tmp_path / "upgrade-paths.json").write_text(json.dumps({"legs": [
        {"start": "4.7.0", "host": "linux", "installer": "bash", "status": "fail", "reason": "x"}]}), encoding="utf-8")
    titles = [title for title, _ in harness.issues_to_file(tmp_path, "failure")]
    assert titles == ["Upgrade path from v4.7.0 fails"]


def _workflow(name: str) -> dict:
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load((REPO_ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))


def test_review_p2d_the_pr_upgrade_leg_checks_out_without_persisted_credentials() -> None:
    steps = _workflow("ci.yml")["jobs"]["upgrade-path"]["steps"]
    checkout = next(step for step in steps if str(step.get("uses", "")).startswith("actions/checkout@"))
    assert checkout.get("with", {}).get("persist-credentials") is False


def test_review_p2e_the_issue_job_passes_the_upgrade_result_through_the_environment() -> None:
    job = _workflow("upgrade-paths.yml")["jobs"]["file-issues"]
    step = job["steps"][-1]
    assert step["env"]["UPGRADE_RESULT"] == "${{ needs.upgrade.result }}"
    assert '--upgrade-result "$UPGRADE_RESULT"' in step["run"] and "${{" not in step["run"]


def test_post_install_verify_uses_the_same_platform_as_the_installer(tmp_path, monkeypatch) -> None:
    installed = tmp_path / ".nexus-hub/src/scripts/lib/integrations/runner.py"
    installed.parent.mkdir(parents=True)
    installed.touch()
    seen = []

    def run(argv, *_):
        seen.extend(argv)
        return 0, "[verify] PASS Claude"

    monkeypatch.setattr(harness, "run_unattended", run)
    assert harness.verify_from_home(tmp_path, {}, 1)[0] is True
    assert seen[-2:] == ["--integrations", harness.UPGRADE_PLATFORM]


def test_inline_verify_failure_is_not_hidden_by_a_green_followup(tmp_path) -> None:
    edited = tmp_path / "user.md"
    edited.write_text(harness.USER_LINE, encoding="utf-8")
    leg = harness.Leg("4.15.19", "powershell", "windows")
    output = "checksum OK (abc)\n[verify] NEEDS-ACTION OpenCode -- skills:MISSING"
    harness.evaluate(leg, output, "abc", edited, (True, ""), True)
    assert leg.status == "fail"
    assert leg.assertions["verify-clean"] == "fail"
    assert "NEEDS-ACTION OpenCode" in leg.reason
