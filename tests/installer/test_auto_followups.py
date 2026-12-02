"""The installers do the follow-up steps themselves instead of leaving them as manual notes.

Covers four behaviors, each with fakes in a temp directory (never the real home
folder, a real Antigravity, or the network):

- missing Python packages (psutil, tomlkit, PyYAML) are installed for the current
  user, one report line each, with an opt-out;
- the Antigravity VSIX install no longer depends on the launcher's `--version`
  probe and reports a precise one-line failure;
- the legacy-instruction report carries a read-only review command and a
  ready-to-run removal command;
- a Codex config that points at an uninstalled desktop app version gets a warning.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
INSTALLER_SH = ROOT / "scripts" / "installer.sh"
INSTALLER_PS1 = ROOT / "scripts" / "installer.ps1"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.lib.installer import auto_pip, codex_stale_paths  # noqa: E402
from scripts.lib.integrations import runner  # noqa: E402


def _function(text: str, start: str) -> str:
    match = re.search(rf"^{re.escape(start)}.*?^}}", text, re.MULTILINE | re.DOTALL)
    assert match, f"{start!r} not found"
    return match.group(0)


# --- A: automatic pip install ---------------------------------------------------


def test_auto_pip_reports_already_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auto_pip, "usable", lambda package: True)
    assert auto_pip.ensure("psutil", {}) == (True, "[OK] psutil already present")


def test_auto_pip_installs_for_the_current_user_and_rechecks(monkeypatch: pytest.MonkeyPatch) -> None:
    state = {"installed": False}
    calls: list[list[str]] = []

    def fake_run(argv: list[str], timeout: int) -> tuple[int, str]:
        calls.append(argv)
        state["installed"] = True
        return 0, "Successfully installed tomlkit"

    monkeypatch.setattr(auto_pip, "usable", lambda package: state["installed"])
    monkeypatch.setattr(auto_pip, "_run", fake_run)
    monkeypatch.setattr(auto_pip, "_in_virtualenv", lambda: False)
    ok, line = auto_pip.ensure("tomlkit", {})
    assert ok and line.startswith("[OK] tomlkit installed (")
    assert calls[0][1:4] == ["-m", "pip", "install"] and "--user" in calls[0] and calls[0][-1] == "tomlkit"
    assert "sudo" not in " ".join(calls[0]) and "--break-system-packages" not in calls[0]


def test_auto_pip_inside_a_virtualenv_does_not_pass_user(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(auto_pip, "usable", lambda package: bool(calls))
    monkeypatch.setattr(auto_pip, "_run", lambda argv, timeout: (calls.append(argv) or 0, ""))
    monkeypatch.setattr(auto_pip, "_in_virtualenv", lambda: True)
    assert auto_pip.ensure("PyYAML", {})[0]
    assert "--user" not in calls[0]


def test_auto_pip_failure_names_the_exact_pip_error_and_manual_command(monkeypatch: pytest.MonkeyPatch) -> None:
    error = "ERROR: externally-managed-environment"
    monkeypatch.setattr(auto_pip, "usable", lambda package: False)
    monkeypatch.setattr(auto_pip, "_run", lambda argv, timeout: (1, f"note: x\n{error}\n"))
    monkeypatch.setattr(auto_pip, "_in_virtualenv", lambda: False)
    ok, line = auto_pip.ensure("psutil", {})
    assert not ok
    assert line.startswith(f"[FAILED] psutil: {error}.")
    assert "Install it manually with:" in line and "-m pip install --user psutil" in line


@pytest.mark.parametrize("value", ["1", "true"])
def test_auto_pip_opt_out_installs_nothing(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(auto_pip, "usable", lambda package: False)
    monkeypatch.setattr(auto_pip, "_run", lambda argv, timeout: pytest.fail("pip must not run when opted out"))
    ok, line = auto_pip.ensure("psutil", {"NEXUS_HUB_NO_AUTO_PIP": value})
    assert ok and line.startswith("[SKIPPED] psutil") and "NEXUS_HUB_NO_AUTO_PIP" in line


def test_auto_pip_rejects_unknown_package_names(capsys: pytest.CaptureFixture[str]) -> None:
    assert auto_pip.main(["requests"]) == 2


def test_auto_pip_child_processes_are_windowless() -> None:
    text = (ROOT / "scripts" / "lib" / "installer" / "auto_pip.py").read_text(encoding="utf-8")
    assert 'creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)' in text and "sudo" not in text.replace("never ``sudo``", "")


def test_dependency_step_runs_before_any_platform_adapter() -> None:
    sh = INSTALLER_SH.read_text(encoding="utf-8")
    ps1 = INSTALLER_PS1.read_text(encoding="utf-8-sig")
    assert sh.index('install_python_dependencies "$REPO_ROOT"') < sh.index('install_global "$REPO_ROOT"')
    assert ps1.index("Install-PythonDependencies -RepoRoot $repoRoot") < ps1.index("Install-Global -RepoRoot $repoRoot")
    for text in (sh, ps1):
        assert "pip install tomlkit PyYAML" not in text
        assert re.search(r"tomlkit[\" ,]+PyYAML", text) and "auto_pip.py" in text


def test_installer_ps1_keeps_its_bom_and_ascii_free_of_new_surprises() -> None:
    assert INSTALLER_PS1.read_bytes().startswith(b"\xef\xbb\xbf")


# --- B: Antigravity VSIX install ------------------------------------------------


def test_both_installers_remove_stale_vsix_files_before_packaging() -> None:
    sh = INSTALLER_SH.read_text(encoding="utf-8")
    ps1 = INSTALLER_PS1.read_text(encoding="utf-8-sig")
    assert sh.index('rm -f -- "$extension_dir"/*.vsix') < sh.index("npx vsce package")
    assert ps1.index('-Filter "*.vsix" -File -ErrorAction SilentlyContinue | Remove-Item') < ps1.index("npx vsce package")


@pytest.mark.skipif(sys.platform == "win32", reason="installer.sh runs on macOS and Linux; Windows uses installer.ps1")
@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")
def test_bash_install_failure_is_one_precise_line_and_probe_failure_falls_back(tmp_path: Path) -> None:
    text = INSTALLER_SH.read_text(encoding="utf-8")
    helpers = "\n".join(
        _function(text, header)
        for header in ("run_with_timeout() {", "select_working_launcher() {", "select_antigravity_launcher() {", "install_vsix_to_host() {")
    )
    bad = tmp_path / "bad"
    bad.write_text("#!/bin/sh\necho 'Fatal error: version mismatch' >&2\nexit 3\n", encoding="utf-8", newline="\n")
    good = tmp_path / "good"
    good.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
    for launcher in (bad, good):
        launcher.chmod(0o755)
    script = tmp_path / "drive.sh"
    script.write_text(
        "YELLOW=''\n"
        'write_item() { echo "NOTE: $1"; }\n'
        f"install_failure_detail=''\n{helpers}\n"
        f'select_antigravity_launcher Antigravity 20 "{bad.as_posix()}"; echo "fallback=$selected_launcher"\n'
        f'install_vsix_to_host "{bad.as_posix()}" x.y "/v/x.vsix" || echo "detail=$install_failure_detail"\n'
        f'install_vsix_to_host "{good.as_posix()}" x.y "/v/x.vsix" && echo "good-ok"\n',
        encoding="utf-8",
        newline="\n",
    )
    proc = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True, timeout=90, check=False)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert f"fallback={bad.as_posix()}" in proc.stdout
    assert "answered --version; the install will be tried" in proc.stdout
    assert "detail=exited with status 3 (Fatal error: version mismatch)" in proc.stdout
    assert "good-ok" in proc.stdout


def _ps1_driver(tmp_path: Path, headers: tuple[str, ...], body: str) -> list[str]:
    text = INSTALLER_PS1.read_text(encoding="utf-8-sig")
    helpers = "\n".join(_function(text, header) for header in headers)
    driver = tmp_path / "drive.ps1"
    driver.write_text("function Restore-Title {}\n" + helpers + "\n" + body, encoding="utf-8")
    shell = "powershell" if shutil.which("powershell") else "pwsh"
    proc = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(driver)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc.stdout.strip().splitlines()


@pytest.mark.skipif(sys.platform != "win32", reason="the PowerShell helpers drive cmd.exe launchers")
def test_powershell_finds_bundled_cli_pairs_and_formats_the_command(tmp_path: Path) -> None:
    root = tmp_path / "Antigravity"
    (root / "bin").mkdir(parents=True)
    (root / "resources" / "app" / "out").mkdir(parents=True)
    (root / "resources" / "app" / "out" / "cli.js").write_text("", encoding="utf-8")
    launcher = root / "bin" / "antigravity-ide.cmd"
    launcher.write_text("@echo off\r\n", encoding="ascii")
    for name in ("Antigravity IDE.exe", "Antigravity.exe", "unins000.exe", "Uninstall Antigravity.exe"):
        (root / name).write_bytes(b"")
    lines = _ps1_driver(
        tmp_path,
        ("function Get-BundledCliLaunchers {", "function Format-LauncherCommand {"),
        f"$found = @(Get-BundledCliLaunchers -Launcher '{launcher}')\n"
        "$cmd = Format-LauncherCommand -Launcher $found[0] -Arguments '--version'\n"
        "@{ count = $found.Count; cmd = $cmd; names = @($found | ForEach-Object { Split-Path -Leaf ($_.Split('|')[1]) }) } | ConvertTo-Json -Compress\n",
    )
    result = json.loads(lines[-1])
    assert sorted(result["names"]) == ["Antigravity IDE.exe", "Antigravity.exe"] and result["count"] == 2
    assert 'set "ELECTRON_RUN_AS_NODE=1"' in result["cmd"] and result["cmd"].endswith('cli.js" --version')


@pytest.mark.skipif(sys.platform != "win32", reason="the PowerShell helpers drive cmd.exe launchers")
def test_powershell_install_reports_exit_code_last_line_and_manual_command(tmp_path: Path) -> None:
    crash = tmp_path / "crash.cmd"
    crash.write_bytes(b"@echo off\r\necho Fatal error: Version mismatch between V8 binary and snapshot 1>&2\r\nexit /b -2147483645\r\n")
    ok = tmp_path / "ok.cmd"
    ok.write_bytes(b"@echo off\r\nexit /b 0\r\n")
    lines = _ps1_driver(
        tmp_path,
        (
            "function Invoke-CommandWithTimeout {",
            "function Format-LauncherCommand {",
            "function Install-VsixToHost {",
        ),
        f"$a = Install-VsixToHost -Cli '{crash}' -ExtensionId x.y -VsixPath 'C:\\v\\x.vsix'\n"
        f"$b = Install-VsixToHost -Cli '{ok}' -ExtensionId x.y -VsixPath 'C:\\v\\x.vsix'\n"
        "@{ aOk = $a.Ok; aDetail = $a.Detail; aManual = $a.Manual; bOk = $b.Ok } | ConvertTo-Json -Compress\n",
    )
    result = json.loads(lines[-1])
    assert result["aOk"] is False and result["bOk"] is True
    assert "exited with code -2147483645" in result["aDetail"] and "Version mismatch between V8 binary and snapshot" in result["aDetail"]
    assert result["aManual"].endswith('--install-extension "C:\\v\\x.vsix" --force')


def test_the_antigravity_caller_uses_the_probe_independent_selector() -> None:
    sh = INSTALLER_SH.read_text(encoding="utf-8")
    ps1 = INSTALLER_PS1.read_text(encoding="utf-8-sig")
    assert 'select_antigravity_launcher "$antigravity_label" 30' in sh
    assert "Select-AntigravityLauncher -Candidates $antigravityCandidates" in ps1


# --- C: legacy instruction report ----------------------------------------------


@pytest.mark.parametrize(
    ("form", "review", "run"),
    [
        ("sh", 'cat "/state/{t}.diff"', 'bash "/i/installer.sh" --remove-legacy-instructions={t}'),
        (
            "ps1",
            'Get-Content -LiteralPath "/state/{t}.diff"',
            'powershell -NoProfile -ExecutionPolicy Bypass -File "/i/installer.ps1" -RemoveLegacyInstructions {t}',
        ),
    ],
)
def test_legacy_report_prints_review_and_removal_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], form: str, review: str, run: str
) -> None:
    token = "a" * 64
    candidate = {
        "file": "/h/CLAUDE.md",
        "start_line": 4,
        "end_line": 400,
        "estimated_tokens": 10000,
        "consent_sha256": token,
        "diff": f"/state/{token}.diff",
    }
    summary = {"legacy": {"files": ["/h/CLAUDE.md"], "candidates": [candidate], "backups": [], "consumed": []}}
    (tmp_path / "0000.json").write_text(json.dumps(summary), encoding="utf-8")
    installer = "/i/installer.sh" if form == "sh" else "/i/installer.ps1"
    assert runner.main(["legacy-report", "--summaries", str(tmp_path), "--form", form, "--installer", installer]) == 0
    out = capsys.readouterr().out
    assert "~10000 estimated tokens" in out
    assert f"read-only command: {review.format(t=token)}" in out
    assert f"full command: {run.format(t=token)}" in out
    assert "Total: ~10000 estimated tokens in 1 block(s). Nothing was removed" in out


def test_legacy_report_is_printed_at_the_end_of_the_install() -> None:
    sh = INSTALLER_SH.read_text(encoding="utf-8")
    ps1 = INSTALLER_PS1.read_text(encoding="utf-8-sig")
    assert sh.rindex('show_install_followups "$REPO_ROOT"') > sh.index('write_section_banner "INSTALL VERIFICATION"')
    assert ps1.rindex("Show-InstallFollowUps -RepoRoot $repoRoot") > ps1.index('-Text "INSTALL VERIFICATION"')
    assert '--installer" "$repo_root/scripts/installer.sh"' in sh and '"--installer"' in ps1


# --- D: stale Codex desktop paths ------------------------------------------------

OLD = "OpenAI.Codex_26.1120.6357.0_x64__2p2nqsd0c76g0"
NEW = "OpenAI.Codex_26.1201.100.0_x64__2p2nqsd0c76g0"
BASE = "C:\\Program Files\\WindowsApps"
CONFIG = (
    'notify = [ "C:\\\\Program Files\\\\WindowsApps\\\\' + OLD + '\\\\app\\\\x.exe", "turn-ended" ]\n'
    "[mcp_servers.node_repl]\n"
    "command = 'C:\\Program Files\\WindowsApps\\" + OLD + "\\app\\node_repl.exe'\n"
)


def _write(tmp_path: Path) -> Path:
    config = tmp_path / "config.toml"
    config.write_text(CONFIG, encoding="utf-8")
    return config


def test_codex_paths_parse_from_basic_and_literal_toml_strings() -> None:
    assert codex_stale_paths.referenced_packages(CONFIG) == [(BASE, OLD)]


def test_codex_warning_when_old_version_is_gone_and_a_new_one_is_installed(tmp_path: Path) -> None:
    line = codex_stale_paths.stale_warning(_write(tmp_path), installed=lambda: [NEW], exists=lambda path: False)
    assert line is not None and line.count("\n") == 0
    assert "26.1120.6357.0" in line and "26.1201.100.0" in line and "Open the Codex desktop app once" in line
    assert "does not edit" in line


def test_codex_no_warning_when_the_referenced_folder_exists(tmp_path: Path) -> None:
    assert codex_stale_paths.stale_warning(_write(tmp_path), installed=lambda: [NEW], exists=lambda path: True) is None


def test_codex_no_warning_when_no_other_version_is_installed(tmp_path: Path) -> None:
    assert codex_stale_paths.stale_warning(_write(tmp_path), installed=lambda: [], exists=lambda path: False) is None
    assert codex_stale_paths.stale_warning(_write(tmp_path), installed=lambda: [OLD], exists=lambda path: False) is None


def test_codex_never_edits_the_config(tmp_path: Path) -> None:
    config = _write(tmp_path)
    before = config.read_bytes()
    codex_stale_paths.stale_warning(config, installed=lambda: [NEW], exists=lambda path: False)
    assert config.read_bytes() == before


def test_codex_missing_config_is_silent(tmp_path: Path) -> None:
    assert codex_stale_paths.stale_warning(tmp_path / "none.toml", installed=lambda: [NEW]) is None
