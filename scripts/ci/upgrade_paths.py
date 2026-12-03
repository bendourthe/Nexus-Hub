"""Real upgrades from earlier releases to this checkout, inside a sandboxed home.

Each leg installs a published starting release with the native installer, edits
the user's own text in the installed instruction file, then upgrades to the
candidate (a tarball built from this checkout, supplied through
NEXUS_HUB_TARBALL with its expected SHA-256) and asserts:

1. download-verified   the installer printed `checksum OK (<sha>)` for the candidate;
2. no-overwrite-question  no "Overwrite these with the Nexus-Hub version?" question
                       and no "Existing customizations detected" list appeared for
                       unedited files (bash legs run under a terminal so the
                       interactive path is real; Windows legs are recorded as not
                       covering it, because a redirected console makes the
                       PowerShell installer assume yes);
3. user-edit-preserved the user's line outside the managed block survived;
4. verify-clean        `runner.py verify` from the home folder reports no NEEDS-ACTION;
5. real-home-untouched sentinel files in the real home kept their hashes.

The sandbox refuses to start when HOME, USERPROFILE, XDG_CONFIG_HOME or
GIT_CONFIG_GLOBAL would resolve to the real home, and on Windows the user PATH
in HKCU is snapshotted and restored, because releases before the sandbox-aware
PATH step could append their bin directory to it.

Sets: `pr` is the previous release only (the default, and the only set meant
for a developer machine); `full` is the three releases before the candidate
plus v4.7.0, the first release with a published, checksummed artifact set.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import select
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.ci.verify_scenarios import catalog_tarball, isolated_environment  # noqa: E402

import runpy as _process_runpy  # noqa: E402
from pathlib import Path as _ProcessPath  # noqa: E402

_PROCESS_POLICY = _process_runpy.run_path(str(_ProcessPath(__file__).resolve().parents[1] / "nexus_process.py"))
_PROCESS_POLICY["install_no_window_default"]()

FLOOR_RELEASE = "4.7.0"
PREVIOUS_COUNT = 3
INSTALL_TIMEOUT = 1500
TAIL_LINES = 60
OVERWRITE_QUESTION = "Overwrite these with the Nexus-Hub version?"
CUSTOMIZATIONS_LIST = "Existing customizations detected"
USER_LINE = "Upgrade-path sentinel: this line was written by the user and must survive the upgrade."
NO_ASSET_HINTS = ("could not resolve release", "carries no SHA256SUMS", "has no entry for")
SANDBOX_KEYS = ("HOME", "USERPROFILE", "XDG_CONFIG_HOME", "GIT_CONFIG_GLOBAL")
SENTINELS = (
    ".nexus-hub/VERSION",
    ".claude/CLAUDE.md",
    ".claude/settings.json",
    ".codex/AGENTS.md",
    ".gitconfig",
)
ASSERTIONS = (
    "download-verified",
    "no-overwrite-question",
    "user-edit-preserved",
    "verify-clean",
    "real-home-untouched",
)


class SandboxError(RuntimeError):
    """The sandbox would touch the real home; nothing was run."""


@dataclass
class Leg:
    start: str
    installer: str
    host: str
    status: str = "pending"  # pass | fail | skipped | pending
    reason: str = ""
    assertions: dict[str, str] = field(default_factory=dict)
    not_covered: list[str] = field(default_factory=list)
    tail: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def candidate_version(root: Path = ROOT) -> str:
    match = re.search(r'^NEXUS_HUB_VERSION="([0-9.]+)"', (root / "scripts/installer.sh").read_text(encoding="utf-8"), re.MULTILINE)
    if match is None:
        raise RuntimeError("scripts/installer.sh declares no NEXUS_HUB_VERSION")
    return match.group(1)


def released_versions(root: Path = ROOT) -> list[str]:
    """Released versions from CHANGELOG.md headings, newest first."""
    found = re.findall(r"^## \[([0-9]+\.[0-9]+\.[0-9]+)\]", (root / "CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE)
    return sorted(set(found), key=_version_key, reverse=True)


def is_published(version: str, root: Path = ROOT) -> bool:
    """True when the tag vX.Y.Z exists locally or on origin (a shallow CI clone has no tags)."""
    tag = f"refs/tags/v{version}"
    local = subprocess.run(["git", "rev-parse", "-q", "--verify", tag], cwd=root, capture_output=True, check=False)
    if local.returncode == 0:
        return True
    try:
        remote = subprocess.run(["git", "ls-remote", "--tags", "origin", tag], cwd=root, capture_output=True,
                                text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return remote.returncode == 0 and bool(remote.stdout.strip())


def starting_releases(set_name: str, root: Path = ROOT) -> list[str]:
    """The starting releases of a set, newest first.

    Before the release bump a branch still carries the last released version,
    and upgrading from that published release is the newest real path, so the
    candidate's own version counts when its tag is published. After the bump
    (release preparation) the version has no tag yet and is excluded.
    """
    version = candidate_version(root)
    candidate = _version_key(version)
    released = released_versions(root)
    before = [v for v in released if _version_key(v) < candidate]
    if version in released and is_published(version, root):
        before.insert(0, version)
    if not before:
        raise RuntimeError("CHANGELOG.md lists no release before the candidate")
    if set_name == "pr":
        return before[:1]
    starts = before[:PREVIOUS_COUNT]
    if FLOOR_RELEASE not in starts:
        starts.append(FLOOR_RELEASE)
    return starts


def host_class() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    return "macos" if sys.platform == "darwin" else "linux"


def native_installer(host: str) -> str:
    return "powershell" if host == "windows" else "bash"


def plan(set_name: str, slot: int | None, root: Path = ROOT) -> dict[str, Any]:
    host = host_class()
    starts = starting_releases(set_name, root)
    if slot is not None:
        if not 0 <= slot < len(starts):
            raise RuntimeError(f"slot {slot} is outside the {set_name} set of {len(starts)} starting releases {starts}")
        starts = [starts[slot]]
    return {
        "candidate": candidate_version(root),
        "set": set_name,
        "host": host,
        "installer": native_installer(host),
        "starting_releases": starts,
        "assertions": list(ASSERTIONS),
        "not_covered": not_covered(host),
    }


def not_covered(host: str) -> list[str]:
    gaps = ["VS Code and Cursor extension delivery: the sandbox stubs the code/cursor CLIs, so extension installs are not exercised"]
    if host == "windows":
        gaps.append("interactive overwrite question: a redirected console makes installer.ps1 assume yes, so only the unattended path is exercised")
    return gaps


# ---------------------------------------------------------------------------
# Sandbox
# ---------------------------------------------------------------------------


def real_home_paths(environ: dict[str, str] | None = None) -> set[Path]:
    environ = dict(os.environ if environ is None else environ)
    homes = {Path.home()}
    for key in ("HOME", "USERPROFILE"):
        if environ.get(key):
            homes.add(Path(environ[key]))
    return {h.resolve() for h in homes}


def assert_sandboxed(env: dict[str, str], real_homes: set[Path]) -> None:
    """Refuse to run when a redirected location resolves to the real home."""
    forbidden = set(real_homes)
    forbidden |= {h / ".config" for h in real_homes} | {h / ".gitconfig" for h in real_homes}
    for key in SANDBOX_KEYS:
        value = env.get(key)
        if not value:
            raise SandboxError(f"{key} is not redirected; refusing to run an installer")
        if Path(value).resolve() in forbidden:
            raise SandboxError(f"{key}={value} resolves to the real home; refusing to run an installer")


def sentinel_hashes(real_homes: set[Path]) -> dict[str, str]:
    hashes = {}
    for home in sorted(real_homes):
        for rel in SENTINELS:
            path = home / rel
            try:
                hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "absent"
            except OSError:
                hashes[str(path)] = "unreadable"
    return hashes


class UserPathGuard:
    """Snapshot the Windows user PATH (HKCU) and restore it if a run changed it."""

    def __init__(self) -> None:
        self.snapshot: tuple[Any, int] | None = None
        self.restored = False

    def __enter__(self) -> UserPathGuard:
        if os.name == "nt":
            self.snapshot = self._read()
        return self

    @staticmethod
    def _read() -> tuple[Any, int]:
        import winreg  # noqa: PLC0415 - Windows only

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            try:
                return winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                return (None, -1)

    def __exit__(self, *exc: object) -> None:
        if self.snapshot is None or self._read() == self.snapshot:
            return
        import winreg  # noqa: PLC0415 - Windows only

        value, kind = self.snapshot
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
            if value is None:
                winreg.DeleteValue(key, "Path")
            else:
                winreg.SetValueEx(key, "Path", 0, kind, value)
        self.restored = True


def sandbox_environment(work: Path) -> dict[str, str]:
    env = isolated_environment(work)
    env.update(NEXUS_HUB_FORCE_STANDALONE="1", NEXUS_HUB_NO_MODIFY_PATH="1", NPM_CONFIG_OFFLINE="true")
    return env


# ---------------------------------------------------------------------------
# Running installers
# ---------------------------------------------------------------------------


def installer_command(installer: str, start: str | None, root: Path = ROOT) -> list[str]:
    if installer == "powershell":
        command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(root / "install.ps1")]
        return command + (["-Ref", f"v{start}"] if start else []) + ["-Platforms", "claude"]
    command = ["bash", str(root / "install.sh")]
    return command + (["--ref", f"v{start}"] if start else []) + ["--platforms", "claude"]


def _tail(text: str) -> list[str]:
    return text.splitlines()[-TAIL_LINES:]


def run_unattended(argv: list[str], env: dict[str, str], cwd: Path, timeout: int) -> tuple[int, str]:
    """Run with no terminal; a hang is killed and reported with its last lines."""
    options: dict[str, Any] = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
        if os.name == "nt" else {"start_new_session": True}
    )
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, **options)
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        out, _ = proc.communicate()
        return 124, (out or b"").decode("utf-8", "replace") + f"\n[upgrade-paths] killed after {timeout}s"
    return proc.returncode, (out or b"").decode("utf-8", "replace")


def run_with_terminal(argv: list[str], env: dict[str, str], cwd: Path, timeout: int) -> tuple[int, str]:
    """Run under a pseudo-terminal (POSIX), answering any [y/N] question with no."""
    import pty  # noqa: PLC0415 - POSIX only

    master, slave = pty.openpty()
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
    os.close(slave)
    output = bytearray()
    answered = 0
    deadline = time.monotonic() + timeout
    try:
        while True:
            if time.monotonic() > deadline:
                _kill_tree(proc)
                output += f"\n[upgrade-paths] killed after {timeout}s".encode()
                return 124, output.decode("utf-8", "replace")
            ready, _, _ = select.select([master], [], [], 1.0)
            if ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    chunk = b""
                if not chunk and proc.poll() is not None:
                    break
                output += chunk
                if output.count(b"[y/N]") > answered:
                    answered = output.count(b"[y/N]")
                    os.write(master, b"n\n")
            elif proc.poll() is not None:
                break
    finally:
        os.close(master)
    return proc.wait(), output.decode("utf-8", "replace")


def _kill_tree(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=30, check=False)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


# ---------------------------------------------------------------------------
# One leg
# ---------------------------------------------------------------------------


def add_user_edit(home: Path) -> Path:
    target = home / ".claude" / "CLAUDE.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    existing = target.read_text(encoding="utf-8") if target.is_file() else ""
    target.write_text(existing.rstrip("\n") + "\n\n" + USER_LINE + "\n", encoding="utf-8")
    return target


def verify_from_home(home: Path, env: dict[str, str], timeout: int) -> tuple[bool, str]:
    runner = home / ".nexus-hub" / "src" / "scripts" / "lib" / "integrations" / "runner.py"
    if not runner.is_file():
        return False, f"installed runner not found at {runner}"
    code, out = run_unattended([sys.executable, str(runner), "verify", "--target", str(home)], env, home, timeout)
    flagged = [line for line in out.splitlines() if "NEEDS-ACTION" in line]
    return code == 0 and not flagged, "\n".join(flagged) or out[-400:]


def evaluate(leg: Leg, upgrade_output: str, sha: str, edited: Path, verify: tuple[bool, str], untouched: bool) -> None:
    checks = {
        "download-verified": f"checksum OK ({sha})" in upgrade_output,
        "no-overwrite-question": OVERWRITE_QUESTION not in upgrade_output and CUSTOMIZATIONS_LIST not in upgrade_output,
        "user-edit-preserved": edited.is_file() and USER_LINE in edited.read_text(encoding="utf-8"),
        "verify-clean": verify[0],
        "real-home-untouched": untouched,
    }
    leg.assertions = {name: "pass" if ok else "fail" for name, ok in checks.items()}
    failed = [name for name, ok in checks.items() if not ok]
    leg.status = "fail" if failed else "pass"
    if "verify-clean" in failed:
        leg.reason = "verify: " + verify[1]
    elif failed:
        leg.reason = "failed: " + ", ".join(failed)


def run_leg(start: str, installer: str, tarball: Path, sha: str, timeout: int) -> Leg:
    host = host_class()
    leg = Leg(start=start, installer=installer, host=host, not_covered=not_covered(host))
    real_homes = real_home_paths()
    before = sentinel_hashes(real_homes)
    with tempfile.TemporaryDirectory(prefix="nexus-upgrade-path-") as scratch, UserPathGuard() as path_guard:
        work = Path(scratch).resolve()
        env = sandbox_environment(work)
        assert_sandboxed(env, real_homes)
        home = Path(env["HOME"])
        code, out = run_unattended(installer_command(installer, start) + ["--yes" if installer == "bash" else "-Yes"], env, work, timeout)
        if code != 0:
            leg.tail = _tail(out)
            hint = next((h for h in NO_ASSET_HINTS if h in out), None)
            leg.status, leg.reason = ("skipped", f"v{start} has no usable download asset ({hint})") if hint else ("fail", f"starting install exited {code}")
            return leg
        edited = add_user_edit(home)
        upgrade_env = dict(env, NEXUS_HUB_TARBALL=str(tarball), NEXUS_HUB_EXPECTED_SHA256=sha)
        runner = run_with_terminal if installer == "bash" and os.name != "nt" else run_unattended
        code, upgrade_out = runner(installer_command(installer, None), upgrade_env, work, timeout)
        leg.tail = _tail(upgrade_out)
        if code != 0:
            leg.status, leg.reason = "fail", f"upgrade exited {code}"
            return leg
        verify = verify_from_home(home, env, 300)
        evaluate(leg, upgrade_out, sha, edited, verify, sentinel_hashes(real_homes) == before)
    if path_guard.restored:
        leg.reason = (leg.reason + "; " if leg.reason else "") + "the Windows user PATH was changed and has been restored"
    return leg


def build_candidate(work: Path) -> tuple[Path, str]:
    tarball = work / "candidate.tar.gz"
    catalog_tarball(ROOT, tarball, dict(os.environ))
    return tarball, hashlib.sha256(tarball.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# Issues (nightly reporting job)
# ---------------------------------------------------------------------------


def failing_starts(reports: Path) -> dict[str, list[dict[str, Any]]]:
    failing: dict[str, list[dict[str, Any]]] = {}
    for path in sorted(reports.rglob("upgrade-paths*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        for leg in data.get("legs", []):
            if leg.get("status") == "fail":
                failing.setdefault(leg["start"], []).append(leg)
    return failing


def file_issues(reports: Path, dry_run: bool) -> int:
    """Open or update one issue per failing starting release through the gh CLI."""
    for start, legs in sorted(failing_starts(reports).items()):
        title = f"Upgrade path from v{start} fails"
        body = "\n".join(f"- {leg['host']} / {leg['installer']}: {leg.get('reason', '')}" for leg in legs)
        if dry_run:
            print(f"would file: {title}\n{body}")
            continue
        found = subprocess.run(["gh", "issue", "list", "--state", "open", "--search", f'in:title "{title}"',
                                "--json", "number,title"], capture_output=True, text=True, check=True)
        match = next((i for i in json.loads(found.stdout or "[]") if i["title"] == title), None)
        if match:
            subprocess.run(["gh", "issue", "comment", str(match["number"]), "--body", body], check=True)
        else:
            subprocess.run(["gh", "issue", "create", "--title", title, "--body", body], check=True)
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _slot(value: str | None) -> int | None:
    raw = value if value is not None else os.environ.get("NEXUS_UPGRADE_SLOT")
    return int(raw) if raw not in (None, "") else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="print the starting releases and assertions; run nothing")
    mode.add_argument("--run", action="store_true", help="run the legs in a sandboxed home")
    mode.add_argument("--file-issues", type=Path, metavar="REPORTS", help="open or update one issue per failing starting release")
    parser.add_argument("--set", choices=("pr", "full"), default="pr", help="pr: previous release (default); full: three previous plus v4.7.0")
    parser.add_argument("--slot", help="run only this index of the set (also NEXUS_UPGRADE_SLOT)")
    parser.add_argument("--report", type=Path, help="write the leg results as JSON here")
    parser.add_argument("--timeout", type=int, default=INSTALL_TIMEOUT, help="seconds per installer run")
    parser.add_argument("--dry-run", action="store_true", help="with --file-issues: print instead of calling gh")
    args = parser.parse_args(argv)
    if args.file_issues is not None:
        return file_issues(args.file_issues, args.dry_run)
    slot = _slot(args.slot)
    if slot is not None and slot >= len(starting_releases(args.set)):
        # The workflow matrix has a fixed slot count; when v4.7.0 is already one
        # of the three newest releases the last slot has no release of its own.
        print(f"NOTE: slot {slot} is outside the {args.set} set {starting_releases(args.set)}; nothing to run")
        return 0
    planned = plan(args.set, slot)
    if args.plan:
        print(json.dumps(planned, indent=2))
        return 0
    with tempfile.TemporaryDirectory(prefix="nexus-upgrade-candidate-") as scratch:
        tarball, sha = build_candidate(Path(scratch))
        legs = [run_leg(start, planned["installer"], tarball, sha, args.timeout) for start in planned["starting_releases"]]
    result = {**planned, "candidate_sha256": sha, "legs": [asdict(leg) for leg in legs]}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    for leg in legs:
        print(f"[{leg.status.upper()}] v{leg.start} -> v{planned['candidate']} ({leg.host}, {leg.installer}) {leg.reason}".rstrip())
        if leg.status == "fail":
            print("\n".join("    " + line for line in leg.tail))
    return 1 if any(leg.status == "fail" for leg in legs) else 0


if __name__ == "__main__":
    raise SystemExit(main())
