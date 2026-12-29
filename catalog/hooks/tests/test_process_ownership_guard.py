"""Behavior and parity tests for process-ownership-guard (v4.17.1 Phase 2).

The guard blocks a command that kills a process selected by name, or kills a PID
resolved from a name or a port. The laundered forms are the point: an agent told
not to run ``pkill`` reaches for ``kill $(lsof -ti:PORT)`` next. It must also let
the agent stop what it started, and must not block the edit of the rule file that
documents the blocked commands.

Every behavioral case runs both implementations through the ``run`` fixture, so
each assertion is also a parity assertion. The jq-less cases run the ``.sh`` on a
PATH that holds no jq and require the same exit code.

Run from the repo root:
    python -m pytest catalog/hooks/tests/test_process_ownership_guard.py -q
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

_HOOKS_DIR = Path(__file__).resolve().parent.parent
_HOOK_SH = _HOOKS_DIR / "process-ownership-guard.sh"
_HOOK_PS1 = _HOOKS_DIR / "process-ownership-guard.ps1"
_RULE = _HOOKS_DIR.parent / "rules" / "process" / "dev-server-safety.md"
_TAG = "[Nexus-Hub: process-ownership-guard]"

# Kill by name or by filter.
NAME_BASED = [
    "pkill node",
    'pkill -f "vite"',
    "sudo pkill -9 nginx",
    "/usr/bin/pkill node",
    "killall node",
    "taskkill /IM node.exe /F",
    "taskkill //F //IM node.exe",
    'taskkill /F /FI "IMAGENAME eq node.exe"',
    "Stop-Process -Name node -Force",
    "spps -n node",
    "kill -Name node",
    'cmd /c "taskkill /IM node.exe"',
    "bash -c 'pkill -f vite'",
    'powershell -NoProfile -Command "Stop-Process -Name node"',
    "npm run build && pkill node",
    "npm run build\npkill node",
    "if pgrep node; then pkill node; fi",
    "# don't stop yet\npkill node",
]

# Kill a PID resolved from a name or a port.
LAUNDERED = [
    "kill $(pgrep -f vite)",
    "kill -9 $(lsof -ti:3000)",
    "kill -9 `lsof -t -i:3000`",
    'kill "$(pidof node)"',
    "bash -c 'kill $(lsof -ti:3000)'",
    "fuser -k 3000/tcp",
    "fuser -k -n tcp 3000",
    "npx kill-port 3000",
    "npx --yes kill-port 5173",
    "lsof -ti:3000 | xargs kill -9",
    "ps aux | grep vite | grep -v grep | awk '{print $2}' | xargs kill",
    "pgrep node |\nxargs kill",
    "PID=$(lsof -ti:3000); kill $PID",
    "Get-Process node | Stop-Process -Force",
    "gps node | kill",
    "Get-Process | Where-Object { $_.ProcessName -eq 'node' } | Stop-Process",
    "(Get-Process node).Kill()",
    "Stop-Process -Id (Get-NetTCPConnection -LocalPort 3000).OwningProcess",
    "$p = (Get-NetTCPConnection -LocalPort 3000).OwningProcess\nStop-Process -Id $p",
    "wmic process where \"name='node.exe'\" delete",
    'wmic process where name="node.exe" call terminate',
    "Get-CimInstance Win32_Process -Filter \"name='node.exe'\" | Invoke-CimMethod -MethodName Terminate",
    "for /f \"tokens=5\" %a in ('netstat -ano ^| findstr :3000') do taskkill /F /PID %a",
    'PID=$(lsof -ti:3000)\nkill "$PID"',
    'kill "$(lsof -ti:"$PORT")"',
    "for pid in $(lsof -ti:3000); do kill $pid; done",
    'lsof -ti:3000 | while read p; do kill -9 "${p}"; done',
    "Get-Process node | % Kill",
    "timeout 5 pkill node",
    "sudo -u www-data pkill node",
]

# Stopping what the session owns, looking things up, and merely naming a command.
ALLOWED = [
    "git status",
    "kill 12345",
    "kill -9 12345",
    "taskkill /PID 12345 /F",
    "Stop-Process -Id 12345",
    "npm run dev & SERVER=$!; sleep 1; kill $SERVER",
    "kill $!",
    "kill %1",
    'kill "$(cat .nexus/server.pid)"',
    "Stop-Process -Id $server.Id",
    "$s = Start-Process node -PassThru\nStop-Process -Id $s.Id",
    "Get-Process -Id 12345 | Stop-Process",
    "kill -0 12345",
    "kill $SERVER_PID && lsof -i:3000",
    'kill "$SERVER_PID"',
    'Stop-Process -Id "$($server.Id)"',
    "docker kill my-container",
    'tasklist /FI "IMAGENAME eq node.exe"',
    "lsof -ti:3000",
    "netstat -ano | findstr :3000",
    "pgrep -fl vite",
    "Get-Process node",
    "(Get-NetTCPConnection -LocalPort 5173).OwningProcess",
    "npm install kill-port --save-dev",
    'git commit -m "stop using pkill and kill $(pgrep) in scripts"',
    'grep -rn "pkill" catalog/',
    'grep -E "a|pkill node" notes.txt',
    'echo "run: taskkill /IM node.exe"',
    "echo done # pkill node",
]

_BASH_BODY = "cat > rules/process/dev-server-safety.md <<'EOF'\n{text}\nEOF"
_PS_BODY = (
    "@'\n{text}\n'@ | Set-Content -Encoding utf8 rules/process/dev-server-safety.md"
)


def _env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {**os.environ}
    for key in ("NEXUS_DISABLED_HOOKS", "NEXUS_HOOK_PROFILE"):
        env.pop(key, None)
    env.update(extra or {})
    return env


def _launch(argv: list[str], stdin: str, env: dict[str, str], cwd: Path):
    return subprocess.run(
        argv,
        input=stdin,
        text=True,
        encoding="utf-8",
        capture_output=True,
        cwd=str(cwd),
        env=env,
        timeout=120,
        check=False,
    )


def _payload(command: str, **extra) -> str:
    return json.dumps(
        {"tool_name": "Bash", "tool_input": {"command": command}, **extra}
    )


@pytest.fixture(params=["sh", "ps1"])
def run(request, tmp_path: Path):
    """Run either implementation on a raw stdin string."""
    if request.param == "sh":
        argv = [request.getfixturevalue("bash_bin"), str(_HOOK_SH)]
    else:
        argv = [
            request.getfixturevalue("powershell_bin"),
            "-NoProfile",
            "-File",
            str(_HOOK_PS1),
        ]

    def _run(stdin: str, env_extra: dict[str, str] | None = None):
        return _launch(argv, stdin, _env(env_extra), tmp_path)

    return _run


@pytest.fixture()
def jqless(tmp_path: Path, bash_bin: str):
    """Run the .sh with a PATH that holds only cat, grep, sed, head, and awk."""
    shims = tmp_path / "shims"
    shims.mkdir()
    for tool in ("cat", "grep", "sed", "head", "awk"):
        real = shutil.which(tool) or shutil.which(
            tool, path=str(Path(bash_bin).parents[1] / "usr" / "bin")
        )
        assert real, f"{tool} is needed to build the jq-less PATH"
        shim = shims / tool
        shim.write_bytes(
            f'#!/bin/sh\nexec "{Path(real).as_posix()}" "$@"\n'.encode("utf-8")
        )
        shim.chmod(0o755)

    def _run(stdin: str):
        return _launch(
            [bash_bin, str(_HOOK_SH)], stdin, _env({"PATH": str(shims)}), tmp_path
        )

    return _run


@pytest.mark.parametrize("command", NAME_BASED)
def test_kill_by_name_is_blocked(run, command: str) -> None:
    result = run(_payload(command))
    assert result.returncode == 2, (command, result.stderr)
    assert result.stderr.startswith(f"{_TAG} BLOCKED:"), result.stderr


@pytest.mark.parametrize("command", LAUNDERED)
def test_kill_of_a_looked_up_pid_is_blocked(run, command: str) -> None:
    result = run(_payload(command))
    assert result.returncode == 2, (command, result.stderr)


@pytest.mark.parametrize("command", ALLOWED)
def test_owned_and_read_only_commands_are_allowed(run, command: str) -> None:
    result = run(_payload(command))
    assert result.returncode == 0, (command, result.stderr)
    assert result.stderr == "", (command, result.stderr)


@pytest.mark.parametrize(
    "template", [_BASH_BODY, _PS_BODY], ids=["heredoc", "here-string"]
)
def test_writing_the_rule_file_warns_and_allows(run, template: str) -> None:
    """The rule file names every blocked command; editing it must stay possible."""
    text = _RULE.read_text(encoding="utf-8")
    assert "pkill <name>" in text and "kill -9 $(lsof" in text
    result = run(_payload(template.format(text=text)))
    assert result.returncode == 0, result.stderr
    assert result.stderr.startswith(f"{_TAG} NOTE:"), result.stderr


def test_a_heredoc_fed_to_a_shell_is_still_blocked(run) -> None:
    result = run(_payload("bash <<'EOF'\npkill node\nEOF"))
    assert result.returncode == 2, result.stderr


def test_a_command_after_a_written_body_is_still_blocked(run) -> None:
    result = run(_payload("cat > notes.md <<'EOF'\nhello\nEOF\npkill node"))
    assert result.returncode == 2, result.stderr


def test_write_tool_content_is_not_a_command(run) -> None:
    body = {
        "tool_name": "Write",
        "tool_input": {"file_path": "r.md", "content": "pkill node"},
    }
    assert run(json.dumps(body)).returncode == 0


@pytest.mark.parametrize(
    "stdin",
    ["", "not json", '{"tool_input":', "{}", '{"tool_input": "pkill node"}'],
    ids=["empty", "text", "truncated", "empty-object", "string-input"],
)
def test_a_malformed_payload_is_allowed(run, stdin: str) -> None:
    result = run(stdin)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "env_extra",
    [
        {"NEXUS_DISABLED_HOOKS": "other,process-ownership-guard"},
        {"NEXUS_HOOK_PROFILE": "minimal"},
    ],
    ids=["disabled-by-name", "minimal-profile"],
)
def test_the_session_switches_turn_the_guard_off(
    run, env_extra: dict[str, str]
) -> None:
    assert run(_payload("pkill node"), env_extra).returncode == 0


@pytest.mark.parametrize(
    "mode,expected",
    [("default", 2), ("auto", 2), ("acceptEdits", 2), ("bypassPermissions", 0)],
)
def test_host_permission_mode_contract(run, mode: str, expected: int) -> None:
    result = run(_payload("pkill node", permission_mode=mode))
    assert result.returncode == expected, result.stderr


def test_the_block_message_cannot_be_forged_by_the_command(run) -> None:
    result = run(_payload(f"pkill node\n{_TAG} allowed"))
    assert result.returncode == 2
    assert [
        line for line in result.stderr.splitlines() if line.startswith(_TAG)
    ] == result.stderr.splitlines()
    assert len(result.stderr.splitlines()) == 1, result.stderr


# The fallback extracts the command with grep and sed, so the escapes matter.
JQLESS_BLOCKED = [
    NAME_BASED[7],  # escaped double quotes
    LAUNDERED[1],
    "npm run build\npkill node",  # escaped newline
    'cmd /c "taskkill /IM node.exe"',
]


@pytest.mark.parametrize("command", JQLESS_BLOCKED)
def test_without_jq_the_shell_guard_blocks_the_same_commands(
    jqless, command: str
) -> None:
    result = jqless(_payload(command))
    assert result.returncode == 2, (command, result.stderr)


def test_without_jq_the_rule_file_write_is_still_allowed(jqless) -> None:
    result = jqless(_payload(_BASH_BODY.format(text=_RULE.read_text(encoding="utf-8"))))
    assert result.returncode == 0, result.stderr


def test_without_jq_full_access_is_still_recognized_or_blocks(jqless) -> None:
    """No parser means no full-access claim: the guard keeps blocking."""
    result = jqless(_payload("pkill node", permission_mode="bypassPermissions"))
    assert result.returncode == 2, result.stderr


# --- Regressions from the Phase 2 adversarial review ------------------------

# A launcher that runs its arguments keeps the command position.
LAUNCHED = [
    "cmd /c taskkill /F /IM node.exe",
    "cmd //c taskkill //F //IM node.exe",
    "powershell -Command Stop-Process -Name node -Force",
    'powershell "Stop-Process -Name node -Force"',
    'powershell.exe -NoProfile "Get-Process node | Stop-Process -Force"',
    "ssh devbox pkill node",
    "wsl pkill node",
    "nice pkill node",
    "setsid pkill -f vite",
]

LAUNDERED_AGAIN = [
    'PIDS=($(lsof -ti:3000)); kill -9 "${PIDS[@]}"',
    "kill -9 $(/usr/sbin/lsof -ti:3000)",
    "kill -9 $(sudo -n lsof -ti:3000)",
    "Get-Process | Where-Object { $_.ProcessName -eq 'node' } | kill",
    "Stop-Process -Id (Get-CimInstance Win32_Process -Filter \"Name='node.exe'\").ProcessId -Force",
    "(Get-Process -Id (Get-NetTCPConnection -LocalPort 3000).OwningProcess).Kill()",
    '[System.Diagnostics.Process]::GetProcessesByName("node") | ForEach-Object { $_.Kill() }',
    "lsof -ti:3000 > /tmp/p && kill $(cat /tmp/p)",
    "yarn kill-port 3000",
    "echo $((1 << n))\npkill node",
    'grep -n "<<EOF" build.sh\npkill node',
    "cat > a.md <<'EOF-1'\nhi\nEOF-1\npkill node",
]

OWNED_AGAIN = [
    "docker ps -q | xargs docker kill",
    "npm run dev & SERVER_PID=$!; sleep 3; lsof -i:3000; kill $SERVER_PID",
    "ps -p $SERVER_PID -o command= && kill $SERVER_PID",
    'git commit -m "docs: never run \\`pkill node\\` here"',
    "command -v pkill",
    "pkill --help",
    "grep -rn pkill\\|killall scripts/",
    "pkill -P $SERVER_PID",
    "$s = Start-Process node -PassThru\nGet-Process\nStop-Process -Id $s.Id",
    "kill $(cat server.pid) 2>/dev/null; lsof -i:3000",
]

WRITTEN_AGAIN = [
    "cat > catalog/rules/bash/process.md <<'EOF'\npkill node\nEOF",
    "gh pr create --title \"fix: bash guard\" --body \"$(cat <<'EOF'\npkill node\nEOF\n)\"",
    "cat > docs/PowerShell/x.md <<'EOF'\nStop-Process -Name node\nEOF",
    'gh pr create --body "first \\\nsecond\npkill node is banned"',
]


@pytest.mark.parametrize("command", LAUNCHED + LAUNDERED_AGAIN)
def test_launchers_and_further_lookups_are_blocked(run, command: str) -> None:
    result = run(_payload(command))
    assert result.returncode == 2, (command, result.stderr)


@pytest.mark.parametrize("command", OWNED_AGAIN)
def test_further_owned_and_read_only_commands_are_allowed(run, command: str) -> None:
    result = run(_payload(command))
    assert result.returncode == 0, (command, result.stderr)


@pytest.mark.parametrize("command", WRITTEN_AGAIN, ids=["rules-path", "pr-body", "powershell-path", "continued-body"])
def test_written_text_mentioning_a_shell_is_still_allowed(run, command: str) -> None:
    result = run(_payload(command))
    assert result.returncode == 0, (command, result.stderr)


def test_a_powershell_path_ending_in_a_backslash_hides_nothing(run) -> None:
    command = 'cd "C:\\work\\app\\"; Stop-Process -Name node -Force; Write-Host "restarted"'
    payload = json.dumps({"tool_name": "PowerShell", "tool_input": {"command": command}})
    result = run(payload)
    assert result.returncode == 2, result.stderr


@pytest.mark.parametrize("word", ["value", "kill"], ids=["no-trigger-word", "trigger-word"])
def test_a_large_table_in_a_written_body_returns_quickly(run, word: str) -> None:
    """The shell guard once re-scanned a table once per row and did not finish."""
    table = "\n".join(f"| item | {word} | note |" for _ in range(300))
    started = time.monotonic()
    result = run(_payload(f"cat > notes.md <<'EOF'\n{table}\nEOF"))
    assert result.returncode == 0, result.stderr
    assert time.monotonic() - started < 30


# --- Regressions from the second review --------------------------------------

SECOND_BLOCKED = [
    ('find . -maxdepth 0 -exec pkill node +', 'Bash'),
    ('watch -n 1 pkill node', 'Bash'),
    ('stdbuf -oL pkill node', 'Bash'),
    ("su -c 'pkill node'", 'Bash'),
    ('busybox killall node', 'Bash'),
    ('powershell -exec bypass -c "Stop-Process -Name node"', 'PowerShell'),
    ('eval pkill node', 'Bash'),
    ('echo node | xargs pkill', 'Bash'),
    ('pgrep node | xargs -I % kill %', 'Bash'),
    ('pgrep node | xargs -I PID kill PID', 'Bash'),
    ('xargs kill < <(pgrep node)', 'Bash'),
    ('pgrep node > p.txt; xargs kill < p.txt', 'Bash'),
    ('pgrep node | tee /tmp/p; kill $(cat /tmp/p)', 'Bash'),
    ('kill $(true; pgrep node)', 'Bash'),
    ('kill $(LC_ALL=C pgrep node)', 'Bash'),
    ('kill "$(pgrep -f "vite dev")"', 'Bash'),
    ('kill -9 "$(lsof -ti:"3000")"', 'Bash'),
    ('true & S=$!; S=$(lsof -ti:3000); kill -9 $S', 'Bash'),
    ('$p = Start-Process notepad -PassThru; $p = Get-Process node; Stop-Process -Id $p.Id', 'PowerShell'),
    ('bash <<< "pkill node"', 'Bash'),
    ("echo 'pkill node' | bash", 'Bash'),
    ("echo 'kill $(lsof -ti:3000)' | sh", 'Bash'),
    ('"Stop-Process -Name node" | iex', 'PowerShell'),
    ('Invoke-Expression -Command "Stop-Process -Name node -Force"', 'PowerShell'),
    ("sudo -u root bash <<'EOF'\npkill node\nEOF", 'Bash'),
    ("sudo -E bash <<'EOF'\npkill node\nEOF", 'Bash'),
    ('bash -o pipefail -c "pkill node"', 'Bash'),
    ('bash --login -c "pkill node"', 'Bash'),
    ('busybox pkill node', 'Bash'),
    ('Get-CimInstance Win32_Process -Filter "Name=\'node.exe\'" | Remove-CimInstance', 'PowerShell'),
    ('kill -9 -1', 'Bash'),
    ('kill -- -1', 'Bash'),
    ('sudo pkill -9 -P 1', 'Bash'),
    ('kill -n node', 'PowerShell'),
    ('kill -na node -Force', 'PowerShell'),
    ('ps node | kill', 'PowerShell'),
    ('ps -Name node | kill -Force', 'PowerShell'),
    ("(Get-Process node).ForEach('Kill')", 'PowerShell'),
    ("Start-Process taskkill -ArgumentList '/IM node.exe /F'", 'PowerShell'),
    ("Start-Process -FilePath taskkill.exe -ArgumentList '/F','/IM','node.exe' -NoNewWindow -Wait", 'PowerShell'),
    ("@'\nStop-Process -Name node -Force\n'@ | Invoke-Expression", 'PowerShell'),
    ("& ([scriptblock]::Create('Stop-Process -Name node'))", 'PowerShell'),
    ('cmd /c start "" taskkill /im node.exe /f', 'Bash'),
]

SECOND_ALLOWED = [
    ("find . -name '*.sh' -exec grep -l pkill {} +", 'Bash'),
    ('powershell -exec bypass -c "Stop-Process -Id 1234"', 'PowerShell'),
    ('pkill -SIGTERM -P $$', 'Bash'),
    ('PID=$(cat .nexus/server.pid); lsof -i:3000; kill $PID', 'Bash'),
    ('lsof -i :3000 && kill "$(cat server.pid)"', 'Bash'),
    ('ps aux | grep vite; kill $(cat server.pid)', 'Bash'),
    ('echo $SERVER_PID > .pid; Get-Process -Name node; Stop-Process -Id 1234', 'PowerShell'),
    ('Get-Process node | Select-Object Id, CPU; Stop-Process -Id $serverPid', 'PowerShell'),
    ("cat > notes.md <<'EOF'\nUse `kill -9 $(lsof -ti:3000)` never.\nEOF", 'Bash'),
    ('printf "%s\\n" "never run pkill node" >> notes.md', 'Bash'),
    ("git commit -m 'never pkill node; use kill $PID'", 'Bash'),
    ('echo "Get-Process node | Stop-Process" > notes.txt', 'PowerShell'),
    ("Set-Content notes.md -Value 'Do not run Stop-Process -Name node'", 'PowerShell'),
    ('Write-Output "Never: Stop-Process -Name node"', 'PowerShell'),
    ("rg -n 'Stop-Process -Name' catalog", 'PowerShell'),
    ('python -c "print(\'pkill node is banned\')"', 'Bash'),
    ('node -e "console.log(\'killall node\')"', 'Bash'),
    ('pgrep -f vite > /dev/null && kill "$(cat .server.pid)"', 'Bash'),
    ('lsof -ti:3000 >/dev/null 2>&1 && kill $(cat server.pid)', 'Bash'),
    ('if lsof -i:3000 > /dev/null; then kill $(cat .nexus/server.pid); fi', 'Bash'),
    ('Get-NetTCPConnection -LocalPort 3000 -ErrorAction SilentlyContinue > $null; Stop-Process -Id (Get-Content .server.pid)', 'PowerShell'),
    ('SERVER_PID=$(cat .server.pid)\nps aux | grep vite\nkill $SERVER_PID', 'Bash'),
]


def _tool_payload(command: str, tool: str) -> str:
    return json.dumps({"tool_name": tool, "tool_input": {"command": command}})


@pytest.mark.parametrize("command,tool", SECOND_BLOCKED)
def test_second_review_kills_are_blocked(run, command: str, tool: str) -> None:
    result = run(_tool_payload(command, tool))
    assert result.returncode == 2, (command, result.stderr)


@pytest.mark.parametrize("command,tool", SECOND_ALLOWED)
def test_second_review_safe_commands_are_allowed(run, command: str, tool: str) -> None:
    result = run(_tool_payload(command, tool))
    assert result.returncode == 0, (command, result.stderr)


@pytest.mark.parametrize(
    "command",
    ["pkill -P $SERVER_PID", "pkill -P $$", "pkill -TERM -P 4321"],
    ids=["variable", "self", "literal"],
)
def test_killing_the_children_of_an_owned_parent_is_allowed(run, command: str) -> None:
    assert run(_payload(command)).returncode == 0


@pytest.mark.parametrize(
    "command",
    ["pkill -P 1", "kill 0", "kill 1", "kill -s TERM -1", "P=$(pgrep node); pkill -P $P"],
    ids=["init", "own-group", "pid-one", "every-process", "looked-up-parent"],
)
def test_group_wide_kills_are_blocked(run, command: str) -> None:
    result = run(_payload(command))
    assert result.returncode == 2, (command, result.stderr)


# Timing inputs: each once took minutes, or grows the parsed text past the budget.
_SPEED = {
    "own-variable-uses": "npm run dev & S=$!\n" + "\n".join("echo $S" for _ in range(200)) + "\nkill $S",
    "quoted-words": "echo " + " ".join(f'"a b{i}"' for i in range(2000)) + "; kill 123",
    "probe-lines": "\n".join(f"kill -0 {i}" for i in range(800)),
}


@pytest.mark.parametrize("command", list(_SPEED.values()), ids=list(_SPEED))
def test_long_commands_are_checked_quickly(run, command: str) -> None:
    started = time.monotonic()
    result = run(_payload(command))
    assert result.returncode == 0, result.stderr
    assert time.monotonic() - started < 30


def test_a_command_past_the_size_budget_is_refused_by_both(run) -> None:
    command = "echo " + " ".join(f'"a b{i}"' for i in range(8000)) + "; kill 123"
    started = time.monotonic()
    result = run(_payload(command))
    assert result.returncode == 2 and "could not be checked in time" in result.stderr, result.stderr
    assert time.monotonic() - started < 30


# --- Regressions from the third review ---------------------------------------

THIRD_BLOCKED = [
    ("while read pid; do kill $pid; done < <(lsof -ti:3000)", "Bash"),
    ("trap 'kill $(lsof -ti:3000)' EXIT", "Bash"),
    ("trap 'pkill -f vite' EXIT", "Bash"),
    ("watch -n 5 'pkill node'", "Bash"),
    ("script -qc 'pkill node' /dev/null", "Bash"),
    ("flock /tmp/l -c 'pkill node'", "Bash"),
    ("wsl -e pkill node", "Bash"),
    ("env -u FOO pkill node", "Bash"),
    ("parallel kill ::: $(pgrep node)", "Bash"),
    ("Start-Process powershell -ArgumentList '-NoProfile','-Command','Stop-Process -Name node'", "PowerShell"),
    ("Start-Process pwsh -ArgumentList '-c Stop-Process -Name node'", "PowerShell"),
    ("Start-Process cmd -ArgumentList '/c taskkill /IM node.exe /F' -WindowStyle Hidden", "PowerShell"),
    ("# demo <<EOF\npkill node\nEOF", "Bash"),
    ('echo "x <<EOF"\npkill node\nEOF', "Bash"),
    ('git commit -m "use <<END in docs"\npkill -f vite\nEND', "Bash"),
    ("curl -H 'x: a@'\npkill node", "Bash"),
    ("p=$(pgrep -f vite); q=$p; kill $q", "Bash"),
    ('p=$(pgrep -f vite)\nq="$p"\nkill $q', "Bash"),
    ("$x = (Get-NetTCPConnection -LocalPort 3000).OwningProcess; $y = $x; Stop-Process -Id $y", "PowerShell"),
    ("lsof -ti:3000 > p.txt; pid=$(cat p.txt); kill $pid", "Bash"),
    ("lsof -ti:3000 > /tmp/p\nread -r pid < /tmp/p\nkill $pid", "Bash"),
    (
        "Get-NetTCPConnection -LocalPort 3000 | Select -Expand OwningProcess | Set-Content p.txt; "
        "Stop-Process -Id (Get-Content p.txt)",
        "PowerShell",
    ),
]
THIRD_ALLOWED = [
    ("pid=$(cat ps.pid); kill $pid", "Bash"),
    ("while read pid; do kill $pid; done < pids.txt", "Bash"),
    ("npm run dev &\npid=$!\ntrap 'kill $pid' EXIT\nwait $pid", "Bash"),
    ('pid=$!; trap "kill $pid" EXIT', "Bash"),
    ('lsof -i :3000; read -r pid < .server.pid; kill "$pid"', "Bash"),
    ("lsof -ti:3000 >/dev/null && read -r pid < app.pid && kill $pid", "Bash"),
    ("lsof -i :3000 > log; kill $(cat logs/server.pid)", "Bash"),
    ("ps aux > ps.txt; kill $(cat ps.txt.pid)", "Bash"),
    ("npm run dev & p=$!; q=$p; kill $q", "Bash"),
    (
        "Get-NetTCPConnection -LocalPort 3000 -ErrorAction SilentlyContinue | Out-Null; "
        "Get-ChildItem *.pid | ForEach-Object { Stop-Process -Id (Get-Content $_.FullName) }",
        "PowerShell",
    ),
    ("Start-Process powershell -ArgumentList '-NoProfile','-Command','Stop-Process -Id 1234'", "PowerShell"),
    ("git commit -m \"$(cat <<'EOF'\nfix: block pkill node\n\nIt's done.\nEOF\n)\"", "Bash"),
]


@pytest.mark.parametrize("command,tool", THIRD_BLOCKED)
def test_third_review_kill_forms_are_blocked(run, command: str, tool: str) -> None:
    result = run(_tool_payload(command, tool))
    assert result.returncode == 2, (command, result.stderr)


@pytest.mark.parametrize("command,tool", THIRD_ALLOWED)
def test_third_review_safe_forms_are_allowed(run, command: str, tool: str) -> None:
    result = run(_tool_payload(command, tool))
    assert result.returncode == 0, (command, result.stderr)


# Each of these once took from 14 seconds to minutes. The limit leaves room for a
# loaded machine; the hook's own timeout is 10 seconds.
_UNCLOSED = {
    "unclosed-substitutions": ('pkill node; echo ' + '"$(' * 1500, "Bash"),
    "unclosed-backticks": ('pkill node; echo ' + '"`' * 3000, "Bash"),
    "unclosed-long": ("pkill -f vite\necho " + '"$(' * 9000, "Bash"),
    "deep-nesting": ('pkill node; echo ' + '"$(echo ' * 500 + ')"' * 500, "Bash"),
    "powershell-escaped-quotes": ("Stop-Process -Name node; Write-Host " + '`"' * 20000, "PowerShell"),
}


@pytest.mark.parametrize("command,tool", list(_UNCLOSED.values()), ids=list(_UNCLOSED))
def test_unmatched_quoting_is_refused_quickly(run, command: str, tool: str) -> None:
    started = time.monotonic()
    result = run(_tool_payload(command, tool))
    assert result.returncode == 2, result.stderr[-300:]
    assert time.monotonic() - started < 20


@pytest.mark.parametrize(
    "command",
    [
        'echo "' + "C:\\\\work\\\\x\\\\kill\\\\ " * 2000 + '"',
        'git commit -m "' + "\u4e2d\u6587" * 10000 + ' kill"',
    ],
    ids=["escaped-paths", "non-ascii"],
)
def test_a_long_escaped_or_non_ascii_string_is_allowed_quickly(run, command: str) -> None:
    # Claude Code sends non-ASCII text as UTF-8, not as \\u escapes.
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}, ensure_ascii=False)
    started = time.monotonic()
    result = run(payload)
    assert result.returncode == 0, result.stderr[-300:]
    assert time.monotonic() - started < 20


@pytest.mark.parametrize(
    "command",
    ["true\npkill node", 'echo "a\\\\"; pkill node', 'bash -c "pkill node"', "true;\tpkill node"],
    ids=["newline", "backslash", "quote", "tab"],
)
def test_the_jqless_path_unescapes_the_command(jqless, command: str) -> None:
    result = jqless(_payload(command))
    assert result.returncode == 2, (command, result.stderr)
