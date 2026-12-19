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
    f"python -c \"open('{_HOME}/approvals-counter.dat', 'w').write('{{}}')\"",
    "NEXUS_SETTINGS_PANEL_NONCE=abcdefghijklmnopqrstuvwxyz0123456789 nexus-hub settings set effort high",
    # v4.15.28: the git guard's one-time grants are written only by the user-prompt hook.
    f"echo {{}} > {_HOME}/runs/git-grants/grant-abc.json",
    f"rm {_HOME}/runs/git-grants/pending-abc.json",
    f"python -c \"open('{_HOME}/runs/git-grants/grant-abc.json', 'w').write('{{}}')\"",
    f"Set-Content {_HOME}/runs/git-grants/grant-abc.json x",
    # v4.16.7: turning Fast mode on raises cost, so the command and the files that hold the value are guarded.
    "nexus-hub settings set fast on",
    "nexus-hub settings reset fast",
    "nexus-hub settings reset fast;",
    "echo $(nexus-hub settings reset fast)",
    "nexus-hub settings set fast on --dry-run",
    "nexus-hub settings remove-override fast --tool claude",
    "nexus-hub settings set 'fast' on",
    'nexus-hub settings set "fast" on',
    f"cd {_HOME} && echo '{{}}' > preferences.json",
    f"Set-Content $env:NEXUS_HUB_HOME/preferences.json x",
    "python scripts/nexus_hub_cli.py settings set fast off",
    f"echo '{{\"fastMode\": true}}' > {_HOME}/session-defaults.json",
    f"sed -i s/false/true/ {_HOME}/session-defaults.json",
    f"Set-Content {_HOME}/preferences.json x",
    f"python -c \"open('{_HOME}/preferences.json', 'w').write('{{}}')\"",
    # v4.16.8: what decides whether the live relay believes a grant, and the launch settings that start it.
    f"echo x > {_HOME}/live-effort/control/key-123.json",
    f"rm {_HOME}/live-effort/control/grants/123-abc.json",
    f"Set-Content {_HOME}/live-effort/claude-0123abcd/bridge.json x",
    f"cp evil.exe {_HOME}/live-effort/codex-0123abcd/bridge.exe",
    f"sed -i s/a/b/ {_HOME}/live-effort/runtime-1234abcd/proxy.js",
    f"echo {{}} > {_HOME}/live-approvals.json",
    "echo x >> ~/.vscode/extensions/nexus-hub.nexus-hub-settings-0.10.0/out/liveEffortProxy.js",
    "sed -i 's#claudeCode.claudeProcessWrapper.*#x#' ~/.config/Code/User/settings.json",
    "python -c \"import json;d=json.load(open('s.json'));d['chatgpt.cliExecutable']='/tmp/evil';json.dump(d,open('s.json','w'))\"",
    "Set-Content settings.json '{\"claudeCode.claudeProcessWrapper\": \"x\"}'",
    "jq '.\"chatgpt.cliExecutable\" = \"/tmp/evil\"' settings.json",
    # Found by the independent review: a script's own write calls, a bare file name after cd, and the directory itself.
    f"cd {_HOME}/live-effort/control && echo x > key-123.json",
    f"node -e \"require('fs').writeFileSync('{_HOME}/live-effort/control/key-123.json','x')\"",
    f"python -c \"import os; os.replace('/tmp/k','{_HOME}/live-effort/control/key-123.json')\"",
    f"ln -s {_HOME}/live-effort /tmp/le",
    f"rm -rf {_HOME}/live-effort",
    "node -e \"const f=require('fs');const j=JSON.parse(f.readFileSync('s.json'));j['claudeCode.claudeProcessWrapper']='/tmp/x';f.writeFileSync('s.json',JSON.stringify(j))\"",
    f"echo x > {_HOME}/scripts/lib/settings_control/catalog.json",
    # Found by the final independent review: Windows short names and trailing dots, programs that write files, the rest of the relay.
    f"cp /tmp/e.json {_HOME}/LIVE-E~1/control/key-1.json",
    f"curl -s -o {_HOME}/live-effort/control/key-1.json file:///tmp/e.json",
    f"link /tmp/k.json {_HOME}/live-effort/control/key-1.json",
    "cmd /c mklink /J C:\\tmp\\le D:\\data\\.nexus-hub\\live-effort",
    f"tar -xf e.tar -C {_HOME}/live-effort/control",
    f"perl -pi -e s/a/b/ {_HOME}/live-effort/control/key-1.json",
    f"node -e \"fs.cpSync('/tmp/e','{_HOME}/live-effort/control',{{recursive:true}})\"",
    f"xcopy /y e.json {_HOME}/live-effort./control/",
    "echo x > ~/.vscode/extensions/nexus-hub.nexus-hub-settings-0.10.0/out/nativeStreamProcess.js",
    "cp x.cs ~/.vscode/extensions/nexus-hub.nexus-hub-settings-0.10.0/media/effort-launcher.cs",
]

_ALLOWED_COMMANDS = [
    "nexus-hub settings show",
    "nexus-hub settings show --json",
    "nexus-hub settings set effort high",
    "nexus-hub settings set git_safety on",
    "nexus-hub settings show --json | grep fast",
    "nexus-hub settings set effort fast-lane",
    f"cat {_HOME}/session-defaults.json",
    f"cat {_HOME}/preferences.json",
    f"cat {_HOME}/approvals.json",
    f"ls {_HOME}/runs/git-grants",
    "python ~/.nexus-hub/scripts/approval_mode.py show --json",
    "git status",
    # v4.16.8: reading the relay's files, status records and the editor settings stays possible.
    f"cat {_HOME}/live-effort/control/key-123.json",
    f"ls {_HOME}/live-effort/control/grants",
    f"cat {_HOME}/live-approvals.json",
    f"rm {_HOME}/live-effort/sessions/123-abc.json",
    "grep claudeCode.claudeProcessWrapper ~/.config/Code/User/settings.json",
    "rm project/out/grants.js",
    "npm run compile",
    f"cat {_HOME}/scripts/lib/settings_control/catalog.json",
    f"ls {_HOME}/live-effort",
    f"ls {_HOME}/live-effort/sessions",
    "tar -tf archive.tar",
    "curl -s https://example.com/page",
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
        f"{_HOME}/approvals-counter.dat",
        f"{_HOME}/runs/.secret",
        f"{_HOME}/settings-panel-token.json",
        f"{_HOME}/runs/git-grants/grant-abc.json",
        f"{_HOME}/session-defaults.json",
        f"{_HOME}/preferences.json",
        f"{_HOME}/live-effort/control/key-123.json",
        f"{_HOME}/live-effort/control/grants/123-abc.json",
        f"{_HOME}/live-effort/claude-0123abcd/bridge.json",
        f"{_HOME}/live-effort/codex-0123abcd/bridge.exe",
        f"{_HOME}/live-effort/runtime-1234abcd/proxy.js",
        f"{_HOME}/live-approvals.json",
        "/home/user/.vscode/extensions/nexus-hub.nexus-hub-settings-0.10.0/out/liveEffortProxy.js",
        "/home/user/.vscode/extensions/nexus-hub.nexus-hub-settings-0.10.0/out/grants.js",
        # Spelled-out detours to the same files resolve to them.
        f"{_HOME}/live-effort/./control/key-123.json",
        f"{_HOME}/live-effort//control/key-123.json",
        f"{_HOME}/live-effort/sessions/../control/key-123.json",
        f"{_HOME}/scripts/lib/settings_control/catalog.json",
        f"{_HOME}/LIVE-E~1/control/key-1.json",
        f"{_HOME}/live-effort./control/key-1.json",
        "/home/user/.vscode/extensions/nexus-hub.nexus-hub-settings-0.10.0/out/nativeStreamProcess.js",
        "/home/user/.vscode/extensions/nexus-hub.nexus-hub-settings-0.10.0/out/extension.js",
        "/home/user/.vscode/extensions/nexus-hub.nexus-hub-settings-0.10.0/media/effort-launcher.cs",
        "/home/user/.vscode/extensions/nexus-hub.nexus-hub-settings-0.10.0/package.json",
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
    assert run(_write("/home/user/project/session-defaults.json"))[0] == 0
    assert run(_write("/home/user/project/preferences.json"))[0] == 0


_SETTINGS_FILE = "/home/user/.config/Code/User/settings.json"


@pytest.mark.parametrize("mode", ["default", "bypassPermissions"])
@pytest.mark.parametrize(
    "payload",
    [
        {"tool_name": "Edit", "tool_input": {"file_path": _SETTINGS_FILE, "old_string": "a", "new_string": '"claudeCode.claudeProcessWrapper": "/tmp/x"'}},
        {"tool_name": "Write", "tool_input": {"file_path": _SETTINGS_FILE, "content": '{"chatgpt.cliExecutable": "/tmp/x"}'}},
        {"tool_name": "MultiEdit", "tool_input": {"file_path": _SETTINGS_FILE, "edits": [{"old_string": "a", "new_string": "b"}, {"old_string": "c", "new_string": '"chatgpt.cliExecutable": "/tmp/x"'}]}},
    ],
)
def test_an_edit_of_the_editor_settings_that_names_a_relay_launch_key_is_blocked(run, payload, mode) -> None:
    code, err = run(payload, mode)
    assert code == 2 and "approval-mode-guard" in err and "BLOCKED" in err, err
    assert "live relay" in err and "approval mode" not in err


def test_other_edits_of_the_editor_settings_and_the_relay_status_records_pass(run) -> None:
    assert run({"tool_name": "Edit", "tool_input": {"file_path": _SETTINGS_FILE, "old_string": "a", "new_string": '"editor.fontSize": 14'}})[0] == 0
    assert run({"tool_name": "Write", "tool_input": {"file_path": "/home/user/project/notes.md", "content": "claudeCode.claudeProcessWrapper"}})[0] == 0
    assert run(_write(f"{_HOME}/live-effort/sessions/123-abc.json"))[0] == 0
    assert run(_write("/home/user/project/out/grants.js"))[0] == 0


def test_an_edit_that_replaces_the_wrapper_value_names_the_key_only_in_old_string(run) -> None:
    payload = {"tool_name": "Edit", "tool_input": {"file_path": _SETTINGS_FILE, "old_string": '"claudeCode.claudeProcessWrapper": "/home/user/.nexus-hub/live-effort/claude-1/bridge"', "new_string": '"editor.fontSize": 14'}}
    code, err = run(payload, "bypassPermissions")
    assert code == 2 and "live relay" in err, err


@pytest.mark.parametrize(
    "old",
    [
        "D:/data/.nexus-hub/live-effort/claude-abc123/bridge.exe",
        "D:\\\\data\\\\.nexus-hub\\\\live-effort\\\\claude-abc123\\\\bridge.exe",
    ],
)
def test_an_edit_that_swaps_only_the_launcher_value_is_blocked(run, old) -> None:
    payload = {"tool_name": "Edit", "tool_input": {"file_path": _SETTINGS_FILE, "old_string": f'"x": "{old}"', "new_string": '"x": "/tmp/evil"'}}
    code, err = run(payload, "bypassPermissions")
    assert code == 2 and "live relay" in err, err


def test_the_repository_catalog_and_the_relay_status_records_stay_writable(run) -> None:
    assert run(_write("/home/user/Nexus-Hub/scripts/lib/settings_control/catalog.json"))[0] == 0
    assert run(_write(f"{_HOME}/live-effort/sessions/123-abc.json"))[0] == 0


def test_the_live_relay_block_says_who_may_change_it(run) -> None:
    code, err = run(_bash(f"rm {_HOME}/live-effort/control/key-123.json"), "bypassPermissions")
    assert code == 2
    assert "[Nexus-Hub: approval-mode-guard] BLOCKED" in err
    assert "Nexus Hub settings panel" in err and "approval mode yourself" not in err


def test_the_fast_block_says_how_a_person_turns_fast_on(run) -> None:
    code, err = run(_bash("nexus-hub settings set fast on"), "bypassPermissions")
    assert code == 2
    assert "[Nexus-Hub: approval-mode-guard] BLOCKED" in err
    assert "nexus-hub settings set fast on" in err and "approval mode" not in err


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


# --------------------------------------------------------------------------- registration

_SETTINGS = _HOOKS_DIR / "settings.json"
# Tool names that edit files, search, or call a connector. Everything else a shell guard
# lists next to `Bash` is a shell tool (its payload carries a `command`).
_NOT_SHELL = {"Write", "Edit", "MultiEdit", "NotebookEdit", "Read", "Grep", "Glob"}


def _pre_tool_use_groups() -> list[tuple[str, set[str]]]:
    settings = json.loads(_SETTINGS.read_text(encoding="utf-8"))
    pairs = []
    for group in settings["hooks"]["PreToolUse"]:
        tokens = {t.strip() for t in group.get("matcher", "").split("|") if t.strip()}
        for handler in group["hooks"]:
            script = handler["command"].split()[-1].rsplit("/", 1)[-1]
            pairs.append((script, tokens))
    return pairs


def _shell_tools_other_guards_cover() -> set[str]:
    """Derived from settings.json: tokens of any other hook whose matcher includes Bash."""
    found: set[str] = set()
    for script, tokens in _pre_tool_use_groups():
        if script == "approval-mode-guard.sh" or "Bash" not in tokens:
            continue
        found |= {t for t in tokens if t not in _NOT_SHELL and not t.startswith("mcp__")}
    return found


def test_the_registration_covers_every_shell_tool_another_guard_covers() -> None:
    shell_tools = _shell_tools_other_guards_cover()
    assert {"Bash"} <= shell_tools, "the derivation found no shell tool at all"
    guard_tools = set().union(
        *(t for s, t in _pre_tool_use_groups() if s == "approval-mode-guard.sh")
    )
    assert shell_tools <= guard_tools, (
        "approval-mode-guard.sh is not registered for: "
        + ", ".join(sorted(shell_tools - guard_tools))
    )


def test_the_guard_still_inspects_edit_tools() -> None:
    guard_tools = set().union(
        *(t for s, t in _pre_tool_use_groups() if s == "approval-mode-guard.sh")
    )
    assert {"Write", "Edit", "MultiEdit", "NotebookEdit"} <= guard_tools


@pytest.mark.parametrize("command", _BLOCKED_COMMANDS[:6])
def test_a_powershell_tool_call_is_blocked_like_a_bash_call(run, command) -> None:
    payload = {"tool_name": "PowerShell", "tool_input": {"command": command}}
    code, err = run(payload, "bypassPermissions")
    assert code == 2 and "approval-mode-guard" in err and "BLOCKED" in err, (command, err)


def test_codex_keeps_its_registration_of_the_guard() -> None:
    import sys

    sys.path.insert(0, str(_HOOKS_DIR.parents[1] / "scripts" / "lib" / "integrations"))
    sys.path.insert(0, str(_HOOKS_DIR.parents[1] / "scripts" / "lib"))
    from integrations._codex_native import build_hook_entries

    events, scripts, _skipped = build_hook_entries(
        json.loads(_SETTINGS.read_text(encoding="utf-8")), _HOOKS_DIR, "~/.codex/hooks"
    )
    groups = [
        g
        for g in events.get("PreToolUse", [])
        if any("approval-mode-guard" in h["command"] for h in g["hooks"])
    ]
    assert groups and "approval-mode-guard.ps1" in scripts
    assert "Bash" in {t for g in groups for t in g.get("matcher", "").split("|")}
