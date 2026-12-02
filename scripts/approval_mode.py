#!/usr/bin/env python3
"""Sealed approval-mode store: read, write and show the `approvals` setting.

The mode (`manual`, `auto`, `full-auto`) lives in `<home>/approvals.json`, sealed
with an HMAC over the other fields keyed by the run secret (`runs/.secret`).

What the seal proves: integrity against hand edits and corruption. It does not
prove origin against a process that can read the run secret; an agent runs as
the user and can. Agent-issued changes are blocked by the `approval-mode-guard`
hook on hosts that run hooks (`guarded_hosts` in docs/policy/approval-modes.json);
what remains possible is recorded as known gap DF-19. See
docs/policy/approval-modes.md.

Every fault falls closed to `manual` with a fixed reason id and never raises to a
caller of `effective`. `full-auto` on a host without the guard is `auto`.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

import approval_binding

SCHEMA_VERSION = 1
MODES = ("manual", "auto", "full-auto")
FILE_NAME = "approvals.json"
COUNTER_NAME = "approvals-counter.dat"
GUARD_HOOK = "approval-mode-guard"
FIELDS = {"schema_version", "mode", "counter", "written_at", "seal"}


class WriteRefused(Exception):
    """A write that must not happen (unknown value, runner session, no secret)."""


@dataclass(frozen=True)
class Mode:
    """The effective mode with the reason a person can read."""

    value: str
    requested: str | None
    source: str  # "sealed" or "fallback"
    reason: str
    counter: int | None = None
    sealed_at: str | None = None


@dataclass(frozen=True)
class Proof:
    """What authorized a write. The caller (the settings engine or the installer) fills it."""

    via: str  # "presence" (settings engine after its presence check) or "installer"


def _home(env: Mapping[str, str]) -> Path:
    override = env.get("NEXUS_HUB_HOME")
    return Path(override) if override else Path.home() / ".nexus-hub"


def _runs(env: Mapping[str, str]) -> Path:
    override = env.get("NEXUS_HUB_RUNS_DIR")
    return Path(override) if override else _home(env) / "runs"


def mode_path(env: Mapping[str, str]) -> Path:
    return _home(env) / FILE_NAME


def counter_path(env: Mapping[str, str]) -> Path:
    return _runs(env) / COUNTER_NAME


def _seal(secret: bytes, body: Mapping[str, object]) -> str:
    return hmac.new(
        secret, approval_binding.canonical(dict(body)), hashlib.sha256
    ).hexdigest()


def _body(value: str, counter: int, written_at: str) -> dict[str, object]:
    return {
        "schema_version": SCHEMA_VERSION,
        "mode": value,
        "counter": counter,
        "written_at": written_at,
    }


def guard_registered(host: str | None, env: Mapping[str, str]) -> bool:
    """True when this host runs the guard hook and the session has not disabled it."""
    hosts = approval_binding.APPROVAL_MODE_TABLE["guarded_hosts"]
    disabled = {item.strip() for item in env.get("NEXUS_DISABLED_HOOKS", "").split(",")}
    return host in hosts and GUARD_HOOK not in disabled


def _fallback(
    reason: str, requested: str | None = None, counter: int | None = None
) -> Mode:
    return Mode("manual", requested, "fallback", reason, counter, None)


def _highest(env: Mapping[str, str], secret: bytes) -> int:
    """The highest sealed counter recorded under runs/, or 0 when none is readable."""
    try:
        data = json.loads(counter_path(env).read_text(encoding="utf-8"))
        highest = data["highest"]
        if type(highest) is int and hmac.compare_digest(
            str(data.get("seal", "")), _seal(secret, {"highest": highest})
        ):
            return highest
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # a missing or damaged counter reads as 0; the sealed mode file stays authoritative
    return 0


def _read_file(env: Mapping[str, str]) -> tuple[dict | None, str]:
    try:
        raw = mode_path(env).read_bytes()
    except FileNotFoundError:
        return None, "absent"
    except OSError:
        return None, "unreadable"
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "unreadable"
    if not isinstance(data, dict) or set(data) != FIELDS:
        return None, "unreadable"
    return data, "ok"


def effective(host: str | None, env: Mapping[str, str]) -> Mode:
    """The mode the checker must obey. Never raises; every fault is `manual`."""
    try:
        return _effective(host, env)
    except (
        Exception
    ):  # noqa: BLE001 - a fault in the store must read as manual, never as a crash
        return _fallback("unreadable")


def _effective(host: str | None, env: Mapping[str, str]) -> Mode:
    data, status = _read_file(env)
    if data is None:
        return _fallback(status)
    secret = approval_binding.run_secret(_runs(env), create=False)
    if secret is None:
        return _fallback("secret-unavailable")
    body = {k: data[k] for k in ("schema_version", "mode", "counter", "written_at")}
    if (
        not isinstance(data["seal"], str)
        or type(data["counter"]) is not int
        or not hmac.compare_digest(data["seal"], _seal(secret, body))
    ):
        return _fallback("seal-invalid")
    if (
        type(data["schema_version"]) is not int
        or data["schema_version"] > SCHEMA_VERSION
    ):
        return _fallback("newer-schema")
    if data["mode"] not in MODES:
        return _fallback("unknown-value")
    counter = data["counter"]
    if counter < _highest(env, secret):
        return _fallback("rolled-back", data["mode"], counter)
    value, reason = data["mode"], "sealed"
    if value == "full-auto" and not guard_registered(host, env):
        value, reason = "auto", "no-guard"
    return Mode(value, data["mode"], "sealed", reason, counter, str(data["written_at"]))


def _replace(source: str, target: Path) -> None:
    """os.replace, retried briefly: on Windows a reader holding the target open refuses it."""
    for attempt in range(40):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.025)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=".approvals-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        approval_binding.restrict(Path(name), directory=False)
        _replace(name, path)
    except OSError:
        Path(name).unlink(missing_ok=True)
        raise


def write(value: str, proof: Proof, env: Mapping[str, str] | None = None) -> Mode:
    """Seal and store `value`. The caller holds `settings-control.lock` and has checked presence."""
    env = os.environ if env is None else env
    if env.get("NEXUS_RUNNER_LAUNCH") == "1":
        raise WriteRefused("a runner-launched session cannot change the approval mode")
    if value not in MODES:
        raise WriteRefused(f"unknown approval mode {value!r}")
    if not isinstance(proof, Proof) or proof.via not in {"presence", "installer"}:
        raise WriteRefused("a write needs a proof of who authorized it")
    runs = _runs(env)
    runs.mkdir(parents=True, exist_ok=True)
    secret = approval_binding.run_secret(runs, create=True)
    if secret is None:
        raise WriteRefused("the run secret is unavailable")
    data, _ = _read_file(env)
    previous = data["counter"] if data and type(data.get("counter")) is int else 0
    counter = max(previous, _highest(env, secret)) + 1
    written_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    body = _body(value, counter, written_at)
    # The counter file first: a crash between the two writes then reads as the old file with a
    # higher recorded counter, which falls closed (`rolled-back`), never open.
    _atomic_write(
        counter_path(env),
        json.dumps({"highest": counter, "seal": _seal(secret, {"highest": counter})}),
    )
    _atomic_write(
        mode_path(env),
        json.dumps({**body, "seal": _seal(secret, body)}, indent=2) + "\n",
    )
    return _effective_after_write(env, value, counter, written_at)


def _effective_after_write(
    env: Mapping[str, str], value: str, counter: int, written_at: str
) -> Mode:
    return Mode(value, value, "sealed", "sealed", counter, written_at)


def init_default(env: Mapping[str, str] | None = None) -> Mode | None:
    """Brand-new install only: seal `auto` when no mode file exists. Returns None when it wrote nothing."""
    env = os.environ if env is None else env
    if mode_path(env).exists():
        return None
    return write("auto", Proof("installer"), env)


def _show(args: argparse.Namespace) -> int:
    # The checker reads the host from the session (CLAUDECODE), so `show` does too unless --host is given;
    # otherwise a sealed full-auto would always print as `auto (no-guard)`.
    host = args.host if args.host is not None else approval_binding.detect_host(dict(os.environ))
    mode = effective(host, os.environ)
    if args.json:
        print(json.dumps(asdict(mode), sort_keys=True))
    else:
        counter = "" if mode.counter is None else f", write {mode.counter}"
        print(f"{mode.value} ({mode.reason}{counter})")
    return 0


def _init_default(_args: argparse.Namespace) -> int:
    try:
        mode = init_default()
    except (WriteRefused, OSError) as exc:
        print(f"approval mode not written: {exc}", file=sys.stderr)
        return 1
    print(
        "approvals: left unchanged"
        if mode is None
        else f"approvals: sealed {mode.value}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    show = sub.add_parser("show", help="print the effective mode and its reason")
    show.add_argument("--json", action="store_true")
    show.add_argument(
        "--host", help="host key (for example claude); decides guard coverage; default: the session's host"
    )
    show.set_defaults(func=_show)
    default = sub.add_parser(
        "init-default", help="installer: seal auto on a brand-new install only"
    )
    default.set_defaults(func=_init_default)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
