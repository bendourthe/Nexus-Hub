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
# Antigravity runs commands without asking under every four-value set tried as Manual (real message tests,
# 2026-12-23). What holds them is an ask rule for every command, so Manual is the DEFAULT set plus that rule.
# The rule is handled as a fifth on/off key; it overrides Auto and Fully automated, so leaving Manual removes it.
_RULE = "askEveryCommand"
_GRANTS = ("globalPermissionGrants", "ask")
_EVERY_COMMAND = "command(*)"
_DEFAULT = _four("DEFAULT", "PROCEED_IN_SANDBOX", True, "ASK")
ANTIGRAVITY_MODES: dict[str, tuple[Any, ...]] = {
    "manual": (*_DEFAULT, True),
    "auto": (*_four("AUTO", "AUTO", True, "ASK"), False),
    "full-auto": (*_four("TURBO", "EAGER", False, "ALLOW"), False),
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
    #: What an absent key counts as where it is not the Manual value: the vendor's own default.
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
        (*_FIELDS, _RULE),
        ANTIGRAVITY_MODES,
        (
            (_P + "REQUEST_REVIEW", _P + "DEFAULT", _P + "AUTO", _P + "TURBO"),
            (_E + "OFF", _E + "PROCEED_IN_SANDBOX", _E + "AUTO", _E + "EAGER"),
            (True, False),
            (_F + "DENY", _F + "ASK", _F + "ALLOW"),
            (True, False),
        ),
        False,
        assumed=(*_DEFAULT, False),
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


def _insert(text: str, node: writers._Node, first: int | None, entry: str, newline: str) -> str:
    """Put `entry` first in the object or list `node`, laid out like what is already there."""
    at = node.start + 1
    if first is not None:
        lead = _mask(text)[at:first]
        gap = newline + lead[lead.rfind("\n") + 1 :] if "\n" in lead else ""
        return text[:at] + gap + entry + "," + ("" if gap else " ") + text[at:]
    if "\n" not in text:
        return text[:at] + entry + text[at:]
    indent = writers._line_indent(text, node.start)
    closing = "" if "\n" in text[at : node.end] else newline + indent
    return text[:at] + newline + indent + "  " + entry + closing + text[at:]


def _set_key(
    text: str, parent: tuple[str, ...], key: str, value: Any, newline: str
) -> str:
    node = _object_at(text, parent)
    member = writers._member(node, key)
    rendered = json.dumps(value)
    if member is not None:
        return text[: member.value.start] + rendered + text[member.value.end :]
    first = node.members[0].kstart if node.members else None
    return _insert(text, node, first, f"{json.dumps(key)}: {rendered}", newline)


def _cut(text: str, start: int, end: int) -> str:
    """Remove one member or list item together with one comma next to it."""
    masked = _mask(text)
    after = end + len(masked[end:]) - len(masked[end:].lstrip())
    before = len(masked[:start].rstrip())
    if masked[after : after + 1] == ",":
        return text[:start] + text[after + 1 :]
    if masked[before - 1 : before] == ",":
        return text[: before - 1] + text[before:start] + text[end:]
    return text[:start] + text[end:]


def _remove_key(text: str, parent: tuple[str, ...], key: str) -> str:
    member = writers._member(_object_at(text, parent), key)
    return text if member is None else _cut(text, member.kstart, member.value.end)


def _items(text: str, node: writers._Node) -> list[tuple[int, int, Any]]:
    """Where each item of the list `node` starts and ends."""
    masked, found, at = _mask(text), [], node.start + 1
    while True:
        at = re.compile(r"[\s,]*").match(masked, at).end()  # type: ignore[union-attr]
        if at >= node.end - 1:
            return found
        value, end = json.JSONDecoder().raw_decode(masked, at)
        found.append((at, end, value))
        at = end


def _set_rule(
    text: str, holder: dict[str, Any], parent: tuple[str, ...], on: bool, made: list[str], newline: str
) -> str:
    """Add or remove the ask rule in `text` and in `holder`, the parsed object at `parent`. `made` names the
    containers Nexus-Hub creates (filled when adding) and may remove again when they end up empty."""
    outer, inner = _GRANTS
    grants = holder.get(outer)
    rules = grants.get(inner) if grants is not None else None
    if on:
        if rules is None:
            made.append(inner)
            if grants is None:
                made.insert(0, outer)
                holder[outer] = {inner: [_EVERY_COMMAND]}
                return _set_key(text, parent, outer, holder[outer], newline)
            grants[inner] = [_EVERY_COMMAND]
            return _set_key(text, (*parent, outer), inner, grants[inner], newline)
        if _EVERY_COMMAND in rules:
            return text
        node = writers._member(_object_at(text, (*parent, outer)), inner)
        assert node is not None
        items = _items(text, node.value)
        rules.insert(0, _EVERY_COMMAND)
        return _insert(text, node.value, items[0][0] if items else None, json.dumps(_EVERY_COMMAND), newline)
    if rules is None or _EVERY_COMMAND not in rules:
        return text
    node = writers._member(_object_at(text, (*parent, outer)), inner)
    assert node is not None
    for start, end, value in reversed(_items(text, node.value)):
        if value == _EVERY_COMMAND:
            text = _cut(text, start, end)
    rules[:] = [rule for rule in rules if rule != _EVERY_COMMAND]
    if not rules and inner in made:
        del grants[inner]
        text = _remove_key(text, (*parent, outer), inner)
    if not grants and outer in made:
        del holder[outer]
        text = _remove_key(text, parent, outer)
    return text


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
    if _RULE in spec.keys:
        grants = holder.get(_GRANTS[0])
        rules = grants.get(_GRANTS[1]) if isinstance(grants, dict) else None
        if not isinstance(grants, (dict, type(None))) or not isinstance(rules, (list, type(None))):
            return Read(None, {}, f"{shown} has permission rules Nexus-Hub does not know")
        values[_RULE] = _EVERY_COMMAND in (rules or [])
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
    """For `show`: what each editor's file says now. Neither `selected` nor `custom` means its own mode is not
    known (no value, or a file that cannot be read): the options stay, and a click writes or reports why not."""
    found: dict[str, Any] = {}
    for name, spec in EDITORS.items():
        here = installed(ctx, name)
        current = read(ctx, name) if here else Read(None, {})
        readable = current.loaded is not None
        selected = _mode_of(spec, current.values) if readable else None
        found[name] = {
            "label": spec.label,
            "installed": here,
            "offers": [m for m in apply.APPROVAL_VALUES if m in spec.modes]
            if here
            else [],
            "selected": selected,
            "custom": readable
            and selected is None
            and any(key != _RULE or on for key, on in current.values.items()),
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
    note: str = ""


def _ours(entry: dict[str, Any] | None, values: dict[str, Any]) -> bool:
    """The rule in the file is one Nexus-Hub added. A rule the person had is never removed."""
    return bool(entry) and "rule" in entry and values.get(_RULE) is True


def _valid(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    rule = entry.get("rule", [])
    if not isinstance(rule, list) or not all(isinstance(part, str) for part in rule):
        return False
    if ("new" in entry) != ("previous" in entry):
        return False
    return all(
        isinstance(entry[name], dict)
        and all(
            isinstance(state, dict)
            and isinstance(state.get("present"), bool)
            and (not state["present"] or "value" in state)
            for state in entry[name].values()
        )
        for name in ("previous", "new")
        if name in entry
    )


def _clean(held: Any) -> dict[str, Any]:
    """Only well formed editor entries. Anything else counts as nothing of ours."""
    if not isinstance(held, dict):
        return {}
    return {name: entry for name, entry in held.items() if _valid(entry)}


def _entries(ctx: apply.Context) -> tuple[bool, dict[str, Any]]:
    """(record readable, editor entries). A record that cannot be read never stops a stricter write."""
    try:
        return True, _clean(apply.load_record(ctx.home).get(RECORD_KEY))
    except apply.RecordError:
        return False, {}


def plan(ctx: apply.Context, value: str) -> list[Planned]:
    """What `value` would write for every installed editor. An absent key counts as that editor's Manual."""
    found = []
    held = _entries(ctx)[1]
    for name, spec in EDITORS.items():
        if not installed(ctx, name):
            continue
        current = read(ctx, name)
        mode = spec.modes.get(value, spec.modes["manual"])
        wanted = dict(zip(spec.keys, mode))
        note = ""
        if current.values.get(_RULE) and not wanted[_RULE] and not _ours(held.get(name), current.values):
            wanted[_RULE] = True
            note = f"{spec.label} still asks because of your own command rule."
        skip = ""
        if (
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
        found.append(Planned(name, current, wanted, loosens, skip, note))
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
    spec: Editor, loaded: writers.Loaded, changes: dict[str, dict[str, Any]], made: list[str]
) -> None:
    """Edit only the named keys, check the result parses to exactly that, then temp file plus rename."""
    text = loaded.text if loaded.exists else "{\n}\n"
    expected = copy.deepcopy(loaded.data)
    holder = expected
    for part in spec.parent:
        holder = holder[part]
    for key, change in changes.items():
        if key == _RULE:
            on = change["present"] and change["value"]
            text = _set_rule(text, holder, spec.parent, on, made, loaded.newline)
        elif change["present"]:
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
    held = updated[RECORD_KEY] = _clean(updated.get(RECORD_KEY))
    made = list(held.get(editor, {}).get("rule", []))  # containers an earlier write of ours created
    assert current.loaded is not None
    if entry is None:
        held.pop(editor, None)
    else:
        held[editor] = entry
        if "rule" in entry:
            # Name the containers this write creates before writing, so the record is never behind the file.
            spec = EDITORS[editor]
            holder: Any = current.loaded.data
            for part in spec.parent:
                holder = holder[part]
            grants = holder.get(_GRANTS[0])
            missing = _GRANTS if grants is None else _GRANTS[1:] if _GRANTS[1] not in grants else ()
            entry["rule"] = list(dict.fromkeys([*entry["rule"], *(missing if changes else ())]))
            made = list(entry["rule"])
    apply.save_record(ctx.home, updated)
    try:
        _commit(EDITORS[editor], current.loaded, changes, made)
    except writers.WriterRefusal:
        apply.save_record(ctx.home, original)
        raise


def _stricter_picked(ctx: apply.Context, value: str) -> bool:
    """True when the sealed mode is now stricter than `value`: another window chose while this one was asking."""
    sealed = apply._approval_module().effective("claude", apply._approval_env(ctx))
    order = apply.APPROVAL_VALUES
    return (
        sealed.source == "sealed"
        and sealed.requested in order
        and order.index(sealed.requested) < order.index(value)
    )


def write(
    ctx: apply.Context, planned: list[Planned], dry_run: bool, value: str
) -> list[dict[str, Any]]:
    """Write each editor on its own: one that fails never stops another from changing."""
    results = []
    for item in planned:
        name, spec = item.editor, EDITORS[item.editor]
        extra = {"note": item.note} if item.note else {}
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
                results.append(_row(name, "would-keep" if same else "would-write", **extra))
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
                if item.loosens and _stricter_picked(ctx, value):
                    detail = "a stricter mode was picked while this was being confirmed"
                    results.append(_row(name, "skipped", detail))
                    continue
                readable, held = _entries(ctx)
                old = held.get(name)
                if before == new:
                    results.append(
                        _row(name, "unchanged", **extra)
                    )  # nothing written, so nothing is claimed as ours
                    continue
                if not readable:
                    if item.loosens:
                        raise writers.WriterRefusal(
                            "the ownership record cannot be read, so a looser value is not written"
                        )
                    _commit(spec, current.loaded, new, [])  # stricter only; nothing is claimed as ours
                    results.append(_row(name, "written", **extra))
                    continue
                if old and old.get("new") == before:
                    previous = old["previous"]
                else:
                    previous = dict(before)
                    if _ours(old, current.values):  # our rule is not part of what the person had
                        previous[_RULE] = {"present": True, "value": False}
                entry: dict[str, Any] = {"previous": previous, "new": new}
                if item.wanted.get(_RULE):
                    if not current.values.get(_RULE):
                        entry["rule"] = []
                    elif _ours(old, current.values):
                        entry["rule"] = old["rule"]
                _write_recorded(ctx, name, current, new, entry)
            results.append(_row(name, "written", **extra))
        except (writers.WriterRefusal, apply.RecordError, OSError) as exc:
            results.append(_row(name, "refused", str(exc)))
    return results


# --------------------------------------------------------------------------
# Reset
# --------------------------------------------------------------------------


def _restore_target(
    spec: Editor, previous: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    """What a reset writes. Never a set looser than Manual: the person may have run loose before choosing a
    mode here, and removing Nexus must not silently bring that back. For Cursor an absent key is loose too,
    because Cursor then follows its own stored pick, which can be "Run Everything". For Antigravity nothing
    was ever shown to ask without the rule, so the earlier values come back only when the person's own rule
    was with them and they are no looser than Manual. A reset never removes the rule."""
    manual = dict(zip(spec.keys, spec.modes["manual"]))
    held = {key: previous[key]["value"] for key in spec.keys if previous[key]["present"]}
    loose = _loosens(spec, {k: v for k, v in held.items() if k != _RULE}, manual)
    if _RULE in spec.keys:
        loose = loose or held.get(_RULE) is not True
    elif spec.absent_is_loose:
        loose = loose or len(held) != len(spec.keys)
    if loose:
        return {key: {"present": True, "value": manual[key]} for key in spec.keys}
    return previous


def _forget(ctx: apply.Context, editor: str, rule: list[str] | None) -> None:
    """Drop what is recorded for an editor, keeping only that the ask rule in its file is ours."""
    record = apply.load_record(ctx.home)
    record[RECORD_KEY] = _clean(record.get(RECORD_KEY))
    if rule is None:
        record[RECORD_KEY].pop(editor, None)
    else:
        record[RECORD_KEY][editor] = {"rule": rule}
    apply.save_record(ctx.home, record)


def reset(ctx: apply.Context, dry_run: bool) -> list[dict[str, Any]]:
    """Restore each editor whose values are still the ones Nexus-Hub wrote. The caller holds the record lock."""
    results = []
    for name, entry in _clean(apply.load_record(ctx.home).get(RECORD_KEY)).items():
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
            mine = _ours(entry, current.values)
            if "new" not in entry:  # only the ownership of our rule is left to remember
                if not mine and not dry_run:
                    _forget(ctx, name, None)
                continue
            ours = (
                current.loaded.exists
                and {key: _state(current.values, key) for key in spec.keys}
                == entry["new"]
            )
            target = _restore_target(spec, entry["previous"]) if ours else None
            kept = None
            if _RULE in spec.keys:
                if target is None:
                    kept = entry["rule"] if mine else None
                elif target[_RULE]["value"]:
                    kept = entry["rule"] if mine else None if current.values.get(_RULE) else []
            if not dry_run:
                if target is None:
                    _forget(ctx, name, kept)
                else:
                    _write_recorded(ctx, name, current, target, None if kept is None else {"rule": kept})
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
