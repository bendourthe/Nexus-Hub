"""Behavioral tests for the daily vendor promise canary."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import vendor_canary as canary


def test_canary_plan_uses_the_registry_and_honors_account_and_os_boundaries() -> None:
    registry = canary.load_registry(ROOT)
    windows = {row["id"]: row for row in canary.registry_checks(registry, "windows")}
    linux = {row["id"] for row in canary.registry_checks(registry, "linux")}
    assert "hidden-child-windows" in windows
    assert "hidden-child-windows" not in linux
    assert windows["platform-desktop-apps"]["needs_account"] is True


def test_child_environment_discards_credentials_and_redirects_home(tmp_path, monkeypatch) -> None:
    for key in ("GH_TOKEN", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "NPM_TOKEN",
                "CODEX_HOME", "VSCODE_PORTABLE", "GITHUB_ENV"):
        monkeypatch.setenv(key, "outside-canary")
    env = canary.clean_environment(tmp_path, os.environ.get("PATH", ""))
    assert "outside-canary" not in env.values()
    for key in ("HOME", "CODEX_HOME", "APPDATA", "NEXUS_HUB_HOME", "NPM_CONFIG_USERCONFIG",
                "NPM_CONFIG_GLOBALCONFIG", "TEMP"):
        assert Path(env[key]).is_relative_to(tmp_path)
    assert env["NPM_CONFIG_USERCONFIG"] != env["NPM_CONFIG_GLOBALCONFIG"]


def test_dry_run_never_installs_or_launches_vendors(tmp_path, monkeypatch) -> None:
    registry = canary.load_registry(ROOT)
    monkeypatch.setattr(canary, "tool_version", lambda *_: "1.2.3")
    for name in ("install_cli", "install_extension", "check_registry"):
        monkeypatch.setattr(canary, name, lambda *_: pytest.fail("dry run launched a check or install"))
    result = canary.plan_or_run(registry, "windows", tmp_path, dry=True)
    assert {entry["version"] for entry in result["tools"].values()} == {"1.2.3"}
    assert set(result["checks"].values()) == {"planned", "needs-account"}


def test_install_failure_and_account_check_never_become_broken_promises(tmp_path, monkeypatch) -> None:
    registry = canary.load_registry(ROOT)
    executed = []
    monkeypatch.setattr(canary, "tool_version", lambda *_: "1.2.3")
    monkeypatch.setattr(canary, "retry", lambda operation: operation())
    monkeypatch.setattr(canary, "install_extension", lambda *_: None)
    monkeypatch.setattr(canary, "install_catalog", lambda *_: None)
    monkeypatch.setattr(canary.shutil, "which", lambda *_: "code")

    def install(key, *_):
        if key == "codex-cli":
            raise canary.CanaryError("missing installed binary")
        return key

    monkeypatch.setattr(canary, "install_cli", install)
    monkeypatch.setattr(canary, "check_claude", lambda *_: None)
    monkeypatch.setattr(canary, "check_registry", lambda check, _env: executed.append(check["target"]))
    result = canary.plan_or_run(registry, "windows", tmp_path, dry=False)
    checks = result["checks"]
    assert checks["platform-claude-code"] == "passed"
    assert checks["platform-codex"] == "install-failed"
    assert checks["usage-monitors"] == "needs-account"
    assert "claude coverage" not in executed
    assert executed.count("registry-smoke") == 1


def write_report(tmp_path, host, version, checks) -> None:
    folder = tmp_path / f"promises-{host}"
    folder.mkdir()
    report = {"schema_version": 1, "host": host, "checks": checks,
              "tools": {"codex-cli": {"version": version}}}
    (folder / f"{host}.json").write_text(json.dumps(report), encoding="utf-8")


def test_reporter_names_one_issue_per_trusted_promise_and_accepts_versions_only(tmp_path) -> None:
    registry = canary.load_registry(ROOT)
    write_report(tmp_path, "linux", "1.2.3", {
        "platform-codex": "failed", "platform-desktop-apps": "failed",
        "hidden-child-windows": "failed", "arbitrary-artifact-key": "failed",
    })
    write_report(tmp_path, "windows", "invalid version", {
        "platform-codex": "failed", "platform-claude-code": "install-failed",
    })
    issues = canary.issue_updates(registry, tmp_path)
    assert list(issues) == ["platform-codex"]
    assert "linux:" in issues["platform-codex"]
    assert "windows:" in issues["platform-codex"]
    assert "codex-cli 1.2.3" in issues["platform-codex"]
    assert "invalid version" not in issues["platform-codex"]


def test_workflow_keeps_vendor_processes_and_issue_writes_in_separate_jobs() -> None:
    jobs = yaml.safe_load((ROOT / ".github/workflows/vendor-canary.yml").read_text(encoding="utf-8"))["jobs"]
    canary_job = jobs["promises"]
    assert canary_job["permissions"] == {"contents": "read"}
    assert {leg["host"] for leg in canary_job["strategy"]["matrix"]["include"]} == {"linux", "macos", "windows"}
    steps = canary_job["steps"]
    assert steps[0]["if"] == "runner.os == 'Windows'"
    assert steps[0]["run"] == "git config --global core.longpaths true"
    assert steps[1]["uses"].startswith("actions/checkout@")
    assert steps[1]["with"]["persist-credentials"] is False
    test_runner = next(step for step in steps if step.get("id") == "test_runner")
    assert "pytest" in test_runner["run"]
    prerequisite = "always() && !cancelled() && steps.test_runner.outcome == 'success'"
    by_name = {step["name"]: step for step in steps if "name" in step}
    assert by_name["Run the registered promises with current vendor tools"]["if"] == prerequisite
    assert by_name["Upload the OS results"]["if"] == prerequisite
    assert not any("secrets." in str(step.get("env", {})) for step in canary_job["steps"])
    reporting = jobs["report-promises"]
    assert reporting["needs"] == "promises"
    assert reporting["permissions"] == {"contents": "read", "issues": "write"}
    assert reporting["steps"][0]["with"]["persist-credentials"] is False
    assert [step["run"] for step in reporting["steps"] if "run" in step] == [
        "python -B scripts/vendor_canary.py --report-issues reports/promises",
    ]


@pytest.mark.parametrize(("qualifier_status", "step_status"), [(0, 0), (2, 0), (3, 0), (9, 1)])
def test_vendor_qualification_step_handles_reported_status_under_bash_errexit(
    tmp_path: Path, qualifier_status: int, step_status: int
) -> None:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("Bash is unavailable")
    workflow = yaml.safe_load((ROOT / ".github/workflows/vendor-canary.yml").read_text(encoding="utf-8"))
    step = next(step["run"] for step in workflow["jobs"]["qualify"]["steps"]
                if step.get("name", "").startswith("Qualify the newest build"))
    stub = """calls=0
python() {
  calls=$((calls + 1))
  printf 'fixture: %s\\n' "$calls"
  if [ "$calls" -eq 1 ]; then return "$first_status"; fi
  return 0
}
"""
    result = subprocess.run(
        [bash, "-e", "-c", 'first_status=$1\n' + stub + step, "qualify-fixture", str(qualifier_status)],
        cwd=tmp_path, capture_output=True, text=True, timeout=30, check=False,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert result.returncode == step_status, result.stdout + result.stderr
    assert result.stdout.count("fixture: ") == 16
    assert ("::error::vendor_qualify.py failed" in result.stdout) == (step_status != 0)


def test_codex_samples_check_the_transcript_fields_needed_for_approval() -> None:
    rows = [
        {"type": "session_meta", "payload": {"source": "vscode", "originator": "codex_vscode", "id": "sample"}},
        {"type": "turn_context", "payload": {"cwd": "sample", "approval_policy": "on-request",
                                            "sandbox_policy": {"type": "workspace-write"}}},
        {"type": "event_msg", "timestamp": "2026-12-04T00:00:00Z",
         "payload": {"type": "user_message", "message": "Sample conversation"}},
    ]
    assert canary.validate_sample("codex-vsix", rows) == "passed"
    rows[1]["payload"].pop("sandbox_policy")
    assert canary.validate_sample("codex-vsix", rows) == "failed"
    rows[0]["payload"]["source"] = "cli"
    assert canary.validate_sample("codex-vsix", rows) == "no-vscode-sample"


def test_settings_matrix_uses_the_coverage_result_not_the_package_result(tmp_path) -> None:
    report = tmp_path / "summary.json"
    assert canary.settings_coverage_result(report) == "not-run"
    coverage = {"name": "settings extension coverage", "status": "pass"}
    summary = {"groups": [{"name": "nexus-hub-settings", "commands": [
        coverage, {"name": "settings extension package", "status": "fail"},
    ]}]}
    report.write_text(json.dumps(summary), encoding="utf-8")
    assert canary.settings_coverage_result(report) == "passed"
    coverage["status"] = "fail"
    report.write_text(json.dumps(summary), encoding="utf-8")
    assert canary.settings_coverage_result(report) == "failed"
