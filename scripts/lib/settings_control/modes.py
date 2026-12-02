"""Per-tool approval-mode choice: availability read from files, and the fallback each tool takes (plan v4.15.10).

Nexus-Hub's three approval modes map to a posture value (`ask`, `auto`, `full-auto`), and the catalog maps a
posture value to each tool's own setting. A tool may not offer the mode that was asked for: a managed file can
disable it, the editor toggle can be off, or the configured model cannot run it. `choose` walks the catalog's
`mode_fallbacks` chain for one tool surface and returns the first mode that nothing in the files rules out,
with the reason the preferred mode was skipped. It only reads; a managed source that cannot be read here
(MDM, a server, a plan) is never guessed, and the caller says "may fall back" instead.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import readers

#: Models Claude Code's auto mode does not run on (code.claude.com permission-modes page, fetched 2026-11-29).
_AUTO_UNSUPPORTED_MODEL = re.compile(r"claude-3|sonnet-4[-.]5|opus-4[-.]5|haiku-4[-.]5", re.IGNORECASE)
_BYPASS_TOGGLE = "claudeCode.allowDangerouslySkipPermissions"


@dataclass(frozen=True)
class Choice:
    """What one tool surface gets for a requested posture value."""

    tool: str
    surface: str
    requested: str
    effective: str
    label: str
    preferred_label: str
    reason: str | None
    note: str | None
    backup: str | None = None
    backup_label: str | None = None

    @property
    def fallback(self) -> bool:
        return self.effective != self.requested

    def as_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool, "surface": self.surface, "requested": self.requested, "effective": self.effective,
            "label": self.label, "preferred_label": self.preferred_label, "fallback": self.fallback,
            "reason": self.reason, "note": self.note, "backup": self.backup, "backup_label": self.backup_label,
        }


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_bytes().decode("utf-8-sig"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _claude_sources(ctx: Any) -> list[tuple[str, dict[str, Any]]]:
    """Every Claude settings source the files can show: managed file, managed drop-ins, registry, user, project."""
    managed = (ctx.managed_dir / "managed-settings.json") if ctx.managed_dir else readers.managed_claude_path(ctx.platform)
    found: list[tuple[str, dict[str, Any]]] = []
    for path in [managed, *sorted((managed.parent / "managed-settings.d").glob("*.json"))]:
        data = _read_json(path) if path.is_file() else None
        if data is not None:
            found.append((str(path), data))
    if ctx.platform == "windows" and ctx.managed_dir is None:
        found += _registry_claude()
    user = readers.file_path("claude-user", ctx.home, ctx.env, ctx.project, ctx.platform)
    paths = [("~/.claude/settings.json", user)]
    if ctx.project is not None:
        paths += [(".claude/settings.json", ctx.project / ".claude" / "settings.json"), (".claude/settings.local.json", ctx.project / ".claude" / "settings.local.json")]
    for shown, path in paths:
        data = _read_json(path) if path is not None and path.is_file() else None
        if data is not None:
            found.append((shown, data))
    return found


def _registry_claude() -> list[tuple[str, dict[str, Any]]]:
    """HKLM\\SOFTWARE\\Policies\\ClaudeCode value `Settings` (a JSON string), when present."""
    try:
        import winreg  # type: ignore[import-not-found]

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Policies\ClaudeCode") as key:
            raw, _ = winreg.QueryValueEx(key, "Settings")
    except (ImportError, OSError):
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [("HKLM\\SOFTWARE\\Policies\\ClaudeCode", data)] if isinstance(data, dict) else []


def _disabled(sources: list[tuple[str, dict[str, Any]]], *spellings: tuple[str, ...]) -> str | None:
    for shown, data in sources:
        for path in spellings:
            node: Any = data
            for part in path:
                node = node.get(part) if isinstance(node, dict) else None
            if node == "disable":
                return f"{'.'.join(path)} is set to disable in {shown}"
    return None


def _is_root(ctx: Any) -> bool:
    if ctx.is_root is not None:
        return bool(ctx.is_root())
    geteuid = getattr(os, "geteuid", None)
    return bool(geteuid and geteuid() == 0)


def _claude_unavailable(ctx: Any, surface: str, value: str) -> str | None:
    sources = _claude_sources(ctx)
    if value == "full-auto":
        if surface == "vscode-host" and ctx.editor_state.get(_BYPASS_TOGGLE) is not True:
            return 'Bypass permissions not enabled: turn on "Allow dangerously skip permissions" in the editor first'
        blocked = _disabled(sources, ("permissions", "disableBypassPermissionsMode"))
        if blocked:
            return f"Bypass permissions is disabled: {blocked}"
        if ctx.platform != "windows" and _is_root(ctx):
            return "Bypass permissions is refused when Claude Code runs as root"
    if value == "auto":
        blocked = _disabled(sources, ("disableAutoMode",), ("permissions", "disableAutoMode"))
        if blocked:
            return f"Auto is disabled: {blocked}"
        for shown, data in sources:
            model = data.get("model")
            if isinstance(model, str) and _AUTO_UNSUPPORTED_MODEL.search(model):
                return f"Auto does not run on the configured model {model} (set in {shown})"
    return None


def _codex_requirements(ctx: Any) -> dict[str, Any]:
    path = (ctx.managed_dir / "requirements.toml") if ctx.managed_dir else readers.managed_codex_requirements(ctx.platform, ctx.env)
    if not path.is_file():
        return {}
    read = readers.read_file("codex-requirements", path, str(path))
    return read.data if read.status == "ok" else {}


def _missing(allowed: Any, value: str) -> bool:
    return isinstance(allowed, list) and value not in allowed


def _codex_unavailable(ctx: Any, value: str) -> str | None:
    required = _codex_requirements(ctx)
    needs = {
        "full-auto": [("allowed_approval_policies", "never"), ("allowed_sandbox_modes", "danger-full-access")],
        "auto": [("allowed_approval_policies", "on-request"), ("allowed_sandbox_modes", "workspace-write"), ("allowed_approvals_reviewers", "auto_review")],
    }.get(value, [])
    for key, wanted in needs:
        if _missing(required.get(key), wanted):
            return f"{key} in requirements.toml does not allow {wanted}"
    return None


def unavailable(ctx: Any, tool: str, surface: str, value: str) -> str | None:
    """Why `value` cannot be used for this tool surface, from the files alone; None when nothing rules it out."""
    if tool == "claude":
        return _claude_unavailable(ctx, surface, value)
    if tool == "codex":
        return _codex_unavailable(ctx, value)
    return None


def _label(catalog: dict[str, Any], tool: str, surface: str, value: str) -> str:
    return catalog.get("mode_labels", {}).get(f"{tool}|{surface}", {}).get(value, value)


def choose(ctx: Any, tool: str, surface: str, value: str) -> Choice:
    """The mode this tool surface gets for `value`: the first of value and its fallbacks that nothing rules out."""
    key = f"{tool}|{surface}"
    chain = [value, *ctx.catalog.get("mode_fallbacks", {}).get(key, {}).get(value, [])]
    reason: str | None = None
    effective = chain[-1]
    for candidate in chain:
        why = unavailable(ctx, tool, surface, candidate)
        if why is None:
            effective = candidate
            break
        if candidate == value:
            reason = why
    note = ctx.catalog.get("mode_notes", {}).get(key, {}).get(effective)
    if effective == value:
        reason = None
    after = chain[chain.index(effective) + 1:]
    backup = after[0] if after else None
    return Choice(
        tool, surface, value, effective, _label(ctx.catalog, tool, surface, effective), _label(ctx.catalog, tool, surface, value), reason, note,
        backup, _label(ctx.catalog, tool, surface, backup) if backup else None,
    )
