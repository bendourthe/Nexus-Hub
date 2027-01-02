#!/usr/bin/env python3
"""Approve-once for a git command the git guard blocked (v4.15.28, untimed since v4.17.4).

The git guard (catalog/hooks/git-guardrails.{sh,ps1}) blocks a dangerous git command and
prints it in its block message, which the host shows the user. This helper lets the user
allow that exact command once, with one approving reply, without turning the guard off:

1. `guard` (called by the guard on an eligible block): when this session holds a grant for
   this exact command in this folder and repository, it consumes it and exits 0 (allow
   once). Otherwise it adds the command to the session's waiting list and exits 1.
2. `observe_display` (end of a turn, completion_gate.py reconcile-stop): records what the
   closing message did: showed a waiting command, asked something else, or asked nothing.
   Evidence only: it grants nothing.
3. `observe_prompt` (user-prompt hook core, completion_gate.py capture): an approving reply
   writes a sealed one-time grant; a decline drops the waiting commands; any other reply
   names what is still waiting.
4. `end_turn` (same Stop path): an approval the agent did not use in the turn that received
   it ends there, and the user is told.
5. `forget` (session end and resume): a session's waiting commands and grants are removed.

Nothing here expires with time. Three rules replace the time limits:

- Newest request wins. One reply approves at most one request. An approval round shown
  after the block takes the reply; so does a closing message that asked something else.
  A plain reply that answers a blocked command is claimed, granted or not, so it can never
  also answer a round.
- Shown commands only. Every distinct command blocked since the user's last message is
  kept. One waiting command: a yes approves it. Several: none is approved until the reply
  names one ("approve 2") or all ("approve all"). When the closing text was not seen, only
  the first reply may be any approval; later ones need an explicit approval word.
- Place and turn binding. A grant is used only in the folder and repository it was blocked
  in, and only in the turn that received it.

A branch deletion is also checked against the commits stored at the block, so a branch that
changed since keeps the command blocked. One reply may approve a shown command and add a
separate request, in clear cases only (`approves_with_request`), and never for a command
that discards files. A background-task notification of the host is not a reply.

Only the user-prompt hook writes a grant, and it runs on a prompt the user typed. Entries
are sealed with the run secret and kept under `runs/git-grants/`, which agent tool calls
may not write. A process running as the same operating-system account outside a guarded
tool call can still forge them (known gap DF-19, the same boundary as approval rounds).

Approve-once runs only under Claude Code (`approval_binding.detect_host`), the host whose
transcript is verified to show the user a hook's block message. Elsewhere the guard blocks
exactly as before and no pending entry is written.

Exit codes for `guard`: 0 allowed once, 1 blocked with a pending entry (the guard tells the
user how to approve it, after the line this helper printed, if any), 2 blocked with
approve-once unavailable on this host, 3 unavailable. `forget` always exits 0.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Iterable, TypeVar

sys.path.insert(0, str(Path(__file__).resolve().parent))
import approval_binding  # installed beside this file

T = TypeVar("T")

COMMAND_LIMIT = 5  # distinct waiting commands kept per session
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


def _marker(path: Path, mac: object) -> Path:
    return path.with_name(f"used-{hashlib.sha256(str(mac).encode()).hexdigest()}")


def _spent(path: Path, grant: dict) -> bool:
    return _marker(path, grant.get("mac")).exists()


def _take(path: Path, grant: dict) -> bool:
    """Spend a grant. Only one of several simultaneous calls gets True.

    Deleting the grant cannot decide this: on Windows two calls can both delete one file with
    success. Creating the marker file works for exactly one of them. The file is read again
    afterwards, so a caller that held an old copy cannot spend a grant that is already gone.
    """
    try:
        os.close(os.open(_marker(path, grant["mac"]), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        return False
    try:
        if json.loads(_patient(lambda: path.read_text(encoding="utf-8"))).get("mac") != grant["mac"]:
            return False
    except (
        OSError,
        ValueError,
        AttributeError,
    ):  # gone or unreadable: nothing to spend
        return False
    with contextlib.suppress(OSError):  # the marker already spent it
        _remove(path)
    return True


def _forget_markers(folder: Path) -> None:
    """Delete the markers whose grant file no longer exists, whatever their age."""
    live = set()
    for grant in folder.glob("grant-*.json"):
        try:
            live.add(_marker(grant, json.loads(grant.read_text(encoding="utf-8"))["mac"]).name)
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, TypeError):
            return  # an unreadable grant: keep every marker
    for marker in folder.glob("used-*"):
        if marker.name not in live:
            with contextlib.suppress(OSError):  # housekeeping only
                marker.unlink()


def _read(path: Path, secret: bytes, session: str, field: str) -> dict | None:
    """The sealed entry for `session` with a list under `field`, else None (and removed)."""
    try:
        body = json.loads(_patient(lambda: path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None
    except (ValueError, RecursionError):
        body = None
    if isinstance(body, dict) and body.get("session") == session:
        if hmac.compare_digest(
            str(body.get("mac", "")).encode("utf-8", "replace"),
            _seal(secret, body).encode(),
        ):
            items = body.get(field)
            if isinstance(items, list) and items and all(isinstance(item, dict) for item in items):
                return body
    _remove(path)
    return None


# --------------------------------------------------------------------------- place: folder and repository


def _git(folder: str, *args: str) -> subprocess.CompletedProcess[str] | None:
    """Run one read-only git command in `folder`; None when git could not run."""
    hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        return subprocess.run(
            ["git", "-C", folder, *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_SECONDS,
            check=False,
            env={**os.environ, "LC_ALL": "C"},
            **hidden,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _repository(folder: str) -> str | bool | None:
    """The repository of `folder`; None outside a repository, False when git cannot tell."""
    done = _git(folder, "rev-parse", "--show-toplevel")
    if done is None:
        return False
    if done.returncode == 0:
        return os.path.realpath(done.stdout.strip())
    return None if re.search(r"not a git repository|work tree", done.stderr) else False


def _place(cwd: str | None) -> tuple[str, str | bool | None]:
    """(folder, repository) the command runs from. The hook runs in the session's folder."""
    folder = os.path.realpath(cwd or os.getcwd())
    return folder, _repository(folder)


def _same(first: object, second: object) -> bool:
    if isinstance(first, str) and isinstance(second, str):
        return os.path.normcase(first) == os.path.normcase(second)
    return first is None and second is None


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
    Then there is no branch check.
    """
    target = _named_deletion(command, cwd)
    if target is None:
        return None
    folder, names = target
    refs = {f"refs/heads/{name}": name for name in names}
    done = _git(folder, "for-each-ref", "--format=%(objectname) %(refname)", *refs)
    if done is None or done.returncode != 0:
        return None
    found = {}
    for line in done.stdout.splitlines():
        commit, _, ref = line.partition(" ")
        if ref in refs:  # a pattern also matches refs below it
            found[refs[ref]] = commit
    return {"folder": os.path.realpath(folder), "commits": found} if len(found) == len(names) else None


def _changed(command: str, stored: dict, cwd: str | None) -> str | None:
    """Why an approved deletion must stay blocked, or None."""
    current = branch_state(command, cwd)
    if current == stored:
        return None
    if current is not None and current["folder"] != stored.get("folder"):
        return "the command would now run in another repository"
    if current is None:
        return "the branches could not be checked again: one may be gone, or git did not answer"
    moved = [name for name, commit in current["commits"].items() if stored.get("commits", {}).get(name) != commit]
    return f"changed since the command was blocked: {', '.join(moved)}"


# --------------------------------------------------------------------------- block and use


def _visible(command: str) -> str:
    text = "".join(ch if ch.isprintable() else f"\\x{ord(ch):02x}" if ord(ch) < 256 else "?" for ch in command)
    return text if len(text) <= SHOWN_COMMAND_LIMIT else text[:SHOWN_COMMAND_LIMIT] + " ..."


def _command(item: dict) -> str:
    return _visible(str(item.get("command", "the earlier command")))


def _listing(items: list[dict]) -> str:
    return "; ".join(f"{number}) {_command(item)}" for number, item in enumerate(items, 1))


def _where(folder: object, repo: object) -> str:
    if isinstance(repo, str) and not _same(folder, repo):
        return f"{_visible(str(folder))} (repository {_visible(repo)})"
    return _visible(str(folder))


def _unusable(item: dict, command: str, cwd: str | None) -> str | None:
    """Why this approval does not let `command` run here, or None when it does."""
    folder, repo = _place(cwd)
    if repo is False:
        return "The approval was not used: the repository could not be identified."
    if not _same(folder, item.get("folder")) or not _same(repo, item.get("repo")):
        return (
            f"The approval was not used: it was given for {_where(item.get('folder'), item.get('repo'))}, and the "
            f"command would now run in {_where(folder, repo)} (another repository or folder)."
        )
    stored = item.get("branches")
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
    """Consume a matching grant (True) or add the command to the waiting list (False).

    `notes` receives the reason when an approval for this command could not be used. `now`
    only orders the block against approval rounds.
    """
    wanted = command_digest(command)
    grant_path = _path(runs, "grant", session)
    grant = _read(grant_path, secret, session, "items")
    other = False  # the user approved another command than this one
    if grant is not None and _take(grant_path, grant):  # one use, whatever it matched
        granted = grant["items"]
        match = next((item for item in granted if item.get("command_sha256") == wanted), None)
        if match is None:
            other = True
            reason = f"The approval for {_command(granted[0])} was not used: another blocked git command came first."
        else:
            reason = _unusable(match, command, cwd)
            if reason is None:
                rest = [item for item in granted if item is not match]
                if rest:
                    body = {
                        "session": session,
                        "grant_id": secrets.token_hex(16),
                        "items": rest,
                    }
                    with contextlib.suppress(OSError):  # the others are then asked for again
                        _write(grant_path, secret, body)
                return True
        if notes is not None:
            notes.append(reason)
    folder, repo = _place(cwd)
    item: dict[str, object] = {
        "command_sha256": wanted,
        "command": _plain(command),
        "folder": folder,
        "repo": repo,
    }
    branches = branch_state(command, cwd)
    if branches is not None:
        item["branches"] = branches
    pending_path = _path(runs, "pending", session)
    old = _read(pending_path, secret, session, "commands")
    waiting = [kept for kept in old["commands"] if kept.get("command_sha256") != wanted] if old else []
    replaced = list(old.get("replaced") or []) if old else []
    unseen = other or bool(old and old.get("unseen"))
    if old and old.get("replies"):  # the user answered since: the newer request takes the place
        unseen = unseen or bool(waiting)
        replaced += [str(kept.get("command", "")) for kept in waiting]
        waiting = []
    elif len(waiting) >= COMMAND_LIMIT:
        dropped = len(waiting) - COMMAND_LIMIT + 1
        replaced += [str(kept.get("command", "")) for kept in waiting[:dropped]]
        waiting = waiting[dropped:]
    entry: dict[str, object] = {
        "session": session,
        "grant_id": secrets.token_hex(16),
        "commands": [*waiting, item],
        "blocked_at": time.time() if now is None else now,
        "replies": 0,
    }
    replaced = [text for text in dict.fromkeys(replaced) if command_digest(text) != wanted]
    if replaced:
        entry["replaced"] = replaced
    if unseen:
        entry["unseen"] = True  # the user last saw another command, so the next yes may mean that one
    _write(pending_path, secret, entry)
    return False


# --------------------------------------------------------------------------- the closing message


def _fences(message: str) -> tuple[tuple[list[str], int] | None, bool, list[str]]:
    """(last closed fenced block as body and end line, whether one is left open, lines)."""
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
    return found, opened is not None, lines


def _last_block(message: str) -> tuple[str, str] | None:
    """The last closed fenced code block of a message and the text after it."""
    found, unclosed, lines = _fences(message)
    if unclosed or found is None:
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


_CODE = re.compile(r"```.*?```|~~~.*?~~~|`[^`\n]*`", re.DOTALL)


def _shows(message: str, command: str) -> bool:
    """True when the message ends on a code block with exactly this command and asks nothing else."""
    block = _last_block(message)
    if block is None or _plain(block[0]) != command or _asks(block[1]):
        return False
    prose = _CODE.sub(" ", message)
    return (
        "?" not in prose
        and "\uff1f" not in prose
        and not approval_binding._HIDING_MARKUP.search(message)
        and all(ch.isprintable() or ch == "\n" for ch in command)
    )


# What makes a closing message that does not show a waiting command a request of its own.
_REQUESTS = re.compile(
    r"\b(?:approve|approval|confirm|confirmation|permission|go[- ]ahead|answer|reply|respond|decide|decision|agree|"
    r"say yes|tell me|let me know|your (?:call|choice|pick|ok|okay|word)|do you|would you|if you|shall i|should i|"
    r"i can|i could|i would|i may|next step|ready to|which (?:one|option))\b",
    re.IGNORECASE,
)


def _asked_something(message: str) -> bool:
    """True when a closing message asks or offers something the user's next yes could answer."""
    unclosed = _fences(message)[1]
    block = _last_block(message)
    if unclosed or (block is not None and not block[1].strip()):  # it ends on some other command
        return True
    text = re.sub(r"\s{3,}", "\n\n", message)  # long blank runs make the shared pattern slow
    return approval_binding.asks_question(text) or _REQUESTS.search(text) is not None


def observe_display(runs: Path, secret: bytes, session: str, message: object) -> None:
    """Record what the turn's closing message did. It grants nothing.

    `closing` is the digest of the waiting command it showed, "asked" (it asked something
    else, which stays true until the user answers or a message shows a command), "quiet"
    (it asked nothing) or None (the host gave no closing text).
    """
    pending_path = _path(runs, "pending", session)
    pending = _read(pending_path, secret, session, "commands")
    if pending is None:
        return
    items = pending["commands"]
    asked = pending.get("closing") == "asked"
    shown = None
    if isinstance(message, str) and message.strip():
        shown = next(
            (item.get("command_sha256") for item in items if _shows(message, str(item.get("command", "")))),
            None,
        )
        state = shown or ("asked" if asked or _asked_something(message) else "quiet")
    else:
        state = "asked" if asked else None
    pending["closing"] = state
    if shown is not None and shown == items[-1].get("command_sha256"):
        pending.pop("unseen", None)
    _write(pending_path, secret, pending)


def end_turn(runs: Path, secret: bytes, session: str) -> str | None:
    """End an approval that was not used in the turn that received it; return the notice."""
    grant_path = _path(runs, "grant", session)
    grant = _read(grant_path, secret, session, "items")
    if grant is None or _spent(grant_path, grant) or not _take(grant_path, grant):
        return None
    names = "; ".join(_command(item) for item in grant["items"])
    return (
        f"{_PREFIX} Your approval was not used in the turn that received it, so it has ended. Still blocked: "
        f"{names}. If it is still wanted, the agent runs it again and shows it to you."
    )


def forget(runs: Path, session: str) -> None:
    """Remove a session's waiting commands and grants (session end and resume). Never raises."""
    for kind in ("pending", "grant"):
        with contextlib.suppress(OSError):  # a held file stays; the session hooks never fail
            _remove(_path(runs, kind, session))


# --------------------------------------------------------------------------- an approval that adds a request
#
# One message may approve the shown command and add a separate request, in clear cases only
# (owner's decisions of 2026-12-24 and 2026-12-31): the request holds no word that holds back,
# declines or limits, names nothing the command names, and the command discards no files.
# A refusal costs one more reply and a wrong approval can cost work. Approval rounds never use it.

_REQUEST_CHARS = 500
# "OK, ..." and "Go ahead and ..." often only start the next task, so they are not enough here.
_LEAD_WORDS = frozenset({"approve", "approved", "yes"})
_LEAD_OTHER = frozenset(
    {
        "ok",
        "okay",
        "go",
        "ahead",
        "please",
        "i",
        "it",
        "this",
        "that",
        "thanks",
        "thank",
        "you",
    }
)
_JOINING = frozenset({"and", "then", "also", "now", "please"})
# Words of a request that are never a name of something the command works on.
_SKIPPED = frozenset(
    {
        "the",
        "a",
        "an",
        "my",
        "our",
        "for",
        "to",
        "of",
        "on",
        "in",
        "about",
        "with",
        "me",
        "and",
    }
)
# Words that could point at the command or at the work it deletes, limit it or change it.
_UNCLEAR = frozenset(
    "it its them they their these those this that ones one same other others another rest remaining whole entire "
    "alternative original initial recovery recover rescue archive merge copy partial "
    "two three four five six seven eight nine ten both half few several single second third last previous old older "
    "now today tonight tomorrow soon again next late early smaller safer safe narrower better wrong right correct "
    "opposite reverse unmerged merged unsaved unpushed uncommitted unfinished local missing lost deleted removed "
    "keep keeping kept skip leave leaving drop remove removing delete deleting deletion removal cleanup clean "
    "exclude excluding save saved preserve retain restore undo revert rollback backup dry stop change replace "
    "rename use run differently but first before after only except without unless if not instead "
    "branch branches tag tags stash stashes command commands git".split()
)


def _stem(word: str) -> str:
    """One form for `fix` and `fixes`, `summary` and `summaries`, `docs` and `documentation`."""
    return "doc" if word.startswith("doc") else re.sub(r"(?:ies|es|e|s|y)$", "", word)


def _names_branch(word: str, names: Iterable[str]) -> bool:
    """True when a word of the request could mean one of the branches (or other named things)."""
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


def _approval_then_more(text: str) -> bool:
    """True when a reply opens with an approval in any words and then says more.

    It only explains a refusal ("the reply adds a request"); it never approves anything.
    """
    for end in re.finditer(r"[,;.!](?=\s)|\b(?:and|but)\b", text, re.IGNORECASE):
        lead = text[: end.start()].strip()
        if lead and text[end.end() :].strip(" .!") and approval_binding.classify_reply(lead) == "approve":
            return True
    return False


def approves_with_request(prompt: str, names: Iterable[str]) -> bool:
    """True when a reply clearly approves a command that names `names` and adds one separate request."""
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
    if not words or not all(re.fullmatch(r"[a-z]+(?:-[a-z]+)*", word) for word in words):
        return False
    # "plan the guard fix" says nothing about a branch in `fix/`, but "commit the fix" may mean it.
    names = [name.lower().removeprefix("fix/") if words[0] == "plan" else name.lower() for name in names]
    refused = _UNCLEAR | approval_binding._REPLY_HOLD | approval_binding._DECLINE_CORE
    if any({word, *word.split("-")} & refused for word in words):
        return False
    return not any(
        part not in _SKIPPED and _names_branch(part, names) for word in words[1:] for part in word.split("-")
    )


# Commands that discard the working tree or the index: never combined with a request.
_DISCARDS = re.compile(
    r"\bgit(?:\.exe)?\b[^\n;&|]*?\s(?:reset|clean|checkout|restore|switch|rm|stash\s+(?:drop|clear|pop)|"
    r"worktree\s+remove)\b"
)


def _named(item: dict) -> list[str]:
    """The paths, branches and refs a waiting command names."""
    branches = item.get("branches")
    if isinstance(branches, dict):
        return list(branches.get("commits", {}))  # the repository folder is not one of them
    words = re.findall(r"[^\s\"';&|()]+", str(item.get("command", "")))
    return [word for word in words[2:] if not word.startswith("-") and word not in ("git", "cd")]


# --------------------------------------------------------------------------- the reply

_EXPLICIT = re.compile(
    r"\b(?:approve|approved|yes|yep|go ahead|do it|run it|confirmed|oui)\b",
    re.IGNORECASE,
)
# "approve 2", "approve 1 and 3", "approve all": names which of several waiting commands.
_SELECTION = re.compile(
    r"(?:approve|approved|yes|ok|okay|run|go ahead with)(?: to)?[, ]+(?:(?:number|command)\s+|#)?"
    r"(all|both|everything|[0-9]{1,2}(?:\s*(?:,|&|and)\s*[0-9]{1,2})*)(?: of them)?\s*[.!]*",
    re.IGNORECASE,
)


def _selection(prompt: str, count: int) -> list[int] | None:
    """The positions a reply names; [] when it names one that does not exist; else None."""
    match = _SELECTION.fullmatch(prompt.strip())
    if match is None:
        return None
    value = match[1].lower()
    if value in ("all", "everything") or (value == "both" and count == 2):
        return list(range(count))
    numbers = sorted({int(number) - 1 for number in re.findall(r"[0-9]+", value)})
    return numbers if numbers and all(0 <= number < count for number in numbers) else []


def _answer(prompt: str) -> str | None:
    """`approve`, `decline` or None for one whole reply, judged by meaning (v4.15.30)."""
    word = approval_binding.canonical_reply_word(prompt)
    if word is None:
        row = {
            "prompt": approval_binding.digest(prompt),
            "trimmed": approval_binding.exact_digest(prompt),
        }
        word = approval_binding.reply_of(row)
    if word in approval_binding.APPROVE_REPLIES:
        return "approve"
    return "decline" if word in approval_binding.DECLINE_REPLIES else None


def _round_newer(runs: Path, secret: bytes, session: str, blocked_at: object) -> bool:
    """True when an unanswered approval round was rendered or shown after the block.

    An unreadable round record counts as newer: the command then stays blocked.
    """
    try:
        marker = approval_binding._question_marker(runs, secret, session)
        key = marker.get("key")
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key):
            return False
        if not approval_binding.pending_path(runs, key).is_file():
            return False  # the round was answered or removed
        shown = marker.get("shown")
        times = [
            marker.get("last_activation_at"),
            shown.get("at") if isinstance(shown, dict) else None,
        ]
        return any(isinstance(at, (int, float)) and at > float(blocked_at) for at in times)
    except (approval_binding.Refusal, OSError, ValueError, TypeError, AttributeError):
        return True


_WHY = {
    "round": "An approval round was shown after this command was blocked, so your reply goes to the round.",
    "asked": "The last message asked you something else, so this reply counts for that. The agent shows the "
    "command again in a code block at the end of its message.",
    "unseen": "Another command was waiting before this one, so nothing was approved yet.",
    "quiet": "The last message did not show this command, so this reply does not approve it. The agent shows "
    "the command again in a code block at the end of its message.",
    "explicit": "This reply does not say approve or yes, so nothing was approved.",
    "request": "Nothing was approved, because the reply adds a request to the approval.",
    "repo": "The repository could not be identified, so nothing was approved. Send your approval once more.",
    "used": "This reply was already used for another approval, so nothing was approved.",
}


def _also_replaced(pending: dict) -> str:
    """Name, once, the commands that a newer one replaced."""
    names = [_visible(text)[:200] for text in pending.pop("replaced", None) or [] if isinstance(text, str)]
    if not names:
        return ""
    more = f" and {len(names) - REPLACED_LIMIT} more" if len(names) > REPLACED_LIMIT else ""
    return (
        f" No longer waiting, because a newer blocked command replaced it: {'; '.join(names[:REPLACED_LIMIT])}{more}."
    )


def _still_waiting(items: list[dict], why: str | None) -> str:
    lead = f"{_WHY[why]} " if why in _WHY else ""
    if len(items) > 1:
        return (
            f"{_PREFIX} {lead}{len(items)} blocked git commands are waiting: {_listing(items)}. To allow one, reply "
            f'"approve 1" (or its number); "approve all" allows every one; "no" cancels them.'
        )
    return (
        f"{_PREFIX} {lead}A blocked git command is waiting: {_command(items[0])}. To allow it once, reply with an "
        f'approval (for example "approve" or "yes, go ahead"); anything else keeps it blocked.'
    )


def _cancel(path: Path, grant: dict, answer: str | None) -> str:
    """Cancel an approval that was not used yet.

    The agent runs an approved command first, so a newer message usually finds no approval. When it
    does, no list of words can tell a second thought ("wrong branch!") from an unrelated message.
    """
    _take(path, grant)
    shown = "; ".join(_command(item) for item in grant["items"])
    if answer == "decline":
        return f"{_PREFIX} Declined. The approval is cancelled and this git command stays blocked: {shown}."
    return (
        f"{_PREFIX} Your approval was not used before this message, so it is cancelled. This git command stays "
        f"blocked: {shown}. If it is still wanted, the agent runs it again and shows it to you."
    )


def _decide(
    runs: Path,
    secret: bytes,
    session: str,
    pending: dict,
    prompt: str,
    answer: str | None,
) -> tuple[list[int], str | None]:
    """(positions of the waiting commands this reply approves, or why it approves none)."""
    items = pending["commands"]
    selected = _selection(prompt, len(items))
    combined = False
    if selected is not None:
        if not selected:
            return [], None
    elif answer == "approve":
        if len(items) > 1:
            return [], None
    else:
        if len(items) > 1 or not approves_with_request(prompt, _named(items[0])):
            more = _request_after(prompt.strip()) is not None or _approval_then_more(prompt.strip())
            return [], ("request" if len(items) == 1 and more else None)
        combined = True
    chosen = [0] if selected is None else selected
    closing = pending.get("closing")
    if _round_newer(runs, secret, session, pending.get("blocked_at")):
        return [], "round"
    if closing == "asked" and not (selected is not None and pending.get("listed")):
        return [], "asked"
    if selected is None:
        shown = closing == items[0].get("command_sha256")
        # A plain yes counts only when the last closing message showed this command; after one that
        # showed something else, the yes may answer that (adversarial pass, v4.17.4).
        if closing is not None and not shown:
            return [], "quiet"
        if combined and (not shown or _DISCARDS.search(str(items[0].get("command", "")))):
            return [], "request"
        if pending.get("unseen") and not shown:
            return [], "unseen"
        if closing is None and pending.get("replies") and not _EXPLICIT.search(prompt):
            return [], "explicit"
    for position in chosen:
        item = items[position]
        if item.get("repo") is False:  # git could not answer at the block: ask it again
            item["repo"] = _repository(str(item.get("folder")))
            if item["repo"] is False:
                return [], "repo"
    return chosen, None


def _claim_if_newest(
    runs: Path, secret: bytes, session: str, pending: dict, claim: Callable[[], bool] | None
) -> None:
    """Use up a plain reply that answers the blocked command, even when it grants nothing.

    An approval round has no time limit, so an older one could otherwise take the same reply.
    A round shown after the block is the newer request, and the reply is left for it.
    """
    if claim is None or _round_newer(runs, secret, session, pending.get("blocked_at")):
        return
    with contextlib.suppress(OSError):  # the reply then stays unclaimed; the command stays blocked
        claim()


def observe_prompt(
    runs: Path,
    secret: bytes,
    session: str,
    prompt: str,
    *,
    claim: Callable[[], bool] | None = None,
) -> str | None:
    """Turn the user's reply into a grant, a decline or a reminder; return the systemMessage.

    `claim` marks the reply as used before a grant is written; False means it already was.
    """
    try:
        return _reply(runs, secret, session, prompt, claim)
    except OSError:
        return (
            f"{_PREFIX} Your reply could not be recorded, because a file could not be written. The git command "
            f"stays blocked. Please send your reply again."
        )


def _reply(
    runs: Path,
    secret: bytes,
    session: str,
    prompt: str,
    claim: Callable[[], bool] | None,
) -> str | None:
    if prompt.lstrip().startswith(_HOST_NOTIFICATION):
        return None  # the host reports a background task through the same hook; the user said nothing
    pending_path = _path(runs, "pending", session)
    pending = _read(pending_path, secret, session, "commands")
    grant_path = _path(runs, "grant", session)
    grant = _read(grant_path, secret, session, "items")
    if grant is not None and _spent(grant_path, grant):
        grant = None
    answer = _answer(prompt)
    note = None
    # A second yes keeps an unused approval, so a reply sent twice never costs a new request.
    if grant is not None and answer != "approve" and not (pending and _selection(prompt, len(pending["commands"]))):
        note, grant = _cancel(grant_path, grant, answer), None
    if pending is None:
        return note
    items = pending["commands"]
    if answer == "decline":
        _claim_if_newest(runs, secret, session, pending, claim)
        _remove(pending_path)
        word = "This git command stays" if len(items) == 1 else "These git commands stay"
        declined = f"{_PREFIX} Declined. {word} blocked: {'; '.join(map(_command, items))}."
        return "\n".join(filter(None, (note, declined + _also_replaced(pending))))
    chosen, why = _decide(runs, secret, session, pending, prompt, answer)
    if chosen and claim is not None and not claim():
        chosen, why = [], "used"
    elif not chosen and answer == "approve":
        _claim_if_newest(runs, secret, session, pending, claim)
    also = _also_replaced(pending)
    pending["replies"] = int(pending.get("replies", 0)) + 1
    pending.pop("closing", None)  # the closing message that counts is the one after this reply
    pending.pop("unseen", None)  # every answer below names the waiting commands
    if not chosen:
        if len(items) > 1:
            pending["listed"] = True
        _write(pending_path, secret, pending)
        return "\n".join(filter(None, (note, _still_waiting(items, why) + also)))
    approved = [items[position] for position in chosen]
    rest = [item for position, item in enumerate(items) if position not in chosen]
    if grant is not None:  # never carried into a grant for other commands (adversarial pass, v4.17.4)
        note, grant = _cancel(grant_path, grant, None), None
    _forget_markers(grant_path.parent)
    body = {
        "session": session,
        "grant_id": secrets.token_hex(16),
        "items": approved,
    }
    written = _write(grant_path, secret, body)  # first, so a failed write leaves the command waiting
    try:
        if rest:
            pending["commands"] = rest
            _write(pending_path, secret, pending)
        else:
            _remove(pending_path)
    except OSError:
        _take(grant_path, written)  # never leave both: the next yes would approve it a second time
        raise
    if len(approved) == 1:
        what = f"this exact git command once: {_command(approved[0])}. The agent runs it"
    else:
        what = f"these exact git commands once each: {_listing(approved)}. The agent runs them"
    left = f" Still waiting: {'; '.join(map(_command, rest))}." if rest else ""
    approval = (
        f"{_PREFIX} You approved {what} now, in this turn, before anything else this reply asks for; any other "
        f"command stays blocked.{left}{also}"
    )
    return "\n".join(filter(None, (note, approval)))


# --------------------------------------------------------------------------- command line


def _decoded_cwd(encoded: str) -> str | None:
    """The host's working directory: base64 of the path, or of its JSON string (guard without jq)."""
    try:
        text = base64.b64decode(encoded, validate=True).decode("utf-8")
        value = json.loads(text) if text.startswith('"') else text
    except (binascii.Error, ValueError, UnicodeDecodeError):
        return None
    return value.strip() or None if isinstance(value, str) else None


def _forget_from_payload(raw: bytes) -> str:
    """The session a hook payload ends or resumes, or "" for every other payload."""
    try:
        payload = json.loads(raw.decode("utf-8-sig", "replace"))
        event, session = payload.get("hook_event_name"), payload.get("session_id")
        ends = event == "SessionEnd" or (event == "SessionStart" and payload.get("source") == "resume")
    except (ValueError, AttributeError, RecursionError):
        return ""
    return session if ends and isinstance(session, str) else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    one = sub.add_parser(
        "guard",
        help="consume a grant or record the command as pending (stdin: base64 command)",
    )
    one.add_argument("--session", required=True)
    one.add_argument("--cwd", default="", help="base64 of the working directory the host reported")
    end = sub.add_parser("forget", help="remove a session's waiting commands and grants")
    which = end.add_mutually_exclusive_group(required=True)
    which.add_argument("--session")
    which.add_argument(
        "--hook",
        action="store_true",
        help="read a SessionEnd or resume payload on stdin",
    )
    args = parser.parse_args(argv)
    if args.mode == "forget":
        session = _forget_from_payload(sys.stdin.buffer.read()) if args.hook else args.session
        if session:
            forget(runs_dir(), session)
        return 0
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
