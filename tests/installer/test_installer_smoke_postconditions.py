"""Tests for the shared cross-OS installer-smoke postcondition checker."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import check_installer_smoke as smoke
from scripts.check_installer_smoke import EXPECTED_SCRIPTS, collect_findings

NEXUS_START_MARKER = "<!-- NEXUS_HUB_START -->"
NEXUS_END_MARKER = "<!-- NEXUS_HUB_END -->"
ORG_START_MARKER = "<!-- NEXUS_HUB_ORG_START -->"
ORG_END_MARKER = "<!-- NEXUS_HUB_ORG_END -->"
EVAL_AND_REPORT_SCRIPTS = (
    "package_skill.py",
    "aggregate_benchmark.py",
    "skill_eval_viewer.py",
    "optimize_skill_description.py",
    "generate_report.py",
)
FUNCTIONAL_VERIFICATION_ARTIFACTS = (
    Path(".claude") / "skills" / "functional-verification" / "SKILL.md",
    Path(".claude")
    / "skills"
    / "functional-verification"
    / "scripts"
    / "detect_visual_defects.py",
    Path(".claude")
    / "skills"
    / "functional-verification"
    / "references"
    / "deep-pass.md",
    Path(".claude") / "rules" / "html" / "responsive-layout.md",
)


def _host_hook_suffix() -> str:
    return ".ps1" if smoke.os.name == "nt" else ".sh"


def _seed(home: Path, workspace: Path, *, metadata: bool = False) -> None:
    scripts = home / ".nexus-hub" / "scripts"
    scripts.mkdir(parents=True)
    for name in EXPECTED_SCRIPTS:
        (scripts / name).write_text("# fixture\n", encoding="utf-8")
    (home / ".nexus-hub" / "VERSION").write_text("3.17.0", encoding="ascii")
    settings_dir = workspace / ".claude"
    settings_dir.mkdir(parents=True)
    settings = {"permissions": {"allow": ["Read"]}}
    if metadata:
        settings["_description"] = "must not leak"
    (settings_dir / "settings.local.json").write_text(
        json.dumps(settings), encoding="utf-8"
    )
    (workspace / "CLAUDE.md").write_text(
        f"{NEXUS_START_MARKER}\n# Nexus-Hub\n{NEXUS_END_MARKER}\n"
        f"{ORG_START_MARKER}\n# Organization Standards\n{ORG_END_MARKER}\n",
        encoding="utf-8",
    )
    org_rule = workspace / ".claude" / "rules" / "org" / "python" / "code-style.md"
    org_rule.parent.mkdir(parents=True)
    org_rule.write_text("# Organization Python Style\n", encoding="utf-8")
    for relative_path in FUNCTIONAL_VERIFICATION_ARTIFACTS:
        artifact = workspace / relative_path
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text("# fixture\n", encoding="utf-8")
    hook_name = f"html-responsive-guard{_host_hook_suffix()}"
    installed_hook = workspace / ".claude" / "hooks" / hook_name
    installed_hook.parent.mkdir(parents=True, exist_ok=True)
    installed_hook.write_text("# fixture\n", encoding="utf-8")
    settings = {
        "customUserSetting": {"preserve": True},
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": matcher,
                    "hooks": [
                        {
                            "type": "command",
                            "command": f"run .claude/hooks/{hook_name}",
                        }
                    ],
                }
                for matcher in ("Write", "Edit")
            ]
        },
    }
    worktree_hook = f"worktree-policy{_host_hook_suffix()}"
    for name in (worktree_hook, "_worktree_policy.py"):
        (workspace / ".claude" / "hooks" / name).write_text(
            "# fixture\n", encoding="utf-8"
        )
    settings["hooks"]["PreToolUse"].append(
        {
            "matcher": "Bash|PowerShell",
            "hooks": [
                {"type": "command", "command": f"run .claude/hooks/{worktree_hook}"}
            ],
        }
    )
    (workspace / ".claude" / "settings.json").write_text(
        json.dumps(settings), encoding="utf-8"
    )


def test_complete_install_has_no_findings(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    assert collect_findings(home, workspace) == []


@pytest.fixture
def installed_copy(tmp_path: Path) -> tuple[Path, Path]:
    """Copy the distributed scripts and launcher into a disposable home."""
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    repo = Path(smoke.__file__).resolve().parents[1]
    install_root = home / ".nexus-hub"
    for name in set(EXPECTED_SCRIPTS) | set(EVAL_AND_REPORT_SCRIPTS):
        source = repo / "scripts" / name
        target = install_root / "scripts" / name
        shutil.copyfile(source, target)
        assert target.read_bytes() == source.read_bytes()
    bin_dir = install_root / "bin"
    bin_dir.mkdir()
    launcher = "nexus-hub.cmd" if smoke.os.name == "nt" else "nexus-hub"
    shutil.copy2(repo / "scripts" / launcher, bin_dir / launcher)
    (bin_dir / launcher).chmod(0o755)
    return home, workspace


def test_eval_and_report_scripts_are_literal_smoke_requirements() -> None:
    assert set(EVAL_AND_REPORT_SCRIPTS) <= set(EXPECTED_SCRIPTS)


@pytest.mark.parametrize("name", (*EVAL_AND_REPORT_SCRIPTS, "completion_budget.py"))
def test_cli_rejects_a_missing_distributed_script(
    installed_copy: tuple[Path, Path], name: str
) -> None:
    assert name in EXPECTED_SCRIPTS
    home, workspace = installed_copy
    command = [
        sys.executable, str(Path(smoke.__file__).resolve()),
        "--home", str(home), "--workspace", str(workspace),
    ]
    complete = subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)
    assert complete.returncode == 0, complete.stderr
    assert complete.stdout.strip() == "installer smoke: PASS"

    (home / ".nexus-hub" / "scripts" / name).unlink()
    incomplete = subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)
    assert incomplete.returncode == 1
    assert incomplete.stdout == ""
    assert incomplete.stderr.strip() == f"installer smoke: FAIL: expected installed script is missing: {name}"


@pytest.mark.parametrize("problem", ["missing", "unreadable"])
def test_cli_refuses_an_unreadable_or_missing_permission_artifact(
    installed_copy: tuple[Path, Path], problem: str
) -> None:
    home, workspace = installed_copy
    settings = workspace / ".claude" / "settings.local.json"
    settings.unlink()
    if problem == "unreadable":
        settings.mkdir()
    result = subprocess.run(
        [sys.executable, str(Path(smoke.__file__).resolve()),
         "--home", str(home), "--workspace", str(workspace)],
        capture_output=True, text=True, timeout=45, check=False,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert "permission baseline is missing or invalid" in result.stderr
    assert str(settings) in result.stderr


def test_missing_script_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    (home / ".nexus-hub" / "scripts" / EXPECTED_SCRIPTS[0]).unlink()
    assert any(
        EXPECTED_SCRIPTS[0] in finding for finding in collect_findings(home, workspace)
    )


@pytest.mark.parametrize("relative_path", FUNCTIONAL_VERIFICATION_ARTIFACTS)
def test_missing_functional_verification_artifact_is_reported(
    tmp_path: Path, relative_path: Path
) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    (workspace / relative_path).unlink()

    assert any(str(relative_path) in finding for finding in collect_findings(home, workspace))


def test_missing_host_hook_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    relative_path = Path(".claude") / "hooks" / f"html-responsive-guard{_host_hook_suffix()}"
    (workspace / relative_path).unlink()

    assert any(str(relative_path) in finding for finding in collect_findings(home, workspace))


def test_duplicate_html_hook_registration_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    settings_path = workspace / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    settings["hooks"]["PreToolUse"].append(settings["hooks"]["PreToolUse"][0])
    settings_path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("exactly one Write registration" in finding for finding in collect_findings(home, workspace))


def test_wrong_host_html_hook_registration_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    settings_path = workspace / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    wrong_suffix = ".sh" if _host_hook_suffix() == ".ps1" else ".ps1"
    for entry in settings["hooks"]["PreToolUse"]:
        entry["hooks"][0]["command"] = (
            f"run .claude/hooks/html-responsive-guard{wrong_suffix}"
        )
    settings_path.write_text(json.dumps(settings), encoding="utf-8")

    assert any("host-correct registration" in finding for finding in collect_findings(home, workspace))


def _worktree_settings(workspace: Path) -> tuple[Path, dict]:
    path = workspace / ".claude" / "settings.json"
    return path, json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("missing", ["host-hook", "helper"])
def test_missing_worktree_policy_payload_is_reported(
    tmp_path: Path, missing: str
) -> None:
    home, workspace = tmp_path / "home", tmp_path / "workspace"
    _seed(home, workspace)
    name = (
        f"worktree-policy{_host_hook_suffix()}"
        if missing == "host-hook"
        else "_worktree_policy.py"
    )
    (workspace / ".claude" / "hooks" / name).unlink()

    assert any(
        f"worktree-policy payload is missing: .claude/hooks/{name}" in finding
        for finding in collect_findings(home, workspace)
    )


def test_duplicate_or_absent_worktree_policy_registration_is_reported(
    tmp_path: Path,
) -> None:
    home, workspace = tmp_path / "home", tmp_path / "workspace"
    _seed(home, workspace)
    path, settings = _worktree_settings(workspace)
    settings["hooks"]["PreToolUse"].append(settings["hooks"]["PreToolUse"][-1])
    path.write_text(json.dumps(settings), encoding="utf-8")
    assert any(
        "exactly one Bash|PowerShell registration for worktree-policy; found 2" in f
        for f in collect_findings(home, workspace)
    )
    settings["hooks"]["PreToolUse"] = settings["hooks"]["PreToolUse"][:2]
    path.write_text(json.dumps(settings), encoding="utf-8")
    assert any("found 0" in f for f in collect_findings(home, workspace))


def test_wrong_host_worktree_policy_registration_is_reported(tmp_path: Path) -> None:
    home, workspace = tmp_path / "home", tmp_path / "workspace"
    _seed(home, workspace)
    path, settings = _worktree_settings(workspace)
    wrong = ".sh" if _host_hook_suffix() == ".ps1" else ".ps1"
    settings["hooks"]["PreToolUse"][-1]["hooks"][0]["command"] = (
        f"run .claude/hooks/worktree-policy{wrong}"
    )
    path.write_text(json.dumps(settings), encoding="utf-8")
    assert any(
        "host-correct registration: worktree-policy" in f
        for f in collect_findings(home, workspace)
    )


def test_worktree_helper_is_an_expected_installed_script() -> None:
    assert "nexus_worktrees.py" in EXPECTED_SCRIPTS


@pytest.mark.parametrize("invalid_hooks", [None, []])
def test_non_object_hooks_are_reported_without_crashing(
    tmp_path: Path, invalid_hooks: object
) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    settings_path = workspace / ".claude" / "settings.json"
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    settings["hooks"] = invalid_hooks
    settings_path.write_text(json.dumps(settings), encoding="utf-8")

    assert any(
        "hooks to be an object" in finding for finding in collect_findings(home, workspace)
    )


def test_template_metadata_leak_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace, metadata=True)
    assert any(
        "template metadata" in finding for finding in collect_findings(home, workspace)
    )


def test_org_block_before_nexus_block_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    (workspace / "CLAUDE.md").write_text(
        f"{ORG_START_MARKER}\n# Organization Standards\n{ORG_END_MARKER}\n"
        f"{NEXUS_START_MARKER}\n# Nexus-Hub\n{NEXUS_END_MARKER}\n",
        encoding="utf-8",
    )

    assert any(
        "must follow the Nexus-Hub block" in finding
        for finding in collect_findings(home, workspace)
    )


def test_missing_org_rule_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    (workspace / ".claude" / "rules" / "org" / "python" / "code-style.md").unlink()

    assert any(
        "organization rule is missing" in finding
        for finding in collect_findings(home, workspace)
    )


def test_duplicate_org_marker_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    instruction = workspace / "CLAUDE.md"
    instruction.write_text(
        instruction.read_text(encoding="utf-8") + f"{ORG_START_MARKER}\n",
        encoding="utf-8",
    )

    assert any("found 2" in finding for finding in collect_findings(home, workspace))


def test_missing_instruction_surface_is_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    (workspace / "CLAUDE.md").unlink()

    assert any(
        "instruction surface is missing or unreadable" in finding
        for finding in collect_findings(home, workspace)
    )


def test_invalid_settings_are_reported(tmp_path: Path) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    (workspace / ".claude" / "settings.local.json").write_text("{", encoding="utf-8")

    assert any("permission baseline is missing or invalid" in finding for finding in collect_findings(home, workspace))


def test_main_runs_installed_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    monkeypatch.setattr(
        smoke.subprocess,
        "run",
        lambda *args, **kwargs: smoke.subprocess.CompletedProcess(
            args[0], 0, "nexus-hub 3.17.4\n", ""
        ),
    )

    assert smoke.main(["--home", str(home), "--workspace", str(workspace)]) == 0
    assert "installer smoke: PASS" in capsys.readouterr().out


def test_main_reports_launcher_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    _seed(home, workspace)
    monkeypatch.setattr(
        smoke.subprocess,
        "run",
        lambda *args, **kwargs: smoke.subprocess.CompletedProcess(
            args[0], 1, "", "launcher failed"
        ),
    )

    assert smoke.main(["--home", str(home), "--workspace", str(workspace)]) == 1
    assert "nexus-hub --version failed" in capsys.readouterr().err


@pytest.mark.parametrize("problem", [None, "missing-reference", "changed-eval", "changed-command", "missing-source"])
def test_source_payload_requires_exact_nested_files_and_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], problem: str | None
) -> None:
    home, workspace, source = (tmp_path / name for name in ("home", "workspace", "source"))
    _seed(home, workspace)
    files = (
        "skills/category/example/SKILL.md",
        "skills/category/example/references/detail.md",
        "skills/category/example/evals/cases.json",
        "commands/example.md",
    )
    for relative in files:
        original = source / "catalog" / relative
        parts = Path(relative).parts
        installed = workspace / ".claude" / (Path("skills", *parts[2:]) if parts[0] == "skills" else Path(relative))
        original.parent.mkdir(parents=True, exist_ok=True)
        installed.parent.mkdir(parents=True, exist_ok=True)
        original.write_bytes(b"exact payload\r\n")
        installed.write_bytes(original.read_bytes())
    if problem == "missing-reference":
        (workspace / ".claude/skills/example/references/detail.md").unlink()
    elif problem == "changed-eval":
        (workspace / ".claude/skills/example/evals/cases.json").write_bytes(b"different")
    elif problem == "changed-command":
        (workspace / ".claude/commands/example.md").write_bytes(b"different")
    elif problem == "missing-source":
        source = source / "absent"
    monkeypatch.setattr(smoke.subprocess, "run", lambda *args, **kwargs: smoke.subprocess.CompletedProcess(args[0], 0, "nexus-hub 4.14.2\n", ""))
    code = smoke.main(["--home", str(home), "--workspace", str(workspace), "--source", str(source)])
    assert code == (0 if problem is None else 1)
    output = capsys.readouterr()
    assert ("installer smoke: PASS" in output.out) == (problem is None)
    if problem is not None:
        assert "catalog" in output.err


def test_org_findings_read_the_shared_agents_md_when_the_recorded_decision_selects_it(tmp_path: Path) -> None:
    """v4.15.2: a supported Claude project has no project CLAUDE.md by design."""
    block = f"{NEXUS_START_MARKER}\nbody\n{NEXUS_END_MARKER}\n\n{ORG_START_MARKER}\norg\n{ORG_END_MARKER}\n"
    (tmp_path / "AGENTS.md").write_text(block, encoding="utf-8")
    decision = tmp_path / ".nexus-hub" / "claude-instruction-decision.json"
    decision.parent.mkdir()
    decision.write_text(json.dumps({"effective_path": "AGENTS.md"}), encoding="utf-8")
    findings = smoke._org_findings(tmp_path)
    assert not any("missing or unreadable" in f for f in findings), findings
    decision.write_text(json.dumps({"effective_path": "CLAUDE.md"}), encoding="utf-8")
    assert any("CLAUDE.md" in f and "missing or unreadable" in f for f in smoke._org_findings(tmp_path))
    decision.write_text("{broken", encoding="utf-8")
    assert any("CLAUDE.md" in f for f in smoke._org_findings(tmp_path)), "unknown decision stays conservative"


# --- Gemini monitor in VS Code (v4.16.7) -------------------------------------
#
# Both installers list the extensions of the VS Code launcher (without opening a window) and install the
# Gemini monitor there only when `google.google-antigravity` is present. These drive each installer's exact
# helper text with a stub editor command in a temporary folder; no real editor and no real profile is used.

GEMINI_EXTENSION = "google.google-antigravity"
_ROOT = Path(__file__).resolve().parents[2]


def _installer_function(text: str, start: str) -> str:
    import re

    match = re.search(rf"^{re.escape(start)}.*?^}}", text, re.MULTILINE | re.DOTALL)
    assert match, f"{start!r} not found"
    return match.group(0)


@pytest.mark.skipif(sys.platform == "win32", reason="installer.sh runs on macOS and Linux")
@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is not installed")
def test_bash_lists_editor_extensions_with_a_stub_editor_command(tmp_path: Path) -> None:
    text = (_ROOT / "scripts" / "installer.sh").read_text(encoding="utf-8")
    helpers = _installer_function(text, "run_with_timeout() {") + "\n" + _installer_function(text, "editor_extension_state() {")
    stubs = {
        "with": f"#!/bin/sh\nprintf 'ms-python.python\\n{GEMINI_EXTENSION}\\n'\n",
        "without": "#!/bin/sh\nprintf 'ms-python.python\\nopenai.chatgpt\\n'\n",
        "broken": "#!/bin/sh\necho 'cannot list' >&2\nexit 7\n",
    }
    paths: dict[str, str] = {}
    for name, body in stubs.items():
        stub = tmp_path / name
        stub.write_text(body, encoding="utf-8", newline="\n")
        stub.chmod(0o755)
        paths[name] = stub.as_posix()
    driver = tmp_path / "drive.sh"
    driver.write_text(
        "set -e\n"
        f"{helpers}\n"
        + "".join(
            f'rc=0; editor_extension_state "{paths[name]}" "{GEMINI_EXTENSION}" || rc=$?; echo "{name}=$rc"\n' for name in stubs
        ),
        encoding="utf-8",
        newline="\n",
    )

    proc = subprocess.run(["bash", driver.as_posix()], capture_output=True, text=True, timeout=120, check=False)

    assert proc.returncode == 0, f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    assert "with=0" in proc.stdout and "without=1" in proc.stdout and "broken=2" in proc.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="the PowerShell helper drives cmd.exe launchers")
def test_powershell_lists_editor_extensions_with_a_stub_editor_command(tmp_path: Path) -> None:
    text = (_ROOT / "scripts" / "installer.ps1").read_text(encoding="utf-8-sig")
    helpers = "\n".join(
        _installer_function(text, header)
        for header in (
            "function Invoke-CommandWithTimeout {",
            "function Format-LauncherCommand {",
            "function Get-EditorExtensionState {",
        )
    )
    stubs = {
        "with.cmd": f"@echo off\r\necho ms-python.python\r\necho {GEMINI_EXTENSION}\r\nexit /b 0\r\n",
        "without.cmd": "@echo off\r\necho ms-python.python\r\nexit /b 0\r\n",
        "broken.cmd": "@echo off\r\necho cannot list 1>&2\r\nexit /b 7\r\n",
    }
    for name, body in stubs.items():
        (tmp_path / name).write_bytes(body.encode("ascii"))
    driver = tmp_path / "drive.ps1"
    driver.write_text(
        f"{helpers}\n"
        + "".join(
            f"$r{i} = Get-EditorExtensionState -Cli '{tmp_path / name}' -ExtensionId '{GEMINI_EXTENSION}'\n"
            for i, name in enumerate(stubs)
        )
        + "@{ with = $r0; without = $r1; broken = $r2 } | ConvertTo-Json -Compress\n",
        encoding="utf-8",
    )
    shell = "powershell" if shutil.which("powershell") else "pwsh"

    proc = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(driver)],
        capture_output=True, text=True, timeout=120, check=False,
    )

    assert proc.returncode == 0, f"stdout={proc.stdout!r} stderr={proc.stderr!r}"
    assert json.loads(proc.stdout.strip().splitlines()[-1]) == {"with": "present", "without": "absent", "broken": "unknown"}


def test_both_installers_gate_the_vscode_gemini_install_on_the_extension_and_keep_the_ide_target() -> None:
    sh = (_ROOT / "scripts" / "installer.sh").read_text(encoding="utf-8")
    ps1 = (_ROOT / "scripts" / "installer.ps1").read_text(encoding="utf-8-sig")
    assert 'editor_extension_state "$vscode_cli" "google.google-antigravity"' in sh
    assert "Get-EditorExtensionState -Cli $vscodeCli -ExtensionId \"google.google-antigravity\"" in ps1
    # The Antigravity IDE launcher stays the primary host; an unreadable VS Code profile is skipped with a note.
    assert 'local gemini_primary_cli="$antigravity_cli"' in sh and "$geminiPrimaryCli = $antigravityCli" in ps1
    assert "its extensions could not be listed" in sh and "its extensions could not be listed" in ps1
    # Neither the legacy-extension sweep nor the Cursor host can remove or receive the monitor.
    for body, name in ((sh, "remove_legacy_vscode_extensions() {"), (ps1, "function Remove-LegacyVSCodeExtensions {")):
        assert "gemini-usage-monitor" not in _installer_function(body, name)
