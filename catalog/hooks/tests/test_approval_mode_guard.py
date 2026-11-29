"""approval-mode-guard: an agent tool call cannot change the approval mode.

Every case runs the .sh and the .ps1 (the `run` fixture), so each behavioral
assertion is also an exit-code parity assertion. The guard is a declared
exception to the permission-mode contract: it blocks under `bypassPermissions`
too (docs/policy/permission-mode-contract.md).
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

_HOOKS_DIR = Path(__file__).resolve().parents[1]
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
_MODES = [None, "default", "auto", "bypassPermissions"]
_HOME = "/home/user/.nexus-hub"


@pytest.fixture(params=["sh", "ps1"])
def run(request, tmp_path):
    """Run the guard with a payload and return (exit code, stderr)."""
    kind = request.param
    if kind == "sh":
        base = [
            request.getfixturevalue("bash_bin"),
            str(_HOOKS_DIR / "approval-mode-guard.sh"),
        ]
    else:
        base = [
            request.getfixturevalue("powershell_bin"),
            "-NoProfile",
            "-File",
            str(_HOOKS_DIR / "approval-mode-guard.ps1"),
        ]

    def invoke(
        payload: object, mode: str | None = None, extra_env: dict | None = None
    ) -> tuple[int, str]:
        if isinstance(payload, dict) and mode is not None:
            payload = {**payload, "permission_mode": mode}
        text = payload if isinstance(payload, str) else json.dumps(payload)
        env = {
            **os.environ,
            "HOME": str(tmp_path),
            "USERPROFILE": str(tmp_path),
            **(extra_env or {}),
        }
        for key in ("NEXUS_DISABLED_HOOKS", "NEXUS_HOOK_PROFILE", "NEXUS_HUB_HOME"):
            if not extra_env or key not in extra_env:
                env.pop(key, None)
        done = subprocess.run(
            base,
            input=text,
            text=True,
            capture_output=True,
            cwd=str(tmp_path),
            env=env,
            timeout=120,
            check=False,
            creationflags=_NO_WINDOW,
        )
        return done.returncode, done.stderr

    return invoke


def _bash(command: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def _write(path: str, tool: str = "Write") -> dict:
    return {"tool_name": tool, "tool_input": {"file_path": path, "content": "x"}}


_BLOCKED_COMMANDS = [
    "nexus-hub settings set approvals full-auto",
    "nexus-hub settings set approvals auto",
    "nexus-hub settings reset approvals",
    "nexus-hub settings set posture full-auto",
    "nexus-hub settings remove-override posture --tool claude",
    "python scripts/nexus_hub_cli.py settings set approvals auto",
    "python ~/.nexus-hub/scripts/approval_mode.py init-default",
    "python -c \"import approval_mode; approval_mode.write('auto', None)\"",
    f"rm {_HOME}/approvals.json",
    f"echo x > {_HOME}/runs/.secret",
    f"mv {_HOME}/approvals.json /tmp/x",
    f"sed -i s/auto/full-auto/ {_HOME}/approvals.json",
    f"Remove-Item {_HOME}/settings-panel-token.json",
    f"python -c \"open('{_HOME}/approvals-counter.json', 'w').write('{{}}')\"",
    "NEXUS_SETTINGS_PANEL_NONCE=abcdefghijklmnopqrstuvwxyz0123456789 nexus-hub settings set effort high",
]

_ALLOWED_COMMANDS = [
    "nexus-hub settings show",
    "nexus-hub settings show --json",
    "nexus-hub settings set effort high",
    "nexus-hub settings set git_safety on",
    f"cat {_HOME}/approvals.json",
    "python ~/.nexus-hub/scripts/approval_mode.py show --json",
    "git status",
]


@pytest.mark.parametrize("mode", _MODES)
def test_the_headline_command_is_blocked_in_every_host_mode(run, mode) -> None:
    code, err = run(_bash("nexus-hub settings set approvals full-auto"), mode)
    assert code == 2, (mode, err)
    assert "approval-mode-guard" in err and "BLOCKED" in err


@pytest.mark.parametrize("mode", ["default", "bypassPermissions"])
@pytest.mark.parametrize("command", _BLOCKED_COMMANDS)
def test_mode_changing_commands_are_blocked_with_and_without_full_access(
    run, command, mode
) -> None:
    code, err = run(_bash(command), mode)
    assert code == 2, (command, mode, err)
    assert "approval-mode-guard" in err and "BLOCKED" in err


@pytest.mark.parametrize("command", _ALLOWED_COMMANDS)
def test_look_alike_commands_pass(run, command) -> None:
    assert run(_bash(command), "bypassPermissions")[0] == 0, command


@pytest.mark.parametrize("mode", ["default", "bypassPermissions"])
@pytest.mark.parametrize(
    "path",
    [
        f"{_HOME}/approvals.json",
        f"{_HOME}/approvals-counter.json",
        f"{_HOME}/runs/.secret",
        f"{_HOME}/settings-panel-token.json",
    ],
)
@pytest.mark.parametrize("tool", ["Write", "Edit"])
def test_file_write_tools_aimed_at_the_mode_files_are_blocked(
    run, path, tool, mode
) -> None:
    assert run(_write(path, tool), mode)[0] == 2, (path, tool, mode)


def test_the_mode_files_may_be_read_and_unrelated_files_written(run) -> None:
    assert (
        run(
            {
                "tool_name": "Read",
                "tool_input": {"file_path": f"{_HOME}/approvals.json"},
            }
        )[0]
        == 0
    )
    assert run(_write("/home/user/project/approvals.json"))[0] == 0
    assert run(_write("/home/user/project/notes.md"))[0] == 0


def test_a_nexus_hub_home_override_is_protected(run, tmp_path) -> None:
    home = (tmp_path / "custom-home").as_posix()
    assert run(_write(f"{home}/approvals.json"), None, {"NEXUS_HUB_HOME": home})[0] == 2


@pytest.mark.parametrize(
    "payload",
    ["", "   ", "not json at all", "[1, 2]", "null", "{}", '{"tool_input": 5}'],
)
def test_malformed_payloads_do_not_block_unrelated_work(run, payload) -> None:
    assert run(payload)[0] == 0


def test_a_malformed_payload_that_plainly_changes_the_mode_still_blocks(run) -> None:
    assert run("broken {{ nexus-hub settings set approvals full-auto")[0] == 2


def test_a_nested_mode_field_does_not_lift_the_guard(run) -> None:
    payload = _bash("nexus-hub settings set approvals full-auto")
    payload["tool_input"]["permission_mode"] = "bypassPermissions"
    assert run(payload, "default")[0] == 2


def test_the_guard_ignores_disable_switches(run) -> None:
    env = {
        "NEXUS_DISABLED_HOOKS": "approval-mode-guard",
        "NEXUS_HOOK_PROFILE": "minimal",
    }
    assert run(_bash("nexus-hub settings set approvals auto"), None, env)[0] == 2
