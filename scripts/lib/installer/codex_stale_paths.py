"""Warn when ~/.codex/config.toml points at a Codex desktop app version that is gone.

The Codex desktop app (a Windows Store package, ``OpenAI.Codex_<version>_<arch>__<id>``)
writes absolute paths into ``config.toml`` (the ``notify`` command and the
``node_repl`` MCP server). An app update installs a new package folder and removes
the old one, so those paths then point at nothing and the Codex helper tools fail
until the app is opened once and rewrites them.

This module only reads: it never edits ``config.toml``. ``main`` prints at most one
warning line and always exits 0 so it can never fail an install. It does nothing on
non-Windows systems.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

PACKAGE = re.compile(r"(?P<base>[A-Za-z]:[\\/]+[^\"'\r\n]*?WindowsApps)[\\/]+(?P<name>OpenAI\.Codex_[^\\/\"'\r\n;]+)")
APPX_QUERY = "Get-AppxPackage -Name 'OpenAI.Codex' | ForEach-Object { $_.PackageFullName }"
QUERY_TIMEOUT = 30


def referenced_packages(text: str) -> list[tuple[str, str]]:
    """Return unique (WindowsApps folder, package folder name) pairs the config names."""
    seen: dict[tuple[str, str], None] = {}
    for match in PACKAGE.finditer(text):
        # A TOML basic string doubles every backslash; collapse to one separator.
        base = re.sub(r"[\\/]+", lambda _: "\\", match.group("base"))
        seen[(base, match.group("name"))] = None
    return list(seen)


def installed_packages() -> list[str]:
    """Names of the installed Codex desktop packages, from the Windows package registry."""
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", APPX_QUERY],
            capture_output=True,
            text=True,
            timeout=QUERY_TIMEOUT,
            check=False,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.strip() for line in done.stdout.splitlines() if line.strip().startswith("OpenAI.Codex_")]


def _version(package: str) -> str:
    parts = package.split("_")
    return parts[1] if len(parts) > 1 else package


def stale_warning(
    config: Path,
    installed: Callable[[], list[str]] = installed_packages,
    exists: Callable[[str], bool] = os.path.exists,
) -> str | None:
    """One warning line when the config names a missing package while another is installed."""
    try:
        text = config.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    missing = [(base, name) for base, name in referenced_packages(text) if not exists(f"{base}\\{name}")]
    if not missing:
        return None
    current = [name for name in installed() if all(name != gone for _, gone in missing)]
    if not current:
        return None
    gone_versions = ", ".join(sorted({_version(name) for _, name in missing}))
    return (
        f"Warning: {config} points at Codex desktop app version {gone_versions}, which is no longer "
        f"installed (installed: {_version(current[-1])}), so Codex helper tools fail. "
        "Open the Codex desktop app once to refresh the paths; Nexus-Hub does not edit this file."
    )


def main(argv: Sequence[str] | None = None) -> int:
    if os.name != "nt":
        return 0
    args = list(sys.argv[1:] if argv is None else argv)
    config = Path(args[0]) if args else Path.home() / ".codex" / "config.toml"
    line = stale_warning(config)
    if line:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
