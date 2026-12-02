"""Seed two editor defaults into an installed Antigravity IDE's user settings.

Agent-edited files should not pile up as tabs in the Antigravity IDE, so the
installer pins two settings in the editor's ``User/settings.json``:

- ``antigravity.autoOpenFiles: false`` (vendor extension manifest, google-antigravity
  1.12.0: boolean, default false, "Automatically open files in the editor when the
  agent proposes edits.")
- ``workbench.editor.enablePreview: true`` (standard VS Code setting, default true;
  https://code.visualstudio.com/docs/getstarted/userinterface#_preview-mode)

Both values equal their vendor defaults, so on a clean profile the seed pins them.
The case that matters is a user who set ``enablePreview`` false or ``autoOpenFiles``
true explicitly.

Rules, in the order they matter:

1. The editor's own directory is never created. A ``User`` directory must already
   exist; only a missing ``settings.json`` inside it is created.
2. Seed-if-absent. An explicit user value is kept on a normal run and reported with
   one hint line. It is replaced only when ``ctx.overwrite`` is set (the installer's
   ``--overwrite``, which is also what ``repair`` uses).
3. ``settings.json`` is JSONC (comments, trailing commas). The file is edited as
   text, by value span, so comments, other keys, indentation and line endings
   survive. A file that cannot be scanned safely is left untouched and reported.
4. The write is UTF-8 without BOM and replaces the file atomically.

The file is deliberately not recorded in the install manifest: it is the editor's
own file, so teardown must never remove it.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

DEFAULTS: Dict[str, bool] = {
    "antigravity.autoOpenFiles": False,
    "workbench.editor.enablePreview": True,
}

REPAIR_COMMAND = "nexus-hub install --scope global --integrations antigravity2 --overwrite"

_EDITOR_DIRS = ("Antigravity IDE", "Antigravity")


class JsoncError(ValueError):
    """The text is not a JSONC object this module can edit safely."""


def user_dirs(home: Path, platform: Optional[str] = None, appdata: Optional[str] = None) -> List[Path]:
    """Candidate editor ``User`` directories for the current OS, current name first."""
    plat = sys.platform if platform is None else platform
    if plat.startswith("win"):
        base = Path(appdata if appdata is not None else os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    elif plat == "darwin":
        base = home / "Library" / "Application Support"
    else:
        base = home / ".config"
    return [base / name / "User" for name in _EDITOR_DIRS]


# --------------------------------------------------------------------------
# JSONC scanning
# --------------------------------------------------------------------------


def _tokens(text: str):
    """Yield ``(kind, start, end)`` for strings, punctuation and bare literals.

    Whitespace and ``//`` / ``/* */`` comments are skipped. Raises JsoncError on an
    unterminated string or comment.
    """
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j == -1 else j + 1
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            if j == -1:
                raise JsoncError("unterminated block comment")
            i = j + 2
        elif c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                raise JsoncError("unterminated string")
            yield "str", i, j + 1
            i = j + 1
        elif c in "{}[],:":
            yield "punct", i, i + 1
            i += 1
        else:
            j = i
            while j < n and text[j] not in ' \t\r\n{}[],:"/':
                j += 1
            if j == i:
                raise JsoncError(f"unexpected character {c!r}")
            yield "lit", i, j
            i = j


def scan_object(text: str) -> Tuple[Dict[str, Tuple[int, int]], int, Optional[int]]:
    """Locate the top-level members of a JSONC object.

    Returns ``(values, close_index, last_member_end)`` where ``values`` maps each key
    to its value's ``(start, end)`` span (last duplicate wins), ``close_index`` is the
    position of the closing brace, and ``last_member_end`` is the end of the last
    member's value (None for an empty object).
    """
    toks = list(_tokens(text))
    pos = 0

    def peek() -> Tuple[str, int, int]:
        if pos >= len(toks):
            raise JsoncError("unexpected end of file")
        return toks[pos]

    def skip_value() -> Tuple[int, int]:
        nonlocal pos
        kind, start, end = peek()
        if kind == "punct" and text[start] in "{[":
            depth = 0
            while True:
                kind, s, e = peek()
                pos += 1
                if kind == "punct" and text[s] in "{[":
                    depth += 1
                elif kind == "punct" and text[s] in "}]":
                    depth -= 1
                    if depth == 0:
                        return start, e
        if kind == "punct":
            raise JsoncError("unexpected punctuation where a value was expected")
        pos += 1
        return start, end

    kind, start, _ = peek()
    if not (kind == "punct" and text[start] == "{"):
        raise JsoncError("top level is not an object")
    pos += 1
    values: Dict[str, Tuple[int, int]] = {}
    last_end: Optional[int] = None
    while True:
        kind, s, e = peek()
        if kind == "punct" and text[s] == "}":
            pos += 1
            if pos != len(toks):
                raise JsoncError("content after the closing brace")
            return values, s, last_end
        if kind != "str":
            raise JsoncError("expected a quoted key")
        key = json.loads(text[s:e])
        pos += 1
        kind, s, _ = peek()
        if not (kind == "punct" and text[s] == ":"):
            raise JsoncError("expected ':' after a key")
        pos += 1
        values[key] = skip_value()
        last_end = values[key][1]
        kind, s, _ = peek()
        if kind == "punct" and text[s] == ",":
            pos += 1
        elif not (kind == "punct" and text[s] == "}"):
            raise JsoncError("expected ',' or '}' after a value")


def _style(text: str) -> Tuple[str, str]:
    """Return ``(indent, newline)`` observed in ``text``, with VS Code-like fallbacks."""
    newline = "\r\n" if "\r\n" in text else "\n"
    for line in text.splitlines()[1:]:
        stripped = line.lstrip(" \t")
        if stripped.startswith('"'):
            return line[: len(line) - len(stripped)], newline
    return "    ", newline


def _literal(value: bool) -> str:
    return "true" if value else "false"


def apply_defaults(text: str, overwrite: bool) -> Tuple[str, List[str], List[str]]:
    """Return ``(new_text, changed_keys, kept_keys)`` for the declared defaults.

    ``kept_keys`` are explicit user values that differ from the default and were not
    replaced. Raises JsoncError when the text cannot be edited safely.
    """
    if text.strip() == "":
        body = ",\n".join(f'    "{k}": {_literal(v)}' for k, v in DEFAULTS.items())
        return "{\n" + body + "\n}\n", list(DEFAULTS), []

    values, close, last_end = scan_object(text)
    replacements: List[Tuple[int, int, str]] = []
    missing: List[str] = []
    changed: List[str] = []
    kept: List[str] = []
    for key, desired in DEFAULTS.items():
        if key not in values:
            missing.append(key)
            continue
        start, end = values[key]
        try:
            current: Any = json.loads(text[start:end])
        except ValueError as exc:
            raise JsoncError(f"value of {key!r} is not plain JSON") from exc
        if current is desired:
            continue
        if overwrite:
            replacements.append((start, end, _literal(desired)))
            changed.append(key)
        else:
            kept.append(key)

    out = text
    insertion = ""
    has_comma = False
    insertion = ""
    if missing:
        indent, newline = _style(text)
        members = [f'{indent}"{k}": {_literal(DEFAULTS[k])}' for k in missing]
        if last_end is not None:
            between = text[last_end:close]
            has_comma = any(between[s] == "," for _, s, _ in _tokens(between))
        lead = "" if last_end is None or has_comma else ","
        insertion = lead + newline + ("," + newline).join(members)
        changed.extend(missing)
    edits = sorted(replacements, reverse=True)
    for start, end, literal in edits:
        out = out[:start] + literal + out[end:]
    if missing:
        # Insert right after the last member (or the opening brace), so a trailing
        # comma, comments and the closing-brace layout stay exactly as they were.
        shift = sum(len(lit) - (e - s) for s, e, lit in edits if s < (last_end or 0))
        if last_end is None:
            open_idx = out.index("{")
            _, newline = _style(text)
            out = out[: open_idx + 1] + insertion + newline + out[open_idx + 1 :]
        else:
            anchor = last_end + shift
            if has_comma:
                comma_at = out.index(",", anchor)
                out = out[: comma_at + 1] + insertion + "," + out[comma_at + 1 :]
            else:
                out = out[:anchor] + insertion + out[anchor:]
    return out, changed, kept


# --------------------------------------------------------------------------
# File handling
# --------------------------------------------------------------------------


def _atomic_write(path: Path, content: str) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_bytes(content.encode("utf-8"))
        try:
            os.chmod(temporary, path.stat().st_mode & 0o777)
        except OSError:
            # Keeping the original mode is best effort (Windows ignores most bits);
            # the replace below must still happen, so a failed chmod is not an error.
            pass
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def seed_file(settings: Path, overwrite: bool, dry_run: bool) -> List[str]:
    """Seed one ``settings.json``; return plain report lines (never raises on bad content)."""
    existed = settings.is_file()
    try:
        raw = settings.read_bytes().decode("utf-8-sig") if existed else ""
        new_text, changed, kept = apply_defaults(raw, overwrite)
    except (JsoncError, UnicodeDecodeError) as exc:
        wanted = ", ".join('"' + k + '": ' + _literal(v) for k, v in DEFAULTS.items())
        return [
            f"Antigravity editor defaults: {settings} was left untouched ({exc}). "
            f"Add {wanted} by hand if you want them."
        ]
    except OSError as exc:
        return [f"Antigravity editor defaults: could not read {settings} ({exc}); nothing changed."]

    lines: List[str] = []
    if changed:
        try:
            if not dry_run:
                _atomic_write(settings, new_text)
        except OSError as exc:
            return [f"Antigravity editor defaults: could not write {settings} ({exc}); nothing changed."]
        verb = "updated" if existed else "created"
        lines.append(f"Antigravity editor defaults: {verb} {settings} ({', '.join(changed)}).")
    for key in kept:
        lines.append(
            f"Antigravity editor defaults: kept your explicit {key} in {settings}; "
            f"to apply the default ({_literal(DEFAULTS[key])}) run: {REPAIR_COMMAND}"
        )
    return lines


def seed_editor_defaults(ctx: Any, home: Optional[Path] = None) -> List[str]:
    """Seed every installed Antigravity IDE profile; returns report lines.

    Global scope only. Never creates the editor's directory, and never raises.
    """
    if getattr(ctx, "scope", None) != "global":
        return []
    root = Path(getattr(ctx, "global_root", None) or Path.home()) if home is None else Path(home)
    notes: List[str] = []
    appdata = str(root / "AppData" / "Roaming") if getattr(ctx, "explicit_target", False) else None
    for user_dir in user_dirs(root, appdata=appdata):
        if not user_dir.is_dir():
            continue
        try:
            notes.extend(
                seed_file(user_dir / "settings.json", bool(getattr(ctx, "overwrite", False)),
                          bool(getattr(ctx, "dry_run", False)))
            )
        except Exception as exc:  # an editor tweak must never break an install
            notes.append(f"Antigravity editor defaults: skipped {user_dir} ({exc}).")
    return notes
