#!/usr/bin/env python3
"""`nexus-hub` command-line interface (v3.7.0 Phase 3).

This is the logic core behind the small `nexus-hub` launcher the installer drops
on PATH (`~/.nexus-hub/bin/nexus-hub` on POSIX, `nexus-hub.cmd` on Windows). The
native launcher is a thin shim that locates a Python interpreter and execs this
module; all of the real work lives here so a single cross-platform `.py` file
covers every platform (the NI-v24-1 convention -- a stdlib-only Python tool needs
no `.ps1` sibling).

Subcommands:

    nexus-hub --version        Print the installed Nexus-Hub version.
    nexus-hub upgrade          Compare the installed version against the latest
                               on the project's own GitHub, show what's new, and
                               offer to upgrade in place by re-running the
                               install bootstrap. A release install moves to the
                               newest release tag; see cmd_upgrade for locks.
    nexus-hub verify           Recompute SHA-256 of the installed catalog and
                               diff it against the published MANIFEST.sha256,
                               reporting OK / MODIFIED / MISSING / EXTRA and a
                               single PASS / FAIL. Strictly local, no outbound
                               call (see scripts/verify_install.py for the
                               threat-model boundary).
    nexus-hub setup-media      Guided, opt-in bring-your-own-key setup for
                               optional license-free stock-media API keys (Pexels,
                               for stock video). Captures the key via a HIDDEN
                               terminal prompt and stores it under
                               ~/.nexus-hub/config/media.env at mode 0600. Strictly
                               local, no outbound call (see
                               scripts/setup_media_keys.py).
    nexus-hub org              Connect, synchronize, inspect, or disconnect an
                               organization knowledge bundle from a local directory
                               or user-selected Git remote.
    nexus-hub worktree         Resolve, create, list, audit, and migrate linked Git
                               worktrees under one configured root (path, create,
                               list, audit, migrate, prune-merged). Logic lives in
                               scripts/nexus_worktrees.py; no outbound call.
    nexus-hub --help           Usage.

The `upgrade` command calls only the project's own GitHub. The opt-in `org
connect` and `org sync` commands may call the Git remote the user explicitly
selects, using the user's installed Git client and existing credential helper.
No third-party data processor, new credential, or new dependency is introduced.
The upgrade fetch prefers `curl`, falls back to `wget`, and finally to the Python
stdlib `urllib` so it works on a bare machine; a `file://` source (used by the
tests) is read directly without any network tool.

Internal testing affordances (environment variables):

    NEXUS_HUB_HOME            install root to read VERSION from   (default: ~/.nexus-hub)
    NEXUS_HUB_REPO            owner/name slug        (default: bendourthe/Nexus-Hub)
    NEXUS_HUB_REF             git ref to check against            (default: main)
                              The install bootstrap reads the same variable, and
                              `upgrade --ref` / `--latest` set it for the re-run.
    NEXUS_HUB_RAW_BASE        override the raw.githubusercontent base (a URL or a
                              local/`file://` dir holding plugin.json + CHANGELOG.md)
    NEXUS_HUB_INSTALL_BASE    override the install.sh/.ps1 base URL the upgrade re-runs
    NEXUS_HUB_UPGRADE_DRY_RUN=1  print the bootstrap command instead of executing it
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_REPO = "bendourthe/Nexus-Hub"
DEFAULT_REF = "main"

# A semantic-version token. Mirrors the one in check_version_sync.py so the CLI
# reads exactly the surfaces that guard writes.
_SEMVER_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
_PLUGIN_VERSION_RE = re.compile(r'"version"\s*:\s*"([^"]+)"')
_GIT_URL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_GIT_SCP_RE = re.compile(r"^[^@\s]+@[^:\s]+:.+")
ORG_CONNECTION_SCHEMA_VERSION = 1


import runpy as _process_runpy
from pathlib import Path as _ProcessPath

_PROCESS_POLICY = _process_runpy.run_path(str(_ProcessPath(__file__).resolve().parents[0] / "nexus_process.py"))
_PROCESS_POLICY["install_no_window_default"]()


def _eprint(message: str) -> None:
    """Write a line to stderr (informational/error output)."""
    print(message, file=sys.stderr)


# --- Environment-derived configuration --------------------------------------


def install_home() -> Path:
    """The install root (`~/.nexus-hub`), overridable via NEXUS_HUB_HOME."""
    override = os.environ.get("NEXUS_HUB_HOME")
    if override:
        return Path(override)
    return Path.home() / ".nexus-hub"


def _repo() -> str:
    return os.environ.get("NEXUS_HUB_REPO") or DEFAULT_REPO


def _ref() -> str:
    return os.environ.get("NEXUS_HUB_REF") or DEFAULT_REF


def _raw_base() -> str:
    """Base for raw file reads (plugin.json, CHANGELOG.md) on the chosen ref."""
    override = os.environ.get("NEXUS_HUB_RAW_BASE")
    if override:
        return override.rstrip("/")
    return f"https://raw.githubusercontent.com/{_repo()}/{_ref()}"


def _install_base() -> str:
    """Base the `upgrade` re-run fetches install.sh / install.ps1 from."""
    override = os.environ.get("NEXUS_HUB_INSTALL_BASE")
    if override:
        return override.rstrip("/")
    return f"https://raw.githubusercontent.com/{_repo()}/{_ref()}"


# --- Version reading --------------------------------------------------------


def read_installed_version() -> str | None:
    """Return the installed version, or None if it cannot be determined.

    Reads the `VERSION` file the installer writes (install-mode independent),
    falling back to the extracted catalog's plugin.json for a standalone install.
    """
    home = install_home()
    version_file = home / "VERSION"
    if version_file.is_file():
        # utf-8-sig so a BOM (a PowerShell-written file can carry one) is dropped.
        text = version_file.read_text(encoding="utf-8-sig", errors="replace").strip()
        if text:
            return text.splitlines()[0].strip()

    plugin = home / "src" / ".claude-plugin" / "plugin.json"
    if plugin.is_file():
        match = _PLUGIN_VERSION_RE.search(
            plugin.read_text(encoding="utf-8", errors="replace")
        )
        if match:
            return match.group(1)
    return None


def parse_semver(version: str) -> tuple[int, int, int] | None:
    """Parse `X.Y.Z` (ignoring any pre-release/build suffix) into a tuple."""
    match = _SEMVER_RE.search(version)
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def compare_semver(installed: str, latest: str) -> int:
    """Return -1 if installed < latest, 0 if equal, 1 if installed > latest.

    Unparseable versions sort as oldest (0.0.0), so a missing/garbled installed
    version is always treated as "behind" -- the safe default that still offers
    the upgrade rather than silently refusing it.
    """
    a = parse_semver(installed) or (0, 0, 0)
    b = parse_semver(latest) or (0, 0, 0)
    return (a > b) - (a < b)


# --- Network: fetch text from the project's own GitHub ----------------------


class FetchError(Exception):
    """A version-check fetch failed (offline, 404, or no usable downloader)."""


def fetch_text(url: str) -> str:
    """Fetch the text at `url`, preferring curl, then wget, then urllib.

    A `file://` URL or a bare local path is read directly (no network tool) so
    the tests can point NEXUS_HUB_RAW_BASE at a local fixture. For real https
    URLs the tool order honors the Phase 1 precheck (curl preferred, wget
    fallback); urllib is the last resort so a machine with neither still works.
    Raises FetchError with a clear message on any failure.
    """
    # Local fixture / offline-friendly path: read straight off disk.
    if url.startswith("file://"):
        local = Path(urllib.request.url2pathname(url[len("file://"):]))
        return _read_local(local)
    if "://" not in url:
        return _read_local(Path(url))

    import shutil

    if shutil.which("curl"):
        proc = subprocess.run(
            ["curl", "-fsSL", "--connect-timeout", "15", "--max-time", "60", url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode == 0:
            return proc.stdout
        raise FetchError(f"download failed (curl, exit {proc.returncode}): {url}")

    if shutil.which("wget"):
        proc = subprocess.run(
            ["wget", "-q", "--timeout=60", "-O", "-", url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode == 0:
            return proc.stdout
        raise FetchError(f"download failed (wget, exit {proc.returncode}): {url}")

    try:
        with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - project's own GitHub
            return response.read().decode("utf-8", errors="replace")
    except OSError as exc:
        raise FetchError(f"download failed (urllib): {url} -- {exc}") from exc


def _read_local(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise FetchError(f"cannot read {path}: {exc}") from exc


def fetch_latest_version() -> str:
    """Read the latest version from the project's own GitHub plugin.json."""
    text = fetch_text(f"{_raw_base()}/.claude-plugin/plugin.json")
    match = _PLUGIN_VERSION_RE.search(text)
    if not match:
        raise FetchError("could not parse 'version' from the remote plugin.json")
    return match.group(1)


# --- CHANGELOG summary ------------------------------------------------------

_VERSION_HEADING_RE = re.compile(r"^## \[(\d+\.\d+\.\d+)\](?:\s*-\s*(\S+))?")
_SECTION_HEADING_RE = re.compile(r"^### (.+?)\s*$")
_TOP_BULLET_RE = re.compile(r"^[-*] +(.*\S)\s*$")
_BOLD_LEAD_RE = re.compile(r"^\*\*(.+?)\*\*")
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_EMPHASIS_RE = re.compile(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])")
_ASCII_FIXES = {
    0x2014: "-", 0x2013: "-", 0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2026: "...",
}

# Bounds that keep the what's-new block scannable on one screen.
WHATS_NEW_MAX_VERSIONS = 5
WHATS_NEW_MAX_ITEMS_PER_SECTION = 3
WHATS_NEW_ITEM_WIDTH = 100


def _plain_text(text: str) -> str:
    """Strip Markdown emphasis, code ticks and links; keep ASCII for any console."""
    text = _LINK_RE.sub(r"\1", text)
    text = text.replace("`", "").replace("**", "").replace("__", "")
    text = _EMPHASIS_RE.sub(r"\1", text)
    text = text.translate(_ASCII_FIXES).encode("ascii", "ignore").decode("ascii")
    return " ".join(text.split())


def _shorten(text: str, width: int) -> str:
    """Trim to `width` characters at a word boundary, adding `...` when cut."""
    if len(text) <= width:
        return text
    cut = text[: width - 3].rsplit(" ", 1)[0].rstrip(" ,;:-(")
    return (cut or text[: width - 3]) + "..."


def _bullet_headline(bullet: str, width: int = WHATS_NEW_ITEM_WIDTH) -> str:
    """One line for a changelog bullet: its bold lead phrase, else its first sentence."""
    lead = _BOLD_LEAD_RE.match(bullet)
    if lead:
        text = _plain_text(lead.group(1)).rstrip(".:")
    else:
        flat = _plain_text(bullet)
        sentence = re.match(r"(.+?[.!?])(?:\s|$)", flat)
        text = (sentence.group(1) if sentence else flat).rstrip(".:")
    return _shorten(text, width)


def _parse_changelog_releases(changelog: str) -> list[dict[str, Any]]:
    """Versioned releases in file order: version, date, and top-level bullets per section.

    Nested sub-bullets (the Activation/Validation/... lines of a capability entry)
    are indented, so only column-zero bullets are read.
    """
    releases: list[dict[str, Any]] = []
    release: dict[str, Any] | None = None
    section: list[str] | None = None
    for line in changelog.splitlines():
        heading = _VERSION_HEADING_RE.match(line)
        if heading:
            release = {"version": heading.group(1), "date": heading.group(2) or "", "sections": []}
            releases.append(release)
            section = None
            continue
        if line.startswith("## "):
            release = None  # `## [Unreleased]` and any non-version heading
            continue
        if release is None:
            continue
        section_heading = _SECTION_HEADING_RE.match(line)
        if section_heading:
            section = []
            release["sections"].append((section_heading.group(1), section))
            continue
        bullet = _TOP_BULLET_RE.match(line)
        if bullet:
            if section is None:
                section = []
                release["sections"].append(("", section))
            section.append(bullet.group(1))
    return releases


def summarize_changelog(changelog: str, installed: str | None, latest: str) -> str:
    """A short, structured what's-new block for every release after `installed`.

    Newest first, capped at WHATS_NEW_MAX_VERSIONS (the rest become an "and N
    earlier releases" line). Each release lists one headline per top-level bullet
    under its changelog section. With no usable installed version only the newest
    release is shown. Returns an empty string when nothing parses, so the caller
    prints no notes and the upgrade is never blocked.
    """
    releases = [r for r in _parse_changelog_releases(changelog) if compare_semver(r["version"], latest) <= 0]
    if installed:
        releases = [r for r in releases if compare_semver(installed, r["version"]) < 0]
    else:
        releases = releases[:1]
    if not releases:
        return ""

    shown = releases[:WHATS_NEW_MAX_VERSIONS]
    lines: list[str] = []
    for release in shown:
        lines.append(f"v{release['version']}" + (f" ({release['date']})" if release["date"] else ""))
        for name, bullets in release["sections"]:
            headlines = [h for h in (_bullet_headline(b) for b in bullets) if h]
            if not headlines:
                continue
            if name:
                lines.append(f"  {name}")
            for headline in headlines[:WHATS_NEW_MAX_ITEMS_PER_SECTION]:
                lines.append(f"    - {headline}")
            extra = len(headlines) - WHATS_NEW_MAX_ITEMS_PER_SECTION
            if extra > 0:
                lines.append(f"    + {extra} more")
        lines.append("")
    if len(releases) > len(shown):
        lines.append(f"... and {len(releases) - len(shown)} earlier releases")
        lines.append("")
    lines.append(f"Full release notes: https://github.com/{_repo()}/releases/tag/v{latest}")
    return "\n".join(lines)


# --- Bootstrap re-run -------------------------------------------------------


# A selector id is kebab-case by construction (every id in data/bundles.json is).
# Validating against this instead of quoting is what makes forwarding safe: the
# selectors end up inside a shell command string, and an id that cannot contain a
# quote, space, semicolon, or backtick cannot break out of it. Anything failing
# this check is dropped rather than escaped, because a selector that does not
# match is not a selector we wrote.
_SELECTOR_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def recorded_selection() -> dict | None:
    """The selection recorded by the last global install, or None for full."""
    manifest = install_home() / "install-manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    selection = data.get("selection")
    return selection if isinstance(selection, dict) else None


def recorded_selector_flags(style: str) -> list[str]:
    """Selector flags to re-apply on upgrade, in `style` = "sh" or "ps".

    An upgrade must not silently widen a focused install back to the full
    catalog. That would be the single most annoying way to lose a selection,
    because it happens during an operation the user expects to be a no-op on
    scope.
    """
    selection = recorded_selection()
    if not selection:
        return []
    requested = selection.get("requested") or {}
    profile = requested.get("profile")
    modules = [m for m in (requested.get("modules") or []) if _SELECTOR_ID.match(str(m))]
    bundles = [b for b in (requested.get("bundles") or []) if _SELECTOR_ID.match(str(b))]
    flags: list[str] = []
    prefix = "-" if style == "ps" else "--"
    name = {"profile": "Profile", "modules": "Modules", "bundles": "Bundles"} if style == "ps" \
        else {"profile": "profile", "modules": "modules", "bundles": "bundles"}
    if profile and _SELECTOR_ID.match(str(profile)):
        flags += [f"{prefix}{name['profile']}", str(profile)]
    if modules:
        flags += [f"{prefix}{name['modules']}", ",".join(modules)]
    if bundles:
        flags += [f"{prefix}{name['bundles']}", ",".join(bundles)]
    return flags


def _bootstrap_command(script_path: str | None = None) -> list[str]:
    """Build the platform-appropriate bootstrap re-run command (project GitHub).

    Any selection recorded by the previous install is re-applied, so an upgrade
    preserves the user's scope instead of quietly restoring the full catalog.

    On Windows the command runs a LOCAL copy of install.ps1 (`script_path`, which
    run_bootstrap downloads first) with `-File`. It never starts PowerShell with
    `irm <url> | iex` on its command line: Microsoft Defender scores a new
    process's command line and blocks that download-and-run text as
    Trojan:Win32/Commando.B!ml, which Python reports as WinError 5. Typing the same
    pipe into an open PowerShell window starts no process, so the manual install
    line is unaffected. RemoteSigned is enough for a file this process wrote
    itself, because it carries no download mark.
    """
    base = _install_base()
    if sys.platform == "win32":
        target = script_path or f"<downloaded {base}/install.ps1>"
        flags = recorded_selector_flags("ps")
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-File", target, *flags]
    sh_flags = recorded_selector_flags("sh")
    # `bash -s --` is the standard way to hand arguments to a piped script.
    suffix = (" -s -- " + " ".join(sh_flags)) if sh_flags else ""
    sh_cmd = f"curl -fsSL {base}/install.sh | bash{suffix}"
    return ["bash", "-c", sh_cmd]


PINNED_REF_FILE = "PINNED_REF"
# Second line of PINNED_REF when the user chose the version with `upgrade --ref`.
# A marker without it (every marker before v4.15.17, and every `upgrade` or
# `--latest` move) follows the newest release.
EXPLICIT_PIN = "explicit"
_RELEASE_TAG = re.compile(r"^v\d+\.\d+\.\d+$")


def _read_pin() -> tuple[str | None, bool]:
    """(tag, chosen_on_purpose) from `~/.nexus-hub/PINNED_REF`, or (None, False)."""
    try:
        lines = (install_home() / PINNED_REF_FILE).read_text(encoding="utf-8").split()
    except OSError:
        return None, False
    if not lines:
        return None, False
    return lines[0], EXPLICIT_PIN in lines[1:]


def pinned_ref() -> str | None:
    """The release tag this install came from, or None for a branch install.

    The bootstrap writes `~/.nexus-hub/PINNED_REF` when it installs a release tag
    (v4.7.0) and removes it when it installs a branch, so `upgrade` keeps a
    release install on verified release tags instead of tip-of-branch.
    """
    return _read_pin()[0]


def _mark_explicit_pin(tag: str) -> None:
    """Record that the user chose `tag` on purpose (after a successful `--ref`)."""
    if not _RELEASE_TAG.match(tag):
        return  # A branch install has no marker to mark.
    if os.environ.get("NEXUS_HUB_UPGRADE_DRY_RUN") == "1":
        print(f"[dry-run] would mark {tag} as chosen on purpose")
        return
    path = install_home() / PINNED_REF_FILE
    if _read_pin()[0] != tag:
        return  # The bootstrap did not install it; leave the marker as it is.
    try:
        path.write_text(f"{tag}\n{EXPLICIT_PIN}\n", encoding="utf-8")
    except OSError as exc:
        _eprint(f"nexus-hub: could not record the version lock: {exc}")


def run_bootstrap(ref: str | None = None) -> int:
    """Re-run the install bootstrap to upgrade in place. Honors the dry-run seam.

    `ref` (a tag such as `v4.7.0`, or a branch) is handed to the bootstrap through
    NEXUS_HUB_REF, the same variable a first install accepts, so a pinned upgrade
    and a first pinned install take one code path.
    """
    env = dict(os.environ)
    if ref:
        env["NEXUS_HUB_REF"] = ref
    if os.environ.get("NEXUS_HUB_UPGRADE_DRY_RUN") == "1":
        # Show the exact command rather than executing it (used by the tests and
        # by anyone who wants to inspect the re-run before trusting it).
        command = _bootstrap_command()
        if sys.platform == "win32":
            print(f"[dry-run] would download {_install_base()}/install.ps1 and run: {subprocess.list2cmdline(command)}")
        else:
            print(f"[dry-run] would upgrade by running: {command[-1]}")
        print(f"[dry-run] NEXUS_HUB_REF={env.get('NEXUS_HUB_REF', 'main')}")
        return 0
    _eprint("Upgrading by re-running the install bootstrap...")
    if sys.platform != "win32":
        return _launch_bootstrap(_bootstrap_command(), env)
    # A fresh folder, so install.ps1 finds no scripts\installer.ps1 beside it and
    # takes its standalone path, exactly as `irm | iex` does.
    workdir = Path(tempfile.mkdtemp(prefix="nexus-hub-upgrade-"))
    try:
        script = workdir / "install.ps1"
        try:
            text = fetch_text(f"{_install_base()}/install.ps1")
        except FetchError as exc:
            _eprint(f"nexus-hub: {exc}")
            _eprint(f"Upgrade directly instead:\n    {_manual_upgrade_hint()}")
            return 1
        # A byte-order mark, because Windows PowerShell 5.1 reads a file without
        # one in the ANSI code page.
        script.write_text(text, encoding="utf-8-sig", newline="")
        return _launch_bootstrap(_bootstrap_command(str(script)), env)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _manual_upgrade_hint() -> str:
    """The one-line bootstrap a person can paste to upgrade without this CLI."""
    base = _install_base()
    if sys.platform == "win32":
        return f"irm {base}/install.ps1 | iex"
    return f"curl -fsSL {base}/install.sh | bash"


def _launch_bootstrap(command: list[str], env: dict[str, str]) -> int:
    """Run the bootstrap; a refused start prints the manual command, not a traceback."""
    try:
        # Shares this console when one is visible, so the bootstrap's own messages,
        # download progress bar and any prompt appear here instead of in a hidden
        # console. Falls back to the windowless default for piped or agent hosts.
        return _PROCESS_POLICY["run_in_current_console"](command, env=env).returncode
    except OSError as exc:
        # Security software that blocks a process at creation surfaces here as
        # WinError 5 (Access is denied).
        _eprint(f"nexus-hub: could not start the installer: {exc}")
        _eprint(f"Upgrade directly instead:\n    {_manual_upgrade_hint()}")
        return 1


# --- Subcommands ------------------------------------------------------------


def cmd_version() -> int:
    """Print the installed version (or a clear 'unknown' note)."""
    version = read_installed_version()
    if version:
        print(f"nexus-hub {version}")
        return 0
    _eprint(
        "nexus-hub: installed version unknown "
        f"(no VERSION file under {install_home()}). Re-run the installer."
    )
    return 1


def _confirm_upgrade(assume_yes: bool) -> bool:
    """Ask whether to upgrade. Auto-yes with --yes; safe 'no' without a TTY."""
    if assume_yes:
        return True
    if not sys.stdin or not sys.stdin.isatty():
        _eprint(f"Run `nexus-hub upgrade --yes`, or upgrade directly with:\n    {_manual_upgrade_hint()}")
        return False
    try:
        answer = input("Upgrade now? [y/N] ").strip().lower()
    except EOFError:
        return False
    return answer in {"y", "yes"}


def cmd_upgrade(assume_yes: bool, to_ref: str | None = None, to_latest: bool = False) -> int:
    """Compare installed vs latest; show what's new; offer the in-place upgrade.

    Release installs (v4.7.0, revised v4.15.17): an install from a release tag
    moves to the newest release TAG (`v<latest>`, so the download stays
    verifiable), never to tip-of-branch. Plain `upgrade` offers that move; the
    y/N prompt names the current lock first. Only `--ref` locks a version on
    purpose (the marker's `explicit` line, also the rollback path); plain
    `upgrade --yes` refuses to move such a lock, because no person confirmed
    it, while `--latest` or an answered prompt moves it. Before v4.15.17 every
    release install refused, and `--latest` locked it again, so each upgrade
    needed the flag. Since v4.15.18 an install with no lock marker also moves
    to the release tag instead of re-downloading the unverified `main` branch;
    `--ref <branch>` still installs a branch on request.
    """
    installed = read_installed_version()
    installed_label = installed or "unknown"
    pinned, explicit = _read_pin()

    if to_ref:
        print(f"Installed: {installed_label}" + (f" (locked to {pinned})" if pinned else ""))
        print(f"Target:    {to_ref}")
        if not _confirm_upgrade(assume_yes):
            print("\nUpgrade skipped.")
            return 0
        rc = run_bootstrap(to_ref)
        if rc == 0:
            _mark_explicit_pin(to_ref)
        return rc

    try:
        latest = fetch_latest_version()
    except FetchError as exc:
        # Offline / fetch failure: clear message, non-zero exit, NO partial state
        # (nothing has been changed at this point).
        _eprint(f"nexus-hub upgrade: could not reach the project's GitHub -- {exc}")
        _eprint("Check your network connection and try again.")
        return 2

    print(f"Installed: {installed_label}" + (f" (locked to {pinned})" if pinned else ""))
    print(f"Latest:    {latest}")

    if installed and compare_semver(installed, latest) >= 0:
        print("\nYou are already on the latest version. Nothing to do.")
        return 0

    if pinned and explicit and assume_yes and not to_latest:
        _eprint(
            f"nexus-hub upgrade: this install was locked to {pinned} on purpose with --ref. Nothing was changed.\n"
            f"  To move to the latest release:   nexus-hub upgrade --latest\n"
            f"  To move to another version:      nexus-hub upgrade --ref v{latest}"
        )
        return 3

    # Behind (or unknown installed version): show a short what's-new summary.
    try:
        changelog = fetch_text(f"{_raw_base()}/CHANGELOG.md")
        whats_new = summarize_changelog(changelog, installed, latest)
    except Exception:  # noqa: BLE001 - notes are best-effort; never block the upgrade
        whats_new = ""  # The version comparison is enough.

    print(f"\nA newer version is available ({installed_label} -> {latest}).")
    if whats_new:
        print("\nWhat's new:\n")
        print(whats_new)

    if pinned and explicit:
        print(f"\nThis install was locked to {pinned} on purpose with --ref. Upgrading moves it to v{latest}.")

    if not _confirm_upgrade(assume_yes):
        print("\nUpgrade skipped.")
        return 0

    # Every install moves to the newest RELEASE TAG, never to tip-of-branch, so
    # the re-run stays on the verifiable artifact path (published SHA256SUMS).
    # An install without a lock marker used to re-download `main`, which has no
    # published checksum, and never gained a marker, so it stayed unverified.
    return run_bootstrap(f"v{latest}")


def cmd_verify(argv: list[str]) -> int:
    """Dispatch `nexus-hub verify` to the installed verify_install sibling.

    The verifier is a separate stdlib-only module so the integrity logic stays
    out of this network-capable CLI core (the only outbound call in this file is
    `upgrade`'s version check). Imported lazily so importing this module does
    not pull in the verifier; the CLI's own directory is put on sys.path so the
    sibling resolves both at runtime (~/.nexus-hub/scripts/) and in tests.
    """
    cli_dir = str(Path(__file__).resolve().parent)
    if cli_dir not in sys.path:
        sys.path.insert(0, cli_dir)
    try:
        import verify_install
    except ImportError as exc:  # pragma: no cover - missing install artifact
        _eprint(
            "nexus-hub verify: verify_install.py not found "
            f"({exc}). Re-run the installer."
        )
        return 2
    return verify_install.main(argv)


def cmd_setup_media(argv: list[str]) -> int:
    """Dispatch `nexus-hub setup-media` to the installed setup_media_keys sibling.

    The helper captures an optional stock-media API key (Pexels, for stock video)
    via a HIDDEN terminal prompt and stores it under ~/.nexus-hub/config/. It is
    run as a SUBPROCESS (not imported) with this CLI's own interpreter, inheriting
    stdin / stdout / stderr so the hidden getpass prompt reads from the real
    terminal; the key is never passed as an argument. This adds no outbound call
    (the setup helper makes none).
    """
    helper = Path(__file__).resolve().parent / "setup_media_keys.py"
    if not helper.is_file():  # pragma: no cover - missing install artifact
        _eprint(
            "nexus-hub setup-media: setup_media_keys.py not found "
            f"at {helper}. Re-run the installer."
        )
        return 2
    return subprocess.run([sys.executable, str(helper), *argv]).returncode


def cmd_attribution(argv: list[str]) -> int:
    """Forward attribution lifecycle commands to the installed Git guard."""
    helper = Path(__file__).resolve().parent / "nexus_git_attribution.py"
    if not helper.is_file():
        _eprint("Attribution guard missing. Re-run the Nexus-Hub installer.")
        return 2
    return subprocess.run([sys.executable, str(helper), *argv], check=False).returncode


def cmd_run_plan(argv: list[str]) -> int:
    """Forward `nexus-hub run-plan` to the installed full-run runner (v4.13.2)."""
    helper = Path(__file__).resolve().parent / "run_plan.py"
    if not helper.is_file():
        _eprint("run_plan.py missing. Re-run the Nexus-Hub installer.")
        return 2
    return subprocess.run([sys.executable, str(helper), *argv], check=False).returncode


def cmd_progress(argv: list[str]) -> int:
    """Show verified workflow status in a terminal independent of the agent host."""
    script = Path(__file__).resolve()
    relative = Path("skills/workflow/implement-phase/scripts/status_snapshot.py")
    candidates = (script.parents[1] / "catalog" / relative, install_home() / relative)
    helper = next((path for path in candidates if path.is_file()), None)
    if helper is None:
        _eprint("Progress reporter missing. Re-run the Nexus-Hub installer.")
        return 2
    import importlib.util

    spec = importlib.util.spec_from_file_location("nexus_progress_snapshot", helper)
    if spec is None or spec.loader is None:
        _eprint("Progress reporter could not be loaded. Re-run the Nexus-Hub installer.")
        return 2
    snapshot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(snapshot)
    output = [] if "--watch" in argv or "--report" in argv else ["--report"]
    return snapshot.main([*output, *argv])


def cmd_worktree(argv: list[str]) -> int:
    """Run `nexus-hub worktree` in-process from the installed nexus_worktrees sibling.

    The helper is loaded by path and registered in sys.modules before it executes, as
    its dataclasses require. Exit codes pass through: 0 complete, 2 refused before any
    mutation, 3 partial or cannot verify.
    """
    import importlib.util

    helper = Path(__file__).resolve().parent / "nexus_worktrees.py"
    if not helper.is_file():
        _eprint("nexus_worktrees.py missing. Re-run the Nexus-Hub installer.")
        return 2
    spec = importlib.util.spec_from_file_location("nexus_worktrees", helper)
    if spec is None or spec.loader is None:
        _eprint("nexus_worktrees.py could not be loaded. Re-run the Nexus-Hub installer.")
        return 2
    module = importlib.util.module_from_spec(spec)
    sys.modules["nexus_worktrees"] = module
    spec.loader.exec_module(module)
    return int(module.main(argv))


def cmd_usage(argv: list[str]) -> int:
    """Run usage recovery in-process, avoiding a script-path Python command."""
    import runpy
    candidates = [Path(__file__).resolve().parents[1] / "catalog" / "hooks",
                  install_home() / "src" / "catalog" / "hooks", install_home() / "hooks"]
    candidates.extend(Path.home() / provider / "hooks" for provider in (".claude", ".codex", ".cursor"))
    candidates.append(Path.home() / ".copilot" / "hooks" / "nexus-hub-scripts")
    for directory in candidates:
        helper = directory / "usage-guard.py"
        if helper.is_file():
            entry = runpy.run_path(str(helper)).get("usage_cli")
            if callable(entry):
                return entry(argv)
    _eprint("usage-guard.py missing. Re-run the Nexus-Hub installer.")
    return 2


def _is_source_tree(root: Path) -> bool:
    runner = root / "scripts" / "lib" / "integrations" / "runner.py"
    return runner.is_file() and (root / "catalog").is_dir()


def _init_source_root() -> Path | None:
    """Return the first source tree that can seed a project, or None.

    `init` copies catalog files into the project, so it needs a tree holding
    both the integration runner and `catalog/`. The installed tree under
    `~/.nexus-hub/scripts` has the runner but no catalog, so it never
    qualifies. Order: the checkout this CLI runs from, then the bootstrap's
    materialized source (`~/.nexus-hub/src`). `NEXUS_HUB_SRC`, when set, is the
    only candidate: cmd_init refuses an override that does not qualify rather
    than silently seeding from a different tree.
    """
    override = os.environ.get("NEXUS_HUB_SRC")
    if override:
        root = Path(override)
        return root if _is_source_tree(root) else None
    for root in (Path(__file__).resolve().parent.parent, install_home() / "src"):
        if _is_source_tree(root):
            return root
    return None


def cmd_init(argv: list[str]) -> int:
    """Forward `nexus-hub init` to the integration runner's `init` subcommand.

    Mirrors `installer.sh init` / `installer.ps1 init`: the same runner, the
    same `NEXUS_HUB_INIT=1` intent marker, and every token forwarded verbatim
    (`--target`, `--dry-run`, `--overwrite`, `--project-name`, `--quiet`).
    """
    root = _init_source_root()
    override = os.environ.get("NEXUS_HUB_SRC")
    if root is None and override:
        _eprint(
            f"NEXUS_HUB_SRC={override} is not a Nexus-Hub source tree "
            "(it needs scripts/lib/integrations/runner.py and catalog/). "
            "Point it at a checkout, or unset it to use the installed source."
        )
        return 2
    if root is None:
        _eprint(
            "nexus-hub init needs the Nexus-Hub source tree (runner and catalog), "
            f"but none was found (checked NEXUS_HUB_SRC and {install_home() / 'src'}). "
            "Re-run the one-line installer, set NEXUS_HUB_SRC to a checkout, or run "
            "`bash <checkout>/scripts/installer.sh init` from the project."
        )
        return 2
    runner = root / "scripts" / "lib" / "integrations" / "runner.py"
    env = dict(os.environ, NEXUS_HUB_INIT="1")
    return subprocess.run(
        [sys.executable, str(runner), "init", *argv], check=False, env=env
    ).returncode


def _run_runner(subcommand: str, argv: list[str]) -> int:
    """Run one integration-runner subcommand with the user's arguments."""
    root = _init_source_root()
    runner = (
        root / "scripts/lib/integrations/runner.py"
        if root is not None
        else install_home() / "scripts/lib/integrations/runner.py"
    )
    if (root is None and os.environ.get("NEXUS_HUB_SRC")) or not runner.is_file():
        _eprint(
            f"nexus-hub {subcommand} needs the bundled integration runner; "
            "set NEXUS_HUB_SRC to a checkout or rerun the installer."
        )
        return 2
    return subprocess.run(
        [sys.executable, str(runner), subcommand, *argv], check=False
    ).returncode


def cmd_doctor(argv: list[str]) -> int:
    """Expose the existing integration doctor and read-only settings diagnostics."""
    return _run_runner("doctor", argv)


def cmd_prune_undetected(argv: list[str]) -> int:
    """Preview, then with --yes remove, Nexus-Hub files for tools not installed (v4.14.7)."""
    return _run_runner("prune-undetected", argv)


def cmd_map(argv: list[str]) -> int:
    """Dispatch `nexus-hub map` to the nexus-code-search context-map CLI.

    Late-imports the extension so this network-capable CLI core does not pull in
    the code-search package on every invocation. The heavy logic lives entirely
    in the extension (`nexus_code_search.contextmap.cli`), so no installer change
    is needed to surface this verb -- this dispatcher is already installed. Adds
    no outbound call (context-map generation is strictly local). Mirrors the
    late-import + pip-hint pattern used by scripts/nexus_hub_affected.py.
    """
    try:
        from nexus_code_search.contextmap.cli import main as map_main
    except ImportError as exc:  # pragma: no cover - missing optional extension
        _eprint(
            "nexus-hub map: nexus-code-search package not installed "
            f"({exc}). Install with `pip install nexus-code-search`."
        )
        return 2
    return map_main(argv)


# --- Organization knowledge connection -------------------------------------


class OrgCliError(Exception):
    """An expected organization CLI failure with a user-actionable message."""


def _org_root() -> Path:
    """Return the Nexus-Hub-owned organization state directory."""

    return install_home() / "org"


def _org_connection_path() -> Path:
    return _org_root() / "connection.json"


def _org_repo_path() -> Path:
    return _org_root() / "repo"


def _utc_now() -> str:
    """Return a stable UTC timestamp for the connection record."""

    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _looks_like_git_url(value: str) -> bool:
    """Distinguish explicit Git remotes from local filesystem paths."""

    return bool(_GIT_URL_RE.match(value) or _GIT_SCP_RE.match(value))


def sanitize_branch_name(raw: str) -> str:
    """Map a branch name to the installer's filesystem-safe cache token."""

    sanitized = re.sub(r"[^A-Za-z0-9._-]", "-", raw)
    sanitized = sanitized.replace("..", "-")
    sanitized = re.sub(r"^[-.]", "", sanitized, count=1)
    return sanitized or "branch"


def _resolve_org_path(value: str) -> Path:
    """Resolve an existing local bundle directory without accepting null bytes."""

    if "\x00" in value:
        raise ValueError(f"Null byte in path: {value!r}")
    try:
        path = Path(value).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError(f"Organization bundle path does not exist: {value}") from exc
    if not path.is_dir():
        raise ValueError(f"Organization bundle path is not a directory: {path}")
    return path


def _load_org_knowledge():
    """Load the validator from the installed ``scripts/lib`` tree on demand.

    Both launchers execute this file from ``~/.nexus-hub/scripts`` and both
    installers recursively copy ``scripts/lib`` beside it. Adding the exact
    integrations directory to ``sys.path`` loads only the standalone validator,
    avoiding the broad ``lib.integrations`` registry import and any dependency
    on the caller's current working directory.
    """

    integrations_dir = str(Path(__file__).resolve().parent / "lib" / "integrations")
    if integrations_dir not in sys.path:
        sys.path.insert(0, integrations_dir)
    try:
        org_knowledge = importlib.import_module("org_knowledge")
    except ImportError as exc:  # pragma: no cover - missing install artifact
        raise OrgCliError(
            "organization validator not found; re-run the Nexus-Hub installer"
        ) from exc
    return org_knowledge


def _write_org_connection(state: dict[str, Any]) -> None:
    """Atomically replace ``connection.json`` with one complete JSON object."""

    root = _org_root()
    root.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix=".connection.",
            suffix=".tmp",
            dir=root,
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            json.dump(state, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        destination = _org_connection_path()
        for attempt in range(5):
            try:
                os.replace(temporary, destination)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                # Concurrent Windows replacements can briefly hold the target.
                # Retrying the same atomic operation preserves last-writer-wins.
                time.sleep(0.01 * (attempt + 1))
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _read_org_connection() -> dict[str, Any] | None:
    """Read and minimally validate the connection record."""

    path = _org_connection_path()
    if not path.exists():
        return None
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise OrgCliError(
            f"cannot read organization connection at {path}: {exc}"
        ) from exc
    if not isinstance(state, dict):
        raise OrgCliError(f"organization connection at {path} is not a JSON object")
    required = {
        "schema_version",
        "source_type",
        "source",
        "branch",
        "connected_at",
        "last_sync",
    }
    missing = sorted(required - set(state))
    if missing:
        raise OrgCliError(
            "organization connection is missing required fields: " + ", ".join(missing)
        )
    if state["schema_version"] != ORG_CONNECTION_SCHEMA_VERSION:
        raise OrgCliError(
            f"unsupported organization connection schema: {state['schema_version']!r}"
        )
    if state["source_type"] not in {"dir", "git"}:
        raise OrgCliError(
            f"unsupported organization source type: {state['source_type']!r}"
        )
    return state


def _diagnostic_tail(proc: subprocess.CompletedProcess[str]) -> str:
    """Return one useful line from a failed Git subprocess."""

    lines = [
        line.strip()
        for line in f"{proc.stderr}\n{proc.stdout}".splitlines()
        if line.strip()
    ]
    return lines[-1] if lines else f"git exited with status {proc.returncode}"


def _run_git(arguments: list[str], action: str) -> None:
    """Run Git through an argument list, never a shell-interpolated command."""

    try:
        proc = subprocess.run(
            ["git", *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        raise OrgCliError(f"{action} failed: git is unavailable ({exc})") from exc
    if proc.returncode != 0:
        raise OrgCliError(f"{action} failed: {_diagnostic_tail(proc)}")


def _remove_owned_path(path: Path) -> None:
    """Remove one exact Nexus-Hub-owned cache path."""

    if not path.exists() and not path.is_symlink():
        return
    if path.is_dir() and not path.is_symlink():

        def make_writable_and_retry(function, blocked_path, _exc_info):
            os.chmod(blocked_path, stat.S_IWRITE)
            function(blocked_path)

        shutil.rmtree(path, onerror=make_writable_and_retry)
    else:
        path.unlink()


#: Bounded retry for a directory rename that another process is transiently
#: blocking. On Windows `os.replace` on a DIRECTORY fails with PermissionError
#: (WinError 5) while any process holds a handle to a file inside it, and the
#: identical call succeeds once released. A lingering `git.exe` child from the
#: clone or fetch, an on-access scanner, or a desktop indexer is enough. This
#: surfaced as an intermittent test failure that moved between tests and never
#: reproduced in isolation (v4.9 BG-1); it is invisible on POSIX, where rename
#: ignores open handles.
#:
#: The retry is BOUNDED on purpose. A permanent permission problem is a real
#: failure the caller must see, so the last attempt re-raises rather than
#: swallowing it or spinning. The module already accepts this class of Windows
#: behavior for deletion, in `_remove_owned_path`'s chmod-and-retry handler.
_RENAME_RETRY_DELAYS = (0.05, 0.15, 0.3, 0.5)


def _replace_path_with_retry(src: Path, dst: Path) -> None:
    """`os.replace`, retrying a transiently-blocked rename a bounded number of times."""

    for delay in _RENAME_RETRY_DELAYS:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            time.sleep(delay)
    # Final attempt outside the loop, so a still-blocked rename raises the real
    # error to the caller instead of a synthesized one.
    os.replace(src, dst)


def _replace_org_repo(candidate: Path) -> None:
    """Replace the cached clone while restoring the old cache on rename failure."""

    destination = _org_repo_path()
    backup = _org_root() / f".repo-backup-{uuid.uuid4().hex}"
    had_destination = destination.exists() or destination.is_symlink()
    if had_destination:
        _replace_path_with_retry(destination, backup)
    try:
        _replace_path_with_retry(candidate, destination)
    except BaseException:
        if had_destination and backup.exists():
            try:
                _replace_path_with_retry(backup, destination)
            except OSError:
                # Best-effort restore, deliberately swallowed. The caller is
                # already unwinding a failure, and raising from here would
                # replace the original error with a less informative one. The
                # old cache staying at the backup path is the worst case, and
                # it is strictly better than losing the original diagnosis.
                pass
        raise
    if backup.exists() or backup.is_symlink():
        _remove_owned_path(backup)


def _validate_org_bundle(path: Path):
    validator = _load_org_knowledge()
    return validator.validate_bundle(path)


def _print_org_report(report) -> None:
    for warning in report.warnings:
        _eprint(f"warning: {warning}")
    for error in report.errors:
        _eprint(f"error: {error}")


def _confirm_org_action(prompt: str, override: bool, flag: str) -> bool:
    """Confirm a destructive replacement/removal, failing closed off-terminal."""

    if override:
        return True
    if not sys.stdin.isatty():
        _eprint(f"nexus-hub org: confirmation required; re-run with {flag}")
        return False
    try:
        answer = input(f"{prompt} [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in {"y", "yes"}


def _connect_org(source: str, branch: str | None, force: bool) -> int:
    connection_path = _org_connection_path()
    if connection_path.exists() and not _confirm_org_action(
        "Replace the existing organization connection?", force, "--force"
    ):
        return 2

    source_type = "git" if _looks_like_git_url(source) else "dir"
    bundle_path: Path
    candidate: Path | None = None
    try:
        if source_type == "git":
            root = _org_root()
            root.mkdir(parents=True, exist_ok=True)
            token = sanitize_branch_name(branch or "default")
            candidate = Path(tempfile.mkdtemp(prefix=f".repo-{token}-", dir=root))
            clone_args = ["clone", "--depth", "1"]
            if branch:
                clone_args.extend(["--branch", branch])
            clone_args.extend(["--", source, str(candidate)])
            _run_git(clone_args, "git clone")
            bundle_path = candidate
        else:
            if branch:
                raise OrgCliError("--branch is valid only for Git organization sources")
            try:
                bundle_path = _resolve_org_path(source)
            except ValueError as exc:
                raise OrgCliError(str(exc)) from exc

        report = _validate_org_bundle(bundle_path)
        _print_org_report(report)
        if not report.valid:
            return 2
        if source_type == "git" and candidate is not None:
            _replace_org_repo(candidate)
            candidate = None

        timestamp = _utc_now()
        _write_org_connection(
            {
                "schema_version": ORG_CONNECTION_SCHEMA_VERSION,
                "source_type": source_type,
                "source": source if source_type == "git" else str(bundle_path),
                "branch": branch,
                "connected_at": timestamp,
                "last_sync": timestamp,
            }
        )
    except (OrgCliError, OSError) as exc:
        _eprint(f"nexus-hub org connect: {exc}")
        return 2
    finally:
        if candidate is not None and (candidate.exists() or candidate.is_symlink()):
            _remove_owned_path(candidate)

    print(f"Connected organization bundle: {source}")
    print(report.summary())
    return 0


def _sync_org() -> int:
    try:
        state = _read_org_connection()
        if state is None:
            raise OrgCliError(
                "no organization bundle is connected; run `nexus-hub org connect <path-or-url>`"
            )
        if state["source_type"] == "git":
            bundle_path = _org_repo_path()
            if not bundle_path.is_dir():
                raise OrgCliError(
                    f"cached organization repository is missing: {bundle_path}"
                )
            _run_git(["-C", str(bundle_path), "pull", "--ff-only"], "git pull")
        else:
            try:
                bundle_path = _resolve_org_path(str(state["source"]))
            except ValueError as exc:
                raise OrgCliError(str(exc)) from exc

        report = _validate_org_bundle(bundle_path)
        _print_org_report(report)
        if not report.valid:
            return 2
        state["last_sync"] = _utc_now()
        _write_org_connection(state)
    except (OrgCliError, OSError) as exc:
        _eprint(f"nexus-hub org sync: {exc}")
        return 2

    print("Organization bundle synchronized.")
    print(report.summary())
    return 0


def _status_org() -> int:
    returncode = 0
    try:
        org = _load_org_knowledge()
        state = _read_org_connection()
        if state is None:
            print(
                "Organization knowledge is not connected. Run `nexus-hub org connect <path-or-url>`."
            )
            returncode = 1
            report = None
        else:
            bundle_path = (
                _org_repo_path()
                if state["source_type"] == "git"
                else _resolve_org_path(str(state["source"]))
            )
            report = _validate_org_bundle(bundle_path)
    except (OrgCliError, OSError, ValueError) as exc:
        _eprint(f"nexus-hub org status: {exc}")
        return 2

    if state is not None and report is not None:
        print("Organization knowledge connection")
        print(f"Source type: {state['source_type']}")
        print(f"Source: {state['source']}")
        print(f"Branch: {state['branch'] or '(default)'}")
        print(f"Connected at: {state['connected_at']}")
        print(f"Last sync: {state['last_sync']}")
        print(report.summary())
        _print_org_report(report)
        if not report.valid:
            returncode = 2

    print("Platform posture (all registered platforms; installation not required)")
    print(f"{'Platform':<18} {'Posture':<26} Justification")
    for key, classification, justification in org.platform_posture_rows():
        print(f"{key:<18} {classification:<26} {justification}")
    print(
        "These projections are instructions, not enforcement. Use the "
        "org-standards-authoring escalation guidance for platform-native managed policy."
    )
    return returncode


def _cleanup_installed_org_artifacts() -> int:
    """Remove organization artifacts owned by the installed global manifest."""

    manifest_path = install_home() / "install-manifest.json"
    if not manifest_path.exists():
        return 0
    package_root = str(Path(__file__).resolve().parent.parent)
    if package_root not in sys.path:
        sys.path.insert(0, package_root)
    try:
        from scripts.lib.integrations.base import InstallContext
        from scripts.lib.integrations.manifest import InstallManifest
        from scripts.lib.integrations.org_knowledge import remove_org_knowledge
    except ImportError as exc:  # pragma: no cover - incomplete installed tree
        raise OrgCliError(
            "organization lifecycle helpers not found; re-run the Nexus-Hub installer"
        ) from exc

    manifest = InstallManifest.load(manifest_path)
    context = InstallContext(
        repo_root=install_home() / "src",
        target_root=Path.home(),
        scope="global",
        overwrite=True,
        dry_run=False,
        manifest=manifest,
    )
    removed = 0
    for key in manifest.all_org_keys():
        removed += sum(
            action.action == "removed"
            for action in remove_org_knowledge(key, context)
        )
    manifest.save(manifest_path)
    return removed


def _disconnect_org(assume_yes: bool) -> int:
    connection = _org_connection_path()
    repository = _org_repo_path()
    if not connection.exists() and not repository.exists():
        print("Organization knowledge is already disconnected.")
        return 0
    if not _confirm_org_action(
        "Disconnect organization knowledge and remove its cached clone?",
        assume_yes,
        "--yes",
    ):
        return 2
    try:
        removed = _cleanup_installed_org_artifacts()
        if connection.exists() or connection.is_symlink():
            connection.unlink()
        _remove_owned_path(repository)
    except (OSError, OrgCliError, ValueError) as exc:
        _eprint(f"nexus-hub org disconnect: {exc}")
        return 2
    print("Organization knowledge disconnected.")
    if removed:
        print(f"Removed {removed} organization artifact(s) from the global install.")
    print("Workspace organization artifacts are removed on the next install or repair.")
    return 0


def _org_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nexus-hub org",
        description="Manage an organization knowledge bundle connection.",
    )
    actions = parser.add_subparsers(dest="org_command")
    connect = actions.add_parser(
        "connect", help="Connect a local directory or Git remote."
    )
    connect.add_argument("source", help="Bundle directory or Git URL.")
    connect.add_argument("--branch", help="Git branch to clone.")
    connect.add_argument(
        "--force", action="store_true", help="Replace an existing connection."
    )
    actions.add_parser("sync", help="Refresh and revalidate the connected bundle.")
    actions.add_parser("status", help="Show connection and validation status.")
    disconnect = actions.add_parser(
        "disconnect", help="Remove the connection and cached clone."
    )
    disconnect.add_argument(
        "--yes", action="store_true", help="Disconnect without prompting."
    )
    return parser


def cmd_org(argv: list[str]) -> int:
    """Dispatch ``nexus-hub org`` without letting the top-level parser alter args."""

    parser = _org_parser()
    if not argv:
        parser.print_help()
        return 0
    args = parser.parse_args(argv)
    if args.org_command == "connect":
        return _connect_org(args.source, args.branch, args.force)
    if args.org_command == "sync":
        return _sync_org()
    if args.org_command == "status":
        return _status_org()
    if args.org_command == "disconnect":
        return _disconnect_org(args.yes)
    parser.print_help()
    return 0


# --- Nexus-Hub Settings (read and write side) --------------------------------


class SettingsCliError(Exception):
    """An expected settings CLI failure with a user-actionable message."""


def _load_settings_control():
    """Load the settings engine from the installed ``scripts/lib`` tree on demand.

    Mirrors ``_load_org_knowledge``: both installers copy ``scripts/lib``
    recursively beside this file, and the package uses relative imports only, so
    one ``sys.path`` entry is enough and no working directory matters.
    """

    lib_dir = str(Path(__file__).resolve().parent / "lib")
    if lib_dir not in sys.path:
        sys.path.insert(0, lib_dir)
    try:
        return tuple(
            importlib.import_module(f"settings_control.{name}")
            for name in ("catalog", "readers", "resolve", "report")
        )
    except ImportError as exc:  # pragma: no cover - missing install artifact
        raise SettingsCliError("settings engine not found; re-run the Nexus-Hub installer") from exc


def _load_settings_apply():
    """The settings write side (``settings_control.apply``) and the catalog loader."""

    catalog_mod = _load_settings_control()[0]
    try:
        return catalog_mod, importlib.import_module("settings_control.apply")
    except ImportError as exc:  # pragma: no cover - missing install artifact
        raise SettingsCliError("settings engine not found; re-run the Nexus-Hub installer") from exc


def _settings_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nexus-hub settings",
        description="Show the default settings Nexus-Hub manages for Claude Code, Codex, and GitHub Copilot, and what overrides them.",
    )
    actions = parser.add_subparsers(dest="settings_command")
    show = actions.add_parser("show", help="Report the state of every control per tool.")
    explain = actions.add_parser("explain", help="Describe one control: sources, timing, overrides, and fixes.")
    explain.add_argument("control", help="Control id (effort, model, posture, attribution, git_guardrails).")
    set_cmd = actions.add_parser("set", help="Write a control's default for NEW sessions in each tool's user file. `set approvals <manual|auto|full-auto>` seals the approval mode and derives posture.")
    set_cmd.add_argument("control", help="Control id (effort, model, posture, attribution, git_guardrails).")
    set_cmd.add_argument("value", help="Value (see `nexus-hub settings explain <control>`).")
    reset = actions.add_parser("reset", help="Restore what `set` replaced, unless the key changed since.")
    reset.add_argument("control", help="Control id.")
    remove = actions.add_parser("remove-override", help="Remove a catalog-listed override key after you confirm; `reset` restores it.")
    remove.add_argument("control", help="Control id.")
    editor = actions.add_parser("record-editor-write", help="Record a VS Code setting the panel wrote (used by the panel).")
    editor.add_argument("payload", help='JSON: {"write": <catalog write id>, "previous": {"present": bool, "value": ...}, "new": ...}')
    owned = actions.add_parser("owned-keys", help="List the key paths in the ownership record per file (used by the installers).")
    owned.add_argument("--home", metavar="DIR", help="Home directory that holds .nexus-hub/ (default: the current user's).")
    for action in (show, explain, set_cmd, reset, remove, editor, owned):
        action.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    for action in (show, explain, set_cmd, reset, remove):
        action.add_argument("--project", metavar="DIR", help="Project whose settings files are read (default: the current directory).")
    for action in (show, set_cmd):
        action.add_argument("--editor-state", metavar="JSON", help='Editor settings the panel read, for example {"claudeCode.allowDangerouslySkipPermissions": true}; the CLI cannot read VS Code settings.')
    for action in (set_cmd, reset, remove):
        action.add_argument("--tool", metavar="TOOL", help="Limit to one tool (claude, codex, copilot-cli, vscode-copilot, cursor-cli, antigravity-cli, internal).")
        action.add_argument("--dry-run", action="store_true", help="Print what would change and write nothing.")
    return parser


def _settings_project(value: str | None) -> Path:
    project = Path(value) if value else Path.cwd()
    if not project.is_dir():
        raise SettingsCliError(f"--project is not a directory: {project}")
    return project.resolve()


def _settings_editor_state(value: str | None) -> dict:
    """The editor values the panel passes: a small JSON object of setting key to boolean or short text."""
    if not value:
        return {}
    try:
        data = json.loads(value) if len(value) <= 4096 else None
    except ValueError:
        data = None
    if not isinstance(data, dict) or not all(isinstance(k, str) and isinstance(v, (bool, str, type(None))) for k, v in data.items()):
        raise SettingsCliError("--editor-state must be a JSON object of setting keys to true, false, text or null for unset (at most 4096 characters)")
    return data


def _settings_attach_approvals(document: dict, catalog: dict, project: Path, editor_state: dict) -> None:
    """Add the approval mode to a `show` document; a missing store leaves the document unchanged."""
    try:
        apply = _load_settings_apply()[1]
        ctx = apply.Context(catalog, project=project, editor_state=editor_state)
        document["approvals"] = apply.approvals_state(ctx, document.get("records"))
    except Exception:  # noqa: BLE001 - show must still print without the store
        return


def _settings_approvals_line(document: dict) -> str:
    state = document.get("approvals")
    return f"\n\napprovals: {state['text']}" if state else ""


def _settings_show(as_json: bool, project: str | None, editor_state: str | None = None) -> int:
    catalog_mod, readers, resolve, report = _load_settings_control()
    catalog = catalog_mod.load_catalog()
    where = _settings_project(project)
    state = _settings_editor_state(editor_state)
    snapshot = readers.take_snapshot(catalog, project=where)
    document = report.build_report(catalog, snapshot, resolve.resolve(catalog, snapshot))
    _settings_attach_approvals(document, catalog, where, state)
    print(json.dumps(document, indent=2) if as_json else report.render_table(document) + _settings_approvals_line(document))
    return 0


def _settings_explain(control: str, as_json: bool, project: str | None) -> int:
    catalog_mod, _readers, _resolve, report = _load_settings_control()
    catalog = catalog_mod.load_catalog()
    _settings_project(project)
    try:
        data = report.explain_data(catalog, control)
    except KeyError as exc:
        raise SettingsCliError(f"unknown control {control!r}; known controls: {exc.args[0]}") from exc
    print(json.dumps(data, indent=2) if as_json else report.render_explain(data))
    return 0


def _settings_write(args: argparse.Namespace) -> int:
    """Run one write-side action and print its result; the document carries the exit code."""

    catalog_mod, apply = _load_settings_apply()
    catalog = catalog_mod.load_catalog()
    command = args.settings_command
    try:
        if command == "owned-keys":
            home = Path(args.home) if args.home else Path.home()
            document = apply.owned_keys(apply.Context(catalog, home=home))
            listing = [f"{file}: {'.'.join(path)}" for file, paths in document["files"].items() for path in paths]
            print(json.dumps(document, indent=2) if args.json else "\n".join(listing))
            return 0
        ctx = apply.Context(
            catalog, project=_settings_project(getattr(args, "project", None)),
            editor_state=_settings_editor_state(getattr(args, "editor_state", None)),
        )
        if command == "record-editor-write":
            document = apply.record_editor_write(ctx, args.payload)
            print(json.dumps(document, indent=2) if args.json else f"recorded {document['write']}")
            return int(document["exit_code"])
        if command == "set" and args.control == "approvals":
            if args.tool:
                raise apply.UsageError("approvals applies to every tool; --tool is not accepted")
            document = apply.set_approvals(ctx, args.value, dry_run=args.dry_run)
        elif command == "set":
            document = apply.set_control(ctx, args.control, args.value, args.tool, dry_run=args.dry_run)
        elif command == "reset":
            document = apply.reset_control(ctx, args.control, args.tool, dry_run=args.dry_run)
        else:
            if not args.tool:
                raise apply.UsageError("remove-override needs --tool")
            document = apply.remove_override(ctx, args.control, args.tool, dry_run=args.dry_run)
    except apply.UsageError as exc:
        _eprint(f"nexus-hub settings: {exc}")
        return 2
    except apply.RecordError as exc:
        _eprint(f"nexus-hub settings: {exc}")
        return 2
    except apply.Refusal as exc:
        _eprint(f"nexus-hub settings: {exc}")
        return 3
    print(json.dumps(document, indent=2) if args.json else apply.render_text(document))
    return int(document["exit_code"])


def cmd_settings(argv: list[str]) -> int:
    """Dispatch ``nexus-hub settings``; exit 2 for a catalog or argument error."""

    parser = _settings_parser()
    if not argv:
        parser.print_help()
        return 0
    args = parser.parse_args(argv)
    try:
        if args.settings_command == "show":
            return _settings_show(args.json, args.project, args.editor_state)
        if args.settings_command == "explain":
            return _settings_explain(args.control, args.json, args.project)
        if args.settings_command:
            return _settings_write(args)
    except SettingsCliError as exc:
        _eprint(f"nexus-hub settings: {exc}")
        return 2
    except Exception as exc:  # the catalog loader's CatalogError carries every finding
        findings = getattr(exc, "findings", None)
        if findings is None:
            raise
        _eprint("nexus-hub settings: the settings catalog is not valid:")
        for finding in findings:
            _eprint(f"  - {finding}")
        return 2
    parser.print_help()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nexus-hub",
        description="Nexus-Hub command-line interface.",
    )
    parser.add_argument(
        "-v", "--version", action="store_true", help="Print the installed version."
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("attribution", add_help=False, help="Install, check or restore user-attribution Git hooks; create checked tags.")
    sub.add_parser("version", help="Print the installed version.")
    up = sub.add_parser("upgrade", help="Check for and install the latest version.")
    up.add_argument(
        "-y", "--yes", action="store_true", help="Upgrade without prompting."
    )
    up.add_argument(
        "--ref",
        help="Install this tag or branch and keep it there on purpose (also the rollback path, e.g. --ref v4.6.0).",
    )
    up.add_argument(
        "--latest",
        action="store_true",
        help="Move to the newest release even when --ref locked the version (needed with --yes on such an install).",
    )
    # Registered only so `nexus-hub --help` lists it; `verify` is intercepted in
    # main() before parsing and its args are forwarded verbatim to the verifier
    # (argparse.REMAINDER mishandles a leading `--flag`, so we slice argv instead).
    sub.add_parser(
        "verify",
        add_help=False,
        help="Verify the installed catalog against the published SHA-256 manifest.",
    )
    # Like `verify`, `setup-media` is intercepted in main() before parsing and its
    # args are forwarded verbatim to the helper; registered here only so
    # `nexus-hub --help` lists it.
    sub.add_parser(
        "setup-media",
        add_help=False,
        help="Configure optional license-free stock-media API keys (e.g. Pexels for stock video).",
    )
    # `map` is intercepted in main() before parsing and forwarded verbatim to the
    # nexus-code-search context-map CLI (its own args: [root] --force --json).
    # Registered here only so `nexus-hub --help` lists it.
    sub.add_parser(
        "map",
        add_help=False,
        help="Compile a committed .nexus/CONTEXT-MAP.md from the local code graph.",
    )
    # `org` owns a nested parser and accepts paths/URLs that must be forwarded
    # byte-for-byte, so main() intercepts it before the top-level parser.
    sub.add_parser(
        "org",
        add_help=False,
        help="Connect, sync, inspect, or disconnect organization knowledge.",
    )
    # `run-plan` forwards its tokens (plan, --platform, --max-cycles) verbatim
    # to scripts/run_plan.py; registered here only so `nexus-hub --help` lists it.
    sub.add_parser(
        "run-plan",
        add_help=False,
        help="Relaunch a platform's headless CLI until a full /implement run is complete.",
    )
    # `init` forwards its tokens (--target, --dry-run, ...) verbatim to the
    # integration runner; registered here only so `nexus-hub --help` lists it.
    sub.add_parser(
        "init",
        add_help=False,
        help="Seed this project's surfaces (Antigravity .agents/, Cursor rules, Claude stub).",
    )
    sub.add_parser("doctor", add_help=False, help="Report managed-file health and persistent effort overrides without writing settings.")
    sub.add_parser(
        "prune-undetected",
        add_help=False,
        help="Preview, then with --yes remove, Nexus-Hub files left for tools that are not installed. Never deletes files you changed, settings files, or backups.",
    )
    # `settings` owns a nested parser, so main() intercepts it before this one.
    sub.add_parser("settings", add_help=False, help="Show the default settings Nexus-Hub manages for each tool and what overrides them.")
    sub.add_parser("usage", add_help=False, help="Inspect usage decisions or record a user-run recovery answer.")
    # `worktree` owns a nested parser in scripts/nexus_worktrees.py, so main() forwards it
    # before this parser runs; registered here only so `nexus-hub --help` lists it.
    sub.add_parser("worktree", add_help=False, help="Resolve, create, list, audit, migrate, and prune merged linked worktrees under one configured root.")
    sub.add_parser("progress", add_help=False, help="Read or watch workflow status in the terminal.")
    return parser


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw and raw[0] == "progress":
        return cmd_progress(raw[1:])
    if raw and raw[0] == "usage":
        return cmd_usage(raw[1:])
    if raw and raw[0] == "attribution":
        return cmd_attribution(raw[1:])

    # `verify` forwards every remaining token to the verifier verbatim, so its
    # own flags (--root/--manifest/--ignore-extra) are never swallowed by this
    # parser. Intercept it before argparse runs (see build_parser for why).
    if raw and raw[0] == "verify":
        return cmd_verify(raw[1:])

    # `setup-media` forwards its remaining tokens to the helper verbatim and runs
    # it as a subprocess (interactive hidden prompt), so intercept before argparse.
    if raw and raw[0] == "setup-media":
        return cmd_setup_media(raw[1:])

    # `map` forwards its remaining tokens ([root] --force --json) to the
    # extension's context-map CLI verbatim, so intercept before argparse.
    if raw and raw[0] == "map":
        return cmd_map(raw[1:])

    # `org` accepts a path-or-URL plus its own flags; preserve them verbatim and
    # let the dedicated parser enforce the connection lifecycle contract.
    if raw and raw[0] == "org":
        return cmd_org(raw[1:])

    if raw and raw[0] == "settings":
        return cmd_settings(raw[1:])

    if raw and raw[0] == "run-plan":
        return cmd_run_plan(raw[1:])

    if raw and raw[0] == "worktree":
        return cmd_worktree(raw[1:])

    if raw and raw[0] == "init":
        return cmd_init(raw[1:])

    if raw and raw[0] == "doctor":
        return cmd_doctor(raw[1:])

    if raw and raw[0] == "prune-undetected":
        return cmd_prune_undetected(raw[1:])

    parser = build_parser()
    args = parser.parse_args(raw)

    if args.version or args.command == "version":
        return cmd_version()
    if args.command == "upgrade":
        return cmd_upgrade(assume_yes=args.yes, to_ref=args.ref, to_latest=args.latest)

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
