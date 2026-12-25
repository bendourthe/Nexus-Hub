#!/usr/bin/env python3
"""Approve-once for a git command the git guard blocked (v4.15.28, windows and replies v4.16.14).

The git guard (catalog/hooks/git-guardrails.{sh,ps1}) blocks a dangerous git command and
prints it in its block message, which the host shows the user. This helper lets the user
allow that exact command once, with one approving reply, without turning the guard off:

1. `guard` (called by the guard on an eligible block): when this session holds an unexpired
   grant for this exact command, it consumes the grant and exits 0 (allow once). Otherwise
   it records a sealed pending entry for the session and command and exits 1 (stay blocked).
2. `observe_display` (called at the end of a turn, completion_gate.py reconcile-stop): when
   the closing message ends on a code block with exactly the pending command, it records
   that the user was shown the command. Evidence only: it grants nothing.
3. `observe_prompt` (called by the user-prompt hook core, completion_gate.py capture): an
   approving reply (approval_binding.classify_reply) writes a sealed one-time grant that
   expires after 15 minutes. A decline drops the command. Any other prompt shows it
   again in the hook's systemMessage, so the next prompt may approve it. An approval that
   was not used before the next prompt is cancelled, unless that prompt approves again.

How long a pending command can be approved:

- 15 minutes after it was last shown, for every command.
- 24 hours after a closing message showed it, only for a plain deletion of named branches.
  Only the next prompt counts, and a later turn that does not show the command again ends
  the long window.
- A late approval grants nothing. It shows the command again, says that the request had
  expired, and lets the next prompt approve it. No pending command ends without a message.

When the repository is known, the commit of every named branch is stored at the block and
compared again before an approved deletion runs, so a branch that changed since keeps the
command blocked. Without a known repository only the 15-minute limit applies.

One prompt may approve a shown branch deletion and add a separate request, in clear cases
only (`approves_with_request`). When a newer command took the place of one the user had seen,
the first yes only shows the newer one. A background-task notification of the host is not a
reply.

Only the user-prompt hook writes a grant, and it runs on a prompt the user typed. Entries
are sealed with the run secret and kept under `runs/git-grants/`, which the
approval-mode-guard hook protects from agent tool calls. A process running as the same
operating-system account outside a guarded tool call can still forge them (known gap
DF-19, the same boundary as approval rounds).

Approve-once runs only under Claude Code (`approval_binding.detect_host`), the host whose
transcript is verified to show the user a hook's block message. Elsewhere the guard blocks
exactly as before and no pending entry is written.

Exit codes for `guard`: 0 allowed once, 1 blocked with a pending entry (the guard tells the
user how to approve it, after the line this helper printed, if any), 2 blocked with
approve-once unavailable on this host, 3 unavailable.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import contextlib
import hashlib
import hmac
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Iterable, TypeVar

sys.path.insert(0, str(Path(__file__).resolve().parent))
import approval_binding  # installed beside this file

T = TypeVar("T")

GRANT_SECONDS = 15 * 60
PENDING_SECONDS = 15 * 60
BRANCH_SECONDS = 24 * 60 * 60  # a shown deletion of named branches (see the module docstring)
SHOWN_COMMAND_LIMIT = 2000
REPLACED_LIMIT = 5
GIT_SECONDS = 5

_PREFIX = "[Nexus-Hub: git-guardrails]"
_HOST_NOTIFICATION = "<task-notification>"


def runs_dir() -> Path:
    override = os.environ.get("NEXUS_HUB_RUNS_DIR")
    home = Path(os.environ.get("USERPROFILE") or os.environ.get("HOME") or Path.home())
    return Path(override) if override else home / ".nexus-hub" / "runs"


def _plain(command: str) -> str:
    """The command as either shell sends it: no CR, no outer whitespace."""
    return command.replace("\r", "").strip()


def command_digest(command: str) -> str:
    """One digest for the same command from either shell."""
    return hashlib.sha256(_plain(command).encode("utf-8")).hexdigest()


def _path(runs: Path, kind: str, session: str) -> Path:
    return runs / "git-grants" / f"{kind}-{hashlib.sha256(session.encode('utf-8')).hexdigest()}.json"


def _seal(secret: bytes, body: dict) -> str:
    fields = {key: value for key, value in body.items() if key != "mac"}
    return hmac.new(secret, approval_binding.canonical(fields), hashlib.sha256).hexdigest()


def _write(path: Path, secret: bytes, body: dict) -> dict:
    """Seal and store an entry; return it as stored."""
    body = dict(body)
    body["mac"] = _seal(secret, body)
    approval_binding._write_private(path, body)
    return body


def _patient(action: Callable[[], T]) -> T:
    """Try a file action again for a moment: on Windows another program can hold the file."""
    for _attempt in range(4):
        try:
            return action()
        except PermissionError:
            time.sleep(0.05)
    return action()


def _remove(path: Path) -> None:
    _patient(lambda: path.unlink(missing_ok=True))


def _take(path: Path, grant: dict) -> bool:
    """Spend a grant. Only one of several simultaneous calls gets True.

    Deleting the grant cannot decide this: on Windows two calls can both delete one file with
    success. Creating the marker file works for exactly one of them.
    """
    marker = path.with_name(f"used-{hashlib.sha256(str(grant['mac']).encode()).hexdigest()}")
    try:
        os.close(os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        return False
    with contextlib.suppress(OSError):  # the marker already spent it
        _remove(path)
    return True


def _forget_markers(folder: Path, now: float) -> None:
    """Delete the markers of grants that are too old to be used anyway."""
    for marker in folder.glob("used-*"):
        with contextlib.suppress(OSError):
            if now - marker.stat().st_mtime > 4 * GRANT_SECONDS:
                marker.unlink()


def _read(path: Path, secret: bytes, session: str) -> dict | None:
    """The sealed entry for `session`, or None (a damaged or foreign entry is removed)."""
    try:
        body = json.loads(_patient(lambda: path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None
    except (ValueError, RecursionError):
        body = None
    if isinstance(body, dict) and body.get("session") == session:
        if hmac.compare_digest(str(body.get("mac", "")).encode("utf-8", "replace"), _seal(secret, body).encode()):
            return body
    _remove(path)
    return None


# --------------------------------------------------------------------------- named branch deletions

_FOLDER = r'"[^"$`!\r\n]+"'
_DELETION = re.compile(
    rf"(?:cd (?P<cd>{_FOLDER}) && git|git -C (?P<option>{_FOLDER}|[A-Za-z0-9_./:+-]+)|git)"
    r" branch(?P<rest>(?: +[^\s]+)+)"
)
_DELETE_OPTIONS = {"-d", "-D", "--delete"}
_FORCE_OPTIONS = {"-f", "--force"}
_BRANCH_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./+-]*")
_ABSOLUTE = re.compile(r"[A-Za-z]:[\\/]|/")


def _named_deletion(command: str, cwd: str | None) -> tuple[str, list[str]] | None:
    """(repository folder, branch names) when the command only deletes named local branches."""
    match = _DELETION.fullmatch(_plain(command))
    if match is None:
        return None
    words = match["rest"].split()
    options = [word for word in words if word.startswith("-")]
    names = [word for word in words if not word.startswith("-")]
    folder = (match["cd"] or match["option"] or "").strip('"') or cwd
    if (
        not names
        or not _DELETE_OPTIONS.intersection(options)
        or not isinstance(folder, str)
        or not set(options) <= _DELETE_OPTIONS | _FORCE_OPTIONS
        or not all(_BRANCH_NAME.fullmatch(name) for name in names)
        or not _ABSOLUTE.match(folder)
    ):
        return None
    if os.name == "nt":  # Git Bash writes C:/x as /c/x
        folder = re.sub(r"^/([A-Za-z])(?=/|$)", r"\1:", folder)
    return folder, sorted(set(names))


def branch_state(command: str, cwd: str | None = None) -> dict | None:
    """The repository and the commit of every branch a plain deletion names.

    None when the command is anything else, or when git cannot report every named branch.
    Then only the 15-minute limit applies.
    """
    target = _named_deletion(command, cwd)
    if target is None:
        return None
    folder, names = target
    refs = {f"refs/heads/{name}": name for name in names}
    hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        done = subprocess.run(
            ["git", "-C", folder, "for-each-ref", "--format=%(objectname) %(refname)", *refs],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_SECONDS,
            check=False,
            **hidden,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    found = {}
    for line in done.stdout.splitlines():
        commit, _, ref = line.partition(" ")
        if ref in refs:  # a pattern also matches refs below it
            found[refs[ref]] = commit
    return {"folder": os.path.realpath(folder), "commits": found} if len(found) == len(names) else None


def _changed(command: str, stored: dict, cwd: str | None) -> str | None:
    """Why a deletion approved through the long window must stay blocked, or None."""
    current = branch_state(command, cwd)
    if current == stored:
        return None
    if current is not None and current["folder"] != stored.get("folder"):
        return "the command would now run in another repository"
    if current is None:
        return "the branches could not be checked again: one may be gone, or git did not answer"
    moved = [name for name, commit in current["commits"].items() if stored.get("commits", {}).get(name) != commit]
    return f"changed since the command was blocked: {', '.join(moved)}"


# --------------------------------------------------------------------------- block, display, reply


def _elapsed(value: object, now: float) -> float:
    """Seconds since a stored time; infinity when it is missing, not a number or in the future."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value > now:
        return math.inf
    return now - value


def _replaced(old: dict | None, wanted: str) -> list[str]:
    """Commands that lost their place to the new one and were not yet named to the user."""
    if old is None:
        return []
    names = [text for text in old.get("replaced") or [] if isinstance(text, str)]
    if old.get("command_sha256") != wanted:
        names.append(str(old.get("command", "")))
    return [text for text in dict.fromkeys(names) if command_digest(text) != wanted]


def _unusable(grant: dict, command: str, cwd: str | None, now: float) -> str | None:
    """Why this approval does not let `command` run now, or None when it does."""
    if grant.get("command_sha256") != command_digest(command):
        other = _visible(str(grant.get("command", "the earlier command")))
        return f"The approval for {other} was not used: another blocked git command came first."
    if now > float(grant.get("expires", 0)):
        return "The approval was not used: it was older than 15 minutes."
    stored = grant.get("branches")
    changed = _changed(command, stored, cwd) if isinstance(stored, dict) else None
    return None if changed is None else f"The approval was not used: {changed}."


def guard(
    runs: Path,
    secret: bytes,
    session: str,
    command: str,
    *,
    cwd: str | None = None,
    now: float | None = None,
    notes: list[str] | None = None,
) -> bool:
    """Consume a matching grant (True) or record the command as pending (False).

    `notes` receives the reason when an approval for this command could not be used.
    """
    now = time.time() if now is None else now
    wanted = command_digest(command)
    grant_path = _path(runs, "grant", session)
    grant = _read(grant_path, secret, session)
    if grant is not None and _take(grant_path, grant):  # one use, whatever it matched
        reason = _unusable(grant, command, cwd, now)
        if reason is None:
            return True
        if notes is not None:
            notes.append(reason)
    pending_path = _path(runs, "pending", session)
    entry: dict[str, object] = {
        "session": session,
        "command_sha256": wanted,
        "command": _plain(command),
        "shown_at": now,
    }
    branches = branch_state(command, cwd)
    if branches is not None:
        entry["branches"] = branches
    old = _read(pending_path, secret, session)
    replaced = _replaced(old, wanted)
    if replaced:
        entry["replaced"] = replaced
    if any(last is not None and last.get("command_sha256") != wanted for last in (old, grant)) or (
        old is not None and old.get("unseen")
    ):
        entry["unseen"] = True  # the user last saw another command, so the next yes may mean that one
    _write(pending_path, secret, entry)
    return False


def _last_block(message: str) -> tuple[str, str] | None:
    """The last closed fenced code block of a message and the text after it."""
    lines = message.replace("\r", "").split("\n")
    found, opened = None, None
    for number, line in enumerate(lines):
        fence = re.match(r"( *)(`{3,}|~{3,})(.*)$", line)
        if fence is None:
            continue
        indent, mark, info = fence.groups()
        if opened is None:
            if mark[0] == "~" or "`" not in info:
                opened = (number, len(indent), mark)
        elif mark[0] == opened[2][0] and len(mark) >= len(opened[2]) and not info.strip():
            indented = re.compile(rf"^ {{0,{opened[1]}}}")
            body = [indented.sub("", text) for text in lines[opened[0] + 1 : number]]
            found, opened = (body, number), None
    if opened is not None or found is None:
        return None
    return "\n".join(found[0]), "\n".join(lines[found[1] + 1 :])


# Text after the block must not ask or offer anything. An offer needs one of these words, because it
# speaks to the user or about what comes next.
_OFFERS = re.compile(
    r"\b(?:you|your|yours|i|we|let|if|unless|next|ready|whether|approve|approval|approved|confirm|confirmation|"
    r"permission|go[- ]ahead|yes|ok|okay|answer|reply|respond|decide|decision|waiting|waits)\b|`",
    re.IGNORECASE,
)


def _asks(text: str) -> bool:
    text = re.sub(r"\s{3,}", "\n\n", text)  # long blank runs make the shared pattern slow
    return approval_binding.asks_question(text) or _OFFERS.search(text) is not None


def _shows(message: str, command: str) -> bool:
    """True when the message ends on a code block with exactly this command and asks nothing after it."""
    block = _last_block(message)
    return (
        block is not None
        and _plain(block[0]) == command
        and not _asks(block[1])
        and not approval_binding._HIDING_MARKUP.search(message)
        and all(ch.isprintable() or ch == "\n" for ch in command)
    )


def observe_display(runs: Path, secret: bytes, session: str, message: object, *, now: float | None = None) -> None:
    """Record that a turn ended on a message that shows the pending command. It grants nothing.

    The short limit starts again at the display. Any later turn that does not show the command again
    ends the display, because the user's next yes may answer that turn.
    """
    pending_path = _path(runs, "pending", session)
    pending = _read(pending_path, secret, session)
    if pending is None:
        return
    if isinstance(message, str) and _shows(message, str(pending.get("command", ""))):
        pending["shown_at"] = pending["displayed_at"] = time.time() if now is None else now
        pending.pop("unseen", None)
    elif "displayed_at" in pending:
        del pending["displayed_at"]
    else:
        return
    _write(pending_path, secret, pending)


def _visible(command: str) -> str:
    text = "".join(ch if ch.isprintable() else f"\\x{ord(ch):02x}" if ord(ch) < 256 else "?" for ch in command)
    return text if len(text) <= SHOWN_COMMAND_LIMIT else text[:SHOWN_COMMAND_LIMIT] + " ..."


# --------------------------------------------------------------------------- an approval that adds a request
#
# The owner's decision (2026-12-24): one message may approve the shown command and add a separate
# request, in clear cases only. The rule lists what is allowed: a plain yes, one listed verb, and a
# short object that ends on a listed noun ("plan the guard fix"). Everything else is refused, because
# a refusal costs one more reply and a wrong approval can cost a branch. Approval rounds never use it.

_REQUEST_CHARS = 500
# "OK, ..." and "Go ahead and ..." often only start the next task, so they are not enough here.
_LEAD_WORDS = frozenset({"approve", "approved", "yes"})
_LEAD_OTHER = frozenset({"ok", "okay", "go", "ahead", "please", "i", "it", "this", "that", "thanks", "thank", "you"})
_JOINING = frozenset({"and", "then", "also", "now", "please"})
_REQUEST_VERBS = frozenset(
    {"plan", "write", "draft", "document", "explain", "review", "implement", "prepare", "publish", "commit", "fix"}
)
_REQUEST_OBJECTS = frozenset(
    "plan plans fix fixes doc docs documentation test tests notes changelog summary report readme guide "
    "page feature article email proposal roadmap spec release".split()
)
_ARTICLES = frozenset({"the", "a", "an", "my", "our"})
_DESCRIBING_WORDS = 3
# Describing words that could point at the command or at the work it deletes, limit it or change it.
_UNCLEAR = frozenset(
    "it its them they their these those this that ones one same other others another rest remaining whole entire "
    "alternative original initial recovery recover rescue archive merge copy partial "
    "two three four five six seven eight nine ten both half few several single second third last previous old older "
    "now today tonight tomorrow soon again next late early smaller safer safe narrower better wrong right correct "
    "opposite reverse unmerged merged unsaved unpushed uncommitted unfinished local missing lost deleted removed "
    "keep keeping kept skip leave leaving drop remove removing delete deleting deletion removal cleanup clean "
    "exclude excluding save saved preserve retain restore undo revert rollback backup dry stop change replace "
    "rename use run "
    "branch branches tag tags stash stashes command commands git".split()
)
_OBJECT = re.compile(r"\"[^\"]*\"|'[^']*'|[^\s\"']+")


def _stem(word: str) -> str:
    """One form for `fix` and `fixes`, `summary` and `summaries`, `docs` and `documentation`."""
    return "doc" if word.startswith("doc") else re.sub(r"(?:ies|es|e|s|y)$", "", word)


def _names_branch(word: str, names: Iterable[str]) -> bool:
    """True when a word of the request could mean one of the branches."""
    stem = _stem(word)
    return any(stem in name or any(word.startswith(part) for part in re.findall(r"[a-z]{3,}", name)) for name in names)


def _request_after(text: str) -> str | None:
    """What follows the longest approving start of a reply, or None when it has none."""
    for end in reversed(list(re.finditer(r"[,;.!](?=\s)|\band\b", text, re.IGNORECASE))):
        lead = text[: end.start()].strip()
        words = re.findall(r"[a-z]+", lead.lower())
        plain = _LEAD_WORDS.intersection(words) and set(words) <= _LEAD_WORDS | _LEAD_OTHER
        if plain and approval_binding.classify_reply(lead) == "approve":
            return text[end.end() :]
    return None


def approves_with_request(prompt: str, names: Iterable[str]) -> bool:
    """True when a reply clearly approves deleting the branches `names` and adds one separate request."""
    text = prompt.replace("\u2019", "'").strip()
    if len(text) > _REQUEST_CHARS or not text.isascii() or not text.isprintable() or "?" in text:
        return False
    rest = _request_after(text)
    if rest is None:
        return False
    # One clause: a second one ("..., the settings stay") could speak about the command.
    rest = re.sub(r"^[\s,]+", "", rest).rstrip(" .!")
    while (first := re.match(r"([a-z]+)[\s,]+", rest, re.IGNORECASE)) and first[1].lower() in _JOINING:
        rest = rest[first.end() :]
    words = rest.lower().split()
    if len(words) < 2 or not all(re.fullmatch(r"[a-z]+(?:-[a-z]+)*", word) for word in words):
        return False
    verb, described, last = words[0], words[1:-1], words[-1]
    if described and described[0] in _ARTICLES:
        described = described[1:]
    # "plan the guard fix" says nothing about a branch in `fix/`, but "commit the fix" may mean it.
    names = [name.lower().removeprefix("fix/") if verb == "plan" else name.lower() for name in names]
    refused = _UNCLEAR | approval_binding._REPLY_HOLD | approval_binding._DECLINE_CORE
    return (
        verb in _REQUEST_VERBS
        and last in _REQUEST_OBJECTS
        and len(described) <= _DESCRIBING_WORDS
        and not any(_names_branch(part, names) for word in [*described, last] for part in word.split("-"))
        and not any({word, *word.split("-")} & refused for word in described)
    )


# Hours later the user may be answering something newer, so only these words, and nothing else, are a
# yes. "Ok, thanks" may just acknowledge a report, so at least one word must approve.
_LATE_YES = frozenset("approve approved yes yeah yep yup sure go do run oui confirmed".split())
_LATE_OTHER = frozenset("ok okay ahead please it i thanks thank you".split())


def _bare_yes(prompt: str) -> bool:
    words = set(re.findall(r"[^\W_]+", prompt.lower()))
    return bool(words & _LATE_YES) and words <= _LATE_YES | _LATE_OTHER


def _answer(pending: dict, prompt: str, now: float) -> str | None:
    """`approve`, `request` (approve and do something else), `decline`, or None."""
    # Judged by meaning (v4.15.30): any reply that means a plain yes or no counts.
    word = approval_binding.canonical_reply_word(prompt)
    if word is None:
        row = {"prompt": approval_binding.digest(prompt), "trimmed": approval_binding.exact_digest(prompt)}
        word = approval_binding.reply_of(row)
    if word in approval_binding.APPROVE_REPLIES:
        return "approve"
    if word in approval_binding.DECLINE_REPLIES:
        return "decline"
    # Only for a branch deletion: the command runs before the request, and `git reset --hard` could
    # discard the work that "commit the fix" asks for.
    branches = pending.get("branches")
    shown = isinstance(branches, dict) and math.isfinite(_elapsed(pending.get("displayed_at"), now))
    return "request" if shown and approves_with_request(prompt, branches.get("commits", {})) else None


def _also_replaced(pending: dict) -> str:
    """Name, once, the commands that a newer one replaced."""
    names = [_visible(text)[:200] for text in pending.pop("replaced", None) or [] if isinstance(text, str)]
    if not names:
        return ""
    more = f" and {len(names) - REPLACED_LIMIT} more" if len(names) > REPLACED_LIMIT else ""
    return (
        f" No longer waiting, because a newer blocked command replaced it: {'; '.join(names[:REPLACED_LIMIT])}{more}."
    )


def _withdraw(path: Path, secret: bytes, session: str, prompt: str, now: float) -> str | None:
    """Cancel an approval that was not used yet, unless this prompt approves again.

    The agent runs an approved command first, so a newer message usually finds no approval. When it
    does, no list of words can tell a second thought ("wrong branch!") from an unrelated message.
    """
    grant = _read(path, secret, session)
    if grant is None:
        return None
    answer = _answer({}, prompt, now)
    if answer == "approve" and now <= float(grant.get("expires", 0)):
        return None
    _take(path, grant)
    shown = _visible(str(grant.get("command", "")))
    if answer == "decline":
        return f"{_PREFIX} Declined. The approval is cancelled and this git command stays blocked: {shown}."
    return (
        f"{_PREFIX} Your approval was not used before this message, so it is cancelled. This git command stays "
        f"blocked: {shown}. If it is still wanted, the agent runs it again and shows it to you."
    )


def observe_prompt(runs: Path, secret: bytes, session: str, prompt: str, *, now: float | None = None) -> str | None:
    """Turn the user's reply into a grant, a decline or a reminder; return the systemMessage."""
    try:
        return _reply(runs, secret, session, prompt, time.time() if now is None else now)
    except OSError:
        return (
            f"{_PREFIX} Your reply could not be recorded, because a file could not be written. The git command "
            f"stays blocked. Please send your reply again."
        )


def _reply(runs: Path, secret: bytes, session: str, prompt: str, now: float) -> str | None:
    if prompt.lstrip().startswith(_HOST_NOTIFICATION):
        return None  # the host reports a background task through the same hook; the user said nothing
    pending_path = _path(runs, "pending", session)
    pending = _read(pending_path, secret, session)
    grant_path = _path(runs, "grant", session)
    if pending is None:
        return _withdraw(grant_path, secret, session, prompt, now)
    shown = _visible(str(pending.get("command", "")))
    answer = _answer(pending, prompt, now)
    if answer == "decline":
        grant = _read(grant_path, secret, session)
        if grant is not None:
            _take(grant_path, grant)
        _remove(pending_path)
        return f"{_PREFIX} Declined. This git command stays blocked: {shown}.{_also_replaced(pending)}"
    recent = _elapsed(pending.get("shown_at"), now) <= PENDING_SECONDS
    late = isinstance(pending.get("branches"), dict) and _elapsed(pending.get("displayed_at"), now) <= BRANCH_SECONDS
    pending.pop("displayed_at", None)  # only the first reply after the display can use it
    unseen = pending.pop("unseen", False)
    if (recent and unseen) or (answer == "approve" and late and not recent and not _bare_yes(prompt)):
        answer = None  # this yes may be meant for something else: show the command and ask for it alone
    also = _also_replaced(pending)
    if answer is not None and (recent or late):
        grant = {"session": session, "command_sha256": pending["command_sha256"], "expires": now + GRANT_SECONDS}
        grant.update({key: pending[key] for key in ("command", "branches") if key in pending})
        _forget_markers(grant_path.parent, now)
        grant = _write(grant_path, secret, grant)  # first, so a failed write leaves the command waiting
        try:
            _remove(pending_path)
        except OSError:
            _take(grant_path, grant)  # never leave both: the next yes would approve it a second time
            raise
        return (
            f"{_PREFIX} You approved this exact git command once (valid 15 minutes): {shown}. The agent runs it "
            f"now, before anything else this reply asks for; any other command stays blocked.{also}"
        )
    if answer is None and not (recent or late) and _request_after(prompt.strip()) is not None:
        answer = "late"  # it approves and says more: show the command again, like any late approval
    if answer is None and not (recent or late):
        _remove(pending_path)
        return f"{_PREFIX} The request to approve this git command has expired. It stays blocked: {shown}.{also}"
    pending["shown_at"] = now
    _write(pending_path, secret, pending)
    if answer is not None:
        return (
            f"{_PREFIX} Your approval came after the request had expired, so nothing was approved. The command: "
            f"{shown}. To allow it once, approve it again in your next message, within 15 minutes.{also}"
        )
    return (
        f"{_PREFIX} A blocked git command is waiting: {shown}. To allow it once, approve it in your next message "
        f'(for example "approve" or "yes, go ahead"); anything else keeps it blocked.{also}'
    )


# --------------------------------------------------------------------------- command line


def _decoded_cwd(encoded: str) -> str | None:
    """The host's working directory: base64 of the path, or of its JSON string (guard without jq)."""
    try:
        text = base64.b64decode(encoded, validate=True).decode("utf-8")
        value = json.loads(text) if text.startswith('"') else text
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None
    return value.strip() or None if isinstance(value, str) else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    one = sub.add_parser("guard", help="consume a grant or record the command as pending (stdin: base64 command)")
    one.add_argument("--session", required=True)
    one.add_argument("--cwd", default="", help="base64 of the working directory the host reported")
    args = parser.parse_args(argv)
    try:
        command = base64.b64decode(sys.stdin.buffer.read().strip(), validate=True).decode("utf-8")
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return 3
    if not args.session or not command.strip() or approval_binding.runner_launched():
        return 3
    if approval_binding.detect_host() != "claude":
        return 2
    runs = runs_dir()
    notes: list[str] = []
    try:
        secret = approval_binding.run_secret(runs, create=True)
        allowed = bool(secret) and guard(runs, secret, args.session, command, cwd=_decoded_cwd(args.cwd), notes=notes)
    except OSError:
        return 3
    for note in notes:
        print(_visible(note).encode("ascii", "backslashreplace").decode())  # any console code page
    return 0 if allowed else 1


if __name__ == "__main__":
    sys.exit(main())
