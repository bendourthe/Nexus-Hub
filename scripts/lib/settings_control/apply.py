"""Write side of the Nexus-Hub Settings engine: set, reset, remove-override, the ownership record.

Every write is planned from catalog rows, never from built-in guesses: a control's
writes, their value maps, admission, and weakening values all come from
`catalog.json`, so a catalog edit changes behavior with no code change. A write
whose catalog row is Not-Settable is reported as skipped with the catalog's reason.

The shared effort choice lives in `~/.nexus-hub/preferences.json`. The ownership
record `~/.nexus-hub/settings-control.json` holds, per tool, file, and key path (a segment array), the first
previous value and the value Nexus-Hub wrote. `reset` restores a key only while its
current value still equals what was written; otherwise it refuses, names both
values, and drops the entry as user-owned. Entries whose tool, file, and key path do
not match a catalog row exactly are ignored and reported, and no file path is ever
taken from the record.

Safety-weakening writes need a person: an interactive terminal (stdin and stdout
are both a TTY and the person types `yes`) or a one-time panel confirmation. The
same holds for every `remove-override` and for a `reset` that would put back a
weaker value than the one Nexus-Hub wrote. All of them are refused when an
agent-session marker named in the catalog is in the environment. There is no flag
that bypasses this.

The panel confirmation is a file holding only the SHA-256 of a nonce, plus the exact
action, control, value, and tool. The panel hands the nonce itself to the one process
it starts, through that process's environment, so reading the file yields nothing
usable. A same-user process that sets the environment itself can still forge a
confirmation, so the agent-marker refusal and the terminal test are the barriers that
matter, and an agent-call hook rule (DF-25) is the planned second layer.

Every read-modify-write of the record runs under an exclusive lock file
(`settings-control.lock`), so two commands at once never lose an entry.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import json
import os
import re
import shutil
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

from . import modes, readers, resolve, writers
from .catalog import (
    MODEL_ID_SEGMENT,
    NEVER_WRITE_REASON,
    PROFILE_ID_SEGMENT,
    PROJECT_FILES,
    USER_FILE_IDS,
    WEAKENING_NATIVE,
    joined_key,
    load_claude_model_ids,
    never_written,
    write_groups,
)
from .effort import codex_levels, mapped

SCHEMA_VERSION = 1
RECORD_NAME = "settings-control.json"
LOCK_NAME = "settings-control.lock"
LOCK_SECONDS = 30
TOKEN_NAME = "settings-panel-token.json"
TOKEN_SECONDS = 30
NONCE_ENV = "NEXUS_SETTINGS_PANEL_NONCE"
NONCE_MIN = 32
# The panel sets this on `set`: it never shows the state afterwards, and reading it starts both vendor command lines.
SKIP_READBACK_ENV = "NEXUS_SETTINGS_SKIP_READBACK"
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@\[\]-]{0,127}\Z")
MODEL_VALUE_LIMIT = 200
EXIT_OK, EXIT_PARTIAL, EXIT_USAGE, EXIT_REFUSED, EXIT_NOTHING = 0, 1, 2, 3, 4


class UsageError(Exception):
    """A bad control, value, or option. Exit 2."""


class RecordError(Exception):
    """The ownership record cannot be read or written. Exit 2."""


class Refusal(Exception):
    """A safety-weakening change without a person present. Exit 3."""


def _now_text() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_tty() -> bool:
    try:
        return bool(sys.stdin.isatty() and sys.stdout.isatty())
    except (AttributeError, ValueError, OSError):
        return False  # a test that cannot be performed means no person is present


def _ask(prompt: str) -> str:
    print(prompt, end="", file=sys.stderr, flush=True)
    return sys.stdin.readline()


@dataclass
class Context:
    """Everything one invocation needs. Tests replace the seams; the CLI passes none."""

    catalog: dict[str, Any]
    home: Path = field(default_factory=Path.home)
    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    project: Path | None = None
    platform: str = field(default_factory=readers.platform_name)
    claude_ids: list[str] | None = None
    which: Callable[[str], str | None] | None = None
    version_runner: Callable[[list[str]], tuple[str | None, str | None]] = readers.run_version
    is_tty: Callable[[], bool] = _is_tty
    ask: Callable[[str], str] = _ask
    clock: Callable[[], float] = time.time
    say: Callable[[str], None] = lambda text: print(text, file=sys.stderr)
    #: Test seams for the approval-mode choice: the folder that holds managed-settings.json and requirements.toml,
    #: a root check, and values the panel read from the editor (the CLI cannot read VS Code settings).
    managed_dir: Path | None = None
    is_root: Callable[[], bool] | None = None
    editor_state: Mapping[str, Any] = field(default_factory=dict)

    def ids(self) -> list[str]:
        return load_claude_model_ids() if self.claude_ids is None else list(self.claude_ids)


# --------------------------------------------------------------------------
# Catalog lookups
# --------------------------------------------------------------------------


def _fmt(file: str) -> str:
    return "toml" if file.endswith(".toml") else "json"


def _user_path(ctx: Context, file: str) -> Path:
    file_id = USER_FILE_IDS[file]
    assert file_id is not None
    path = readers.file_path(file_id, ctx.home, ctx.env, ctx.project, ctx.platform)
    assert path is not None
    return path


def _display(ctx: Context, path: Path) -> str:
    return readers.display_path(path, ctx.home, ctx.project)


def _control(catalog: dict[str, Any], control_id: str) -> dict[str, Any]:
    for control in catalog["controls"]:
        if control["id"] == control_id:
            return control
    raise UsageError(f"unknown control {control_id!r}; known controls: " + ", ".join(c["id"] for c in catalog["controls"]))


def _check_tool(catalog: dict[str, Any], tool: str | None) -> None:
    known = set(catalog["tools"]) | {"internal"}
    if tool is not None and tool not in known:
        raise UsageError(f"unknown tool {tool!r}; known tools: " + ", ".join(sorted(known)))


def _printable_ascii(text: str) -> bool:
    return all(" " <= char <= "~" for char in text)


def validate_value(control: dict[str, Any], value: str) -> None:
    """Refuse a value the control does not accept, with the catalog's list in the message."""
    if value in control.get("never_written", []):
        raise UsageError(f"{value!r} is never written as a default for {control['id']}: no vendor documents it as a user-level setting")
    allowed = control["values"]
    if isinstance(allowed, list):
        if value not in allowed:
            raise UsageError(f"{value!r} is not a value for {control['id']}; use one of: " + ", ".join(allowed))
        return
    if not value or len(value) > MODEL_VALUE_LIMIT or not _printable_ascii(value) or value != value.strip() or value.startswith("-"):
        raise UsageError(
            f"{value!r} is not a usable {control['id']} value (1 to {MODEL_VALUE_LIMIT} printable ASCII characters, "
            "no space at either end, and not starting with a hyphen)"
        )


def _native_for(write: dict[str, Any], value: str) -> tuple[bool, Any, str]:
    """(mappable, native value, reason). A control value with no faithful mapping is Not-Settable.

    A value listed in the write's `absent_values` is written by removing the key (`writers.ABSENT`).
    """
    if value in write.get("absent_values", []):
        return True, writers.ABSENT, ""
    if write["value_map"]:
        if value in write["value_map"]:
            return True, write["value_map"][value], ""
        return False, None, f"no faithful {write['tool']} setting for {value!r}"
    return True, value, ""


def _weakens(write: dict[str, Any], value: str, native: Any) -> bool:
    if write["weakens_safety"] and value in write["weakening_values"]:
        return True
    return isinstance(native, (str, bool)) and (write["tool"], joined_key(write), native) in WEAKENING_NATIVE


def _costs(write: dict[str, Any], value: str) -> bool:
    """True when this control value raises cost and so needs a person present, like a safety-lowering value."""
    return value in write.get("cost_values", [])


def _restores_costlier(entry: dict[str, Any], row: dict[str, Any]) -> bool:
    """True when putting back this entry's previous value would turn a cost-raising value on."""
    previous = entry["previous"]
    if not previous["present"]:
        return False
    cost_natives = [row.get("value_map", {})[v] for v in row.get("cost_values", []) if v in row.get("value_map", {})]
    aliases = [alias for alias, control in row.get("value_aliases", {}).items() if control in row.get("cost_values", [])]
    value = previous.get("value")
    return any(writers.same(value, native) for native in cost_natives) or (isinstance(value, str) and value in aliases)


def _omitted_reason(catalog: dict[str, Any], write: dict[str, Any]) -> str | None:
    joined = joined_key(write)
    exceptions = catalog.get("omitted_user_choice_exceptions", {}).get(write["tool"], [])
    for name in catalog["omitted_keys"].get(write["tool"], []):
        if (joined == name or joined.startswith(name + ".")) and joined not in exceptions:
            return f"{joined} is an omitted key that Nexus-Hub never writes"
    return None


def check_write_allowed(catalog: dict[str, Any], write: dict[str, Any], native: Any) -> str | None:
    """Re-run the catalog's own rules for one concrete write at run time; a reason, or None."""
    joined = joined_key(write)
    omitted = _omitted_reason(catalog, write)
    if omitted:
        return omitted
    if write["tool"] == "codex" and write["key_path"] == ["approval_policy"] and native == "untrusted":
        return "untrusted is retired and never written"
    if write["key_path"][-1] == "effortLevel" and native == "max":
        return "max is never written as a default effort"
    if native is writers.ABSENT:
        return None  # removing a key this write owns is how its off value is reached
    if native is None and write["surface"] == "vscode-host":
        return None  # an editor key left unset is how the mode is reached; the panel removes it
    if isinstance(write["values"], list) and not isinstance(native, dict) and native not in write["values"]:
        return f"{native!r} is not a value the catalog lists for {joined}"
    return None


def _leaves(key_path: tuple[str, ...], native: Any) -> list[tuple[tuple[str, ...], Any]]:
    """A dict value is written leaf by leaf so unrelated sub-keys the user holds survive."""
    if isinstance(native, dict) and native:
        return [leaf for key, child in native.items() for leaf in _leaves((*key_path, key), child)]
    return [(key_path, native)]


# --------------------------------------------------------------------------
# Ownership record
# --------------------------------------------------------------------------


def record_path(home: Path) -> Path:
    return home / ".nexus-hub" / RECORD_NAME


def _record_hint(home: Path) -> str:
    return f"repair or delete {record_path(home)} (it holds the previous values `reset` restores), then run the command again"


def load_record(home: Path) -> dict[str, Any]:
    """The record, or an empty one when it is absent. An unreadable record raises `RecordError`."""
    path = record_path(home)
    try:
        if not path.exists():
            return {"schema_version": SCHEMA_VERSION, "entries": []}
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise RecordError(f"the ownership record cannot be read ({exc}); {_record_hint(home)}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION or not isinstance(data.get("entries"), list):
        raise RecordError(f"the ownership record is not a version {SCHEMA_VERSION} record; {_record_hint(home)}")
    return data


def save_record(home: Path, record: dict[str, Any]) -> None:
    """Atomic, owner-only. Never called on a record that could not be read."""
    path = record_path(home)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=path.parent, prefix=".settings-control-", suffix=".tmp")
        temp = Path(name)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write((json.dumps(record, indent=2, ensure_ascii=True) + "\n").encode("ascii"))
                stream.flush()
                os.fsync(stream.fileno())
            if sys.platform == "win32":
                writers.owner_only_windows(temp)
            else:
                os.chmod(temp, 0o600)
            writers.replace_file(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    except OSError as exc:
        raise RecordError(f"the ownership record cannot be written ({exc.strerror or exc}); {_record_hint(home)}") from exc


def _try_lock(fd: int) -> bool:
    try:
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def _unlock(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def record_lock(home: Path, timeout: float | None = None) -> Iterator[None]:
    """Hold the exclusive cross-process lock that guards every change to the record and the files it describes.

    It is an operating system advisory lock on `settings-control.lock` (fcntl or msvcrt, the same
    pattern the installer uses), so a process that dies releases it. A command that cannot get the
    lock in `LOCK_SECONDS` stops with a message and has written nothing.
    """
    limit = LOCK_SECONDS if timeout is None else timeout
    path = record_path(home).with_name(LOCK_NAME)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as exc:
        raise RecordError(f"the ownership record lock cannot be opened ({exc.strerror or exc}); {_record_hint(home)}") from exc
    deadline = time.monotonic() + limit
    try:
        while not _try_lock(fd):
            if time.monotonic() >= deadline:
                raise RecordError("another nexus-hub settings command is updating the record; wait for it to finish, then run this command again")
            time.sleep(0.05)
        try:
            yield
        finally:
            _unlock(fd)
    finally:
        os.close(fd)


@dataclass(frozen=True)
class Matched:
    kind: str  # "file" | "editor" | "override-removal"
    row: dict[str, Any]
    control: str
    tool: str
    file: str


def _entry_shape_ok(entry: Any) -> bool:
    def state(node: Any) -> bool:
        return isinstance(node, dict) and isinstance(node.get("present"), bool) and ("value" in node or not node["present"])

    return (
        isinstance(entry, dict) and isinstance(entry.get("tool"), str) and isinstance(entry.get("file"), str)
        and isinstance(entry.get("key_path"), list) and bool(entry["key_path"]) and all(isinstance(p, str) for p in entry["key_path"])
        and state(entry.get("previous")) and state(entry.get("new"))
    )


def _path_matches(row_path: list[str], entry_path: list[str]) -> bool:
    if len(row_path) != len(entry_path):
        return False
    return all(
        (MODEL_ID.match(got) is not None) if want in (MODEL_ID_SEGMENT, PROFILE_ID_SEGMENT) else want == got
        for want, got in zip(row_path, entry_path)
    )


def _leaf_allowed(write: dict[str, Any], tail: list[str]) -> bool:
    def inside(node: Any, path: list[str]) -> bool:
        if not path:
            return True
        return isinstance(node, dict) and path[0] in node and inside(node[path[0]], path[1:])

    return any(inside(v, tail) for v in write["value_map"].values() if isinstance(v, dict))


def _control_map(catalog: dict[str, Any]) -> dict[str, str]:
    return {wid: control["id"] for control in catalog["controls"] for wid in control["writes"]}


def match_entry(catalog: dict[str, Any], entry: Any, controls: dict[str, str] | None = None) -> Matched | None:
    """The admitted catalog row an entry belongs to, by exact tool, file, and key path; None otherwise.

    A row that is Not-Settable, or that names an omitted key, never matches: the record is a user file,
    and an entry for such a key can only be forged or left over from an older catalog.
    """
    if not _entry_shape_ok(entry):
        return None
    tool, file, path = entry["tool"], entry["file"], entry["key_path"]
    controls = _control_map(catalog) if controls is None else controls
    for write in catalog["writes"]:
        if write["tool"] != tool or write["file"] != file:
            continue
        if write["admission"] != "admitted" or _omitted_reason(catalog, write):
            continue
        base = write["key_path"]
        head, tail = path[: len(base)], path[len(base):]
        if len(path) < len(base) or not _path_matches(base, head):
            continue
        if tail and not _leaf_allowed(write, tail):
            continue
        kind = "editor" if file == "vscode-config" else "file"
        if entry.get("kind", kind) == kind:
            return Matched(kind, write, controls[write["id"]], tool, file)
    for row in catalog.get("removable_overrides", []):
        if row["tool"] == tool and row["file"] == file and row["key_path"] == path and entry.get("kind") == "override-removal":
            return Matched("override-removal", row, row["control"], tool, file)
    return None


def _split_record(ctx: Context, record: dict[str, Any]) -> tuple[list[tuple[dict[str, Any], Matched]], list[str]]:
    good: list[tuple[dict[str, Any], Matched]] = []
    ignored: list[str] = []
    controls = _control_map(ctx.catalog)
    for entry in record["entries"]:
        matched = match_entry(ctx.catalog, entry, controls)
        if matched is None:
            shown = ".".join(str(p) for p in entry["key_path"]) if isinstance(entry, dict) and isinstance(entry.get("key_path"), list) else "?"
            tool = entry.get("tool") if isinstance(entry, dict) else "?"
            ignored.append(f"ignored a record entry that matches no catalog write ({tool} {shown})")
        else:
            if matched.file in PROJECT_FILES and (ctx.project is None or entry.get("project") != str(ctx.project.resolve())):
                continue  # another workspace's ownership is retained, never applied here
            good.append((entry, matched))
    return good, ignored


def owned_keys(ctx: Context) -> dict[str, Any]:
    """Key paths of every valid record entry, grouped by catalog file, for the installers."""
    good, ignored = _split_record(ctx, load_record(ctx.home))
    files: dict[str, list[list[str]]] = {}
    seen: set[tuple[str, tuple[str, ...]]] = set()
    for entry, matched in good:
        key = (matched.file, tuple(entry["key_path"]))
        if key not in seen:
            seen.add(key)
            files.setdefault(matched.file, []).append(list(entry["key_path"]))
    dotted = {file: [".".join(path) for path in paths] for file, paths in files.items()}  # for jq and PowerShell, which join no arrays
    return {"schema_version": SCHEMA_VERSION, "files": files, "dotted": dotted, "ignored": ignored}


def _find(entries: list[dict[str, Any]], tool: str, file: str, key_path: list[str], project: str | None = None) -> dict[str, Any] | None:
    for entry in entries:
        if isinstance(entry, dict) and (entry.get("tool"), entry.get("file"), entry.get("key_path"), entry.get("project")) == (tool, file, key_path, project):
            return entry
    return None


def _state(present: bool, value: Any) -> dict[str, Any]:
    return {"present": True, "value": value} if present else {"present": False}


def _upsert(record: dict[str, Any], base: dict[str, Any], change: writers.Change, *, file_created: bool) -> None:
    """Add or update one entry, keeping the first previous value of a repeated set."""
    path = list(change.key_path)
    existing = _find(record["entries"], base["tool"], base["file"], path, base.get("project"))
    now = _now_text()
    if existing is not None:
        existing["new"] = _state(change.new_present, change.new)
        existing["at"] = now
        return
    entry: dict[str, Any] = {
        "kind": base["kind"], "tool": base["tool"], "file": base["file"], "key_path": path,
        "previous": _state(change.previous_present, change.previous), "new": _state(change.new_present, change.new),
        "created_depth": change.created_depth, "file_created": file_created, "at": now,
    }
    if base.get("project") is not None:
        entry["project"] = base["project"]
    hint = base.get("restore_hint") or (change.removal if not change.new_present else None)
    if hint:
        entry["restore_hint"] = hint  # retain the original text and position across a later override removal
    record["entries"].append(entry)


# --------------------------------------------------------------------------
# Human presence
# --------------------------------------------------------------------------


def agent_markers(catalog: dict[str, Any]) -> list[str]:
    """Every agent-session marker variable the catalog names, for any tool."""
    return sorted({name for info in catalog["tools"].values() for name in info.get("agent_session_markers", [])})


def _token_path(home: Path) -> Path:
    return home / ".nexus-hub" / TOKEN_NAME


def _nonce_matches(ctx: Context, digest: Any) -> bool:
    """True when the nonce this process was started with hashes to the digest in the token file."""
    nonce = ctx.env.get(NONCE_ENV, "")
    if not isinstance(digest, str) or len(digest) != 64 or len(nonce) < NONCE_MIN:
        return False
    return hmac.compare_digest(hashlib.sha256(nonce.encode("utf-8")).hexdigest().encode("ascii"), digest.lower().encode("ascii", "replace"))


def _consume_token(ctx: Context, action: str, control: str, value: str | None, tool: str | None) -> bool:
    """Read and delete the panel token; True only when it is fresh, names this exact change, and fits this process's nonce."""
    path = _token_path(ctx.home)
    if not path.exists():
        return False
    try:
        info = os.stat(path)
        text = path.read_text(encoding="utf-8")
        owner_ok = True
        if hasattr(os, "getuid"):
            owner_ok = info.st_uid == os.getuid() and (info.st_mode & 0o077) == 0
        path.unlink()  # consumed whether or not it is valid, so it can never be replayed
        token = json.loads(text)
    except (OSError, ValueError):
        return False
    if not owner_ok or not isinstance(token, dict):
        return False
    issued = token.get("issued_at")
    age = ctx.clock() - issued if isinstance(issued, (int, float)) and not isinstance(issued, bool) else None
    return (
        age is not None and -5 <= age <= TOKEN_SECONDS
        and token.get("action") == action and token.get("control") == control
        and token.get("value") == value and token.get("tool") == tool
        and _nonce_matches(ctx, token.get("token_sha256"))
    )


def _printout(ctx: Context, lines: list[str], tools: list[str], cost_only: bool = False) -> None:
    ctx.say(("This change may increase usage or cost for NEW sessions." if cost_only else "This change lowers a safety barrier for NEW sessions.") + " Nexus-Hub will write:")
    for line in lines:
        ctx.say(f"  {line}")
    if cost_only:
        return
    for tool in tools:
        info = ctx.catalog["tools"].get(tool)
        if info:
            ctx.say(f"Still prompts or blocks ({info['label']}):")
            for item in info["cannot_remove"]:
                ctx.say(f"  - {item}")


def require_presence(
    ctx: Context, *, action: str, control: str, value: str | None, tool: str | None,
    lines: list[str], tools: list[str], weakens: bool, costs: bool = False,
) -> None:
    """Gate a write on a person. Raises `Refusal` (exit 3) with nothing written.

    A change that raises cost (turning Fast mode on) is gated exactly like one that lowers a safety barrier.
    """
    markers = [name for name in agent_markers(ctx.catalog) if ctx.env.get(name)]
    needs_person = weakens or costs or action == "remove-override"
    barrier = "lower a safety barrier" if weakens or not costs else "raise cost"
    if needs_person and ctx.env.get("NEXUS_RUNNER_LAUNCH") == "1":
        raise Refusal(
            f"refused: this session was launched by the plan runner (NEXUS_RUNNER_LAUNCH=1), so it cannot {barrier}. "
            "Run the command yourself in an interactive terminal or use the Nexus-Hub Settings panel."
        )
    if needs_person and markers:
        what = ("A change that lowers a safety barrier" if weakens else "A change that raises cost") if weakens or costs else "Removing a setting you did not choose"
        raise Refusal(
            f"refused: {', '.join(markers)} is set, so an agent session is running this command. "
            f"{what} must be run by a person in an interactive terminal or the Nexus-Hub Settings panel."
        )
    if _consume_token(ctx, action, control, value, tool):
        return
    if not needs_person:
        return
    if not ctx.is_tty():
        what = ("lowers a safety barrier" if weakens else "raises cost") if weakens or costs else "removes a setting you did not choose"
        raise Refusal(
            f"refused: this change {what} and needs a person: run it in an interactive terminal "
            "(stdin and stdout must be a terminal) or confirm it in the Nexus-Hub Settings panel."
        )
    _printout(ctx, lines, tools, costs and not weakens)
    if ctx.ask("Type yes to continue: ").strip() != "yes":
        raise Refusal("refused: the confirmation was not 'yes', so nothing was written.")


# --------------------------------------------------------------------------
# set
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Target:
    write: dict[str, Any]
    tool: str
    file: str
    key_path: tuple[str, ...]
    native: Any
    weakens: bool
    costs: bool = False


def _result(tool: str, write_id: str, file: str, key_path: Any, status: str, detail: str = "", **extra: Any) -> dict[str, Any]:
    return {"tool": tool, "write": write_id, "file": file, "key_path": list(key_path) if key_path else None, "status": status, "detail": detail, **extra}


def _expand_models(path: tuple[str, ...] | list[str], ids: list[str]) -> list[tuple[str, ...]]:
    at = list(path).index(MODEL_ID_SEGMENT)
    return [(*path[:at], model, *path[at + 1:]) for model in ids]


def _installed(ctx: Context, tool: str, cache: dict[str, bool]) -> bool:
    if tool == "internal":
        return True
    if tool not in cache:
        find = ctx.which or (lambda command: shutil.which(command, path=ctx.env.get("PATH")))
        info = ctx.catalog["tools"][tool]["detect"]
        dir_id = info.get("config_dir")
        has_dir = dir_id is not None and readers.dir_path(dir_id, ctx.home, ctx.env).is_dir()
        cache[tool] = bool(info.get("command") and find(info["command"])) or has_dir
    return cache[tool]


def _mode_choice(ctx: Context, group: Any, value: str) -> modes.Choice | None:
    """The approval-mode choice for a posture group that the catalog labels; None for every other control."""
    if group.control["id"] != "posture" or f"{group.tool}|{group.surface}" not in ctx.catalog.get("mode_labels", {}):
        return None
    return modes.choose(ctx, group.tool, group.surface, value)


def mode_choices(ctx: Context, value: str) -> list[dict[str, Any]]:
    """What every labeled tool surface gets for a posture value, with its reason when it is not the preferred mode."""
    found = []
    for group in write_groups(ctx.catalog):
        choice = _mode_choice(ctx, group, value)
        if choice is not None:
            found.append(choice.as_dict())
    return found


def _plan_set(ctx: Context, control: dict[str, Any], value: str, tool: str | None) -> tuple[list[Target], list[dict[str, Any]], list[dict[str, Any]]]:
    """Targets to write, editor writes for the panel, and skipped cells with reasons."""
    targets: list[Target] = []
    editor: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    installed: dict[str, bool] = {}
    for group in (g for g in write_groups(ctx.catalog) if g.control["id"] == control["id"] and tool in (None, g.tool)):
        for write in group.writes:
            where = (group.tool, write["id"], write["file"], write["key_path"])
            if write["admission"] != "admitted":
                skipped.append(_result(*where[:3], where[3], "not-settable", write["not_settable_reason"]))
                continue
            if never_written(write):
                skipped.append(_result(*where[:3], where[3], "not-settable", NEVER_WRITE_REASON))
                continue
            if write["file"] in PROJECT_FILES and (ctx.project is None or not _user_path(ctx, write["file"]).exists()):
                continue  # a shared default never creates a project override
            if not _installed(ctx, group.tool, installed):
                skipped.append(_result(*where[:3], where[3], "tool-not-installed", f"{ctx.catalog['tools'][group.tool]['label']} is not installed on this machine"))
                continue
            if write.get("only_when_file_exists") and not _user_path(ctx, write["file"]).exists():
                skipped.append(_result(*where[:3], where[3], "skipped", f"{write['file']} does not exist; Nexus-Hub edits it only once {ctx.catalog['tools'][group.tool]['label']} has created it"))
                continue
            effective = value
            choice = _mode_choice(ctx, group, value)
            if choice is not None:
                effective = choice.effective
            mappable, native, reason = _native_for(write, effective)
            if mappable and group.tool == "codex" and write["key_path"][-1] == "model_reasoning_effort":
                source = readers.file_path("codex-user", ctx.home, ctx.env, ctx.project, ctx.platform)
                read = readers.read_file("codex-user", source, str(source), ctx.project)
                native = mapped(write, value, codex_levels(ctx.home, ctx.env, read.data if read.status == "ok" else {}))
            if not mappable:
                skipped.append(_result(*where[:3], where[3], "not-settable", reason))
                continue
            refusal = check_write_allowed(ctx.catalog, write, native)
            if refusal:
                skipped.append(_result(*where[:3], where[3], "refused", refusal))
                continue
            weakens = _weakens(write, effective, native)
            if write["surface"] == "vscode-host":
                entry = {
                    "tool": group.tool, "write": write["id"], "key": joined_key(write), "key_path": list(write["key_path"]),
                    "value": native, "weakens_safety": weakens, "takes_effect": write["takes_effect"],
                }
                if native is None:
                    entry["remove"] = True  # the mode is reached by leaving the key unset
                if choice is not None:
                    entry["mode"] = choice.as_dict()
                editor.append(entry)
                continue
            target_write = dict(write, requested_effort=value) if PROFILE_ID_SEGMENT in write["key_path"] else write
            targets.append(Target(target_write, group.tool, write["file"], tuple(write["key_path"]), native, weakens, _costs(write, effective)))
    return targets, editor, skipped


def _expand_target(ctx: Context, target: Target, loaded: writers.Loaded) -> list[tuple[tuple[str, ...], Any]]:
    """Concrete (key path, value) pairs for a target: model ids and dict leaves expanded."""
    if PROFILE_ID_SEGMENT in target.key_path:
        profiles = loaded.data.get("profiles", {})
        if not isinstance(profiles, dict):
            return []
        leaves = []
        requested = target.write.get("requested_effort", "")
        for name, profile in profiles.items():
            if not MODEL_ID.match(name) or not isinstance(profile, dict) or "model_reasoning_effort" not in profile:
                continue
            levels = codex_levels(ctx.home, ctx.env, loaded.data, model=profile.get("model", loaded.data.get("model")))
            value = mapped(target.write, requested, levels)
            if value is not None:
                leaves.append((("profiles", name, "model_reasoning_effort"), value))
        return leaves
    if target.write.get("only_when_present") and not writers.lookup(loaded.data, target.key_path)[0]:
        return []
    if MODEL_ID_SEGMENT in target.key_path:
        at = list(target.key_path).index(MODEL_ID_SEGMENT)
        present = writers.lookup(loaded.data, target.key_path[:at])[1]
        extra = list(present) if isinstance(present, dict) else []
        ids = [m for m in dict.fromkeys([*ctx.ids(), *extra]) if MODEL_ID.match(m)]
        paths = _expand_models(target.key_path, ids)
    else:
        paths = [target.key_path]
    return [leaf for path in paths for leaf in _leaves(path, target.native)]


def _commit_group(
    ctx: Context, loaded: writers.Loaded, plan: writers.Plan, bases: list[dict[str, Any]],
) -> None:
    """Record first, then write; a failed write puts the record back."""
    original = load_record(ctx.home)
    updated = copy.deepcopy(original)
    for base, change in zip(bases, plan.changes):
        _upsert(updated, base, change, file_created=plan.file_created)
    if updated != original:
        save_record(ctx.home, updated)
    try:
        writers.commit(plan)
    except writers.WriterRefusal:
        if updated != original:
            save_record(ctx.home, original)
        raise


def _known_value(write: dict[str, Any], current: Any) -> bool:
    """True when a found value is one Nexus-Hub writes or reads as a control value (a mapped value or an alias)."""
    mapped = [v for v in write["value_map"].values()]
    return any(writers.same(current, v) for v in mapped) or (isinstance(current, str) and current in write.get("value_aliases", {}))


def _apply_group(ctx: Context, file: str, group: list[Target], dry_run: bool) -> list[dict[str, Any]]:
    """Load one file, plan every edit for it, and commit; under the record lock when it writes."""
    results: list[dict[str, Any]] = []
    path = _user_path(ctx, file)
    shown = _display(ctx, path)
    tool = group[0].tool
    if file in PROJECT_FILES:
        read = readers.read_file(USER_FILE_IDS[file], path, shown, ctx.project)
        if read.status not in ("ok", "absent"):
            return [_result(t.tool, t.write["id"], shown, t.key_path, "refused", read.detail) for t in group]
        if tool == "codex":
            user = _user_path(ctx, "~/.codex/config.toml")
            if not readers.codex_project_trusted(readers.read_file("codex-user", user, str(user), ctx.project), ctx.project):
                return [_result(t.tool, t.write["id"], shown, t.key_path, "skipped", "the project is not trusted by Codex") for t in group]
    try:
        loaded = writers.load(path, _fmt(file), shown)
    except writers.WriterRefusal as exc:
        return [_result(t.tool, t.write["id"], shown, t.key_path, "refused", str(exc)) for t in group]
    edits: list[writers.Edit] = []
    bases: list[dict[str, Any]] = []
    owners: dict[tuple[str, ...], Target] = {}
    for target in group:
        blockers = [b for b in target.write.get("applies_only_without", []) if b in loaded.data]
        if blockers:
            results.append(_result(tool, target.write["id"], shown, target.key_path, "skipped", f"{shown} sets {blockers[0]}, which outranks this key, so no posture is written"))
            continue
        for key_path, native in _expand_target(ctx, target, loaded):
            if native is writers.ABSENT:
                held, current = writers.lookup(loaded.data, key_path)
                if not held:
                    results.append(_result(tool, target.write["id"], shown, key_path, "unchanged", "not set", previous=_state(False, None), new=_state(False, None), weakens_safety=False, file_created=False))
                    continue
                if not _known_value(target.write, current):
                    results.append(_result(tool, target.write["id"], shown, key_path, "skipped", f"{'.'.join(key_path)} holds {json.dumps(current)}, which Nexus-Hub does not write, so it is left as you have it"))
                    continue
            edits.append(writers.Edit(key_path, native))
            base = {"kind": "file", "tool": tool, "file": file, "key_path": list(key_path)}
            if file in PROJECT_FILES:
                base["project"] = str(ctx.project.resolve())
            if loaded.fmt == "json" and writers.lookup(loaded.data, key_path)[0] and (target.write.get("only_when_present") or target.write["id"] == "claude.effort.existing_env"):
                removal = writers.plan_edits(loaded, [writers.Edit(key_path, writers.ABSENT)])
                base["restore_hint"] = removal.changes[0].removal
            bases.append(base)
            owners[key_path] = target
    if not edits:
        return results
    try:
        plan = writers.plan_edits(loaded, edits)
        if not dry_run:
            _commit_group(ctx, loaded, plan, bases)
    except writers.WriterRefusal as exc:
        return results + [_result(tool, owners[e.key_path].write["id"], shown, e.key_path, "refused", str(exc)) for e in edits]
    for change in plan.changes:
        owner = owners[change.key_path]
        noop = change.previous_present and writers.same(change.previous, change.new)
        if dry_run:
            status = "would-keep" if noop else "would-write"
        else:
            status = "unchanged" if noop else "written"
        results.append(
            _result(
                tool, owner.write["id"], shown, change.key_path, status,
                previous=_state(change.previous_present, change.previous), new=_state(change.new_present, change.new),
                weakens_safety=owner.weakens, file_created=plan.file_created,
            )
        )
    return results


def _apply_targets(ctx: Context, targets: list[Target], value: str, dry_run: bool) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    by_file: dict[str, list[Target]] = {}
    for target in targets:
        by_file.setdefault(target.file, []).append(target)
    for file, group in by_file.items():
        # The lock spans the read of the file, the record update, and the write, so a second command
        # waits and then reads what the first one left instead of racing it.
        with nullcontext() if dry_run else record_lock(ctx.home):
            results += _apply_group(ctx, file, group, dry_run)
    return results


def _after(ctx: Context, control_id: str, tool: str | None) -> list[dict[str, Any]]:
    snapshot = readers.take_snapshot(
        ctx.catalog, home=ctx.home, env=ctx.env, project=ctx.project, platform=ctx.platform,
        which=ctx.which, version_runner=ctx.version_runner,
    )
    found = resolve.resolve(ctx.catalog, snapshot, ctx.ids())
    return [r for r in found if r["control"] == control_id and tool in (None, r["tool"])]


def _exit_code(results: list[dict[str, Any]], editor: list[dict[str, Any]]) -> int:
    statuses = {r["status"] for r in results}
    if statuses & {"refused", "failed"}:
        return EXIT_PARTIAL
    if statuses & {"written", "unchanged", "would-write", "would-keep"} or editor:
        return EXIT_OK
    return EXIT_NOTHING


def _target_lines(ctx: Context, targets: list[Target], editor: list[dict[str, Any]]) -> list[str]:
    lines = [f"{t.tool}: {t.file}  {'.'.join(t.key_path)} {'removed' if t.native is writers.ABSENT else '= ' + json.dumps(t.native)}" for t in targets]
    lines += [f"{e['tool']}: VS Code user settings  {e['key']} {'removed' if e.get('remove') else '= ' + json.dumps(e['value'])}" for e in editor]
    return lines


def _sync_fast_defaults(ctx: Context) -> None:
    """Keep `~/.nexus-hub/session-defaults.json` in step with the engine Fast value (`default_fast`).

    The relay merges that file into each Claude launch, so a Fast change made here must reach it without waiting
    for a panel reload. Only `fastMode` and `fastRevision` are touched, other keys are kept, and a missing file
    gets only those two keys. The revision changes only when the value changes. With no engine value nothing is written.
    """
    hub = ctx.home / ".nexus-hub"
    try:
        stored = json.loads((hub / "preferences.json").read_text(encoding="utf-8")).get("default_fast")
    except (OSError, ValueError, AttributeError):
        return
    if stored not in ("on", "off"):
        return
    wanted = stored == "on"
    target = hub / "session-defaults.json"
    lock = target.with_name(target.name + ".lock")
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except OSError:
        ctx.say("note: the session defaults are being updated by another process; open the Nexus-Hub panel to bring them in step with Fast")
        return
    staged = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        data: dict[str, Any] = {}
        if target.is_symlink():
            raise OSError("the session defaults file is redirected")
        if target.exists():
            data = json.loads(target.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("the session defaults file is not a JSON object")
        if data.get("fastMode") is wanted:
            return
        data["fastMode"] = wanted
        data["fastRevision"] = uuid.uuid4().hex
        staged.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(staged, target)
    except (OSError, ValueError) as exc:  # the engine value is saved; only the relay copy is late
        ctx.say(f"note: the session defaults did not follow Fast ({type(exc).__name__}); open the Nexus-Hub panel to repair them")
    finally:
        try:
            staged.unlink()
        except OSError:
            pass  # the staged file is absent after os.replace; nothing to remove
        os.close(descriptor)
        try:
            lock.unlink()
        except OSError:
            pass  # a lock left behind is reported by the next writer, which skips and says so


def set_control(
    ctx: Context, control_id: str, value: str, tool: str | None = None, *, dry_run: bool = False,
    _presence_checked: bool = False,
) -> dict[str, Any]:
    """Write one control for every admitted tool (or one). Returns the result document."""
    control = _control(ctx.catalog, control_id)
    _check_tool(ctx.catalog, tool)
    if control.get("per_tool") and tool is None:
        raise UsageError(f"{control_id} is chosen per tool: add --tool ({', '.join(sorted({g.tool for g in write_groups(ctx.catalog) if g.control['id'] == control_id}))})")
    validate_value(control, value)
    targets, editor, skipped = _plan_set(ctx, control, value, tool)
    weakens = any(t.weakens for t in targets) or any(e["weakens_safety"] for e in editor)
    costly = any(t.costs for t in targets)
    tools = sorted({t.tool for t in targets} | {e["tool"] for e in editor})
    confirmation: dict[str, Any] = {"required": weakens or costly, "kind": None}
    if costly and not weakens:
        confirmation["cost"] = True  # the person confirms a cost increase, not a lowered safety barrier
    if (weakens or costly) and not dry_run and not _presence_checked:
        require_presence(ctx, action="set", control=control_id, value=value, tool=tool, lines=_target_lines(ctx, targets, editor), tools=tools, weakens=weakens, costs=costly)
        confirmation["kind"] = "confirmed"
    results = _apply_targets(ctx, targets, value, dry_run) + skipped
    if control_id == "fast" and not dry_run:
        _sync_fast_defaults(ctx)
    code = _exit_code(results, editor)
    after = [] if dry_run or ctx.env.get(SKIP_READBACK_ENV) == "1" else _safe_after(ctx, control_id, tool)
    return {
        "schema_version": SCHEMA_VERSION, "action": "set", "control": control_id, "value": value, "tool": tool,
        "dry_run": dry_run, "confirmation": confirmation, "results": results, "editor_writes": editor,
        "after": after, "exit_code": code, "modes": mode_choices(ctx, value) if control_id == "posture" else [],
    }


def _safe_after(ctx: Context, control_id: str, tool: str | None) -> list[dict[str, Any]]:
    try:
        return _after(ctx, control_id, tool)
    except Exception as exc:  # the writes are done; a reporting failure must not hide them
        ctx.say(f"note: the resulting state could not be read ({type(exc).__name__})")
        return []


# --------------------------------------------------------------------------
# reset
# --------------------------------------------------------------------------


def _current(loaded: writers.Loaded, key_path: list[str]) -> dict[str, Any]:
    present, value = writers.lookup(loaded.data, key_path)
    return _state(present, value)


def _entry_matches_current(entry: dict[str, Any], current: dict[str, Any]) -> bool:
    new = entry["new"]
    return current["present"] == new["present"] and (not new["present"] or writers.same(current["value"], new["value"]))


def _describe(state: dict[str, Any]) -> str:
    return json.dumps(state["value"]) if state["present"] else "(not set)"


def _restores_weaker(entry: dict[str, Any]) -> bool:
    """True when putting back this entry's previous value would lower a safety barrier."""
    previous = entry["previous"]
    value = previous.get("value") if previous["present"] else None
    return isinstance(value, (str, bool)) and (entry["tool"], ".".join(entry["key_path"]), value) in WEAKENING_NATIVE


def _weak_restores(ctx: Context, record: dict[str, Any], control_id: str, tool: str | None) -> list[dict[str, Any]]:
    good, _ = _split_record(ctx, record)
    return [e for e, m in good if m.control == control_id and tool in (None, m.tool) and (_restores_weaker(e) or _restores_costlier(e, m.row))]


def reset_control(ctx: Context, control_id: str, tool: str | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """Restore every key Nexus-Hub wrote for a control, unless it changed since.

    A reset is a write like any other: putting back a weaker value than the one Nexus-Hub wrote (for
    example `bypassPermissions` that a person had before choosing Ask) needs a person, exactly as a
    `set` to that value would. A reset that restores a safe value or removes a key stays open to an agent.
    """
    if control_id == "editor_approvals":
        return _reset_editor_approvals(ctx, dry_run)
    _control(ctx.catalog, control_id)
    _check_tool(ctx.catalog, tool)
    weak = _weak_restores(ctx, load_record(ctx.home), control_id, tool)
    confirmation = {"required": bool(weak), "kind": None}
    if weak and not dry_run:
        lines = [f"{e['tool']}: {e['file']}  {'.'.join(e['key_path'])} = {json.dumps(e['previous']['value'])}  (restores what was there before)" for e in weak]
        costly_only = not any(_restores_weaker(e) for e in weak)
        require_presence(ctx, action="reset", control=control_id, value=None, tool=tool, lines=lines, tools=sorted({e["tool"] for e in weak}), weakens=not costly_only, costs=costly_only)
        confirmation["kind"] = "confirmed"
    with nullcontext() if dry_run else record_lock(ctx.home):
        record = load_record(ctx.home)
        if weak and not dry_run and any(e not in weak for e in _weak_restores(ctx, record, control_id, tool)):
            raise Refusal("refused: the record changed while you were confirming, so nothing was restored; run the command again.")
        doc = _reset_recorded(ctx, control_id, tool, record, dry_run)
        if control_id == "posture" and tool is None:
            _add_editor_reset(ctx, doc, dry_run)
        if control_id == "fast" and not dry_run:
            _sync_fast_defaults(ctx)
    doc["confirmation"] = confirmation
    return doc


def _add_editor_reset(ctx: Context, doc: dict[str, Any], dry_run: bool) -> None:
    """Cursor's and Antigravity's own approval settings. Never looser than what is there, so it needs nobody."""
    from . import editor_agents

    rows = editor_agents.reset(ctx, dry_run)
    if not rows:
        return
    doc["results"] += rows
    if any(r["status"] == "refused" for r in rows):
        doc["exit_code"] = EXIT_PARTIAL
    elif doc["exit_code"] == EXIT_NOTHING:
        doc["exit_code"] = EXIT_OK


def _reset_editor_approvals(ctx: Context, dry_run: bool) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "action": "reset", "control": "editor_approvals", "tool": None, "dry_run": dry_run,
        "results": [], "editor_restores": [], "ignored": [], "exit_code": EXIT_NOTHING, "confirmation": {"required": False, "kind": None},
    }
    with nullcontext() if dry_run else record_lock(ctx.home):
        _add_editor_reset(ctx, doc, dry_run)
    return doc


def _reset_recorded(ctx: Context, control_id: str, tool: str | None, record: dict[str, Any], dry_run: bool) -> dict[str, Any]:
    good, ignored = _split_record(ctx, record)
    chosen = [(e, m) for e, m in good if m.control == control_id and tool in (None, m.tool)]
    results: list[dict[str, Any]] = []
    editor_restores: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    handovers: list[str] = []
    by_file: dict[str, list[tuple[dict[str, Any], Matched]]] = {}
    for entry, matched in chosen:
        if matched.kind == "editor":
            row = matched.row
            editor_restores.append(
                {"tool": matched.tool, "write": row["id"], "key": ".".join(entry["key_path"]), "key_path": entry["key_path"],
                 "restore": entry["previous"], "was": entry["new"], "profile": entry.get("profile")}
            )
            results.append(_result(matched.tool, row["id"], "vscode-config", entry["key_path"], "would-editor-restore" if dry_run else "editor-restore", "the panel restores this editor setting"))
            dropped.append(entry)
            continue
        by_file.setdefault(matched.file, []).append((entry, matched))
    for file, items in by_file.items():
        results += _reset_file(ctx, file, items, dropped, dry_run, handovers)
    if (dropped or handovers) and not dry_run:
        updated = copy.deepcopy(record)
        updated["entries"] = [e for e in updated["entries"] if not any(e == d for d in dropped)]
        for file in handovers:  # the file survived, so an entry that remains inherits "created it"
            heir = next((e for e in updated["entries"] if isinstance(e, dict) and e.get("file") == file), None)
            if heir is not None:
                heir["file_created"] = True
        save_record(ctx.home, updated)
    done = {r["status"] for r in results}
    code = EXIT_PARTIAL if done & {"refused", "failed"} else (EXIT_OK if results else EXIT_NOTHING)
    return {
        "schema_version": SCHEMA_VERSION, "action": "reset", "control": control_id, "tool": tool, "dry_run": dry_run, "results": results,
        "editor_restores": editor_restores, "ignored": ignored, "exit_code": code,
    }


def _reset_file(
    ctx: Context, file: str, items: list[tuple[dict[str, Any], Matched]], dropped: list[dict[str, Any]], dry_run: bool, handovers: list[str],
) -> list[dict[str, Any]]:
    path = _user_path(ctx, file)
    shown = _display(ctx, path)
    if file in PROJECT_FILES:
        read = readers.read_file(USER_FILE_IDS[file], path, shown, ctx.project)
        if read.status not in ("ok", "absent"):
            return [_result(m.tool, m.row["id"], shown, e["key_path"], "refused", read.detail) for e, m in items]
    out: list[dict[str, Any]] = []
    try:
        loaded = writers.load(path, _fmt(file), shown)
    except writers.WriterRefusal as exc:
        return [_result(m.tool, m.row["id"], shown, e["key_path"], "refused", f"{exc}; the record entry is kept") for e, m in items]
    edits: list[writers.Edit] = []
    restoring: list[tuple[dict[str, Any], Matched]] = []
    for entry, matched in items:
        current = _current(loaded, entry["key_path"])
        if not _entry_matches_current(entry, current):
            out.append(
                _result(
                    matched.tool, matched.row["id"], shown, entry["key_path"], "drifted",
                    f"changed since Nexus-Hub wrote it: it was {_describe(entry['new'])} and is now {_describe(current)}; "
                    "left as you have it and no longer tracked",
                )
            )
            dropped.append(entry)
            continue
        previous = entry["previous"]
        if previous["present"]:
            edits.append(writers.Edit(tuple(entry["key_path"]), previous["value"], restore=entry.get("restore_hint")))
        else:
            edits.append(writers.Edit(tuple(entry["key_path"]), writers.ABSENT, created_depth=int(entry.get("created_depth", len(entry["key_path"])))))
        restoring.append((entry, matched))
    if not edits:
        return out
    created = any(e.get("file_created") for e, _ in restoring)
    try:
        plan = writers.plan_edits(loaded, edits, delete_when_empty=created)
        if not dry_run:
            writers.commit(plan)
    except writers.WriterRefusal as exc:
        return out + [_result(m.tool, m.row["id"], shown, e["key_path"], "refused", f"{exc}; the record entry is kept") for e, m in restoring]
    for entry, matched in restoring:
        out.append(_result(matched.tool, matched.row["id"], shown, entry["key_path"], "would-restore" if dry_run else "restored", previous=entry["previous"], new=entry["new"]))
        dropped.append(entry)
    if created and not plan.delete_file and not dry_run:
        handovers.append(file)
    return out


# --------------------------------------------------------------------------
# remove-override
# --------------------------------------------------------------------------


def _removable(ctx: Context, control_id: str, tool: str) -> list[dict[str, Any]]:
    rows = [r for r in ctx.catalog.get("removable_overrides", []) if r["control"] == control_id and r["tool"] == tool]
    if not rows:
        raise UsageError(f"{control_id} has no removable override for {tool}")
    return rows


def remove_override(ctx: Context, control_id: str, tool: str, *, dry_run: bool = False) -> dict[str, Any]:
    """Remove a catalog-listed override key after a person confirms, and record it so `reset` restores it."""
    _control(ctx.catalog, control_id)
    _check_tool(ctx.catalog, tool)
    rows = _removable(ctx, control_id, tool)
    admitted = [
        w for g in write_groups(ctx.catalog) if g.control["id"] == control_id and g.tool == tool
        for w in g.writes if w["admission"] == "admitted"
    ]
    results: list[dict[str, Any]] = []
    if not admitted:
        reasons = sorted({w["not_settable_reason"] for g in write_groups(ctx.catalog) if g.control["id"] == control_id and g.tool == tool for w in g.writes if w["admission"] != "admitted"})
        detail = f"{control_id} is not settable for {tool} yet, so removing its override would serve no admitted control: " + (reasons[0] if reasons else "no catalog write")
        results = [_result(tool, r["id"], r["file"], r["key_path"], "not-settable", detail) for r in rows]
        return _override_doc(control_id, tool, dry_run, results, {"required": False, "kind": None}, [])
    present: list[tuple[dict[str, Any], writers.Loaded, str]] = []
    for row in rows:
        path = _user_path(ctx, row["file"])
        shown = _display(ctx, path)
        try:
            loaded = writers.load(path, _fmt(row["file"]), shown)
        except writers.WriterRefusal as exc:
            results.append(_result(tool, row["id"], shown, row["key_path"], "refused", str(exc)))
            continue
        if writers.lookup(loaded.data, row["key_path"])[0]:
            present.append((row, loaded, shown))
        else:
            results.append(_result(tool, row["id"], shown, row["key_path"], "absent", "the key is not set, so there is nothing to remove"))
    weakens = any(row["weakens_safety"] for row, _, _ in present)
    confirmation = {"required": bool(present), "kind": None}
    if present and not dry_run:
        lines = [f"{tool}: {shown}  remove {'.'.join(row['key_path'])}" for row, _, shown in present]
        require_presence(ctx, action="remove-override", control=control_id, value=None, tool=tool, lines=lines, tools=[tool], weakens=weakens)
        confirmation["kind"] = "confirmed"
    for row, loaded, shown in present:
        edit = writers.Edit(tuple(row["key_path"]), writers.ABSENT)
        try:
            with nullcontext() if dry_run else record_lock(ctx.home):
                if not dry_run:  # read again under the lock: another command may have changed the file while a person confirmed
                    loaded = writers.load(_user_path(ctx, row["file"]), _fmt(row["file"]), shown)
                plan = writers.plan_edits(loaded, [edit])
                if not dry_run:
                    base = {"kind": "override-removal", "tool": tool, "file": row["file"], "key_path": list(row["key_path"])}
                    _commit_group(ctx, loaded, plan, [base])
        except writers.WriterRefusal as exc:
            results.append(_result(tool, row["id"], shown, row["key_path"], "refused", str(exc)))
            continue
        change = plan.changes[0]
        results.append(
            _result(tool, row["id"], shown, row["key_path"], "would-remove" if dry_run else "removed",
                    previous=_state(change.previous_present, change.previous), weakens_safety=row["weakens_safety"])
        )
    return _override_doc(control_id, tool, dry_run, results, confirmation, [] if dry_run else _safe_after(ctx, control_id, tool))


def _override_doc(control_id: str, tool: str, dry_run: bool, results: list[dict[str, Any]], confirmation: dict[str, Any], after: list[dict[str, Any]]) -> dict[str, Any]:
    statuses = {r["status"] for r in results}
    if statuses & {"refused", "failed"}:
        code = EXIT_PARTIAL
    elif statuses & {"removed", "would-remove", "absent"}:
        code = EXIT_OK
    else:
        code = EXIT_NOTHING
    return {
        "schema_version": SCHEMA_VERSION, "action": "remove-override", "control": control_id, "tool": tool, "dry_run": dry_run,
        "confirmation": confirmation, "results": results, "editor_writes": [], "after": after, "exit_code": code,
    }


# --------------------------------------------------------------------------
# record-editor-write
# --------------------------------------------------------------------------


def record_editor_write(ctx: Context, payload: str) -> dict[str, Any]:
    """Record a VS Code setting the panel just wrote, so `reset` can return its restore."""
    if len(payload) > 4096:
        raise UsageError("record-editor-write payload is too large")
    try:
        data = json.loads(payload)
    except ValueError as exc:
        raise UsageError(f"record-editor-write needs a JSON object ({exc})") from exc
    if not isinstance(data, dict) or not isinstance(data.get("write"), str) or not isinstance(data.get("previous"), dict):
        raise UsageError('record-editor-write needs {"write": <catalog write id>, "previous": {"present": bool, "value": ...}, "new": ...}')
    write = next((w for w in ctx.catalog["writes"] if w["id"] == data["write"] and w["surface"] == "vscode-host"), None)
    if write is not None and never_written(write):
        raise UsageError(f"{write['id']} is never written by Nexus-Hub, so there is nothing to record")
    if write is None:
        raise UsageError(f"{data['write']!r} is not a VS Code write in the catalog")
    if write["admission"] != "admitted":
        raise UsageError(f"{write['id']} is not settable: {write['not_settable_reason']}")
    previous = data["previous"]
    if not isinstance(previous.get("present"), bool) or (previous["present"] and "value" not in previous):
        raise UsageError('"previous" must be {"present": false} or {"present": true, "value": ...}')
    if "new" not in data:
        raise UsageError('record-editor-write needs a "new" value')
    key_path = tuple(write["key_path"])
    removed = data.get("removed") is True
    change = writers.Change(key_path, previous["present"], previous.get("value"), not removed, None if removed else data["new"], len(key_path))
    with record_lock(ctx.home):
        record = load_record(ctx.home)
        _upsert(record, {"kind": "editor", "tool": write["tool"], "file": write["file"]}, change, file_created=False)
        profile = data.get("profile")
        if isinstance(profile, str) and profile and _printable_ascii(profile) and len(profile) <= 100:
            _find(record["entries"], write["tool"], write["file"], list(key_path))["profile"] = profile  # type: ignore[index]
        save_record(ctx.home, record)
    return {"schema_version": SCHEMA_VERSION, "action": "record-editor-write", "write": write["id"], "recorded": True, "exit_code": EXIT_OK}


# --------------------------------------------------------------------------
# Plain-text rendering
# --------------------------------------------------------------------------


def _shorten(state: Any) -> str:
    if not isinstance(state, dict):
        return ""
    return json.dumps(state["value"]) if state.get("present") else "(not set)"


# --------------------------------------------------------------------------
# approvals (plan v4.15.10): one switch for run approvals and, derived, host posture
# --------------------------------------------------------------------------

APPROVAL_VALUES = ("manual", "auto", "full-auto")
APPROVAL_DERIVES = {"manual": "ask", "auto": "auto", "full-auto": "full-auto"}
_APPROVAL_LABELS = {"manual": "Manual", "auto": "Auto", "full-auto": "Fully automated"}


def _approval_module() -> Any:
    """The flat installed script `approval_mode.py`, imported lazily; fail closed when it is missing."""
    scripts = Path(__file__).resolve().parents[2]
    if not (scripts / "approval_mode.py").is_file():
        raise UsageError(f"the approval-mode store {scripts / 'approval_mode.py'} is missing; re-run the Nexus-Hub installer, nothing was written")
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import importlib

    return importlib.import_module("approval_mode")


def _approval_env(ctx: Context) -> dict[str, str]:
    """The environment the store reads: the engine's Nexus-Hub home, and the checker's runs directory."""
    env = dict(ctx.env)
    env["NEXUS_HUB_HOME"] = str(ctx.home / ".nexus-hub")
    return env


def _shown(value: Any) -> str:
    return "not set" if value is None else json.dumps(value)


def _mode_mismatches(ctx: Context, derived: str) -> tuple[int, list[dict[str, Any]]]:
    """(keys compared, keys that differ) for every posture write the mode chose for an installed tool.

    File keys are read from disk. An editor key is compared only when the panel passed its value in the
    editor state (`null` means unset); without it the key is unknown and is not counted either way.
    """
    installed: dict[str, bool] = {}
    compared = 0
    differ: list[dict[str, Any]] = []
    for group in write_groups(ctx.catalog):
        choice = _mode_choice(ctx, group, derived)
        if choice is None or not _installed(ctx, group.tool, installed):
            continue
        label = ctx.catalog["tools"][group.tool]["label"] + (" in VS Code and Cursor" if group.surface == "vscode-host" else "")
        for write in group.writes:
            if write["admission"] != "admitted" or never_written(write) or choice.effective not in write["value_map"]:
                continue
            key = joined_key(write)
            wanted = write["value_map"][choice.effective]
            if group.surface == "vscode-host":
                if key not in ctx.editor_state:
                    continue
                found, held = True, ctx.editor_state[key]
            else:
                path = _user_path(ctx, write["file"])
                if write.get("only_when_file_exists") and not path.exists():
                    continue
                read = readers.read_file(USER_FILE_IDS[write["file"]], path, str(path))
                if read.status == "ok" and any(b in read.data for b in write.get("applies_only_without", [])):
                    continue
                found, held = resolve._walk(read.data, list(write["key_path"])) if read.status == "ok" else (False, None)
            compared += 1
            if wanted is None and (held is None or not found):
                continue
            if not found or type(held) is not type(wanted) or held != wanted:
                differ.append({
                    "tool": group.tool, "surface": group.surface, "key": key, "expected": _shown(wanted), "found": _shown(held if found else None),
                    "text": f"{label}: {key} is {_shown(held if found else None)}, expected {_shown(wanted)}",
                })
    return compared, differ


def approvals_state(ctx: Context, records: list[dict[str, Any]] | None = None, host: str | None = "claude") -> dict[str, Any]:
    """What `show` reports for approvals: the effective mode, its reason, and whether host tools match."""
    from . import editor_agents

    module = _approval_module()
    mode = module.effective(host, _approval_env(ctx))
    shown = mode.requested if mode.source == "sealed" and mode.requested in APPROVAL_VALUES else mode.value
    derived = APPROVAL_DERIVES[shown]
    compared, mismatches = _mode_mismatches(ctx, derived)
    applied = compared > 0 and not mismatches
    return {
        "value": mode.value, "requested": mode.requested, "source": mode.source, "reason": mode.reason,
        "label": _APPROVAL_LABELS[mode.value], "derived_posture": derived, "host_tools_match": applied,
        "mismatches": [m["text"] for m in mismatches],
        "tools": {name: mode_choices(ctx, APPROVAL_DERIVES[name]) for name in APPROVAL_VALUES},
        "editors": editor_agents.state(ctx),
        "text": f"{_APPROVAL_LABELS[mode.value]} ({mode.reason})" if mode.source == "fallback" else (
            _APPROVAL_LABELS[mode.value] if applied or shown == "manual" else f"{_APPROVAL_LABELS[mode.value]} (host tools not yet set)"
        ),
    }


def set_approvals(ctx: Context, value: str, *, dry_run: bool = False) -> dict[str, Any]:
    """Seal the approval mode, then run a normal `posture` set for the derived value.

    A weaker mode (`manual` < `auto` < `full-auto`) needs a person, exactly like a posture that lowers a
    barrier; a stricter one needs nobody. The sealed write and the derived posture write share one
    confirmation. A derived posture that is not settable for an installed tool reports partial (exit 1),
    names the tool, and leaves the sealed mode written.
    """
    if value not in APPROVAL_VALUES:
        raise UsageError(f"approvals must be one of: {', '.join(APPROVAL_VALUES)}")
    module = _approval_module()
    env = _approval_env(ctx)
    current = module.effective("claude", env)
    stored = current.requested if current.source == "sealed" and current.requested in APPROVAL_VALUES else "manual"
    from . import editor_agents

    mode_weakens = APPROVAL_VALUES.index(value) > APPROVAL_VALUES.index(stored)
    editors = editor_agents.plan(ctx, value)
    loosened = [e.editor for e in editors if e.loosens]
    weakens = mode_weakens or bool(loosened)
    confirmation: dict[str, Any] = {"required": weakens, "kind": None}
    if loosened and not mode_weakens:
        confirmation["editor_only"] = True  # the chosen mode is no weaker; only an editor's own file would loosen
    derived = APPROVAL_DERIVES[value]
    if weakens and not dry_run:
        lines = [
            f"internal: ~/.nexus-hub/approvals.json  mode = {json.dumps(value)}  (sealed; {stored} -> {value})",
            f"derived host posture: {derived}",
            *[f"{m['tool']} ({m['surface']}): {m['label']}" + (f" instead of {m['preferred_label']} ({m['reason']})" if m["fallback"] else "") for m in mode_choices(ctx, derived)],
        ]
        lines += [f"{editor_agents.EDITORS[name].label}: its own approval setting becomes looser" for name in loosened]
        if value == "full-auto":
            lines.append("full-auto never asks: it stops at a fixed limit or an unplanned high-risk action; it runs as auto on a host without the guard")
        try:
            require_presence(ctx, action="set", control="approvals", value=value, tool=None, lines=lines, tools=[], weakens=True)
            confirmation["kind"] = "confirmed"
        except Refusal:
            if mode_weakens:
                raise
            # A stricter or equal mode still applies everywhere else; the editor it would loosen is left alone.
            editors = [replace(e, skip="it would become looser, which needs your confirmation") if e.loosens else e for e in editors]
    row = _result("internal", "internal.approval_mode", "~/.nexus-hub/approvals.json", ("mode",), "would-write" if dry_run else "written")
    row.update(previous={"present": current.source == "sealed", "value": stored}, new={"present": True, "value": value}, weakens_safety=weakens)
    if not dry_run:
        try:
            with record_lock(ctx.home):
                module.write(value, module.Proof("presence"), env)
        except module.WriteRefused as exc:
            raise Refusal(f"refused: {exc}; nothing was written") from exc
    # Editors first: a host posture that cannot be applied must not stop a stricter pick from reaching them.
    editor_rows = editor_agents.write(ctx, editors, dry_run, value)
    posture = set_control(ctx, "posture", derived, None, dry_run=dry_run, _presence_checked=True)
    results = [row, *posture["results"], *editor_rows]
    partial = posture["exit_code"] == EXIT_PARTIAL or any(r["status"] == "refused" for r in editor_rows)
    code = EXIT_PARTIAL if partial else EXIT_OK
    return {
        "schema_version": SCHEMA_VERSION, "action": "set", "control": "approvals", "value": value, "tool": None,
        "dry_run": dry_run, "confirmation": confirmation, "results": results, "editor_writes": posture["editor_writes"],
        "after": posture["after"], "exit_code": code, "derived": {"posture": derived}, "modes": posture["modes"],
    }


def render_text(doc: dict[str, Any]) -> str:
    """ASCII text for a set, reset, or remove-override result."""
    lines: list[str] = []
    for r in doc["results"]:
        key = ".".join(r["key_path"]) if r["key_path"] else "-"
        head = f"{r['tool']:<12} {r['status']:<13} {r['file']}  {key}"
        if r.get("new") is not None and r.get("previous") is not None:
            head += f"  {_shorten(r['previous'])} -> {_shorten(r['new'])}"
        elif r.get("previous") is not None:
            head += f"  was {_shorten(r['previous'])}"
        lines.append(head)
        if r["detail"]:
            lines.append(f"    {r['detail']}")
    for e in doc.get("editor_writes", []):
        lines.append(f"{e['tool']:<12} {'remove in VS Code  ' + e['key'] if e.get('remove') else 'set in VS Code  ' + e['key'] + ' = ' + json.dumps(e['value'])}")
    for m in doc.get("modes", []):
        lines.append(f"{m['tool']:<12} mode {m['label']}" + (f" (preferred {m['preferred_label']}: {m['reason']})" if m["fallback"] else ""))
    for e in doc.get("editor_restores", []):
        lines.append(f"{e['tool']:<12} restore in VS Code  {e['key']} -> {_shorten(e['restore'])}")
    for note in doc.get("ignored", []):
        lines.append(f"note: {note}")
    if doc.get("after"):
        from .report import render_table

        lines += ["", "Now (every control is a default for NEW sessions only):", render_table({"records": doc["after"]})]
    return "\n".join(lines)
