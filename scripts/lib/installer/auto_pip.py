"""Install the optional Python packages the installer needs, for the current user.

The installers call this with the same interpreter that will later import the
package (``python auto_pip.py psutil tomlkit PyYAML``). For each package it
prints exactly one line:

- ``[OK] <pkg> already present``
- ``[OK] <pkg> installed (<python> -m pip install --user <pkg>)``
- ``[SKIPPED] <pkg> not installed: NEXUS_HUB_NO_AUTO_PIP is set. Install it with: ...``
- ``[FAILED] <pkg>: <last pip error line>. Install it manually with: ...``

Rules: never ``sudo``, never ``--break-system-packages``, never prompt, and
every pip child runs without a console window and under a time limit
(``NEXUS_HUB_PIP_TIMEOUT`` seconds, default 300). Inside a virtual environment
``--user`` is not allowed by pip, so the package goes into that environment.
Exit status is 0 when every package is usable afterwards (or skipped by the
opt-out), 1 when any install failed.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence

# Import expression proving the package is usable, per pip package name.
PROBES: dict[str, str] = {
    "psutil": "import psutil; psutil.Process().create_time()",
    "tomlkit": "import tomlkit",
    "PyYAML": "import yaml",
}
DEFAULT_PIP_TIMEOUT = 300
PROBE_TIMEOUT = 10


def _in_virtualenv() -> bool:
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def _run(argv: list[str], timeout: int) -> tuple[int, str]:
    """Run one child with no window and a time limit; return (code, output)."""
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    except OSError as exc:
        return 127, str(exc)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def usable(package: str) -> bool:
    """True when ``package`` imports in a fresh interpreter (no stale import cache)."""
    code, _ = _run([sys.executable, "-B", "-c", PROBES[package]], PROBE_TIMEOUT)
    return code == 0


def manual_command(package: str) -> str:
    user = "" if _in_virtualenv() else " --user"
    return f'"{sys.executable}" -m pip install{user} {package}'


def _last_error_line(output: str) -> str:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    errors = [line for line in lines if line.upper().startswith("ERROR")]
    return (errors or lines or ["pip produced no output"])[-1]


def ensure(package: str, environ: dict[str, str] | None = None) -> tuple[bool, str]:
    """Make ``package`` importable; return (ok, one report line)."""
    env = os.environ if environ is None else environ
    if usable(package):
        return True, f"[OK] {package} already present"
    if env.get("NEXUS_HUB_NO_AUTO_PIP", "").strip() not in ("", "0"):
        return True, (
            f"[SKIPPED] {package} not installed: NEXUS_HUB_NO_AUTO_PIP is set. "
            f"Install it with: {manual_command(package)}"
        )
    raw = env.get("NEXUS_HUB_PIP_TIMEOUT", "")
    timeout = int(raw) if raw.isdigit() and int(raw) > 0 else DEFAULT_PIP_TIMEOUT
    argv = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input"]
    if not _in_virtualenv():
        argv.append("--user")
    argv.append(package)
    code, output = _run(argv, timeout)
    if code == 0 and usable(package):
        return True, f"[OK] {package} installed ({manual_command(package)})"
    reason = _last_error_line(output) if code != 0 else f"pip finished but {package} still does not import"
    return False, f"[FAILED] {package}: {reason}. Install it manually with: {manual_command(package)}"


def main(argv: Sequence[str] | None = None) -> int:
    packages = list(sys.argv[1:] if argv is None else argv)
    unknown = [name for name in packages if name not in PROBES]
    if unknown or not packages:
        print(f"auto_pip: expected one or more of {', '.join(PROBES)}; got {unknown or 'nothing'}", file=sys.stderr)
        return 2
    failed = False
    for package in packages:
        ok, line = ensure(package)
        print(line)
        failed = failed or not ok
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
