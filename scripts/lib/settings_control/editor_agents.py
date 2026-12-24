"""Approval mode for the agents built into Cursor and Antigravity IDE (plan v4.16.15).

`approvals` is one choice for every editor, so `set approvals` writes these two files beside the Claude Code
and Codex ones, through the same commit path (symlinks resolved, temporary file plus rename, never in place)
and the same ownership record. They are not catalog rows because Antigravity's four fields must be written,
judged and restored as one unit, and because a reset must never put back a loose value.

Neither vendor documents these keys, so nothing is guessed: a file that does not parse, or holds a shape or
value this module does not know, is reported and left alone. A team or administrator override is not visible
in any local file, so none is claimed.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import apply, writers

# --------------------------------------------------------------------------
# THE MAPPING. One line per offered mode: change or drop a mode here and the panel follows.
# A mode an editor does not list (Cursor has no Auto) is written as that editor's Manual.
# --------------------------------------------------------------------------
_P, _E, _F = (
    "AGENT_PERMISSION_PRESET_",
    "CASCADE_COMMANDS_AUTO_EXECUTION_",
    "AGENT_SETTING_POLICY_",
)
_FIELDS = (
    "permissionPreset",
    "autoExecutionPolicy",
    "enableTerminalSandbox",
    "nonWorkspaceFileAccessPolicy",
)


def _four(preset: str, run: str, sandbox: bool, files: str) -> tuple[Any, ...]:
    return (_P + preset, _E + run, sandbox, _F + files)


CURSOR_MODES: dict[str, tuple[Any, ...]] = {
    "manual": ("manual",),
    "full-auto": ("unrestricted",),
}
# No "manual" line yet: DEFAULT / PROCEED_IN_SANDBOX ran a command inside its sandbox without asking (real
# message test, 2026-12-23), so it is not Manual. Adding a proven set here turns the option on.
ANTIGRAVITY_DEFAULT = _four("DEFAULT", "PROCEED_IN_SANDBOX", True, "ASK")
ANTIGRAVITY_MODES: dict[str, tuple[Any, ...]] = {
    "auto": _four("AUTO", "AUTO", True, "ASK"),
    "full-auto": _four("TURBO", "EAGER", False, "ALLOW"),
}


@dataclass(frozen=True)
class Editor:
    label: str
    data_folder: str  # the editor's own user-data folder: proof that the editor, not only a CLI or Nexus, is here
    path: tuple[str, ...]  # settings file under the home folder
    parent: tuple[str, ...]  # object that holds the keys
    keys: tuple[str, ...]
    modes: dict[str, tuple[Any, ...]]
    #: Per key, every value the vendor is known to write, strictest first. Anything else is an unknown shape.
    ladder: tuple[tuple[Any, ...], ...]
    #: Antigravity's file is made by the product; Cursor's is optional and may be created.
    may_create: bool
    #: True where a missing key lets the editor follow a stored pick that can be looser than Manual.
    absent_is_loose: bool = False
    #: What an absent key counts as where it is not the Manual value.
    assumed: tuple[Any, ...] = ()


EDITORS: dict[str, Editor] = {
    "cursor": Editor(
        "Cursor",
        "Cursor",
        (".cursor", "permissions.json"),
        (),
        ("approvalMode",),
        CURSOR_MODES,
        (("manual", "allowlist", "unrestricted"),),
        True, True,
    ),
    "antigravity": Editor(
        "Antigravity",
        "Antigravity IDE",
        (".gemini", "config", "config.json"),
        ("userSettings",),
        _FIELDS,
        ANTIGRAVITY_MODES,
        (
            (_P + "REQUEST_REVIEW", _P + "DEFAULT", _P + "AUTO", _P + "TURBO"),
            (_E + "OFF", _E + "PROCEED_IN_SANDBOX", _E + "AUTO", _E + "EAGER"),
            (True, False),
            (_F + "DENY", _F + "ASK", _F + "ALLOW"),
        ),
        False,
        assumed=ANTIGRAVITY_DEFAULT,
    ),
}
RECORD_KEY = "editor_agents"


# --------------------------------------------------------------------------
# JSON with comments: parse a masked copy, edit the original text at the same positions
# --------------------------------------------------------------------------

_TOKEN = re.compile(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/', re.DOTALL)


def _mask(text: str) -> str:
    """Comments and trailing commas replaced by spaces, so every position stays where it was."""
    plain = _TOKEN.sub(
        lambda m: m[0] if m[0][0] == '"' else re.sub(r"[^\r\n]", " ", m[0]), text
    )
    strings = r'("(?:\\.|[^"\\\n])*")|(?<![\[{,\s])(\s*),(?=\s*[}\]])'
    return re.sub(strings, lambda m: m[1] if m[1] is not None else m[2] + " ", plain)


def _parse(text: str) -> Any:
    return json.loads(
        _mask(text),
        object_pairs_hook=writers._reject_duplicates,
        parse_constant=writers._no_constant,
    )


def _object_at(text: str, parent: tuple[str, ...]) -> writers._Node:
    node = writers._scan(_mask(text))
    for part in parent:
        member = writers._member(node, part)
        assert member is not None and member.value.kind == "obj"
        node = member.value
    return node


def _set_key(
    text: str, parent: tuple[str, ...], key: str, value: Any, newline: str
) -> str:
    node = _object_at(text, parent)
    member = writers._member(node, key)
    rendered = json.dumps(value)
    if member is not None:
        return text[: member.value.start] + rendered + text[member.value.end :]
    at = node.start + 1
    entry = f"{json.dumps(key)}: {rendered}"
    if node.members:
        first = node.members[0]
        lead = _mask(text)[first.lead_start : first.kstart]
        gap = newline + lead[lead.rfind("\n") + 1 :] if "\n" in lead else ""
        return text[:at] + gap + entry + "," + ("" if gap else " ") + text[at:]
    if "\n" not in text:
        return text[:at] + entry + text[at:]
    indent = writers._line_indent(text, node.start)
    closing = "" if "\n" in text[at : node.end] else newline + indent
    return text[:at] + newline + indent + "  " + entry + closing + text[at:]


def _remove_key(text: str, parent: tuple[str, ...], key: str) -> str:
    member = writers._member(_object_at(text, parent), key)
    if member is None:
        return text
    masked = _mask(text)
    start, end = member.kstart, member.value.end
    after = end + len(masked[end:]) - len(masked[end:].lstrip())
    before = len(masked[:start].rstrip())
    if masked[after : after + 1] == ",":
        return text[:start] + text[after + 1 :]
    if masked[before - 1 : before] == ",":
        return text[: before - 1] + text[before:start] + text[end:]
    return text[:start] + text[end:]


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Read:
    loaded: writers.Loaded | None
    values: dict[str, Any]  # only the keys that are present
    problem: str = ""  # set when the file must not be written


def installed(ctx: apply.Context, editor: str) -> bool:
    name = EDITORS[editor].data_folder
    if ctx.platform == "windows":
        root = Path(ctx.env.get("APPDATA") or ctx.home / "AppData" / "Roaming")
    elif ctx.platform == "macos":
        root = ctx.home / "Library" / "Application Support"
    else:
        root = Path(ctx.env.get("XDG_CONFIG_HOME") or ctx.home / ".config")
    return (root / name / "User").is_dir()


def _shown(spec: Editor) -> str:
    return "~/" + "/".join(spec.path)


def read(ctx: apply.Context, editor: str) -> Read:
    spec, shown = EDITORS[editor], _shown(EDITORS[editor])
    path = ctx.home.joinpath(*spec.path)
    try:
        real = path.resolve()
        if not real.exists():
            return Read(
                writers.Loaded(
                    path, real, shown, "json", False, b"", "", {}, None, False, "\n"
                ),
                {},
            )
        if not real.is_file() or real.stat().st_size > writers.MAX_BYTES:
            return Read(None, {}, f"{shown} is not a readable settings file")
        raw = real.read_bytes()
        bom = raw.startswith(writers._BOM)
        text = (raw[len(writers._BOM) :] if bom else raw).decode("utf-8")
        data = _parse(text)
    except (OSError, ValueError, RecursionError):
        return Read(None, {}, f"{shown} does not parse")
    holder: Any = data
    for part in spec.parent:
        holder = holder.get(part) if isinstance(holder, dict) else None
    if not isinstance(holder, dict):
        return Read(None, {}, f"{shown} has a layout Nexus-Hub does not know")
    values = {key: holder[key] for key in spec.keys if key in holder}
    for key, known in zip(spec.keys, spec.ladder):
        if key in values and not any(writers.same(values[key], v) for v in known):
            return Read(
                None, {}, f"{shown} holds a value Nexus-Hub does not know for {key}"
            )
    loaded = writers.Loaded(
        path,
        real,
        shown,
        "json",
        True,
        raw,
        text,
        data,
        hashlib.sha256(raw).hexdigest(),
        bom,
        writers._detect_newline(text),
    )
    return Read(loaded, values)


def _mode_of(spec: Editor, values: dict[str, Any]) -> str | None:
    for mode, wanted in spec.modes.items():
        if len(values) == len(spec.keys) and all(
            writers.same(values[k], w) for k, w in zip(spec.keys, wanted)
        ):
            return mode
    return None


def state(ctx: apply.Context) -> dict[str, Any]:
    """For `show`: what each editor's file says now. `offers` is empty when the control must be hidden."""
    found: dict[str, Any] = {}
    for name, spec in EDITORS.items():
        here = installed(ctx, name)
        current = read(ctx, name) if here else Read(None, {})
        usable = current.loaded is not None and (
            current.loaded.exists or spec.may_create
        )
        selected = _mode_of(spec, current.values) if usable else None
        found[name] = {
            "label": spec.label,
            "installed": here,
            "offers": [m for m in apply.APPROVAL_VALUES if m in spec.modes]
            if usable
            else [],
            "selected": selected,
            "custom": usable and selected is None and bool(current.values),
        }
    return found


# --------------------------------------------------------------------------
# Writing
# --------------------------------------------------------------------------


def _state(values: dict[str, Any], key: str) -> dict[str, Any]:
    return (
        {"present": True, "value": values[key]} if key in values else {"present": False}
    )


def _looser(spec: Editor, key: str, value: Any, than: Any) -> bool:
    known = spec.ladder[spec.keys.index(key)]
    rank = {json.dumps(v): i for i, v in enumerate(known)}
    return rank[json.dumps(value)] > rank[json.dumps(than)]


def _loosens(spec: Editor, new: dict[str, Any], old: dict[str, Any]) -> bool:
    """True when writing `new` over `old` lets more run. With commands off, no sandbox setting matters."""
    off = str(new.get("autoExecutionPolicy", "")).endswith("_OFF")
    return any(
        _looser(spec, key, new[key], old[key])
        for key in new
        if not (off and key == "enableTerminalSandbox")
    )


@dataclass(frozen=True)
class Planned:
    editor: str
    current: Read
    wanted: dict[str, Any]
    loosens: bool
    skip: str = ""


def plan(ctx: apply.Context, value: str) -> list[Planned]:
    """What `value` would write for every installed editor. An absent key counts as that editor's Manual."""
    found = []
    for name, spec in EDITORS.items():
        if not installed(ctx, name):
            continue
        current = read(ctx, name)
        mode = spec.modes.get(value, spec.modes.get("manual"))
        wanted = dict(zip(spec.keys, mode or ()))
        skip = ""
        if mode is None:
            skip = f"Nexus-Hub has no Manual for {spec.label} yet; set it in {spec.label}"
        elif (
            current.loaded is not None
            and not current.loaded.exists
            and not spec.may_create
        ):
            skip = f"{_shown(spec)} does not exist yet"
        assumed = dict(zip(spec.keys, spec.assumed or spec.modes["manual"]))
        loosens = (
            not current.problem
            and not skip
            and _loosens(spec, wanted, {**assumed, **current.values})
        )
        found.append(Planned(name, current, wanted, loosens, skip))
    return found


def _row(editor: str, status: str, detail: str = "", **extra: Any) -> dict[str, Any]:
    spec = EDITORS[editor]
    key_path = (
        [*spec.parent, spec.keys[0]] if len(spec.keys) == 1 else list(spec.parent)
    )
    return apply._result(
        editor, f"editor.{editor}", _shown(spec), key_path, status, detail, **extra
    )


def _commit(
    spec: Editor, loaded: writers.Loaded, changes: dict[str, dict[str, Any]]
) -> None:
    """Edit only the named keys, check the result parses to exactly that, then temp file plus rename."""
    text = loaded.text if loaded.exists else "{\n}\n"
    expected = copy.deepcopy(loaded.data)
    holder = expected
    for part in spec.parent:
        holder = holder[part]
    for key, change in changes.items():
        if change["present"]:
            text = _set_key(text, spec.parent, key, change["value"], loaded.newline)
            holder[key] = change["value"]
        else:
            text = _remove_key(text, spec.parent, key)
            holder.pop(key, None)
    try:
        produced = _parse(text)
    except ValueError:
        produced = None
    if not writers.same(produced, expected):
        raise writers.WriterRefusal(
            f"the edit to {loaded.display} failed its consistency check; it was left untouched"
        )
    payload = (writers._BOM if loaded.bom else b"") + text.encode("utf-8")
    writers.commit(writers.Plan(loaded, payload, (), not loaded.exists))


def _write_recorded(
    ctx: apply.Context,
    editor: str,
    current: Read,
    changes: dict[str, dict[str, Any]],
    entry: dict[str, Any] | None,
) -> None:
    """Record first, then write; a failed write puts the record back. The caller holds the record lock."""
    original = apply.load_record(ctx.home)
    updated = copy.deepcopy(original)
    held = updated.setdefault(RECORD_KEY, {})
    if entry is None:
        held.pop(editor, None)
    else:
        held[editor] = entry
    apply.save_record(ctx.home, updated)
    assert current.loaded is not None
    try:
        _commit(EDITORS[editor], current.loaded, changes)
    except writers.WriterRefusal:
        apply.save_record(ctx.home, original)
        raise


def write(
    ctx: apply.Context, planned: list[Planned], dry_run: bool
) -> list[dict[str, Any]]:
    """Write each editor on its own: one that fails never stops another from changing."""
    results = []
    for item in planned:
        name, spec = item.editor, EDITORS[item.editor]
        if item.current.problem or item.skip:
            results.append(
                _row(
                    name,
                    "refused" if item.current.problem else "skipped",
                    item.current.problem or item.skip,
                )
            )
            continue
        try:
            if dry_run:
                same = all(
                    _state(item.current.values, k) == {"present": True, "value": v}
                    for k, v in item.wanted.items()
                )
                results.append(_row(name, "would-keep" if same else "would-write"))
                continue
            with apply.record_lock(ctx.home):
                current = read(
                    ctx, name
                )  # again under the lock: a person may have just confirmed
                if current.problem or current.values != item.current.values:
                    raise writers.WriterRefusal(
                        current.problem
                        or f"{_shown(spec)} changed while Nexus-Hub was preparing the edit"
                    )
                new = {
                    key: {"present": True, "value": v} for key, v in item.wanted.items()
                }
                before = {key: _state(current.values, key) for key in spec.keys}
                if before == new:
                    results.append(
                        _row(name, "unchanged")
                    )  # nothing written, so nothing is claimed as ours
                    continue
                old = apply.load_record(ctx.home).get(RECORD_KEY, {}).get(name)
                previous = (
                    old["previous"] if old and old.get("new") == before else before
                )
                _write_recorded(
                    ctx, name, current, new, {"previous": previous, "new": new}
                )
            results.append(_row(name, "written"))
        except (writers.WriterRefusal, apply.RecordError, OSError) as exc:
            results.append(_row(name, "refused", str(exc)))
    return results


# --------------------------------------------------------------------------
# Reset
# --------------------------------------------------------------------------


def _restore_target(
    spec: Editor, previous: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]] | None:
    """What a reset writes. Never a value looser than Manual: the person may have run loose before choosing a
    mode here, and removing Nexus must not silently bring that back. For Cursor an absent key is loose too,
    because Cursor then follows its own stored pick, which can be "Run Everything". None means the previous
    values are loose and there is no Manual to write instead, so the file is left as it is."""
    manual = spec.modes.get("manual")
    limit = dict(zip(spec.keys, manual or spec.assumed))
    held = {key: previous[key]["value"] for key in spec.keys if previous[key]["present"]}
    loose = _loosens(spec, held, limit) or (
        spec.absent_is_loose and len(held) != len(spec.keys)
    )
    if not loose:
        return previous
    if manual is None:
        return None
    return {key: {"present": True, "value": limit[key]} for key in spec.keys}


def reset(ctx: apply.Context, dry_run: bool) -> list[dict[str, Any]]:
    """Restore each editor whose values are still the ones Nexus-Hub wrote. The caller holds the record lock."""
    results = []
    for name, entry in list(apply.load_record(ctx.home).get(RECORD_KEY, {}).items()):
        spec = EDITORS.get(name)
        if spec is None:
            continue
        current = read(ctx, name)
        if current.problem:
            results.append(
                _row(name, "refused", f"{current.problem}; the record entry is kept")
            )
            continue
        assert current.loaded is not None
        try:
            ours = (
                current.loaded.exists
                and {key: _state(current.values, key) for key in spec.keys}
                == entry["new"]
            )
            target = _restore_target(spec, entry["previous"]) if ours else None
            if ours and target is None:
                detail = f"Nexus-Hub has no Manual for {spec.label} yet, so it was left as set; change it in {spec.label}"
                results.append(_row(name, "refused", detail))
                continue
            if not dry_run:
                if target is None:
                    record = apply.load_record(ctx.home)
                    record[RECORD_KEY].pop(name)
                    apply.save_record(ctx.home, record)
                else:
                    _write_recorded(ctx, name, current, target, None)
        except (
            writers.WriterRefusal,
            apply.RecordError,
            OSError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            results.append(_row(name, "refused", f"{exc}; the record entry is kept"))
            continue
        if target is None:
            results.append(
                _row(
                    name,
                    "drifted",
                    "changed since Nexus-Hub wrote it; left as you have it and no longer tracked",
                )
            )
        else:
            results.append(_row(name, "would-restore" if dry_run else "restored"))
    return results
