#!/usr/bin/env python3
"""Turn-end deck gate: a changed slide deck needs a grade before the turn ends.

Installed to ~/.nexus-hub/scripts/ and run by the deck-gate hook adapters; it
never runs from a working tree. Two modes read the hook payload on stdin:

  baseline  (prompt-submit event) records every deck in the workspace once per
            session: path and SHA-256.
  stop      (turn-end event) finds decks new or changed since that baseline and
            blocks the turn end ONCE per deck version when the deck lacks a
            trusted grade.

A deck is accepted when the installed verifier recorded a non-failing grade for
its exact bytes (<nexus home>/deck-grades/<sha256>.json, schema 1, current
rules hash, not a --dev run) AND the installed size checker, re-run here on the
current bytes, finds no size or shrink violation; a hand-written record cannot
pass that second test. An "unverified" grade is accepted only when the final
reply says "unverified", where the platform supplies that reply.

The gate is silent when no deck changed and after it has blocked a deck version
once in the session (the block message carries the exact report to give). When
the prompt-time baseline is missing (a host killed the slow hook, or has not
trusted it yet), the turn-end run records one itself and treats decks modified
in the last 30 minutes as this session's work.
Every failure of the gate itself allows the turn end. State lives under
<nexus home>/state/deck-gate/, outside the workspace.

Decision record: docs/decisions/implemented/tooling/2026-12-07-slide-deck-turn-end-gate.md
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hook_continuation import emit_continue, resolve_format

DECK_SUFFIXES = {".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", ".mypy_cache", ".pytest_cache"}
MAX_DEPTH = 8
MAX_ENTRIES = 20000
SCAN_SECONDS = 3.0
GIT_SECONDS = 5
MAX_HASH_BYTES = 300 * 1024 * 1024
CHECK_SECONDS = 20
LATE_WINDOW_SECONDS = 30 * 60
CLOCK_SKEW_SECONDS = 2  # file times and time.time() can differ slightly on network and cloud folders
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000  # offline, recall on open, recall on data access
SKILL = Path("skills/specialized-domains/pptx-generation")
SOURCE = "deck-gate"


def nexus_home() -> Path:
    return Path(os.environ.get("NEXUS_HUB_HOME") or Path.home() / ".nexus-hub").expanduser()


def _disabled() -> bool:
    names = {n.strip() for n in os.environ.get("NEXUS_DISABLED_HOOKS", "").split(",")}
    return SOURCE in names or os.environ.get("NEXUS_HOOK_PROFILE") == "minimal"


def _payload() -> dict:
    try:
        data = json.loads(sys.stdin.read().replace("\ufeff", "").strip() or "{}")
    except (ValueError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def _session(payload: dict) -> str:
    for key in ("session_id", "sessionId", "conversation_id", "conversationId"):
        if isinstance(payload.get(key), str) and payload[key]:
            return payload[key]
    return ""


def _roots(payload: dict) -> list[Path]:
    roots = payload.get("workspace_roots")
    found = [Path(r) for r in roots if isinstance(r, str) and r] if isinstance(roots, list) else []
    if isinstance(payload.get("cwd"), str) and payload["cwd"]:
        found.append(Path(payload["cwd"]))
    return [r for r in found if r.is_dir()] or [Path.cwd()]


def _state_path(session: str) -> Path:
    key = hashlib.sha256(session.encode("utf-8")).hexdigest()[:32]
    return nexus_home() / "state" / "deck-gate" / f"{key}.json"


def _key(path: Path) -> str:
    return os.path.normcase(str(path.resolve()))


def _is_deck(name: str) -> bool:
    return Path(name).suffix.lower() in DECK_SUFFIXES and not name.startswith("~$")


def _git_decks(root: Path) -> dict[str, Path] | None:
    """Every tracked or untracked (not ignored) deck git knows under root; None outside git.

    Complete however large the tree is, and fast: git answers from its index.
    """
    specs = [f":(glob,icase)**/*{suffix}" for suffix in sorted(DECK_SUFFIXES)]
    try:
        done = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                               "--", *specs], capture_output=True, timeout=GIT_SECONDS,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                              stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    found = {}
    for rel in done.stdout.decode("utf-8", "replace").split("\0"):
        path = root / rel
        if rel and _is_deck(path.name) and path.is_file():
            found[_key(path)] = path
    return found


def _walk(roots: list[Path], decks: dict[str, Path]) -> bool:
    """Breadth-first bounded walk, so decks near the top (and in ignored output folders) are seen first.

    Returns False when the walk stopped at its entry or time limit.
    """
    deadline, entries = time.monotonic() + SCAN_SECONDS, 0
    queue = deque((root, 0) for root in roots)
    while queue:
        folder, depth = queue.popleft()
        try:
            children = list(os.scandir(folder))
        except OSError:
            continue
        for entry in children:
            entries += 1
            if entries > MAX_ENTRIES or time.monotonic() > deadline:
                return False
            if entry.is_dir(follow_symlinks=False):
                if entry.name not in SKIP_DIRS and depth < MAX_DEPTH:
                    queue.append((Path(entry.path), depth + 1))
            elif _is_deck(entry.name):
                decks[_key(Path(entry.path))] = Path(entry.path)
    return True


def scan(roots: list[Path]) -> tuple[dict[str, Path], list[str]]:
    """Deck files under the roots, and notes about anything left unchecked.

    git lists every tracked and untracked deck completely; the bounded walk adds decks in
    folders git ignores (build output) and covers folders outside git.
    """
    decks: dict[str, Path] = {}
    in_git = False
    for root in roots:
        listed = _git_decks(root)
        if listed is not None:
            in_git = True
            decks.update(listed)
    notes = []
    if not _walk(roots, decks):
        notes.append("the folder walk stopped at its limit; decks deep inside folders git ignores were not checked"
                     if in_git else "the workspace scan stopped at its limit; decks further down were not checked")
    return decks, notes


def digest(path: Path) -> str | None:
    """SHA-256 of a local deck; None for an oversized or cloud-only file (never downloaded)."""
    try:
        info = path.stat()
    except OSError:
        return None
    if info.st_size > MAX_HASH_BYTES or getattr(info, "st_file_attributes", 0) & CLOUD_ONLY:
        return None
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def _load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def baseline(payload: dict) -> int:
    session = _session(payload)
    if not session:
        return 0
    state_path = _state_path(session)
    if state_path.exists():
        return 0
    _record(state_path, payload, late=False)
    return 0


def _record(state_path: Path, payload: dict, late: bool) -> dict:
    """Write the session baseline; a late one (no prompt-time baseline) leaves out recent decks.

    A prompt-time run can be lost: a host kills a slow hook on a loaded machine, or skips a hook
    the user has not trusted yet. The turn-end run then records the baseline itself and treats
    decks modified in the last LATE_WINDOW_SECONDS as this session's work, instead of staying
    silent for the whole session.
    """
    roots = _roots(payload)
    decks, notes = scan(roots)
    cutoff = time.time() - LATE_WINDOW_SECONDS
    known = {}
    for key, path in decks.items():
        try:
            recent = late and path.stat().st_mtime >= cutoff
        except OSError:
            continue
        if not recent:
            known[key] = digest(path)
    if late:
        notes.append("no prompt-time baseline was recorded, so decks modified in the last 30 minutes were checked")
    state = {"roots": [str(r) for r in roots], "baseline": known, "blocked": [], "notes": notes,
             "created": time.time(), "late": late}
    _save(state_path, state)
    return state


def _predates(path: Path, state: dict) -> bool:
    """True when a deck was last written before the session baseline was taken.

    The baseline can miss decks: its git listing can fail on a loaded machine and the bounded walk
    can stop early. A deck the baseline did not list is the session's work only if it changed after
    the baseline. A late baseline already treats the last LATE_WINDOW_SECONDS as session work.
    """
    created = state.get("created")
    if type(created) not in (int, float):
        return False
    cutoff = created - (LATE_WINDOW_SECONDS if state.get("late") else 0) - CLOCK_SKEW_SECONDS
    try:
        return path.stat().st_mtime < cutoff
    except OSError:
        return False


def rules_hash(skill: Path) -> str | None:
    """The installed verifier's own rules hash, so the two can never disagree."""
    import importlib.util

    try:
        spec = importlib.util.spec_from_file_location("installed_verify_deck", skill / "scripts" / "verify_deck.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.rules_hash()
    except (OSError, ImportError, AttributeError, SyntaxError):
        return None


def size_violations(skill: Path, deck: Path) -> list[str] | None:
    """Size and shrink violations from the installed checker; None when it cannot tell."""
    try:
        done = subprocess.run([sys.executable, str(skill / "scripts" / "check_font_sizes.py"), str(deck), "--json"],
                              capture_output=True, text=True, timeout=CHECK_SECONDS,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                              stdin=subprocess.DEVNULL, check=False)
        report = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return [f["message"] for f in report.get("findings", []) if f.get("kind") in {"size", "shrink"}]


def problem(deck: Path, sha: str, skill: Path, payload: dict) -> str | None:
    """Why this deck version cannot be handed over yet, or None when it can."""
    record = _load(nexus_home() / "deck-grades" / f"{sha}.json")
    trusted = (record is not None and record.get("schema_version") == 1 and record.get("sha256") == sha
               and record.get("dev") is False and record.get("rules_hash") == rules_hash(skill)
               and record.get("result") in {"pass", "unverified"})
    if not trusted:
        return "no grade from the installed verifier for its current contents"
    violations = size_violations(skill, deck)
    if violations is None:
        return "the size check could not read it, so the grade cannot be confirmed"
    if violations:
        return f"it still has {len(violations)} size or shrink violation(s), e.g. {violations[0]}"
    reply = payload.get("last_assistant_message")
    if record["result"] == "unverified" and isinstance(reply, str) and "unverified" not in reply.lower():
        return "its grade is unverified, and the report does not say so"
    return None


def _message(problems: list[tuple[Path, str]], skill: Path, notes: list[str]) -> str:
    verifier = skill / "scripts" / "verify_deck.py"
    lines = ["A slide deck changed in this session and is not ready to hand over:"]
    lines += [f"- {deck.name}: {why}" for deck, why in problems]
    lines += ["", "For each deck:", f'1. Run: python "{verifier}" "<deck>"',
              "2. Fix every FAIL line and rerun until it exits 0.",
              "3. Open every PNG it lists and describe each slide in your reply.",
              ("If a deck cannot pass (exit 2, or no renderer), reply with: "
               "\"Deck <name>: unverified. Checks not run: <list>. Open findings: <list>.\""),
              "If you did not create a deck, follow user-edit-preservation before changing it."]
    lines += [f"Note: {n}" for n in notes]
    return "\n".join(lines)


def stop(payload: dict) -> int:
    session = _session(payload)
    state_path = _state_path(session) if session else None
    if state_path is None:
        return 0
    skill = nexus_home() / SKILL
    if not (skill / "scripts" / "verify_deck.py").is_file():
        return 0  # the verifier is not installed, so the agent could not comply
    state = _load(state_path) or _record(state_path, payload, late=True)
    roots = sorted({*(Path(r) for r in state.get("roots", [])), *_roots(payload)}, key=str)
    decks, notes = scan([r for r in roots if r.is_dir()])
    blocked, failing = set(state.get("blocked", [])), []
    baseline_known = state.get("baseline", {})
    for key, path in sorted(decks.items()):
        if key not in baseline_known and _predates(path, state):
            continue  # the baseline scan missed it, but it was not changed in this session
        sha = digest(path)
        if sha is None:
            notes.append(f"{path.name} was not checked (larger than 300 MB, or stored only in the cloud)")
            continue
        if baseline_known.get(key) == sha or sha in blocked:
            continue
        why = problem(path, sha, skill, payload)
        if why:
            failing.append((path, sha, why))
    if not failing:
        return 0
    state["blocked"] = sorted(blocked | {sha for _, sha, _ in failing})
    _save(state_path, state)
    return emit_continue(resolve_format(payload), _message([(p, w) for p, _, w in failing], skill, notes), SOURCE)


def _owner_platform(payload: dict) -> bool:
    """Claude Code, Codex or Cursor (owner decision D3, 2026-12-07); every other host stays silent.

    settings.json also reaches Qwen, Gemini CLI, Kimi and Copilot, so the core filters by payload
    shape, using the same signals as usage-guard.py's detect_platform.
    """
    if "cursor_version" in payload or "turn_id" in payload:
        return True  # Cursor, Codex
    foreign = any(key in payload for key in ("timestamp", "session_title", "client_type"))  # Gemini CLI, Copilot, Kimi
    return not (foreign or os.environ.get("QWEN_PROJECT_DIR"))  # Claude Code, unless Qwen


def _imported_under_cursor(payload: dict) -> bool:
    """Cursor also runs imported Claude hooks; only its native registration speaks."""
    hook_dir = Path(os.environ.get("NEXUS_DECK_GATE_HOOK_DIR") or ".")
    return "cursor_version" in payload and hook_dir.name == "hooks" and hook_dir.parent.name == ".claude"


PROMPT_EVENTS = {"UserPromptSubmit", "beforeSubmitPrompt"}
STOP_EVENTS = {"Stop", "stop"}


def _mode(argv: list[str], payload: dict) -> str:
    """The explicit mode, else the one the payload's own event implies.

    Registrations pass no argument because Codex's hook renderer keeps only the
    runner and the script of a command.
    """
    if len(argv) > 1 and argv[1]:
        return argv[1]
    event = str(payload.get("hook_event_name", ""))
    return "baseline" if event in PROMPT_EVENTS else "stop" if event in STOP_EVENTS else ""


def main(argv: list[str]) -> int:
    if _disabled():
        return 0
    try:
        payload = _payload()
        mode = _mode(argv, payload)
        if mode not in {"baseline", "stop"} or not _owner_platform(payload) or _imported_under_cursor(payload):
            return 0
        return baseline(payload) if mode == "baseline" else stop(payload)
    except Exception as exc:  # noqa: BLE001 - a broken gate must never trap the user's turn
        print(f"[Nexus-Hub: {SOURCE}] allowed after an internal error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
