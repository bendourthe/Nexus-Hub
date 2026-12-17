"""Tests for catalog/hooks/rewrite-command.{sh,ps1}.

The hook is a thin PreToolUse delegate: it asks
``python -m nexus_context_compressor rewrite`` and maps exit 0/1/2/3 onto
allow / passthrough / deny / ask. Missing Python or a failed import is
passthrough (exit 0, no decision JSON), never auto-allow.

Every assertion runs against both implementations via the ``run`` fixture.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

_HOOKS_DIR = Path(__file__).resolve().parent.parent
_HOOK_SH = _HOOKS_DIR / "rewrite-command.sh"
_HOOK_PS1 = _HOOKS_DIR / "rewrite-command.ps1"
_ENGINE_SRC = Path(__file__).resolve().parents[3] / "extensions" / "nexus-context-compressor" / "src"


@pytest.fixture(params=["sh", "ps1"])
def run(request):
    if request.param == "sh":
        prefix = [request.getfixturevalue("bash_bin"), str(_HOOK_SH)]
    else:
        prefix = [
            request.getfixturevalue("powershell_bin"),
            "-NoProfile",
            "-File",
            str(_HOOK_PS1),
        ]

    def _run(
        payload: dict | str,
        env_extra: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess:
        body = payload if isinstance(payload, str) else json.dumps(payload)
        env = {**os.environ}
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(_ENGINE_SRC) + (os.pathsep + existing if existing else "")
        for key in ("NEXUS_DISABLED_HOOKS", "NEXUS_HOOK_PROFILE"):
            env.pop(key, None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            prefix,
            input=body,
            text=True,
            capture_output=True,
            env=env,
            timeout=120,
            check=False,
        )

    return _run


def _payload(command: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def test_git_status_is_passthrough(run) -> None:
    proc = run(_payload("git status"))
    assert proc.returncode == 0
    assert "permissionDecision" not in proc.stdout


def test_empty_stdin_is_passthrough(run) -> None:
    proc = run("")
    assert proc.returncode == 0
    assert proc.stdout.strip() == ""


def test_host_deny_emits_deny_decision(run, tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text(
        json.dumps({"permissions": {"deny": ["curl"]}}),
        encoding="utf-8",
    )
    proc = run(
        _payload("curl https://example.invalid"),
        {"CLAUDE_CONFIG_DIR": str(tmp_path)},
    )
    assert proc.returncode == 0
    body = json.loads(proc.stdout)
    decision = body["hookSpecificOutput"]["permissionDecision"]
    assert decision == "deny"


@pytest.mark.parametrize(
    "mode,expected",
    [(None, "ask"), ("default", "ask"), ("auto", None), ("dontAsk", None), ("bypassPermissions", None)],
)
def test_host_ask_is_forced_only_in_prompting_modes(run, tmp_path: Path, mode, expected) -> None:
    """Permission-mode contract: full access and host-decided modes get no
    forced ask; the host still applies its own ask rules there."""
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"permissions": {"ask": ["curl"]}}), encoding="utf-8")
    payload = _payload("curl https://example.invalid")
    if mode is not None:
        payload["permission_mode"] = mode
    proc = run(payload, {"CLAUDE_CONFIG_DIR": str(tmp_path)})
    assert proc.returncode == 0
    decision = None
    if proc.stdout.strip():
        decision = json.loads(proc.stdout)["hookSpecificOutput"].get("permissionDecision")
    assert decision == expected, proc.stdout


_ADVICE_URL = "https://example.org/?token=CANARY-ADVISORY-URL"


def _advice_of(stdout: str) -> dict:
    return json.loads(stdout)["hookSpecificOutput"]


def test_raw_fetch_passthrough_carries_advice_on_the_non_decision_channel(run) -> None:
    proc = run(_payload(f"curl -s {_ADVICE_URL}"))
    assert proc.returncode == 0
    out = _advice_of(proc.stdout)
    assert out["hookEventName"] == "PreToolUse"
    assert out["additionalContext"].startswith("[Nexus-Hub: rewrite-command] Raw curl or wget output enters context")
    assert set(out) == {"hookEventName", "additionalContext"}
    assert "permissionDecision" not in proc.stdout and "updatedInput" not in proc.stdout


def test_advice_never_contains_the_url_or_its_canary(run) -> None:
    proc = run(_payload(f"wget -qO- {_ADVICE_URL}"))
    assert "CANARY" not in proc.stdout + proc.stderr
    assert "example.org" not in proc.stdout


@pytest.mark.parametrize(
    "command",
    [
        f"curl {_ADVICE_URL} | head",
        f"curl -o page.html {_ADVICE_URL}",
        f"curl {_ADVICE_URL} > page.html",
        "git status",
    ],
)
def test_silenced_commands_print_nothing(run, command: str) -> None:
    proc = run(_payload(command))
    assert proc.returncode == 0 and proc.stdout.strip() == ""


def test_advice_never_travels_with_a_decision(run, tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"permissions": {"deny": ["curl"]}}), encoding="utf-8")
    proc = run(_payload(f"curl {_ADVICE_URL}"), {"CLAUDE_CONFIG_DIR": str(tmp_path)})
    out = _advice_of(proc.stdout)
    assert out["permissionDecision"] == "deny" and "additionalContext" not in out
    settings.write_text(json.dumps({"permissions": {"ask": ["curl"]}}), encoding="utf-8")
    proc = run(_payload(f"curl {_ADVICE_URL}"), {"CLAUDE_CONFIG_DIR": str(tmp_path)})
    assert "additionalContext" not in proc.stdout


def test_an_older_package_without_the_advise_subcommand_stays_silent(run, tmp_path: Path) -> None:
    """A package that rejects `advise` (exit 2) must not turn into a deny or an error."""
    stub = tmp_path / "stub" / "nexus_context_compressor"
    stub.mkdir(parents=True)
    (stub / "__init__.py").write_text("")
    (stub / "__main__.py").write_text(
        "import sys\nsys.exit(1 if sys.argv[1] == 'rewrite' else 2)\n", encoding="utf-8"
    )
    proc = run(_payload(f"curl {_ADVICE_URL}"), {"PYTHONPATH": str(tmp_path / "stub")})
    assert proc.returncode == 0 and proc.stdout.strip() == ""


@pytest.mark.parametrize(("command", "advise_runs"), [("git status", False), ("curl -s https://example.org/", True)])
def test_advise_starts_only_for_curl_or_wget_commands(run, tmp_path: Path, command: str, advise_runs: bool) -> None:
    """A plain passthrough must not pay for a second Python process."""
    stub = tmp_path / "stub" / "nexus_context_compressor"
    stub.mkdir(parents=True)
    (stub / "__init__.py").write_text("")
    marker = tmp_path / "advise-called"
    (stub / "__main__.py").write_text(
        "import sys\n"
        "if sys.argv[1] == 'advise':\n"
        "    open(%r, 'w').close()\n"
        "    sys.exit(1)\n"
        "sys.exit(1)\n" % str(marker),
        encoding="utf-8",
    )
    proc = run(_payload(command), {"PYTHONPATH": str(tmp_path / "stub")})
    assert proc.returncode == 0
    assert marker.exists() is advise_runs
