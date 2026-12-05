"""Run the credential-free promise checks with fresh vendor builds on one CI runner."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
from queue import Empty, Queue
import shutil
import subprocess
import sys
import tempfile
import time
from threading import Thread
from collections.abc import Callable
from typing import TypeVar
from urllib.error import URLError

from check_promise_registry import load_registry
from ci.verify_scenarios import isolated_environment
from nexus_process import install_no_window_default
from vendor_qualify import FetchError, newest_package, valid_version

ROOT = Path(__file__).resolve().parents[1]
HOSTS = {"Linux": "linux", "Darwin": "macos", "Windows": "windows"}
CLI_PACKAGES = {"claude-cli": ("@anthropic-ai/claude-code", "claude"), "codex-cli": ("@openai/codex", "codex")}
EXTENSIONS = {"claude-vsix": ("claude", "anthropic.claude-code"), "codex-vsix": ("codex", "openai.chatgpt")}
TOOLS = (*CLI_PACKAGES, *EXTENSIONS)
COMMANDS = {
    "bootstrap-smoke": ("ci/verify_scenarios.py", "bootstrap"),
    "registry-smoke": ("ci/verify_scenarios.py", "registry"),
    "check_release_preconditions": ("check_release_preconditions.py",),
    "verify_platform_contracts": ("verify_platform_contracts.py",),
    "sync_platform_defaults": ("sync_platform_defaults.py", "--check"),
}
ENVIRONMENT = {
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE",
    "LANG", "LC_ALL", "LC_CTYPE", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS",
}
ISSUE_PREFIX = "Daily promise canary failed: "
MAX_REPORT = 256 * 1024
MAX_PROTOCOL_LINE = 8 * 1024 * 1024
T = TypeVar("T")


class CanaryError(RuntimeError):
    """A tool or promise could not be verified."""


def retry(operation: Callable[[], T]) -> T:
    for attempt in range(3):
        try:
            return operation()
        except (CanaryError, FetchError, URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError("retry must return or raise")


def registry_checks(data: dict, host: str) -> list[dict]:
    """Keep explicit account skips and select only checks promised for the host."""
    return [
        row for row in data["promises"]
        if (row["canary"] or row["needs_account"])
        and (not row["operating_systems"] or host in row["operating_systems"])
    ]


def clean_environment(work: Path, executable_path: str) -> dict[str, str]:
    # Reuse the installer sandbox layout but admit only launch essentials from
    # the parent. No registry auth, model credentials, GH token or Actions paths.
    layout = isolated_environment(work)
    env = {key: value for key, value in os.environ.items() if key.upper() in ENVIRONMENT}
    for key, value in layout.items():
        if key not in os.environ or value != os.environ[key]:
            env[key] = value
    temp = work / "tmp"
    temp.mkdir()
    codex_home = work / "home" / ".codex"
    codex_home.mkdir()
    for name in ("npm-user", "npm-global"):
        (work / name).touch()
    env.update(
        PATH=layout["PATH"].split(os.pathsep, 1)[0] + os.pathsep + executable_path,
        TMP=str(temp), TEMP=str(temp), TMPDIR=str(temp),
        CODEX_HOME=str(codex_home),
        XDG_CACHE_HOME=str(work / "xdg-cache"), XDG_STATE_HOME=str(work / "xdg-state"),
        NPM_CONFIG_USERCONFIG=str(work / "npm-user"), NPM_CONFIG_GLOBALCONFIG=str(work / "npm-global"),
        NPM_CONFIG_REGISTRY="https://registry.npmjs.org", NPM_CONFIG_FETCH_RETRIES="0",
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1",
        CODEX_DISABLE_AUTO_UPDATE="1",
    )
    return env


def run(argv: list[str], work: Path, env: dict[str, str], *,
        timeout: int = 120, input_text: str | None = None) -> str:
    try:
        result = subprocess.run(
            argv, cwd=work, env=env, input=input_text, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CanaryError(f"{Path(argv[0]).name} unavailable or timed out") from exc
    if result.returncode:
        raise CanaryError(f"{Path(argv[0]).name} exited {result.returncode}")
    return result.stdout


def version_target(host: str) -> str:
    machine = platform.machine().lower()
    arch = {"aarch64": "arm64", "arm64": "arm64", "amd64": "x64", "x86_64": "x64"}.get(machine)
    if arch is None:
        raise CanaryError("unsupported runner architecture")
    prefix = {"linux": "linux", "macos": "darwin", "windows": "win32"}[host]
    return f"{prefix}-{arch}"


def tool_version(key: str, work: Path, env: dict[str, str], host: str) -> str:
    if key in CLI_PACKAGES:
        package, _ = CLI_PACKAGES[key]
        output = run(["npm", "view", f"{package}@latest", "version"], work, env, timeout=50)
        version = output.strip()
    else:
        vendor, _ = EXTENSIONS[key]
        version, _ = newest_package(vendor, "marketplace", version_target(host))
    if not valid_version(version):
        raise CanaryError("vendor supplied an unsupported version")
    return version


def install_cli(key: str, version: str, work: Path, env: dict[str, str]) -> str:
    package, command = CLI_PACKAGES[key]
    target = work / key
    target.mkdir(exist_ok=True)
    run(["npm", "install", "--prefix", str(target), "--ignore-scripts", "--no-audit",
         "--no-fund", "--no-save", f"{package}@{version}"], work, env, timeout=150)
    # This vendor makes the public command executable in its own postinstall.
    # Only the resolved official package may run a lifecycle script, on the
    # same read-only runner and with the same credential-free environment.
    if key == "claude-cli":
        run(["npm", "rebuild", "--prefix", str(target), package], work, env, timeout=150)
    binary_dir = target / "node_modules" / ".bin"
    binary = shutil.which(command, path=str(binary_dir))
    if binary is None:
        raise CanaryError("installed CLI command is absent")
    reported = run([binary, "--version"], work, env, timeout=30)
    if version not in reported.split():
        raise CanaryError("installed CLI version did not match the resolved version")
    return binary


def provision_editor(work: Path, env: dict[str, str]) -> str:
    target = work / "vscode"
    target.mkdir(exist_ok=True)
    run(["npm", "install", "--prefix", str(target), "--ignore-scripts", "--no-audit",
         "--no-fund", "--no-save", "@vscode/test-electron@3.1.0"], work, env, timeout=120)
    # Hosted images do not promise VS Code. Use Microsoft's portable test
    # distribution, with all editor state inside the disposable profile.
    script = (
        "const vscode = require('@vscode/test-electron');"
        "vscode.downloadAndUnzipVSCode().then(file => {"
        "console.log(vscode.resolveCliPathFromVSCodeExecutablePath(file));"
        "}).catch(error => { console.error(error.message); process.exitCode = 1; });"
    )
    output = run(["node", "-e", script], target, env, timeout=420)
    lines = output.strip().splitlines()
    if not lines:
        raise CanaryError("portable VS Code returned no CLI path")
    cli = Path(lines[-1]).resolve()
    if not cli.is_relative_to(target.resolve()) or not cli.is_file():
        raise CanaryError("portable VS Code CLI is absent from the disposable profile")
    return str(cli)


def install_extension(key: str, version: str, work: Path, env: dict[str, str], editor: str) -> None:
    _, extension = EXTENSIONS[key]
    argv = [editor, "--user-data-dir", str(work / "code-profile"),
            "--extensions-dir", str(work / "code-extensions"), "--disable-extensions"]
    run([*argv, "--install-extension", f"{extension}@{version}", "--force"], work, env, timeout=180)
    listed = run([*argv, "--list-extensions", "--show-versions"], work, env)
    if f"{extension}@{version}" not in listed.lower().splitlines():
        raise CanaryError("installed VSIX version did not match the resolved version")


def install_catalog(work: Path, env: dict[str, str]) -> None:
    runner = ROOT / "scripts/lib/integrations/runner.py"
    run([sys.executable, str(runner), "install", "--scope", "global", "--integrations",
         "claude,codex", "--overwrite", "--quiet"], work, env, timeout=180)


def json_lines(output: str) -> list[dict]:
    return [value for line in output.splitlines() if line.startswith("{")
            if isinstance(value := json.loads(line), dict)]


def check_claude(binary: str, work: Path, env: dict[str, str]) -> None:
    request = {"type": "control_request", "request_id": "canary",
               "request": {"subtype": "initialize", "hooks": None}}
    output = run([binary, "--print", "--verbose", "--input-format", "stream-json",
                  "--output-format", "stream-json"], work, env,
                 input_text=json.dumps(request) + "\n", timeout=60)
    responses = (row.get("response") for row in json_lines(output) if row.get("type") == "control_response")
    for response in responses:
        if isinstance(response, dict) and response.get("request_id") == "canary":
            details = response.get("response")
            if (response.get("subtype") == "success" and isinstance(details, dict)
                    and isinstance(details.get("commands"), list)):
                return
    raise CanaryError("Claude Code did not return an initialization response with commands")


def check_codex(binary: str, work: Path, env: dict[str, str]) -> None:
    requests = (
        {"id": 1, "method": "initialize", "params": {"clientInfo": {
            "name": "nexus_hub_canary", "title": "Nexus-Hub Canary", "version": "1.0.0"}}},
        {"method": "initialized"},
        {"id": 2, "method": "skills/list", "params": {"cwds": [str(work)]}},
    )
    deadline = time.monotonic() + 45
    replies: Queue = Queue()
    with subprocess.Popen(
        [binary, "app-server", "--listen", "stdio://"], cwd=work, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True, encoding="utf-8", errors="replace",
    ) as server:
        assert server.stdin is not None and server.stdout is not None
        stream = server.stdout

        def read_replies() -> None:
            try:
                while line := stream.readline(MAX_PROTOCOL_LINE + 1):
                    if len(line) > MAX_PROTOCOL_LINE:
                        break
                    for row in json_lines(line):
                        if type(row.get("id")) is int:
                            replies.put(row)
            except (ValueError, OSError):
                # A closed reply stream ends the probe. The sentinel makes
                # send() report a missing result for any outstanding request.
                return
            finally:
                replies.put(None)

        def send(request: dict) -> dict | None:
            server.stdin.write(json.dumps(request) + "\n")
            server.stdin.flush()
            if "id" not in request:
                return None
            while (remaining := deadline - time.monotonic()) > 0:
                try:
                    reply = replies.get(timeout=remaining)
                except Empty:
                    break
                if reply is None:
                    break
                if reply.get("id") == request["id"]:
                    if isinstance(reply.get("result"), dict):
                        return reply["result"]
                    break
            raise CanaryError(f"Codex did not return the {request['method']} result")

        reader = Thread(target=read_replies, daemon=True)
        reader.start()
        try:
            send(requests[0])
            send(requests[1])
            listing = send(requests[2])
            found = (skill for item in (listing or {}).get("data", []) if isinstance(item, dict)
                     for skill in item.get("skills", []) if isinstance(skill, dict))
            if not any(skill.get("name") == "agent-communication" for skill in found):
                raise CanaryError("Codex did not discover the installed agent-communication skill")
        except (OSError, ValueError) as exc:
            raise CanaryError("Codex closed its protocol connection") from exc
        finally:
            try:
                server.stdin.close()
                server.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                server.kill()
                server.wait(timeout=5)
            reader.join(timeout=5)


def validate_sample(name: str, rows: list[dict]) -> str:
    if name == "codex-vsix":
        metadata = [row.get("payload") for row in rows if row.get("type") == "session_meta"]
        if not any(isinstance(item, dict) and item.get("source") == "vscode" for item in metadata):
            return "no-vscode-sample"
        contexts = [row.get("payload") for row in rows if row.get("type") == "turn_context"]
        events = [row for row in rows if row.get("type") == "event_msg"
                  and isinstance(row.get("payload"), dict) and row["payload"].get("type") == "user_message"]
        valid = (
            len(metadata) == 1 and metadata[0].get("originator") == "codex_vscode"
            and isinstance(metadata[0].get("id"), str)
            and bool(contexts) and all(isinstance(item, dict) and isinstance(item.get("cwd"), str)
                                      and "approval_policy" in item and "sandbox_policy" in item
                                      for item in contexts)
            and bool(events) and all(isinstance(item.get("timestamp"), str)
                                    and isinstance(item["payload"].get("message"), str)
                                    for item in events)
        )
    else:
        valid = any(row.get("type") in ("user", "assistant")
                    and isinstance(row.get("message"), dict)
                    and "content" in row["message"] for row in rows)
    return "passed" if valid else "failed"


def inspect_shipped_samples(name: str, work: Path, version: str) -> str:
    _, extension = EXTENSIONS[name]
    base = work / "code-extensions"
    prefix = f"{extension}-{version}"
    for folder in sorted(base.glob(f"{prefix}*")):
        if folder.is_symlink() or not folder.is_dir() or folder.name.split(prefix, 1)[-1].startswith("."):
            continue
        for sample_dir in (folder / "samples", folder / "fixtures", folder / "test" / "fixtures"):
            if not sample_dir.is_dir() or not sample_dir.resolve().is_relative_to(folder.resolve()):
                continue
            pattern = "rollout*.jsonl" if name == "codex-vsix" else "transcript*.jsonl"
            for path in sorted(sample_dir.glob(pattern))[:8]:
                if not path.resolve().is_relative_to(folder.resolve()) or not path.is_file():
                    continue
                with path.open("rb") as handle:
                    raw = handle.read(MAX_REPORT + 1)
                if len(raw) > MAX_REPORT:
                    continue
                try:
                    result = validate_sample(name, json_lines(raw.decode("utf-8")))
                except (ValueError, UnicodeError):
                    return "failed"
                if result != "no-vscode-sample":
                    return result
    return "unavailable"


def check_registry(check: dict, env: dict[str, str]) -> None:
    if check["kind"] == "pytest":
        argv = [sys.executable, "-m", "pytest", "-q", check["target"]]
    else:
        script, *args = COMMANDS[check["target"]]
        argv = [sys.executable, str(ROOT / "scripts" / script), *args]
    run(argv, ROOT, env, timeout=360)


def tool_selection(row: dict) -> set[str]:
    platforms = set(row["platforms"])
    if row["id"] in ("install-detects-and-verifies", "one-install-all-platforms"):
        return set(TOOLS)
    return {key for key in TOOLS if key.split("-", 1)[0] in platforms}


def settings_coverage_result(report_path: Path | None) -> str:
    if report_path is None:
        return "not-run"
    try:
        with report_path.open("rb") as handle:
            body = handle.read(MAX_REPORT + 1)
        if len(body) > MAX_REPORT:
            return "not-run"
        report = json.loads(body)
    except (OSError, ValueError):
        return "not-run"
    for group in report.get("groups", []):
        if group.get("name") == "nexus-hub-settings":
            for command in group.get("commands", []):
                if command.get("name") == "settings extension coverage":
                    return {"pass": "passed", "fail": "failed", "timeout": "failed"}.get(
                        command.get("status"), "not-run",
                    )
    return "not-run"


def plan_or_run(data: dict, host: str, work: Path, dry: bool, settings: str = 'not-run') -> dict:
    editor = shutil.which("code")
    env = clean_environment(work, os.environ.get("PATH", ""))
    if editor is None and not dry:
        try:
            editor = retry(lambda: provision_editor(work, env))
        except CanaryError:
            # CLI checks can still run. The missing editor marks VSIX checks
            # as install-failed without filing a broken-promise issue.
            editor = None
    tools: dict[str, dict] = {}
    probes: dict[str, str] = {}
    samples: dict[str, str] = {}
    binaries: dict[str, str] = {}
    for key in TOOLS:
        ver = None
        try:
            ver = retry(lambda: tool_version(key, work, env, host))
            if not dry:
                if key in CLI_PACKAGES:
                    binaries[key] = retry(lambda: install_cli(key, ver, work, env))
                elif editor is not None:
                    retry(lambda: install_extension(key, ver, work, env, editor))
                    samples[key] = inspect_shipped_samples(key, work, ver)
                else:
                    raise CanaryError("VS Code CLI is absent from the runner")
            state = "planned" if dry else "installed"
        except (CanaryError, FetchError, URLError, ValueError, KeyError, IndexError, OSError):
            state = "fetch-failed" if ver is None else "install-failed"
        tools[key] = {"version": ver, "status": state}
    if binaries:
        try:
            install_catalog(work, env)
            for key, check in (("claude-cli", check_claude), ("codex-cli", check_codex)):
                if key in binaries:
                    try:
                        check(binaries[key], work, env)
                        probes[key] = "passed"
                    except (CanaryError, ValueError, TypeError):
                        probes[key] = "failed"
        except CanaryError:
            probes = dict.fromkeys(binaries, "failed")
    cache = {"settings-extension-tests": settings}
    results = {}
    for row in registry_checks(data, host):
        needed = tool_selection(row)
        check = row["check"]
        if row["needs_account"]:
            result = "needs-account"
        elif dry:
            result = "planned"
        else:
            if check not in cache:
                try:
                    check_registry(data["checks"][check], env)
                    cache[check] = "passed"
                except (CanaryError, KeyError):
                    cache[check] = "failed"
            if any(tools[key]["status"] != "installed" for key in needed):
                result = "install-failed"
            elif any(probes.get(key) == "failed" or samples.get(key) == "failed" for key in needed):
                result = "failed"
            else:
                result = cache[check]
        results[row["id"]] = result
    return {"schema_version": 1, "host": host, "tools": tools, "checks": results,
            "protocols": probes, "shipped_samples": samples}


def issue_updates(data: dict, reports: Path) -> dict[str, str]:
    """Convert untrusted reports to data-only issue bodies using trusted registry IDs."""
    bodies: dict[str, list[str]] = {}
    for host in HOSTS.values():
        path = reports / f"promises-{host}" / f"{host}.json"
        if not path.is_file():
            continue
        with path.open("rb") as handle:
            raw = handle.read(MAX_REPORT + 1)
        if len(raw) > MAX_REPORT:
            raise CanaryError("promise report exceeds its size limit")
        report = json.loads(raw)
        if type(report) is not dict or report.get("schema_version") != 1 or report.get("host") != host:
            raise CanaryError("unexpected promise report identity")
        tools = report.get("tools")
        checks = report.get("checks")
        if not isinstance(tools, dict) or not isinstance(checks, dict):
            raise CanaryError("missing tool or check results")
        versions = []
        for key in TOOLS:
            entry = tools.get(key)
            version = entry.get("version") if isinstance(entry, dict) else None
            versions.append(f"{key} {version if valid_version(version) else 'unavailable'}")
        for row in registry_checks(data, host):
            if row["canary"] and not row["needs_account"] and checks.get(row["id"]) == "failed":
                bodies.setdefault(row["id"], []).append(f"- {host}: {', '.join(versions)}")
    return {key: "\n".join(["The daily credential-free canary found a failing registered check.", "", *lines])
            for key, lines in bodies.items()}


def publish_issues(data: dict, reports: Path) -> None:
    env = dict(os.environ)
    for promise, body in sorted(issue_updates(data, reports).items()):
        title = ISSUE_PREFIX + promise
        output = run(["gh", "issue", "list", "--state", "open", "--search",
                      f'in:title "{title}"', "--json", "number,title"], ROOT, env)
        issue = next((item["number"] for item in json.loads(output)
                      if item["title"] == title and type(item["number"]) is int), None)
        if issue is None:
            args = ["issue", "create", "--title", title]
        else:
            args = ["issue", "comment", str(issue)]
        run(["gh", *args, "--body-file", "-"], ROOT, env, input_text=body + "\n")
        print(f"Recorded result for {promise}.")


def main() -> int:
    install_no_window_default()
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Resolve versions and enumerate checks without installing.")
    mode.add_argument("--run", action="store_true", help="Install and check on an isolated CI runner.")
    mode.add_argument("--report-issues", type=Path, metavar="REPORTS", help="Report validated failures without launching vendors.")
    parser.add_argument("--out", type=Path, help="Report destination for the current runner.")
    parser.add_argument("--settings-results", type=Path, help="Repository-native Settings profile summary.")
    args = parser.parse_args()
    data = load_registry(ROOT)
    if args.report_issues:
        publish_issues(data, args.report_issues)
        return 0
    host = HOSTS[platform.system()]
    with tempfile.TemporaryDirectory(prefix="nexus-promise-canary-") as folder:
        result = plan_or_run(data, host, Path(folder), args.dry_run, settings_coverage_result(args.settings_results))
    if args.dry_run:
        result["plan_by_os"] = {
            name: [row["id"] for row in registry_checks(data, name) if not row["needs_account"]]
            for name in HOSTS.values()
        }
    output = json.dumps(result, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(output, encoding="utf-8")
    print(output, end="")
    failed = any(value == "failed" for value in result["checks"].values())
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
