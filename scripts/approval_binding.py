#!/usr/bin/env python3
"""Bind a recorded approval to the exact line the checker generated for its page.

Installed at ~/.nexus-hub/scripts/approval_binding.py beside
check_plan_completion.py, which imports it and stays a thin dispatcher. The rule
this module executes is owned by the completion contract
(catalog/skills/workflow/implement-phase/references/completion-contract.md,
"Approval origin"); read it before changing this file.

    render   build the canonical page, draw a fresh round nonce, derive the
             single-use code from HMAC-SHA256(runs secret, page + nonce), and
             write an owner-only pending file holding the page, code, nonce,
             render time, session, the exact paste line(s) the page shows, and the
             digests of every whole message that approves (alternatives: any one
             of them), sealed by an HMAC over the whole round so no field can be
             edited
    consume  refuse unless the seal verifies, the live page still yields the same
             code, the round has not been used or replaced, the session already
             had a captured prompt before the round was rendered, and it captured
             one approving message as a whole prompt exactly once; then delete the
             pending file and leave a used marker so a replay reads `code-used`

Only this module generates codes. Paste lines come from approval_page.py (the one
place their templates live), built from validated fields only (a version token, a
blocker index, a base32 code), never from plan text. Which line(s) a create round
shows, and which of them approve, follows the platform's goal capture there.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import time
from collections.abc import Callable
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path

import approval_page  # installed as a sibling in ~/.nexus-hub/scripts/

SUPERSEDED_KEEP = 20
RECOVERABLE_MINOR_ACTIONS = frozenset({'add-class', 'permit-member-execution-paths', 'resume', 'supplement-v415-authority'})
RUNNER_ENV = "NEXUS_RUNNER_LAUNCH"
# BEGIN GENERATED: approval-modes (scripts/build_approval_modes.py; edit docs/policy/approval-modes.json)
APPROVAL_MODE_TABLE: dict = {'schema_version': 1,
 'fallback': 'manual',
 'combine': 'strictest',
 'actions': {'create': {'manual': 'ask',
                        'auto': 'ask',
                        'full-auto': 'proceed',
                        'condition': 'baseline-limits-only',
                        'otherwise': {'full-auto': 'stop'}},
             'answer': {'manual': 'ask', 'auto': 'proceed', 'full-auto': 'proceed'},
             'pause': {'manual': 'ask', 'auto': 'proceed', 'full-auto': 'proceed'},
             'resume': {'manual': 'ask',
                        'auto': 'proceed',
                        'full-auto': 'proceed',
                        'condition': 'no-user-pause',
                        'otherwise': {'auto': 'ask', 'full-auto': 'stop'}},
             'retire': {'manual': 'ask', 'auto': 'ask', 'full-auto': 'stop'},
             'add-class': {'manual': 'ask', 'auto': 'proceed', 'full-auto': 'proceed'},
             'supplement-scope': {'manual': 'ask',
                                  'auto': 'proceed',
                                  'full-auto': 'proceed',
                                  'condition': 'paths-within-approved-write-paths',
                                  'otherwise': {'auto': 'ask', 'full-auto': 'stop'}},
             'permit-manifest': {'manual': 'ask', 'auto': 'proceed', 'full-auto': 'proceed'},
             'permit-outputs': {'manual': 'ask',
                                'auto': 'proceed',
                                'full-auto': 'proceed',
                                'condition': 'paths-within-approved-write-paths',
                                'otherwise': {'auto': 'ask', 'full-auto': 'stop'}},
             'correct-ci-read': {'manual': 'ask', 'auto': 'proceed', 'full-auto': 'proceed'},
             'amend-minor': {'manual': 'ask',
                             'auto': 'ask',
                             'full-auto': 'proceed',
                             'condition': 'named-in-approved-plan',
                             'otherwise': {'full-auto': 'stop'}},
             'permit-member-execution-paths': {'manual': 'ask',
                                               'auto': 'ask',
                                               'full-auto': 'proceed',
                                               'condition': 'named-in-approved-plan',
                                               'otherwise': {'full-auto': 'stop'}},
             'permit-member-paths': {'manual': 'ask',
                                     'auto': 'proceed',
                                     'full-auto': 'proceed',
                                     'condition': 'paths-within-approved-write-paths',
                                     'otherwise': {'auto': 'ask', 'full-auto': 'stop'}},
             'correct-read': {'manual': 'ask', 'auto': 'proceed', 'full-auto': 'proceed'},
             'withdraw-implementation': {'manual': 'ask',
                                         'auto': 'proceed',
                                         'full-auto': 'proceed'},
             'defer-t027-unmeasured': {'manual': 'ask', 'auto': 'ask', 'full-auto': 'stop'},
             'reconcile-member-checkpoint': {'manual': 'ask',
                                             'auto': 'proceed',
                                             'full-auto': 'proceed',
                                             'condition': 'paths-within-approved-write-paths',
                                             'otherwise': {'auto': 'ask', 'full-auto': 'stop'}},
             'supplement-v415-authority': {'manual': 'ask', 'auto': 'ask', 'full-auto': 'stop'},
             'amend-plan': {'manual': 'ask', 'auto': 'ask', 'full-auto': 'stop'},
             'resolve-legacy-blocker': {'manual': 'ask', 'auto': 'ask', 'full-auto': 'stop'},
             'add-plan-class': {'manual': 'ask', 'auto': 'proceed', 'full-auto': 'proceed'},
             'name-gaps': {'manual': 'ask', 'auto': 'ask', 'full-auto': 'stop'},
             'rebind': {'manual': 'ask', 'auto': 'ask', 'full-auto': 'stop'}},
 'categories': {'approval-not-covered': {'manual': 'ask',
                                         'auto': 'proceed',
                                         'full-auto': 'proceed',
                                         'condition': 'resolvable-with-evidence',
                                         'otherwise': {'auto': 'ask', 'full-auto': 'stop'}},
                'unreproducible-red-check': {'manual': 'ask',
                                             'auto': 'proceed',
                                             'full-auto': 'proceed',
                                             'condition': 'resolvable-with-evidence',
                                             'otherwise': {'auto': 'ask', 'full-auto': 'stop'}},
                'user-edit-guard': {'manual': 'ask', 'auto': 'stop', 'full-auto': 'stop'},
                'destructive-outside-approval': {'manual': 'ask',
                                                 'auto': 'stop',
                                                 'full-auto': 'stop'},
                'ci-security-change': {'manual': 'ask',
                                       'auto': 'ask',
                                       'full-auto': 'proceed',
                                       'condition': 'named-in-approved-plan',
                                       'otherwise': {'full-auto': 'stop'}},
                'no-progress': {'manual': 'ask',
                                'auto': 'proceed',
                                'full-auto': 'proceed',
                                'condition': 'resolvable-with-evidence',
                                'otherwise': {'auto': 'ask', 'full-auto': 'stop'}},
                'record-tampered': {'manual': 'ask', 'auto': 'stop', 'full-auto': 'stop'},
                'platform-unavailable': {'manual': 'ask',
                                         'auto': 'proceed',
                                         'full-auto': 'proceed',
                                         'condition': 'resolvable-with-evidence',
                                         'otherwise': {'auto': 'ask', 'full-auto': 'stop'}}},
 'limits': ['repush-bound', 'deletion-rule', 'repository-identity', 'spend-caps'],
 'guarded_hosts': ['claude']}
# END GENERATED: approval-modes
ACTIONS = ("create", "answer", "pause", "resume", "retire", "add-class", "supplement-scope", "permit-manifest", "permit-outputs", "correct-ci-read", "amend-minor")
SCOPE_RE = re.compile(r"^v\d+\.\d+(?:\.\d+)?\Z", re.ASCII)
CODE_RE = re.compile(r"^[A-Z2-7]{8}\Z", re.ASCII)
DIGEST_RE = re.compile(r"^[0-9a-f]{64}\Z", re.ASCII)

# Refusal reasons, each a fixed id so the checker can print it safely.
REASONS = (
    "runner-launched",
    "not-rendered",
    "pending-unreadable",
    "code-used",
    "code-superseded",
    "session-mismatch",
    "session-too-new",
    "page-changed",
    "approval-not-captured",
    "observer-session-required",
    "recovery-unreadable",
    "recovery-capacity",
    "recovery-not-supported",
    "recovery-condition-changed",
    "recovery-context-changed",
    "recovery-claim-owner-unavailable",
    "approval-round-busy",
    "short-reply-undisplayed",
    "short-reply-summary-incomplete",
    "declined",
)


class Refusal(Exception):
    """An approval that must not be recorded; `reason` is one of REASONS."""

    def __init__(self, reason: str) -> None:
        if reason not in REASONS:
            raise ValueError(f"unknown refusal reason: {reason}")
        super().__init__(reason)
        self.reason = reason


# --------------------------------------------------------------------------- primitives


def restrict(path: Path, directory: bool) -> None:
    """Owner-only permissions for records, pending files, and their directory.

    On Windows chmod is best-effort: ACLs are inherited from the user profile, so a
    failed chmod is not a leak.
    """
    try:
        os.chmod(path, 0o700 if directory else 0o600)
    except PermissionError:
        # Deliberately ignored: a path this user does not own (a shared parent such as
        # the runs directory's parent) or a Windows ACL that refuses the POSIX bits. The
        # file keeps its inherited, owner-scoped permissions, so nothing is exposed;
        # any other OSError (a missing path, a read-only volume) still propagates.
        return


def run_secret(runs: Path, create: bool) -> bytes | None:
    """The run secret that keys every seal under `runs/` (records, rounds, the approval mode).

    One reader for every caller. With `create` the secret and its owner-only directory are made
    when absent; without it a missing secret is `None`, so a caller can fail closed.
    """
    path = runs / ".secret"
    if path.is_file():
        return path.read_bytes()
    if not create:
        return None
    runs.mkdir(parents=True, exist_ok=True)
    restrict(runs, directory=True)
    path.write_bytes(secrets.token_bytes(32))
    restrict(path, directory=False)
    return path.read_bytes()


def canonical(obj: object) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def normalize(text: str) -> str:
    return " ".join(text.split())


def digest(text: str) -> str:
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def _clock() -> float:
    return time.time()


def runner_launched(env: dict[str, str] | None = None) -> bool:
    return (os.environ if env is None else env).get(RUNNER_ENV) == "1"


def compute_code(secret: bytes, page: dict, nonce: str) -> str:
    """First 8 base32 characters of HMAC-SHA256(secret, canonical page and nonce)."""
    mac = hmac.new(secret, canonical({"nonce": nonce, "page": page}), hashlib.sha256)
    return base64.b32encode(mac.digest()).decode("ascii")[:8]


def paste_lines(
    action: str,
    scope: str,
    code: str,
    blocker: int | None = None,
    platform: str | None = None,
) -> list[str]:
    """The exact line(s) the page shows, in paste order (templates: approval_page).

    Every field is validated first, so no plan, gap, git, or gh text can reach
    the line; a validation failure raises ValueError. Consumers compare against
    the digests stored at render, never this template.
    """
    return list(approval_page.paste_set(action, scope, code, blocker, platform).lines)


# --------------------------------------------------------------------------- pages


def create_page(
    *,
    rel: str,
    version: str,
    plan_sha256: str,
    repo: str,
    head: str,
    spec: dict,
) -> dict:
    """The canonical data an upfront approval page shows for a one-plan run."""
    cleanup = spec.get("cleanup") or {"branches": [], "worktrees": []}
    # `cleanup-merged` is offered to a one-plan run too (completion contract, "Cleanup receipt").
    merged = any(c.get("class") == "cleanup-merged" for c in spec.get("classes", []))
    return {
        "action": "create",
        "autonomy": validate_policy(spec["autonomy"]) if spec.get("autonomy") else None,
        "scope": {"kind": "plan", "version": version, "plan": rel},
        "members": [{"plan": rel, "version": version, "plan_sha256": plan_sha256}],
        "repo": repo,
        "head": head,
        "branches": {
            "source": spec.get("source_branch"),
            "target": spec.get("target_branch") or "develop",
        },
        "releases": [
            {
                "version": spec.get("release_version") or version,
                "tag": spec.get("tag") or version,
            }
        ],
        "cleanup": {"rule": "merged-and-idle" if merged else "run-owned", "estimate": cleanup},
        "migratable_gaps": [],
        "spend_caps": spec.get("spend_caps") or {},
        "classes": [
            {"class": c.get("class"), "bound": c.get("bound")}
            for c in spec.get("classes", [])
        ],
    }


def action_page(
    action: str,
    *,
    rel: str,
    version: str,
    record_nonce: str,
    blocker: int | None = None,
    category: str | None = None,
    fingerprint: str | None = None,
) -> dict:
    """The canonical data a mid-run answer, pause, or resume page shows."""
    page: dict = {
        "action": action,
        "scope": {"kind": "plan", "version": version, "plan": rel},
        "record_nonce": record_nonce,
    }
    if action == "answer":
        page["blocker"] = {"index": blocker, "category": category, "fingerprint": fingerprint}
    return page


# --------------------------------------------------------------------------- state


def pending_path(runs: Path, key: str) -> Path:
    return runs / "pending" / f"{key}.json"


def used_path(runs: Path, key: str) -> Path:
    return runs / "pending" / f"{key}.used.json"


def private_serialized_size(data: dict) -> int:
    """Match existing UTF-8 private-file serialization, including native newlines."""
    return len((json.dumps(data, indent=2, sort_keys=True) + '\n').replace('\n', os.linesep).encode('utf-8'))


def _write_private(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    restrict(path.parent.parent, directory=True)
    restrict(path.parent, directory=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    restrict(tmp, directory=False)
    os.replace(tmp, path)
    restrict(path, directory=False)


def _seal(secret: bytes, pending: dict) -> str:
    """HMAC over every field of a round except the seal itself.

    The code alone authenticates only the page: without this, editing the pending
    file's digests, expiry, or session (which needs no secret) retargets a round.
    """
    body = {k: v for k, v in pending.items() if k != "mac"}
    return hmac.new(secret, canonical(body), hashlib.sha256).hexdigest()


def _read_pending(path: Path, secret: bytes) -> dict:
    try:
        pending = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise Refusal("pending-unreadable") from exc
    if (
        not isinstance(pending, dict)
        or not isinstance(pending.get("page"), dict)
        or not isinstance(pending.get("nonce"), str)
        or not CODE_RE.match(str(pending.get("code", "")))
        or not isinstance(pending.get("rendered_at"), (int, float))
        or not isinstance(pending.get("paste_digests"), list)
        or not pending["paste_digests"]
        or not all(DIGEST_RE.match(str(d)) for d in pending["paste_digests"])
        or not hmac.compare_digest(str(pending.get("mac", "")), _seal(secret, pending))
    ):
        raise Refusal("pending-unreadable")
    return pending


def _last_used_action(runs: Path, key: str) -> str | None:
    """The action of the round consumed last for `key`, when no newer round is open."""
    try:
        used = json.loads(used_path(runs, key).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return str(used.get("action")) if isinstance(used, dict) else None


def captured_prompts(runs: Path, session: str) -> list[tuple[str, float | None]]:
    """(whole-prompt digest, capture time) pairs the hook stored for a session.

    Oldest first; empty when the session has no capture file. An entry without a
    whole-prompt digest does not count, and one without a time carries None.
    """
    path = runs / "prompts" / f"{hashlib.sha256(session.encode('utf-8')).hexdigest()}.jsonl"
    if not path.is_file():
        return []
    prompts: list[tuple[str, float | None]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and DIGEST_RE.match(str(entry.get("prompt", ""))):
            at = entry.get("at")
            timed = float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) else None
            prompts.append((str(entry["prompt"]), timed))
    return prompts


def approved_text(message: str) -> str:
    """One recorded line for a pasted message: its lines joined with ` / `."""
    return " / ".join(line.strip() for line in message.splitlines() if line.strip())


def pasted(pending: dict) -> str:
    """What a consumed round's user pasted, or every shown line for an older round."""
    return str(pending.get("pasted") or " / ".join(pending["paste_lines"]))


def resolve_session(runs: Path, wanted: list[str]) -> str | None:
    """The newest captured session whose whole prompts include any accepted digest."""
    prompts = runs / "prompts"
    if not prompts.is_dir():
        return None
    for path in sorted(prompts.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        session, seen = None, set()
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                session = entry.get("session") or session
                if DIGEST_RE.match(str(entry.get("prompt", ""))):
                    seen.add(str(entry["prompt"]))
        if session and seen & set(wanted):
            return str(session)
    return None


def resume_condition(record: dict) -> dict:
    """Bind a manual resume to the native owner and pause shown at render."""
    return {'owner_session': str(record['session_id']),
            'pause_sha256': hashlib.sha256(canonical(record.get('pause'))).hexdigest()}


def _condition_valid(value: object) -> bool:
    return (isinstance(value, dict) and set(value) == {'owner_session', 'pause_sha256'}
            and isinstance(value['owner_session'], str) and bool(value['owner_session'])
            and bool(DIGEST_RE.fullmatch(str(value['pause_sha256']))))


def _round_transaction(function):
    """Order mutations: native record lease, round key, then question marker."""
    @wraps(function)
    def locked(runs, key, *args, **kwargs):
        import check_plan_completion as ck
        identity = hashlib.sha256(str(key).encode('utf-8')).hexdigest()
        with ExitStack() as stack:
            try:
                stack.enter_context(ck._minor_os_lock(runs / 'round-locks' / (identity + '.lock'), ck.Budget(3)))
            except ck.MinorConflict as exc:
                raise Refusal('approval-round-busy') from exc
            return function(runs, key, *args, **kwargs)
    return locked


# --------------------------------------------------------------------------- render / consume


_TRANSCRIPT_DEADLINE: ContextVar[float | None] = ContextVar("transcript_deadline", default=None)


@contextmanager
def transcript_deadline(deadline: float | None = None):
    """One binding stage inherits its absolute native budget; direct calls get 60 seconds.

    The caller enters again after a legitimate native budget refresh. This scope
    retains only a deadline, never transcript data, and never clamps an explicit
    longer budget. Deadline checks are cooperative, not JSON-parser preemption.
    """
    inherited = _TRANSCRIPT_DEADLINE.get()
    selected = (inherited if inherited is not None else time.monotonic() + 60.0) if deadline is None else float(deadline)
    if not math.isfinite(selected):
        raise ValueError('invalid transcript operation deadline')
    if inherited is not None:
        selected = min(selected, inherited)
    token = _TRANSCRIPT_DEADLINE.set(selected)
    try:
        yield selected
    finally:
        _TRANSCRIPT_DEADLINE.reset(token)


def _transcript_operation(function):
    @wraps(function)
    def observed(*args, deadline: float | None = None, **kwargs):
        with transcript_deadline(deadline):
            return function(*args, **kwargs)
    return observed


def _check_transcript_deadline() -> None:
    deadline = _TRANSCRIPT_DEADLINE.get()
    if deadline is not None and time.monotonic() >= deadline:
        raise ValueError('transcript observation exceeded its operation deadline')


def _described(pending: dict) -> tuple[object, object]:
    """The sealed summary block of a round and its completeness; (None, None) for an older round."""
    return pending.get('chat_summary'), pending.get('summary_complete')


@_transcript_operation
@_round_transaction
def render(
    runs: Path,
    key: str,
    secret: bytes,
    *,
    action: str,
    scope: str,
    page: dict,
    session: str | None,
    blocker: int | None = None,
    platform: str | None = None,
    check: Callable[[dict], object] | None = None,
    allow_short_reply: bool = False,
    host_transcript: Path | None = None,
    allowed_cwds: set[str] | None = None,
    recovery_condition: dict | None = None,
    render_context: dict | None = None,
    describe: Callable[[dict], tuple[str, bool]] | None = None,
) -> dict:
    """Open a new approval round for `key`, invalidating any older round.

    `describe` receives the round before it is sealed and returns the summary block
    the agent prints in chat and whether that summary is complete
    (approval_page.summary_block). Both are sealed into the round: the turn-end
    observer recognizes the delivered summary from it, and an incomplete summary never
    enables a one-word reply. A round whose summary text changed is replaced, not reused.

    `check` receives the sealed round before anything is written and may raise
    (approval_page.PageError when the page cannot be rendered): then no file
    changes, so the user's previous valid round stays open and unsuperseded.

    `platform` is a completion-levers row; it picks the create round's paste
    shape (approval_page.paste_set). An unknown or absent platform is treated as
    `unverified`, so the plain approval line is the one that approves.
    """
    if runner_launched():
        raise Refusal("runner-launched")
    if host_transcript is not None:
        if not session:
            raise Refusal('session-mismatch')
        try:
            _transcript_path(host_transcript, session)
        except (OSError, ValueError, TypeError) as exc:
            raise Refusal('approval-not-captured') from exc
    if recovery_condition is not None and (action != 'resume' or not _condition_valid(recovery_condition)):
        raise Refusal('pending-unreadable')
    if render_context is not None and not isinstance(render_context, dict):
        raise Refusal('pending-unreadable')
    path = pending_path(runs, key)
    superseded: list[str] = []
    if path.exists():
        try:
            old = _read_pending(path, secret)
        except Refusal:
            superseded = []
        else:
            if (old.get('action') == action and old.get('session') == session
                    and old.get('platform') == platform
                    and old.get('allow_short_reply', False) == bool(allow_short_reply and old.get('summary_complete', True))
                    and bool(old.get('transcript_source')) == (host_transcript is not None)
                    and (host_transcript is None or old['transcript_source']['path'] == str(host_transcript.resolve()))
                    and canonical(old.get('recovery_condition')) == canonical(recovery_condition)
                    and canonical(old.get('render_context')) == canonical(render_context)
                    and canonical(old['page']) == canonical(page)
                    and (describe is None or _described(old) == describe(old))
                    and (host_transcript is None or _transcript_round_reusable(runs, key, secret, old, allowed_cwds or set()))):
                if check is not None:
                    check(old)
                activate_question(runs, key, secret, old)
                return old
            superseded = [*old.get("superseded", []), *old["paste_digests"]]
    nonce = secrets.token_hex(16)  # 128-bit round nonce
    code = compute_code(secret, page, nonce)
    shown = approval_page.paste_set(action, scope, code, blocker, platform)
    now = _clock()
    pending = {
        "action": action,
        "page": page,
        "nonce": nonce,
        "code": code,
        "created_at": int(now),
        "rendered_at": now,
        "session": session,
        "platform": platform,
        "shape": shown.shape,
        "allow_short_reply": allow_short_reply,
        # Every line the page shows, and `paste_digests`: every whole message that
        # approves. Any ONE of them, captured once, approves the round (paste_set).
        "paste_lines": list(shown.lines),
        "approve_lines": list(shown.approve),
        "paste_digests": [digest(line) for line in shown.approve],
        "superseded": superseded[-SUPERSEDED_KEEP:],
    }
    if recovery_condition is not None:
        pending['recovery_condition'] = json.loads(canonical(recovery_condition))
    if render_context is not None:
        pending['render_context'] = json.loads(canonical(render_context))
    if describe is not None:
        summary, complete = describe(pending)
        if not isinstance(summary, str) or not summary.strip() or type(complete) is not bool:
            raise Refusal('pending-unreadable')
        pending['chat_summary'] = summary
        pending['summary_complete'] = complete
        # An incomplete summary hides nothing, but it is too long to stand for the round.
        pending['allow_short_reply'] = bool(allow_short_reply and complete)
    if host_transcript is not None:
        if not session:
            raise Refusal('session-mismatch')
        pending['transcript_source'] = transcript_anchor(host_transcript, session, allowed_cwds or set())
    pending["mac"] = _seal(secret, pending)
    if check is not None:
        check(pending)
    if sum(row.get('action') in RECOVERABLE_MINOR_ACTIONS
           and consumed_capture_valid(runs, row.get('capture'), row['rendered_at'])
           for row in used_recovery_rounds(runs, key, secret)) >= 64:
        # Keep the old operations recoverable instead of opening an unclaimable
        # newer round that would prevent their exact-operation retry.
        raise Refusal('recovery-capacity')
    # Refuse before replacing the old question, leaving earlier claimed work
    # recoverable with its original consent and without a newer-round barrier.
    base = _used_marker(runs, key, secret, _capture_reservation(pending))
    if (private_serialized_size(pending) > RECOVERY_MAX_BYTES
            or private_serialized_size(base) + RECOVERY_CAPTURE_GROWTH_BYTES > RECOVERY_MAX_BYTES):
        raise Refusal('recovery-capacity')
    _write_private(path, pending)
    activate_question(runs, key, secret, pending)
    if not any(row.get('action') in RECOVERABLE_MINOR_ACTIONS
               and consumed_capture_valid(runs, row.get('capture'), row['rendered_at'])
               for row in used_recovery_rounds(runs, key, secret)) and completed_resume_pointer(runs, key, secret) is None:
        used_path(runs, key).unlink(missing_ok=True)
    return pending


@_transcript_operation
@_round_transaction
def consume(
    runs: Path,
    key: str,
    secret: bytes | None,
    *,
    action: str,
    live_page: dict,
    session: str,
    required_session: str | None = None,
    pasted_line: str | None = None,
    allowed_cwds: set[str] | None = None,
    recovery_condition: dict | None = None,
) -> tuple[dict, str]:
    """Return (pending, bound session) and consume the round, or raise Refusal.

    `required_session` restricts pause and blocker answers to the existing owner.
    Resume omits it so its genuine capture can bind the new owning session.
    A session with no capture file refuses; there is no terminal fallback, because
    a process that owns the console or a pty can type into it.
    """
    if runner_launched():
        raise Refusal("runner-launched")
    path = pending_path(runs, key)
    if not path.exists():
        raise Refusal("code-used" if _last_used_action(runs, key) == action else "not-rendered")
    if secret is None:
        raise Refusal("not-rendered")
    pending = _read_pending(path, secret)
    if pending.get("action") != action:
        raise Refusal("not-rendered")
    # No expiry: a round stays open until it is consumed once or replaced by a newer
    # render for the same record, so the user may paste it whenever they come back.
    if not hmac.compare_digest(
        compute_code(secret, live_page, pending["nonce"]), str(pending["code"])
    ) or canonical(live_page) != canonical(pending["page"]):
        raise Refusal("page-changed")
    wanted = [str(d) for d in pending["paste_digests"]]
    superseded = set(pending.get("superseded", []))
    if session == "auto":
        resolved = resolve_session(runs, wanted)
        if resolved is None:
            raise Refusal("approval-not-captured")
        session = resolved
    bound = pending.get("session")
    if (bound and bound != session) or (required_session and required_session != session):
        raise Refusal("session-mismatch")
    if recovery_condition is not None or pending.get('recovery_condition') is not None:
        if action != 'resume' or not _condition_valid(recovery_condition):
            raise Refusal('pending-unreadable')
        if pending.get('recovery_condition') != recovery_condition:
            # Compare the sealed render state before any irreversible claim.
            raise Refusal('recovery-condition-changed')
    if pending.get('transcript_source') is not None:
        return _consume_transcript(runs, key, secret, pending, session, pasted_line, allowed_cwds)
    captured = captured_prompts(runs, session)
    digests = [d for d, _ in captured]
    events = capture_events(runs, session)
    candidates = [row for row in reversed(events) if row['prompt'] in wanted
                  and isinstance(row.get('at'), (int, float)) and not isinstance(row['at'], bool)
                  and row['at'] >= pending['rendered_at']]
    event = next((row for row in candidates if event_available(runs, session, row)), None)
    if event is None and candidates:
        raise Refusal('code-used')
    matched = event['prompt'] if event is not None else None
    short = None
    if matched is None and events:
        candidate = events[-1]
        shown = _display_marker(runs, key, secret, pending, session)
        if shown is not None:  # a decline ends the shown round, whatever was typed after it
            candidate = _declined(runs, session, key, pending['nonce'], events, shown['at']) or candidate
        at = candidate.get('at')
        # Routing only: `_shown_round` (through `reply_of`) still requires the exact typed text.
        typed = REPLY_BY_DIGEST.get(candidate['prompt'])
        word = typed if typed in APPROVE_REPLIES else None
        declined = typed in DECLINE_REPLIES
        if ((word or declined) and isinstance(at, (int, float)) and not isinstance(at, bool)
                and at >= pending['rendered_at']):
            if pending.get('summary_complete') is False:
                raise Refusal('short-reply-summary-incomplete')
            if pending.get('allow_short_reply') and 'chat_summary' in pending:
                if not event_available(runs, session, candidate):
                    raise Refusal('code-used')
                if not _shown_round(runs, key, secret, pending, session, events, candidate):
                    raise Refusal('short-reply-undisplayed')
                if declined:
                    decline_round(runs, key, secret, pending, session, candidate)
                event, short = candidate, word
                matched = candidate['prompt']
            elif (pending.get('allow_short_reply') and candidate['prompt'] in LEGACY_DIGESTS
                    and candidate.get('question') == {'key': key, 'nonce': pending['nonce']}):
                # A round sealed by an older helper has no summary to show. It keeps exactly the
                # rule and the three words it was sealed under, and the next render replaces it.
                if not event_available(runs, session, candidate):
                    raise Refusal('code-used')
                event, short = candidate, LEGACY_DIGESTS[candidate['prompt']]
                matched = candidate['prompt']
    click = None
    if matched is None:
        click = _click_approval(runs, key, secret, pending, session)
        if click is not None:
            short = 'Approve'
            matched = click['response_sha256']
    if matched is None:
        if superseded & set(digests):
            raise Refusal("code-superseded")
        raise Refusal("approval-not-captured")
    # The user typed something in this session before the page existed (at least
    # the /implement request). A session whose first prompt is the paste line is
    # the signature of a headless CLI the agent launched to submit it.
    rendered_at = float(pending["rendered_at"])
    if not any(at is not None and at < rendered_at and d not in wanted for d, at in captured):
        raise Refusal("session-too-new")
    lines = pending.get("approve_lines") or []
    actual = short if short is not None else (
        approved_text(lines[wanted.index(matched)]) if len(lines) == len(wanted) else pasted(pending)
    )
    if pasted_line is not None and normalize(pasted_line) not in {
        normalize(line) for line in [*pending['paste_lines'], actual]
    }:
        # Validate caller input before claiming the genuine capture or spending the round.
        raise Refusal('approval-not-captured')
    if event is not None:
        context = host_capture_context(event, session)
        if not capture_context_valid(context, session, matched):
            raise Refusal('approval-not-captured')
        pending['capture'] = context
        if pending.get('session') is None:
            pending['session'] = session  # Only the genuinely matched capture binds auto.
    elif click is not None:
        pending['capture'] = click  # the recorded choice-box answer, named as a click
    # The message the user actually pasted, so the record stores what was approved.
    if short is not None:
        pending["pasted"] = short
    elif len(lines) == len(wanted):
        pending["pasted"] = approved_text(lines[wanted.index(matched)])
    _retain_used_round(runs, key, secret, pending)
    if event is not None:
        _claim_event(runs, session, event)
    path.unlink()
    return pending, session


# --------------------------------------------------------------------------- host context and continuation

# The owner's word sets (decision of 2026-12-02), exact and case-sensitive. A word counts only
# after the exact round was shown and while it stays answerable (`_shown_round`). No other
# copy of these words exists: every reader uses these constants or `signed_reply_texts`.
APPROVE_REPLIES = ('Approve', 'approve', 'Approved', 'approved', 'Continue', 'continue', 'Yes',
                   'Go ahead', 'go ahead', 'Go', 'go', 'Agreed', 'agreed')
# A decline is never an accepted text: it travels only through `decline_round`, which raises.
DECLINE_REPLIES = ('Decline', 'decline', 'No', 'no')
# Frozen: the words history signed before the sets above existed. Never extend it.
LEGACY_SIGNED_REPLIES = ('Approve', 'Yes', 'Continue')
# How a word may be typed (v4.15.28): its usual letter cases, then optional trailing full stops
# or exclamation marks. No other spelling, no inner-space change, and no new word counts; every
# spelling reads as the word of the set above it was made from, and only that word is signed.
REPLY_SUFFIXES = ('', '.', '!', '..', '!!', '...', '!!!')
REPLY_VARIANTS: dict[str, str] = {word: word for word in (*APPROVE_REPLIES, *DECLINE_REPLIES)}
for _word in (*APPROVE_REPLIES, *DECLINE_REPLIES):
    for _form in (_word, _word.lower(), _word.upper(), _word.capitalize(), _word.title()):
        for _suffix in REPLY_SUFFIXES:
            # A spelling of a set word reads as that word ("approve!!" is "approve").
            REPLY_VARIANTS.setdefault(_form + _suffix, _form if _form in APPROVE_REPLIES + DECLINE_REPLIES else _word)
del _word, _form, _suffix
# The capture store keeps a whitespace-collapsed digest (`prompt`) and an exact digest (`trimmed`).
REPLY_BY_DIGEST = {digest(text): word for text, word in REPLY_VARIANTS.items()}
LEGACY_DIGESTS = {digest(word): word for word in LEGACY_SIGNED_REPLIES}
REPLY_BY_EXACT = {hashlib.sha256(text.encode('utf-8')).hexdigest(): word for text, word in REPLY_VARIANTS.items()}


def reply_of(row: dict) -> str | None:
    """The set word a captured prompt was typed as, or None (see REPLY_VARIANTS).

    Both stored digests must name the same word: the collapsed digest alone would let a doubled
    space or a tab inside "go ahead" pass, so the exact text decides.
    """
    word = REPLY_BY_DIGEST.get(row.get('prompt'))
    return word if word is not None and REPLY_BY_EXACT.get(row.get('trimmed')) == word else None


# --------------------------------------------------------------------------- replies judged by meaning
#
# The owner's rule (2026-12-06, restated 2026-12-14): any message that means approval approves,
# judged by meaning, with no fixed word list. `classify_reply` reads the whole message as one
# short utterance. Refusal rules run first, and the approval reading is a whole-message grammar:
# every word must be part of a plain yes (an approval core plus courtesy or reference words), so
# a word that adds anything else ("yes, then delete main") makes the message not an approval.
# Hesitation never reads as a decline, so "not yet" leaves a round open. The verdict is mapped
# to the canonical signed word (`Approve` or `Decline`), so signed history keeps its form.

REPLY_MAX_CHARS = 120
_INVISIBLE = re.compile('[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]')
_REPLY_EMOJI = {'\U0001f44d': ' yes ', '\u2705': ' yes ', '\U0001f44c': ' ok ', '\U0001f44e': ' no ', '\u274c': ' no '}
_REPLY_TOKEN = re.compile(r"v?\d+(?:\.\d+)+|[^\W_]+(?:['-][^\W_]+)*", re.UNICODE)
_VERSION_TOKEN = re.compile(r'v?\d+(?:\.\d+)+')
# What a plain yes is made of: an approval core ...
_APPROVE_CORE = frozenset({
    'approve', 'approved', 'approving', 'approval', 'yes', 'yeah', 'yep', 'yup', 'ok', 'okay', 'sure',
    'fine', 'agree', 'agreed', 'go', 'proceed', 'proceeding', 'continue', 'confirmed', 'lgtm', 'accept',
    'accepted', 'absolutely', 'definitely', 'certainly', 'correct', 'alright', 'good', 'great', 'run', 'lance-le',
    'perfect', 'ship', 'do', 'granted', 'course', 'launch', 'start', 'begin', 'carry', 'keep', 'going', 'happy',
    'oui', 'ouais', "d'accord", 'daccord', 'vas-y', 'allez', 'go-ahead', 'parfait', 'bon', 'marche',
    'valide', 'validé', 'approuvé', 'approuve', "j'approuve", 'lance',
})
# ... with courtesy words and references to the shown action around it.
_APPROVE_FILLER = frozenset({
    'please', 'pls', 'thanks', 'thank', 'thx', 'you', 'merci', "s'il", 'te', 'vous', 'plait', 'plaît',
    'i', "i'm", 'im', 'am', 'we', "let's", 'lets', 'let', 'us', 'it', "it's", 'its', 'this', 'that',
    'the', 'a', 'all', 'everything', 'plan', 'run', 'round', 'version', 'release', 'now', 'ahead',
    'with', 'on', 'for', 'to', 'me', 'my', 'side', 'sounds', 'looks', 'seems', 'set', 'ready',
    'very', 'much', 'so', 'just', 'really', 'totally', 'fully', 'is', 'are', "that's", 'thats', 'sir',
    'ça', 'ca', "c'est", 'cest', 'est', 'on', 'je', 'tout', 'le', 'la', 'les', 'ce', 'pour', 'moi',
    'oh', 'well', 'cool', 'nice', 'awesome', 'yay', 'indeed', 'of', 'course', 'by', 'means',
    'right', 'thing', 'command', 'have', "you're",
})
# A plain no ...
_DECLINE_CORE = frozenset({
    'no', 'nope', 'nah', 'decline', 'declined', 'reject', 'rejected', 'refuse', 'refused', 'deny',
    'denied', 'disapprove', 'non', 'pas', 'never', 'not', "don't", 'dont', "do-not", 'cancel',
    'abort', 'annule', 'annuler', 'refusé', 'jamais',
})
# ... may carry only these besides its core (so "I do not approve" declines, "no, but" does not).
_DECLINE_FILLER = frozenset({'i', 'do', 'approve', 'approved', 'this', 'that', 'it', 'thanks', 'thank',
                             'you', 'merci', 'je', 'the', 'plan', 'run', 'please', 'way', 'sorry', "d'accord", 'daccord'})
# Fixed phrasings of one yes, rewritten before the words are judged (v4.17.4). "go ahead and run
# it" is one instruction, so its "and" adds nothing; "you can" and "you may" only grant.
_REPLY_PHRASES = tuple((re.compile(pattern), word) for pattern, word in (
    (r'\b(go ahead|yes|ok|okay|sure|approved?) and (run|do) (?=(?:it|that|this|the command)\b)', r'\1 \2 '),
    (r"\byou (?:can|may)\b(?!')", ' '),
    (r'\b(?:by all means|make it so|green light|that works(?: for me)?|works for me)\b', ' yes '),
))
# Anything that turns a yes into "not yet", "only if" or "yes and something else".
_REPLY_HOLD = frozenset({
    'wait', 'hold', 'hmm', 'hm', 'maybe', 'perhaps', 'unsure', 'later', 'first', 'before', 'after',
    'until', 'unless', 'if', 'but', 'except', 'only', 'once', 'when', 'then', 'also', 'however',
    'though', 'although', 'instead', 'without', 'yet', 'still', 'should', 'would', 'could', 'might',
    'what', 'why', 'how', 'which', 'mais', 'sauf', 'attends', 'attendez', 'peut-être', 'plus', 'tard',
    'si', 'quand', 'avant', 'après', 'apres', 'and', 'et', 'or', 'ou',
})


def classify_reply(text: object) -> str | None:
    """`"approve"`, `"decline"` or None for one whole user message (see the block comment above).

    None means "not a plain yes or no": the round stays open and nothing is granted.
    """
    if not isinstance(text, str):
        return None
    import unicodedata

    raw = unicodedata.normalize('NFKC', text).strip()
    if not raw or len(raw) > REPLY_MAX_CHARS or _INVISIBLE.search(raw):
        return None
    if raw[0] in '<[{/\\`>' or '?' in raw or '\n' in raw.strip():
        return None
    for emoji, word in _REPLY_EMOJI.items():
        raw = raw.replace(emoji, word)
    low = raw.lower().replace('\u2019', "'").replace('\u2018', "'")
    for pattern, word in _REPLY_PHRASES:
        low = pattern.sub(word, low)
    tokens = _REPLY_TOKEN.findall(low)
    if not tokens or any(token in _REPLY_HOLD for token in tokens):
        return None
    negated = [t for t in tokens if t in _DECLINE_CORE or t.startswith(("n'", "don'"))]
    if negated:
        rest = [t for t in tokens if t not in _DECLINE_CORE and not t.startswith(("n'", "don'"))]
        return 'decline' if all(t in _DECLINE_FILLER for t in rest) else None
    if not any(t in _APPROVE_CORE for t in tokens):
        return None
    allowed = _APPROVE_CORE | _APPROVE_FILLER
    return 'approve' if all(t in allowed or _VERSION_TOKEN.fullmatch(t) for t in tokens) else None


def judged_reply_sealed(row: object, secret: bytes) -> bool:
    """True when a capture row judged by meaning carries a valid seal (audit evidence only).

    The seal proves the capture hook wrote the judgment; it adds no proof of user origin beyond
    the hook boundary (known gap DF-19), because a row with the canonical digests reads as that
    word either way.
    """
    if not isinstance(row, dict) or row.get('verdict') not in ('Approve', 'Decline'):
        return False
    fields = ('session', 'event_id', 'prompt', 'trimmed', 'verdict', 'original_prompt', 'original_trimmed')
    if any(not isinstance(row.get(name), str) for name in fields):
        return False
    body = json.dumps({name: row[name] for name in fields}, sort_keys=True, separators=(',', ':')).encode()
    return hmac.compare_digest(str(row.get('verdict_mac', '')), hmac.new(secret, body, hashlib.sha256).hexdigest())


def canonical_reply_word(text: object) -> str | None:
    """The signed word a judged message stands for: `Approve`, `Decline`, or None."""
    verdict = classify_reply(text)
    return {'approve': 'Approve', 'decline': 'Decline'}.get(verdict) if verdict else None


def signed_reply_texts() -> frozenset[str]:
    """Every one-word text a signed history entry may carry; a decline word is never one."""
    return frozenset(APPROVE_REPLIES) | frozenset(LEGACY_SIGNED_REPLIES)


def _display_marker(runs: Path, key: str, secret: bytes, pending: dict, session: str) -> dict | None:
    """The sealed turn-end evidence that exactly this round's summary was shown, or None.

    There is no time limit (v4.17.4). None when the round has no summary, when another
    round or a render with a different summary replaced it, when the display was observed
    before this round existed, or when a later turn asked the user something else.
    """
    try:
        marker = _question_marker(runs, secret, session)
    except (Refusal, OSError, ValueError, TypeError):
        return None
    shown, summary = marker.get('shown'), pending.get('chat_summary')
    if (not isinstance(summary, str) or pending.get('summary_complete') is not True
            or marker.get('key') != key or marker.get('nonce') != pending['nonce']
            or not isinstance(shown, dict) or set(shown) != _SHOWN_FIELDS
            or shown['key'] != key or shown['nonce'] != pending['nonce']
            or shown['summary_sha256'] != digest(summary)
            or type(shown['at']) not in (int, float) or type(marker.get('last_activation_at')) not in (int, float)
            or not pending['rendered_at'] <= shown['at']):
        return None
    # A later turn that asked something closes the display, even when its observation failed:
    # its time is sealed first. A turn that asked nothing seals no later time.
    ended = last_turn_end(runs, secret, session)
    if ended is None or ended > shown['at']:
        return None
    return shown


def turn_end_path(runs: Path, session: str) -> Path:
    return runs / 'turn-ends' / f'{hashlib.sha256(session.encode()).hexdigest()}.json'


def record_turn_end(runs: Path, secret: bytes, session: str, at: float) -> None:
    """Seal the time of a turn end that can close a display, without taking the marker lock.

    A turn that asked something is sealed before the display is examined, so an observation
    that then fails (a lock that times out, an unreadable round) still leaves a turn end
    newer than any earlier display.
    """
    body = {'session': session, 'at': at}
    body['mac'] = _seal(secret, body)
    _write_private(turn_end_path(runs, session), body)


def last_turn_end(runs: Path, secret: bytes, session: str) -> float | None:
    """The sealed time of the latest turn end that could close a display; None when none.

    A file that is present but unreadable, altered or for another session reads as a turn
    that ended now and forever (infinity), so a damaged record can only close the display.
    """
    path = turn_end_path(runs, session)
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, UnicodeDecodeError):
        return math.inf
    if (not isinstance(value, dict) or set(value) != {'session', 'at', 'mac'} or value['session'] != session
            or type(value['at']) not in (int, float) or not math.isfinite(value['at'])
            or not hmac.compare_digest(str(value['mac']), _seal(secret, value))):
        return math.inf
    return float(value['at'])


def _declined(runs: Path, session: str, key: str, nonce: str, events: list[dict], since: float) -> dict | None:
    """The first unused decline the user gave this round since its display, or None."""
    for row in events:
        if (row.get('question') == {'key': key, 'nonce': nonce} and reply_of(row) in DECLINE_REPLIES
                and type(row.get('at')) in (int, float) and row['at'] >= since
                and event_available(runs, session, row)):
            return row
    return None


def _shown_round(runs: Path, key: str, secret: bytes, pending: dict, session: str,
                 events: list[dict], candidate: dict) -> bool:
    """True when `candidate` answers this round after it was shown, however long after.

    The capture hook stamped the reply with the session's active round, and the turn-end
    observer recorded that a delivered message showed this round's summary; since then no
    render replaced the round and no turn asked the user something else. Prompts sent
    between the display and the reply do not matter. An approval must be the newest captured
    prompt, so a later message is treated as a second thought (the user can approve again),
    and a round the user declined since the display is never approved.
    """
    shown = _display_marker(runs, key, secret, pending, session)
    if shown is None or candidate.get('question') != {'key': key, 'nonce': pending['nonce']}:
        return False
    if reply_of(candidate) is None:
        return False  # the stored whole-prompt digest collapses whitespace; the word itself must be exact
    since = [row for row in events if type(row.get('at')) in (int, float) and row['at'] >= shown['at']]
    if reply_of(candidate) in DECLINE_REPLIES:
        return candidate in since
    return since[-1:] == [candidate] and _declined(runs, session, key, pending['nonce'], events, shown['at']) is None


def decline_round(runs: Path, key: str, secret: bytes, pending: dict, session: str, event: dict) -> None:
    """Close a round the user declined. Always raises: `Refusal('declined')` on success.

    It checks what an approval checks (the sealed current round, its bound session, an
    unused reply, the shown round), then claims the reply and removes the round so neither
    can be used again. It writes nothing to a run record, closes no blocker, and returns
    nothing, so no caller can go on to write an approval after a decline.
    """
    current = _read_pending(pending_path(runs, key), secret)
    bound = current.get('session')
    if current['nonce'] != pending['nonce'] or not bound or bound != session:
        raise Refusal('session-mismatch')
    if reply_of(event) not in DECLINE_REPLIES or not current.get('allow_short_reply'):
        raise Refusal('approval-not-captured')
    if not event_available(runs, session, event):
        raise Refusal('code-used')
    if not _shown_round(runs, key, secret, current, session, capture_events(runs, session), event):
        raise Refusal('short-reply-undisplayed')
    _claim_event(runs, session, event)
    pending_path(runs, key).unlink()
    raise Refusal('declined')


_SHOWN_FIELDS = {'key', 'nonce', 'at', 'summary_sha256', 'message_sha256'}

_CAPTURE_FIELDS = {'origin', 'session_id', 'permission_mode', 'prompt_sha256', 'event_id', 'at'}
_TRANSCRIPT_FIELDS = _CAPTURE_FIELDS | {'transcript_path', 'transcript_proof'}
_SOURCE_FIELDS = {'format', 'path', 'session', 'prefix_length', 'prefix_sha256', 'device', 'inode', 'allowed_cwds'}
_PROOF_FIELDS = {'source', 'event_offset', 'event_sha256', 'key', 'round_nonce', 'page_sha256', 'rendered_at', 'action'}
_TRANSCRIPT_RECEIPT_DOMAIN = 'nexus-codex-transcript-consumption-v1'


def _strict_object(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for name, value in pairs:
        if name in result:
            raise ValueError('duplicate transcript key')
        result[name] = value
    return result


def _transcript_path(path: Path, session: str) -> Path:
    """Only the canonical runtime source is eligible; a supplied path is no authority."""
    _check_transcript_deadline()
    root = Path.home() / '.codex' / 'sessions'
    if not path.is_absolute() or not re.fullmatch(r'[A-Za-z0-9-]+', session):
        raise ValueError('invalid transcript source identity')
    for component in (path, *path.parents):
        if component.is_symlink() or getattr(component.lstat(), 'st_file_attributes', 0) & 0x400:
            raise ValueError('transcript source cannot traverse a link or junction')
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root.resolve(strict=True)) or not resolved.name.endswith(f'-{session}.jsonl'):
        raise ValueError('transcript source is not the canonical session log')
    if not resolved.is_file():
        raise ValueError('transcript source must be a regular file')
    matches: list[Path] = []
    examined = 0
    for directory, children, files in os.walk(root, followlinks=False, onerror=_transcript_discovery_error):
        _check_transcript_deadline()
        examined += len(children) + len(files)
        if examined > 50000:
            raise ValueError('canonical transcript discovery exceeds the bounded inventory')
        children[:] = [name for name in children if not (
            (Path(directory) / name).is_symlink()
            or getattr((Path(directory) / name).lstat(), 'st_file_attributes', 0) & 0x400)]
        matches.extend(Path(directory) / name for name in files if name.endswith(f'-{session}.jsonl'))
        if len(matches) > 1:
            raise ValueError('canonical transcript session selector is ambiguous')
    if matches != [resolved]:
        raise ValueError('canonical transcript session selector is unavailable')
    return resolved


def _transcript_discovery_error(error: OSError) -> None:
    raise error


_TRANSCRIPT_SCAN_BYTES = 512 * 1024 * 1024
_TRANSCRIPT_RECORD_BYTES = 64 * 1024 * 1024


def _context_status(context: object, allowed_cwds: set[str]) -> dict:
    """Keep historical validity without retaining or prematurely rejecting its payload."""
    try:
        mode = _transcript_mode(context, allowed_cwds)
    except (OSError, ValueError, TypeError):
        return {'valid': False, 'permission_mode': 'manual'}
    return {'valid': True, **mode}


def _event_matches(event: dict | None, message: str) -> bool:
    if event is None:
        return False
    # A reply judged by meaning (v4.15.30) matches its canonical signed word only.
    if event.get('canonical') is not None and event['canonical'] == message:
        return True
    raw = message.encode('utf-8')
    return event['text_utf8_length'] == len(raw) and event['text_sha256'] == hashlib.sha256(raw).hexdigest()


@_transcript_operation
def _read_transcript(path: Path, session: str, allowed_cwds: set[str], *,
                     prefix_length: int | None = None, boundary: int | None = None,
                     selected_offset: int | None = None) -> dict:
    """Strictly scan finite source bytes, retaining only constant-count digest summaries.

    The 512 MiB scan ceiling is distinct from the retained 64 MiB physical-record
    limit. Python parsing can use additional bounded-per-record memory; this is
    not a 64 MiB heap quota. Format-1 hashes and offsets cover original bytes.
    """
    _check_transcript_deadline()
    resolved = _transcript_path(path, session)
    initial = resolved.stat()
    if initial.st_size > _TRANSCRIPT_SCAN_BYTES:
        raise ValueError('transcript source exceeds the bounded reader')
    identity = (initial.st_dev, initial.st_ino)
    fingerprint = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    complete_hash, prefix_hash = hashlib.sha256(), hashlib.sha256()
    result = {'source_identity': identity, 'complete_length': 0, 'partial': False,
              'has_ordinary_event': False, 'last_event': None, 'post_boundary_count': 0,
              'post_boundary_event': None, 'selected_event': None}
    meta_seen = False
    context = None
    context_is_object = False
    total = 0
    permitted = {str(Path(value).resolve()) for value in allowed_cwds}
    with resolved.open('rb') as handle:
        if fingerprint(os.fstat(handle.fileno())) != fingerprint(initial):
            raise ValueError('transcript source changed before observation')
        while True:
            _check_transcript_deadline()
            line = handle.readline(min(_TRANSCRIPT_RECORD_BYTES + 1, _TRANSCRIPT_SCAN_BYTES - total + 1))
            _check_transcript_deadline()
            if not line:
                break
            total += len(line)
            if total > _TRANSCRIPT_SCAN_BYTES:
                raise ValueError('transcript source exceeds the bounded reader')
            if len(line) > _TRANSCRIPT_RECORD_BYTES:
                raise ValueError('transcript physical record exceeds the bounded reader')
            if not line.endswith(b'\n'):
                result['partial'] = True
                break
            offset = result['complete_length']
            complete_hash.update(line)
            if prefix_length is not None and offset < prefix_length:
                prefix_hash.update(memoryview(line)[:min(len(line), prefix_length - offset)])
            result['complete_length'] += len(line)
            row = json.loads(line.decode('utf-8'), object_pairs_hook=_strict_object)
            _check_transcript_deadline()
            if not isinstance(row, dict) or not isinstance(row.get('payload'), dict):
                raise TypeError('malformed completed transcript record')
            payload = row['payload']
            if row.get('type') == 'session_meta':
                if meta_seen or payload.get('id') != session or payload.get('originator') != 'codex_vscode' or payload.get('source') != 'vscode':
                    raise ValueError('transcript metadata does not establish this session')
                meta_seen = True
            elif row.get('type') == 'turn_context':
                context_is_object = True
                context = _context_status(payload, permitted)
            elif row.get('type') == 'event_msg' and payload.get('type') == 'user_message':
                if not meta_seen or not isinstance(payload.get('message'), str):
                    raise ValueError('user event has no canonical session identity')
                at = _timestamp(row.get('timestamp'))
                if at > _clock():
                    raise ValueError('future transcript user event')
                if _human_user_event(row, payload):
                    message = payload['message']
                    text_bytes = trimmed(message).encode('utf-8')  # the same trim as the hook path
                    # A set-word spelling keeps its own word; only new phrasing is judged (v4.15.30).
                    canonical = None if trimmed(message) in REPLY_VARIANTS else canonical_reply_word(message)
                    ordinary = (canonical is None and message not in APPROVE_REPLIES and message not in DECLINE_REPLIES
                                and not re.fullmatch(r'.*\(approval [A-Z2-7]{8}\)', message))
                    event = {'at': at, 'offset': offset, 'sha256': hashlib.sha256(line).hexdigest(),
                             'prompt_sha256': digest(message), 'text_utf8_length': len(text_bytes),
                             'text_sha256': hashlib.sha256(text_bytes).hexdigest(), 'is_ordinary': bool(ordinary),
                             'canonical': canonical, 'context': context}
                    result['last_event'] = event
                    result['has_ordinary_event'] |= bool(ordinary)
                    if boundary is not None and offset >= boundary:
                        result['post_boundary_count'] = min(2, result['post_boundary_count'] + 1)
                        result['post_boundary_event'] = event if result['post_boundary_count'] == 1 else None
                    if offset == selected_offset:
                        result['selected_event'] = event
                    del message, text_bytes, event
            del row, payload, line
        opened_after = os.fstat(handle.fileno())
    _check_transcript_deadline()
    if (fingerprint(opened_after) != fingerprint(initial) or fingerprint(resolved.stat()) != fingerprint(initial)
            or total != initial.st_size):
        raise ValueError('transcript source changed during observation')
    if not meta_seen or not context_is_object:
        raise ValueError('transcript lacks runtime session context')
    if not context['valid']:
        raise ValueError('transcript context does not match an approved worktree')
    result['current'] = {'permission_mode': context['permission_mode']}
    result['complete_sha256'] = complete_hash.hexdigest()
    result['anchored_prefix_sha256'] = prefix_hash.hexdigest() if prefix_length is not None else result['complete_sha256']
    return result


def _human_user_event(row: dict, payload: dict) -> bool:
    """A user-role transport wrapper is not a human instruction or approval."""
    if re.match(r'<(?:codex_internal_context|send_user_message_question_reply|system_reminder)\b', payload['message'].lstrip()):
        return False
    metadata = [row, payload]
    metadata.extend(value.get(name) for value in (row, payload) for name in ('metadata', '_meta')
                    if isinstance(value.get(name), dict))
    for value in metadata:
        if any(name in value and value[name] not in ('user', 'human')
               for name in ('origin', 'message_origin', 'source', 'author')):
            return False
        if 'role' in value and value['role'] != 'user':
            return False
        if any(name in value and value[name] is not False
               for name in ('generated', 'is_generated', 'is_internal', 'is_system', 'synthetic')):
            return False
    return True


def _transcript_mode(context: object, allowed_cwds: set[str]) -> dict:
    if (not isinstance(context, dict) or not isinstance(context.get('cwd'), str)
            or str(Path(context['cwd']).resolve()) not in allowed_cwds):
        raise ValueError('transcript context does not match an approved worktree')
    full = context.get('approval_policy') == 'never' and context.get('sandbox_policy') == {'type': 'danger-full-access'}
    return {'permission_mode': 'bypassPermissions' if full else 'manual'}


@_transcript_operation
def transcript_anchor(path: Path, session: str, allowed_cwds: set[str]) -> dict:
    """Seal an explicit source at render time; no earlier answer may be recovered."""
    try:
        resolved = _transcript_path(path, session)
        scanned = _read_transcript(resolved, session, allowed_cwds)
        if (scanned['partial'] or not scanned['has_ordinary_event']
                or scanned['last_event']['at'] >= _clock() or scanned['current']['permission_mode'] != 'bypassPermissions'):
            raise ValueError('render needs a prior ordinary prompt and current full-access context')
        info = resolved.stat()
        if (info.st_dev, info.st_ino) != scanned['source_identity']:
            raise ValueError('transcript identity changed after observation')
        return {'format': 1, 'path': str(resolved), 'session': session, 'prefix_length': scanned['complete_length'],
                'prefix_sha256': scanned['complete_sha256'], 'device': info.st_dev, 'inode': info.st_ino,
                'allowed_cwds': sorted(str(Path(value).resolve()) for value in allowed_cwds)}
    except (OSError, ValueError, TypeError, UnicodeError) as exc:
        raise Refusal('approval-not-captured') from exc


def _source_valid(source: object) -> bool:
    return (isinstance(source, dict) and set(source) == _SOURCE_FIELDS and type(source['format']) is int and source['format'] == 1
            and isinstance(source['path'], str) and isinstance(source['session'], str)
            and all(type(source[name]) is int and source[name] >= 0 for name in ('prefix_length', 'device', 'inode'))
            and bool(DIGEST_RE.fullmatch(str(source['prefix_sha256'])))
            and isinstance(source['allowed_cwds'], list) and bool(source['allowed_cwds'])
            and all(isinstance(value, str) for value in source['allowed_cwds']))


def _transcript_round_reusable(runs: Path, key: str, secret: bytes, pending: dict, allowed_cwds: set[str]) -> bool:
    """Keep a valid displayed answer; renew only a genuinely superseded source round."""
    try:
        source = pending['transcript_source']
        if not _source_valid(source):
            raise Refusal('pending-unreadable')
        path = _transcript_path(Path(source['path']), source['session'])
        info = path.stat()
        scanned = _read_transcript(path, source['session'], allowed_cwds,
                                   prefix_length=source['prefix_length'], boundary=source['prefix_length'])
        if ((info.st_dev, info.st_ino) != (source['device'], source['inode'])
                or scanned['source_identity'] != (source['device'], source['inode'])
                or scanned['complete_length'] < source['prefix_length']
                or scanned['anchored_prefix_sha256'] != source['prefix_sha256']):
            raise Refusal('approval-not-captured')
        if pending.get('allow_short_reply'):
            question = json.loads(question_path(runs, source['session']).read_text(encoding='utf-8'))
            if (question.get('key') != key or question.get('nonce') != pending['nonce']
                    or not hmac.compare_digest(str(question.get('mac', '')), _seal(secret, question))):
                return False
        if scanned['partial']:
            return True
        if not scanned['post_boundary_count']:
            return True
        if scanned['post_boundary_count'] != 1:
            return False
        event = scanned['post_boundary_event']
        return (any(_event_matches(event, message) for message in pending.get('approve_lines') or [])
                or (pending.get('allow_short_reply')
                    and any(_event_matches(event, message) for message in
                            ((*APPROVE_REPLIES, *DECLINE_REPLIES) if 'chat_summary' in pending else LEGACY_SIGNED_REPLIES))
                    and type(question.get('activated_at')) in (int, float)
                    and event['at'] >= question['activated_at']))
    except Refusal:
        raise
    except (OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        raise Refusal('approval-not-captured') from exc


CHECKPOINT_PROTOCOL = 1
AUTHORITY_BRIDGE_PROTOCOL = 1
PLAN_AMENDMENT_PROTOCOL = 1
REBIND_PROTOCOL = 1


def capture_context_valid(context: object, session: str | None = None, prompt_sha256: str | None = None) -> bool:
    """One strict typed provenance validator shared by all immutable native histories."""
    if not isinstance(context, dict):
        return False
    fields = _CAPTURE_FIELDS if context.get('origin') == 'host-hook-capture' else _TRANSCRIPT_FIELDS
    if (context.get('origin') not in {'host-hook-capture', 'codex-host-transcript'} or set(context) != fields
            or not isinstance(context.get('session_id'), str) or not context['session_id']
            or not DIGEST_RE.fullmatch(str(context.get('prompt_sha256', '')))
            or (session is not None and context['session_id'] != session)
            or (prompt_sha256 is not None and context['prompt_sha256'] != prompt_sha256)):
        return False
    if context['origin'] == 'host-hook-capture':
        return True
    proof = context['transcript_proof']
    return (isinstance(proof, dict) and set(proof) == _PROOF_FIELDS and _source_valid(proof['source'])
            and proof['source']['session'] == context['session_id']
            and proof['source']['path'] == context['transcript_path']
            and type(proof['event_offset']) is int and proof['event_offset'] >= proof['source']['prefix_length']
            and all(DIGEST_RE.fullmatch(str(proof[name])) for name in ('event_sha256', 'page_sha256'))
            and bool(re.fullmatch(r'[0-9a-f]{32}', str(proof['round_nonce'])))
            and isinstance(proof['key'], str) and bool(re.fullmatch(r'[A-Za-z0-9_-]+', proof['key']))
            and isinstance(proof['action'], str) and isinstance(context['event_id'], str)
            and bool(DIGEST_RE.fullmatch(context['event_id']))
            and type(context['at']) in (int, float) and type(proof['rendered_at']) in (int, float)
            and float('-inf') < proof['rendered_at'] <= context['at'] < float('inf'))


def _receipt_path(runs: Path, context: dict) -> Path:
    return runs / 'transcript-receipts' / (context['event_id'] + '.json')


def _transcript_receipt_valid(runs: Path, context: dict, rendered_at: object) -> bool:
    if not capture_context_valid(context) or context['transcript_proof']['rendered_at'] != rendered_at:
        return False
    try:
        receipt = json.loads(_receipt_path(runs, context).read_text(encoding='utf-8'))
        key = (runs / '.secret').read_bytes()
        return (isinstance(receipt, dict) and set(receipt) == {'domain', 'context', 'mac'}
                and receipt['domain'] == _TRANSCRIPT_RECEIPT_DOMAIN and receipt['context'] == context
                and hmac.compare_digest(str(receipt['mac']), _seal(key, receipt)))
    except (OSError, ValueError, TypeError):
        return False


def _claim_transcript(runs: Path, context: dict, secret: bytes) -> None:
    receipt = {'domain': _TRANSCRIPT_RECEIPT_DOMAIN, 'context': context}
    receipt['mac'] = _seal(secret, receipt)
    target = _receipt_path(runs, context)
    target.parent.mkdir(parents=True, exist_ok=True)
    restrict(target.parent, directory=True)
    try:
        with target.open('x', encoding='utf-8') as handle:
            json.dump(receipt, handle, sort_keys=True)
    except FileExistsError:
        raise Refusal('code-used') from None
    restrict(target, directory=False)


def _consume_transcript(runs: Path, key: str, secret: bytes, pending: dict, session: str,
                        pasted_line: str | None, allowed_cwds: set[str] | None) -> tuple[dict, str]:
    try:
        source = pending['transcript_source']
        if not _source_valid(source) or source['session'] != session:
            raise Refusal('session-mismatch')
        path = _transcript_path(Path(source['path']), session)
        info = path.stat()
        permitted = set(source['allowed_cwds']) if allowed_cwds is None else allowed_cwds
        length = source['prefix_length']
        scanned = _read_transcript(path, session, permitted, prefix_length=length, boundary=length)
        if (scanned['partial'] or (info.st_dev, info.st_ino) != (source['device'], source['inode'])
                or scanned['source_identity'] != (source['device'], source['inode'])
                or scanned['complete_length'] < length or scanned['anchored_prefix_sha256'] != source['prefix_sha256']
                or scanned['current']['permission_mode'] != 'bypassPermissions'):
            raise Refusal('approval-not-captured')
        event = scanned['post_boundary_event']
        if scanned['post_boundary_count'] != 1 or event['at'] < pending['rendered_at']:
            raise Refusal('approval-not-captured')
        if not event['context'] or not event['context']['valid'] or event['context']['permission_mode'] != 'bypassPermissions':
            raise Refusal('approval-not-captured')
        summarized = 'chat_summary' in pending
        # A summary round accepts every spelling in REPLY_VARIANTS; an older round keeps its exact words.
        spellings = REPLY_VARIANTS if summarized else {word: word for word in LEGACY_SIGNED_REPLIES}
        permitted_messages = [*(pending.get('approve_lines') or []), *spellings]
        message = next((text for text in permitted_messages if _event_matches(event, text)), None)
        exact = message in (pending.get('approve_lines') or [])
        typed = None if exact else spellings.get(message)
        declined = summarized and typed in DECLINE_REPLIES
        word = typed is not None
        if word and pending.get('summary_complete') is False:
            raise Refusal('short-reply-summary-incomplete')
        short = pending.get('allow_short_reply') and word
        if short:
            question = json.loads(question_path(runs, session).read_text(encoding='utf-8'))
            if (question.get('key') != key or question.get('nonce') != pending['nonce']
                    or question.get('session') != session
                    or type(question.get('activated_at')) not in (int, float)
                    or event['at'] < question['activated_at']
                    or not hmac.compare_digest(str(question.get('mac', '')), _seal(secret, question))):
                raise Refusal('approval-not-captured')
            # The single user event after the render boundary must also follow the display.
            # A round sealed by an older helper has no summary and keeps its earlier rule.
            shown = _display_marker(runs, key, secret, pending, session) if summarized else None
            if summarized and (shown is None or event['at'] < shown['at']):
                raise Refusal('short-reply-undisplayed')
        if not (exact or short) or (pasted_line is not None and pasted_line != message):
            raise Refusal('approval-not-captured')
        proof = {'source': source, 'event_offset': event['offset'], 'event_sha256': event['sha256'],
                 'key': key, 'round_nonce': pending['nonce'], 'page_sha256': hashlib.sha256(canonical(pending['page'])).hexdigest(),
                 'rendered_at': pending['rendered_at'], 'action': pending['action']}
        identity = hashlib.sha256(canonical([session, source['path'], source['device'], source['inode'],
                                             event['offset'], event['sha256']])).hexdigest()
        context = {'origin': 'codex-host-transcript', 'session_id': session, 'permission_mode': 'bypassPermissions',
                   'prompt_sha256': digest(message), 'event_id': identity, 'at': event['at'],
                   'transcript_path': source['path'], 'transcript_proof': proof}
        checked = _read_transcript(path, session, permitted, prefix_length=length, boundary=length)
        latest = path.stat()
        if (checked['partial'] or checked['complete_length'] != scanned['complete_length']
                or checked['complete_sha256'] != scanned['complete_sha256']
                or checked['source_identity'] != scanned['source_identity']
                or (latest.st_dev, latest.st_ino) != (source['device'], source['inode'])):
            raise Refusal('approval-not-captured')
        # The exclusive receipt is the cross-record consumption claim. A concurrent
        # consumer can never turn this same source event into a second decision.
        _check_transcript_deadline()
        if declined:
            # Same one-use claim as an approval; nothing is retained for a record to read.
            _claim_transcript(runs, context, secret)
            pending_path(runs, key).unlink()
            raise Refusal('declined')
        pending['capture'] = context
        pending['pasted'] = typed if typed is not None else message  # the set word, never a spelling
        _retain_used_round(runs, key, secret, pending)
        _claim_transcript(runs, context, secret)
        pending_path(runs, key).unlink()
        return pending, session
    except Refusal:
        raise
    except (OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        raise Refusal('approval-not-captured') from exc


def capture_events(runs: Path, session: str) -> list[dict]:
    """Read genuine capture events; old digest-only rows remain valid for exact pastes."""
    path = runs / 'prompts' / f'{hashlib.sha256(session.encode()).hexdigest()}.jsonl'
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    events = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get('session') == session and DIGEST_RE.fullmatch(str(row.get('prompt', ''))):
            events.append(row)
    return events


def question_path(runs: Path, session: str) -> Path:
    return runs / 'questions' / f'{hashlib.sha256(session.encode()).hexdigest()}.json'


@contextmanager
def _question_mutation(runs: Path, session: str):
    """Use the existing bounded native OS lease for this shared session marker."""
    import check_plan_completion as ck
    try:
        with ck._minor_os_lock(question_path(runs, session).with_suffix('.mutation.lock'), ck.Budget(3)):
            yield
    except ck.MinorConflict as exc:
        raise Refusal('pending-unreadable') from exc


def _unresolved_issued(runs: Path, secret: bytes, rows: list[dict]) -> list[dict]:
    """Keep every request unless its persisted signed native effect verifies."""
    import check_plan_completion as ck
    if ck._runs_dir().resolve() != runs.resolve():
        raise Refusal('pending-unreadable')
    kept = []
    budget = ck.Budget(10)
    for index, row in enumerate(rows):
        if budget.remaining() <= 0:
            return [*kept, *rows[index:]]

        if not isinstance(row, dict) or not hmac.compare_digest(str(row.get('mac', '')), _seal(secret, row)):
            raise Refusal('pending-unreadable')
        key = row.get('issuance', {}).get('key')
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', key):
            raise Refusal('pending-unreadable')
        path = runs / (key + '.json')
        try:
            info = path.lstat()
            if path.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400 or info.st_size > 1_048_576:
                raise Refusal('pending-unreadable')
            record = json.loads(path.read_text(encoding='utf-8'))
            if record.get('schema') == 1:
                if not callable(getattr(ck, 'resolve_plan_controller', None)) or not callable(getattr(ck, 'plan_owner_results', None)):
                    kept.append(row)
                    continue
                _context, record = ck.resolve_plan_controller(path, str(record.get('session_id') or ''),
                    budget_seconds=max(0.1, budget.remaining()))
                results = ck.plan_owner_results(_context, record, [row])
            else:
                _context, record = ck.resolve_minor_controller(path, str(record.get('session_id') or ''),
                    budget_seconds=budget.remaining(), minor_protocol=ck.MINOR_AMENDMENT_PROTOCOL,
                    execution_protocol=ck.MINOR_EXECUTION_PROTOCOL)
                results = ck._minor_module().continuation_owner_results(ck, record, [row])
            sidecar = path.with_name(path.stem + '.continuation.json')
            if sidecar.exists():
                from run_plan import _bounded_json
                frame = _bounded_json(sidecar)
                identity = 'native:' + key + ':' + row['nonce']
                if any(item.get('id') in {identity, identity + ':decision'}
                       for item in frame.get('disposition', {}).get('requests', [])):
                    kept.append(row)
                    continue  # Keep proof until its unsigned request has actually retired.
            if not results:
                kept.append(row)
        except (OSError, ValueError, TypeError, KeyError, ck.Malformed, ck._minor_module().ObservationUnavailable):
            kept.append(row)  # Unavailable observation never retires the request.
    return kept


def activate_question(runs: Path, key: str, secret: bytes, pending: dict) -> None:
    """Only one displayed short-answer challenge is active in a session.

    A render that replaces the round (another summary, another round, another record, or an
    output without one-word replies) forgets the display the session recorded: the user may
    now be looking at that render instead. Rendering the shown round again unchanged keeps it.
    """
    if not pending.get('session'):
        return
    if not pending.get('allow_short_reply') and pending.get('action') != 'resume':
        with _question_mutation(runs, str(pending['session'])):
            marker = _question_marker(runs, secret, str(pending['session']))
            if 'shown' in marker:
                del marker['shown']
                _write_question_marker(runs, secret, str(pending['session']), marker)
        return
    with _question_mutation(runs, str(pending['session'])):
        active = {'key': key, 'nonce': pending['nonce'], 'session': pending['session'],
                  'last_activation_at': _clock()}
        if pending.get('transcript_source') is not None:
            active['activated_at'] = _clock()
            try:
                previous = json.loads(question_path(runs, pending['session']).read_text(encoding='utf-8'))
                if (all(previous.get(name) == active[name] for name in ('key', 'nonce', 'session'))
                        and type(previous.get('activated_at')) in (int, float)
                        and hmac.compare_digest(str(previous.get('mac', '')), _seal(secret, previous))):
                    active['activated_at'] = previous['activated_at']
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        previous_marker = _question_marker(runs, secret, pending['session'])
        shown, summary = previous_marker.get('shown'), pending.get('chat_summary')
        if (isinstance(shown, dict) and isinstance(summary, str) and shown.get('key') == key
                and shown.get('nonce') == pending['nonce'] and shown.get('summary_sha256') == digest(summary)):
            active['shown'] = shown  # the same round with the same summary: still on the user's screen
        if previous_marker.get('issued_rounds'):
            active['issued_rounds'] = _unresolved_issued(runs, secret, previous_marker['issued_rounds'])
        if previous_marker.get('question_attempts'):
            active['question_attempts'] = previous_marker['question_attempts']
        _write_question_marker(runs, secret, pending['session'], active)


def _question_marker(runs: Path, secret: bytes, session: str) -> dict:
    """Read the existing sealed question marker without trusting caller flags."""
    path = question_path(runs, session)
    if not path.exists():
        return {}
    info = path.lstat()
    if path.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400 or info.st_size > 1_048_576:
        raise Refusal('pending-unreadable')
    value = json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(value, dict) or value.get('session') != session
            or not hmac.compare_digest(str(value.get('mac', '')), _seal(secret, value))):
        raise Refusal('pending-unreadable')
    return value


def _round_data(pending: dict, fallback: object = None) -> dict | None:
    """The render data of a sealed round, or None when its scope cannot be named.

    The blocker index of an answer comes from the sealed page, never from a caller.
    """
    scope = pending['page'].get('scope', {})
    label = scope.get('minor') if scope.get('kind') == 'minor' else scope.get('version') if scope.get('kind') == 'plan' else fallback
    if not isinstance(label, str) or not SCOPE_RE.fullmatch(label):
        return None
    blocker = pending['page'].get('blocker')
    index = blocker.get('index') if isinstance(blocker, dict) else None
    return approval_page.render_data(pending, scope=label, blocker=index if type(index) is int else None,
                                     display=(pending.get('render_context') or {}).get('display'))


ASCII_SPACE = ' \t\r\n\x0b\x0c'


def trimmed(text: str) -> str:
    """The one whitespace rule for a shown summary and a typed word, on every capture source.

    Only leading and trailing ASCII whitespace is removed, and a CRLF line ending reads as LF.
    Nothing inside the text is collapsed, so a no-break space, a zero-width character or a
    doubled space is a different text.
    """
    return text.replace('\r\n', '\n').strip(ASCII_SPACE)


def exact_digest(text: str) -> str:
    return hashlib.sha256(trimmed(text).encode('utf-8')).hexdigest()


# Markup that keeps text out of the rendered chat: a summary inside it was never seen.
_HIDING_MARKUP = re.compile(r'<!--|<details\b', re.IGNORECASE)
# What asks the user something: a question mark, or a word that requests an answer.
# A request word counts only as an imperative: at the start of a line, a sentence, a list item or
# after a colon ("Reply Yes.", "Waiting for you: answer the decision."). The same word inside a
# sentence ("any approving reply works") asks nothing; reading it as a question kept a round
# from ever counting as shown on 2026-12-14 (v4.15.30).
_ASKS = re.compile(
    r'[?\uff1f]|(?:^|[.!:;]\s+)\s*(?:[-*>]\s*|\d+[.)]\s*)?(?:please\s+)?(?:reply|type|answer|respond|say|confirm|approve)\b',
    re.IGNORECASE | re.MULTILINE)


def asks_question(text: object) -> bool:
    """True when a delivered message asks the user something (see `_ASKS`).

    Deliberately broad: a false positive only closes a display, so the round is shown again.
    """
    return isinstance(text, str) and _ASKS.search(text) is not None


def summary_shown(message: object, summary: object) -> bool:
    """True when a delivered message shows the round's summary and asks nothing else.

    The summary block must appear whole (`trimmed`, no inner change) and outside hiding
    markup. Text before or after it is allowed (v4.15.28) as long as it asks no question;
    the fixed request line (approval_page.WORD_REQUEST) counts only as a line of its own.
    """
    if not isinstance(message, str) or not isinstance(summary, str) or not trimmed(summary):
        return False
    text, block = trimmed(message), trimmed(summary)
    if block not in text or _HIDING_MARKUP.search(text):
        return False
    # Every copy of the summary is the round's own text. A placeholder keeps the line boundaries,
    # so the request line glued to the summary's last line is not read as a line of its own.
    lines = text.replace(block, '\x00').split('\n')
    rest = '\n'.join(line for line in lines if line.strip(ASCII_SPACE) != approval_page.WORD_REQUEST)
    return not asks_question(rest.replace('\x00', ''))


def observe_shown_round(runs: Path, secret: bytes, session: str, message: object) -> bool:
    """True when this turn end is the display of the session's active round (see `observe_shown_key`)."""
    return observe_shown_key(runs, secret, session, message) is not None


def observe_shown_key(runs: Path, secret: bytes, session: str, message: object) -> tuple[str, str] | None:
    """Record that a delivered turn-end message was the active round's summary block.

    Returns the (record key, round nonce) that was shown, or None.

    This is display evidence only: it grants nothing and consumes nothing. It is the one
    thing that lets a later prompt answer the round with a single word, at any later time.
    A later turn-end message that asks the user anything else (`asks_question`) forgets the
    display, so the round must be shown again before a word counts. A later turn that asks
    nothing (a hook-continued turn, a status line, no text) keeps it.

    The caller is the turn-end hook core, which passes the host's hook input. That input is
    not proof of origin: a process running as the same operating-system account can call
    the hook core with its own input, exactly as it can write the capture store (known gap
    DF-19, the same boundary as the legacy code-bearing lines).
    """
    if runner_launched() or not isinstance(session, str) or not session:
        return None
    # First, and outside the lock: a turn that asks something is sealed here, so if anything
    # below fails the sealed time alone makes every earlier display stale (`_display_marker`).
    # A turn that asks nothing seals nothing and so cannot close a display. A coarse clock can
    # repeat a reading, so a sealed time is always strictly after the previous one.
    prior = last_turn_end(runs, secret, session)
    ended = _clock()
    if prior is not None and math.isfinite(prior) and ended <= prior:
        ended = math.nextafter(prior, math.inf)
    asked = asks_question(message)
    if asked or prior is None or not math.isfinite(prior):
        record_turn_end(runs, secret, session, ended)
    with _question_mutation(runs, session):
        marker = _question_marker(runs, secret, session)
        if not marker:
            return None
        key, nonce = marker.get('key'), marker.get('nonce')
        shown = False
        if isinstance(key, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', key) and isinstance(nonce, str):
            path = pending_path(runs, key)
            if path.is_file() and not path.is_symlink():
                pending = _read_pending(path, secret)
                shown = (pending.get('session') == session and pending['nonce'] == nonce
                         and bool(pending.get('allow_short_reply')) and pending.get('summary_complete') is True
                         and summary_shown(message, pending.get('chat_summary')))
        if shown:
            record_turn_end(runs, secret, session, ended)
            marker['shown'] = {'key': key, 'nonce': nonce, 'at': ended,
                               'summary_sha256': digest(pending['chat_summary']), 'message_sha256': digest(message)}
        elif 'shown' not in marker or not asked:
            return None  # this turn asked nothing: an open display stays open
        else:
            del marker['shown']  # fail safe: this turn asked something else
        _write_question_marker(runs, secret, session, marker)
        return (key, nonce) if shown else None


def waiting_round(runs: Path, secret: bytes, session: str) -> tuple[str, dict] | None:
    """(record key, sealed round) of the session's newest unanswered one-word round, or None."""
    try:
        key = _question_marker(runs, secret, session).get('key')
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', key):
            return None
        path = pending_path(runs, key)
        if not path.is_file() or path.is_symlink():
            return None
        pending = _read_pending(path, secret)
    except (Refusal, OSError, ValueError, TypeError):
        return None
    if (pending.get('session') != session or not pending.get('allow_short_reply')
            or not isinstance(pending.get('chat_summary'), str)):
        return None
    return key, pending


def open_display(runs: Path, secret: bytes, session: str) -> tuple[str, str] | None:
    """(record key, round nonce) of the round that is shown and still answerable, or None."""
    found = waiting_round(runs, secret, session)
    if found is None or _display_marker(runs, found[0], secret, found[1], session) is None:
        return None
    return found[0], found[1]['nonce']


def observe_issued_request(runs: Path, key: str, secret: bytes, record: dict, message: object,
                           *, observer_session: str | None = None) -> bool:
    """Bind a delivered Stop response to a native review page or its summary block.

    Rendering, an attempted tool invocation and a bare approval line do not
    establish issuance. Unsupported provider evidence stays unsupported. This
    records reporting provenance only and never grants or consumes authority.
    """
    if not isinstance(message, str) or not message.strip():
        return False
    session = observer_session or str(record.get('session_id') or '')
    with _question_mutation(runs, session):
        path = pending_path(runs, key)
        if not path.is_file() or path.is_symlink():
            return False
        pending = _read_pending(path, secret)
        if not pending_matches_owner(pending, record, session):
            return False
        shown = isinstance(pending.get('chat_summary'), str) and normalize(pending['chat_summary']) in normalize(message)
        if not shown:
            # The whole page also counts; a round sealed without a summary has only this path.
            data = _round_data(pending, record.get('version'))
            if data is None:
                return False
            try:
                page = approval_page.render_page(data)
            except (approval_page.PageError, KeyError, TypeError, ValueError):
                return False
            if normalize(page) not in normalize(message):
                return False
        marker = _question_marker(runs, secret, session)
        issued = _unresolved_issued(runs, secret, marker.get('issued_rounds', []))
        if not isinstance(issued, list) or len(issued) > 64:
            raise Refusal('pending-unreadable')
        if any(row.get('nonce') == pending['nonce'] and row.get('issuance', {}).get('key') == key for row in issued):
            return True
        if len(issued) == 64:
            raise Refusal('pending-unreadable')  # Never silently discard an unresolved request.
        retained = dict(pending)
        retained['issuance'] = {'origin': 'host-stop-response', 'message_sha256': digest(message),
                                'observed_at': _clock(), 'key': key}
        retained['mac'] = _seal(secret, retained)
        marker.setdefault('key', key)
        marker.setdefault('nonce', pending['nonce'])
        marker['session'] = session
        marker['issued_rounds'] = [*issued, retained]
        marker['mac'] = _seal(secret, marker)
        if private_serialized_size(marker) > 1_048_576:
            raise Refusal('pending-unreadable')
        _write_private(question_path(runs, session), marker)
        return True


QUESTION_TOOLS = frozenset({'AskUserQuestion', 'AskQuestion', 'ask_question', 'cursor/ask_question',
                            'request_user_input', 'request_user_input_async'})

# Platform id -> (question tool name, receipt shape) for every platform whose question-box
# click records the decision: a `verifiable` row under the three-part bar in
# docs/policy/approval-click-capture.md, or an `accepted-risk` row the owner decided on.
# Every other platform keeps the typed word. This reviewed constant is the only authority:
# nothing reads the policy document or completion-levers.json at run time, and
# tests/validators/test_approval_click_capture.py fails when the three disagree. Adding a row
# needs its own maintainer decision.
#   claude: accepted risk, owner decision 2026-12-08 ("Let the click count"); see
#   docs/decisions/implemented/policy/2026-12-09-claude-code-question-click-records-approval.md.
CLICK_RECEIPTS: dict[str, tuple[str, str]] = {
    'claude': ('AskUserQuestion', 'post-tool-result-answers'),
}


def click_receipt(platform: object) -> tuple[str, str] | None:
    """The reviewed click receipt for a platform; an unknown platform has none."""
    return CLICK_RECEIPTS.get(platform) if isinstance(platform, str) else None


def _click_approval(runs: Path, key: str, secret: bytes, pending: dict, session: str) -> dict | None:
    """A sealed choice-box Approve for exactly this round, on a platform whose click counts.

    The answer was recorded by `observe_question_result` from the host's own tool result and
    sealed into the session's question marker. It counts only where `CLICK_RECEIPTS` names the
    round's platform with the same question tool, the round allows a one-word reply, and its
    summary was complete. A Decline, an "Other" answer and a pre-filled question never get here.
    """
    receipt = click_receipt(pending.get('platform'))
    if (receipt is None or not pending.get('allow_short_reply') or pending.get('summary_complete') is False
            or pending.get('session') not in {None, session}):
        return None
    marker = _question_marker(runs, secret, session)
    rows = marker.get('issued_rounds', []) if isinstance(marker, dict) else []
    for row in rows if isinstance(rows, list) else []:
        if (not isinstance(row, dict) or row.get('nonce') != pending.get('nonce')
                or row.get('issuance', {}).get('key') != key
                or not hmac.compare_digest(str(row.get('mac', '')), _seal(secret, row))):
            continue
        answer = row.get('decision_answer')
        if not isinstance(answer, dict) or answer.get('choice') != 'Approve' or not question_decision_valid(runs, row):
            continue
        source = answer.get('source') or {}
        if source.get('origin') != 'host-question-result' or source.get('tool') != receipt[0]:
            continue
        return {'source': 'host-question-click', 'platform': pending.get('platform'), 'tool': source['tool'],
                'call_id': source.get('call_id'), 'response_sha256': source.get('response_sha256'),
                'at': source.get('at'), 'session': session}
    return None


_ANSWER_FIELDS = ('answers', 'answer', 'response', 'selected', 'selection')


def _prefilled(value: object) -> bool:
    """True when a question tool input already carries an answer field."""
    if isinstance(value, str):
        try:
            value = json.loads(value) if len(value) <= 1_048_576 else None
        except ValueError:
            return True
    if not isinstance(value, dict):
        return True
    questions = value.get('questions') if isinstance(value.get('questions'), list) else []
    return any(name in row for row in (value, *(q for q in questions if isinstance(q, dict))) for name in _ANSWER_FIELDS)


def _question_payload(payload: dict) -> tuple[str, str, list[dict]] | None:
    """Accept only an actual host question call with a bounded, explicit handle."""
    tool = str(payload.get('tool_name', '')).removeprefix('functions.')
    call = payload.get('tool_use_id', payload.get('tool_call_id'))
    value = payload.get('tool_input')
    if tool not in QUESTION_TOOLS or not isinstance(call, str) or not 0 < len(call) <= 256 or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in call):
        return None
    if isinstance(value, str):
        if len(value) > 1_048_576:
            return None
        try:
            value = json.loads(value)
        except ValueError:
            return None
    questions = value.get('questions') if isinstance(value, dict) else None
    if (not isinstance(questions, list) or not 0 < len(questions) <= 3
            or any(not isinstance(question, dict) for question in questions)
            or len(canonical(questions)) > 1_048_576):
        return None
    return tool, call, questions


BOX_LABELS = (frozenset({'Approve', 'Decline'}), frozenset({'Approve', 'Decline', 'Other'}))


def _reviewed_question(pending: dict, question: dict, marker: dict) -> tuple[str, str] | None:
    """(question text, page digest) when a host box belongs to this exact round, else None.

    A box is bound by the one-line question the renderer built for this round, which
    carries the round id, and by the digest of the sealed page. Page text copied into the
    box is not evidence and is not needed. A box drawn by an older helper has no round id
    in its text; it still counts through its challenge field after the round was issued.
    """
    data = _round_data(pending)
    if data is None:
        return None
    try:
        scope = str(data['scope'])
        expected = approval_page.question_line(approval_page.question_effect(data), scope, pending['nonce'])
    except (approval_page.PageError, ValueError, KeyError, TypeError):
        return None
    text = next((question.get(field) for field in ('question', 'title', 'prompt')
                 if isinstance(question.get(field), str) and question[field].strip()), None)
    options = question.get('options')
    labels = [row.get('label') if isinstance(row, dict) else row for row in options] if isinstance(options, list) else []
    if (not isinstance(text, str) or any(not isinstance(label, str) for label in labels)
            or len(labels) != len(set(labels)) or frozenset(labels) not in BOX_LABELS):
        return None
    bound = normalize(expected) in normalize(text)
    if not bound:
        legacy = expected.rsplit(' (round ', 1)[0]
        prior = any(row.get('nonce') == pending['nonce'] and row.get('session') == pending['session']
                    for row in marker.get('issued_rounds', []))
        challenge = question.get('challenge') == pending['nonce'] or question.get('id') == 'native_' + pending['nonce']
        if not (normalize(legacy) in normalize(text) and prior and challenge):
            return None
    return text, hashlib.sha256(canonical(pending['page'])).hexdigest()


def _question_attempt(pending: dict, key: str, tool: str, call: str, index: int,
                      question: dict, marker: dict) -> dict | None:
    reviewed = _reviewed_question(pending, question, marker)
    if reviewed is None:
        return None
    text, page_hash = reviewed
    return {'key': key, 'round': pending, 'tool': tool, 'call_id': call, 'question_index': index,
            'question_sha256': digest(text), 'review_page_sha256': page_hash, 'observed_at': _clock()}


def _write_question_marker(runs: Path, secret: bytes, session: str, marker: dict) -> None:
    marker['session'] = session
    marker['mac'] = _seal(secret, marker)
    if private_serialized_size(marker) > 1_048_576:
        raise Refusal('pending-unreadable')
    _write_private(question_path(runs, session), marker)


def observe_question_attempt(runs: Path, key: str, secret: bytes, record: dict, payload: dict) -> bool:
    """Remember a host-observed attempt, never label it delivered or approved."""
    parsed = _question_payload(payload)
    if (runner_launched() or parsed is None or payload.get('hook_event_name') not in {'PreToolUse', 'preToolUse'}
            or not isinstance(payload.get('session_id'), str)):
        return False
    path = pending_path(runs, key)
    if not path.is_file() or path.is_symlink():
        return False
    pending = _read_pending(path, secret)
    if not pending_matches_owner(pending, record, payload['session_id']):
        return False
    tool, call, questions = parsed
    if _prefilled(payload.get('tool_input')):
        return False  # The model supplied an answer with the question: nothing was asked.
    with _question_mutation(runs, pending['session']):
        marker = _question_marker(runs, secret, pending['session'])
        if marker.get('issued_rounds'):
            marker['issued_rounds'] = _unresolved_issued(runs, secret, marker['issued_rounds'])
        attempts = marker.get('question_attempts', [])
        if not isinstance(attempts, list) or len(attempts) > 64:
            raise Refusal('pending-unreadable')
        fresh = []
        for index, question in enumerate(questions):
            attempt = _question_attempt(pending, key, tool, call, index, question, marker)
            if attempt is None:
                continue
            old = [row for row in attempts if (row['call_id'], row['question_index']) == (call, index)]
            if old:
                if any(old[0].get(field) != attempt[field] for field in ('key', 'round', 'tool', 'question_sha256', 'review_page_sha256')):
                    raise Refusal('pending-unreadable')
            else:
                fresh.append(attempt)
        if not fresh:
            return bool(any(row['call_id'] == call for row in attempts))
        if len(attempts) + len(fresh) > 64:
            raise Refusal('pending-unreadable')
        marker['question_attempts'] = [*attempts, *fresh]
        _write_question_marker(runs, secret, pending['session'], marker)
        return True


def _promote_question_answer(runs: Path, secret: bytes, marker: dict, attempt: dict,
                             choice: str, source: dict) -> bool:
    """A bound actual answer proves delivery, not a native permission grant."""
    pending = attempt['round']
    current = _read_pending(pending_path(runs, attempt['key']), secret)
    if (current['nonce'] != pending['nonce'] or canonical(current['page']) != canonical(pending['page'])
            or current.get('session') != pending.get('session')
            or not hmac.compare_digest(str(pending.get('mac', '')), _seal(secret, pending))):
        return False
    rows = _unresolved_issued(runs, secret, marker.get('issued_rounds', []))
    if not isinstance(rows, list) or len(rows) > 64:
        raise Refusal('pending-unreadable')
    existing = next((row for row in rows if row.get('nonce') == pending['nonce']
                     and row.get('issuance', {}).get('key') == attempt['key']), None)
    if existing and existing.get('decision_answer'):
        old = existing['decision_answer']
        return (old.get('choice') == choice and old.get('question_call_id') == attempt['call_id']
                and old.get('question_index') == attempt['question_index'])
    if existing is None and len(rows) == 64:
        raise Refusal('pending-unreadable')
    retained = dict(existing or pending)
    retained.setdefault('issuance', {'origin': 'host-question-answer', 'key': attempt['key'],
        'message_sha256': source.get('prompt_sha256', source.get('response_sha256')),
        'observed_at': source['at'], 'question_call_id': attempt['call_id']})
    retained['decision_answer'] = {'choice': choice, 'question_call_id': attempt['call_id'],
        'question_index': attempt['question_index'], 'question_sha256': attempt['question_sha256'],
        'review_page_sha256': attempt['review_page_sha256'], 'round_nonce': pending['nonce'], 'source': source}
    retained['mac'] = _seal(secret, retained)
    marker['issued_rounds'] = [row for row in rows if row is not existing] + [retained]
    marker['question_attempts'] = [row for row in marker.get('question_attempts', [])
        if (row['call_id'], row['question_index']) != (attempt['call_id'], attempt['question_index'])]
    _write_question_marker(runs, secret, pending['session'], marker)
    return True


def observe_question_reply(runs: Path, secret: bytes, session: str, prompt: str, capture: dict) -> bool:
    """Interpret only a whole genuine host reply envelope bound to a reviewed call.

    The original whole prompt remains the native capture. No synthetic Approve
    event is created and this observer never consumes an event or writes a run.
    """
    if runner_launched() or not isinstance(prompt, str) or len(prompt) > 1_048_576:
        return False
    matched = re.fullmatch(r'\s*<send_user_message_question_reply>\s*(.*?)\s*</send_user_message_question_reply>\s*', prompt, re.DOTALL)
    if matched is None:
        return False
    try:
        replies = json.loads(matched.group(1))
    except ValueError:
        return False
    if not isinstance(replies, list) or not 0 < len(replies) <= 3:
        return False
    if (capture.get('session') != session or capture.get('prompt') != digest(prompt)
            or capture not in capture_events(runs, session)):
        return False
    with _question_mutation(runs, session):
        marker = _question_marker(runs, secret, session)
        attempts = marker.get('question_attempts', [])
        chosen = []
        for reply in replies:
            if not isinstance(reply, dict) or set(reply) != {'questionItemId', 'question', 'answer'}:
                return False
            try:
                identity = json.loads(reply['questionItemId'])
            except (ValueError, TypeError):
                return False
            if (not isinstance(identity, list) or len(identity) != 3 or identity[0] != 'request_user_input_async'
                    or not isinstance(identity[1], str) or type(identity[2]) is not int
                    or not isinstance(reply['answer'], str) or reply['answer'] not in {'Approve', 'Decline'} or not isinstance(reply['question'], str)):
                return False
            matches = [row for row in attempts if (row['tool'], row['call_id'], row['question_index']) == tuple(identity)
                       and row['question_sha256'] == digest(reply['question'])]
            if len(matches) != 1:
                return False
            chosen.append((matches[0], reply['answer']))
        if len({(row[0]['call_id'], row[0]['question_index']) for row in chosen}) != len(chosen):
            return False
        for attempt, choice in chosen:
            source = {'origin': 'host-question-reply', 'session_id': session, 'prompt_sha256': capture['prompt'],
                      'event_id': capture['event_id'], 'at': capture['at']}
            if not _promote_question_answer(runs, secret, marker, attempt, choice, source):
                return False
        return bool(chosen)


def observe_question_result(runs: Path, key: str, secret: bytes, record: dict, payload: dict) -> bool:
    """Observe an explicitly answered post-tool result; pending acknowledgments do not count."""
    parsed = _question_payload(payload)
    if (runner_launched() or parsed is None or payload.get('hook_event_name') not in {'PostToolUse', 'postToolUse'}
            or not isinstance(payload.get('session_id'), str)):
        return False
    response = payload.get('tool_response', payload.get('tool_output'))
    try:
        response = json.loads(response) if isinstance(response, str) and len(response) <= 1_048_576 else response
    except ValueError:
        return False
    if not isinstance(response, dict) or len(canonical(response)) > 1_048_576:
        return False
    outcome = response.get('outcome')
    answered = outcome if isinstance(outcome, dict) else response
    if ((outcome is not None and (outcome.get('outcome') if isinstance(outcome, dict) else outcome) != 'answered')
            or payload.get('is_error') is True
            or any(answered.get(field) for field in ('cancelled', 'canceled', 'isError', 'is_error', 'error'))
            or answered.get('status') in {'cancelled', 'canceled', 'error', 'timeout', 'pending'}):
        return False
    answers = answered.get('answers')
    if not isinstance(answers, dict):
        return False  # Unsupported answer-list/option-ID formats stay explicit gaps.
    path = pending_path(runs, key)
    if not path.is_file() or path.is_symlink():
        return False
    pending = _read_pending(path, secret)
    if not pending_matches_owner(pending, record, payload['session_id']):
        return False
    tool, call, questions = parsed
    # The result may carry the user's answers in its tool input, so pre-filling is judged where the
    # question is asked (`observe_question_attempt` refuses it); only a call seen asked counts here.
    with _question_mutation(runs, pending['session']):
        marker = _question_marker(runs, secret, pending['session'])
        asked = {(row.get('call_id'), row.get('question_index')) for row in marker.get('question_attempts', [])
                 if isinstance(row, dict)}
        # A recorded answer removes its attempt; the same call seen again is still that asked question.
        asked |= {(row['decision_answer'].get('question_call_id'), row['decision_answer'].get('question_index'))
                  for row in marker.get('issued_rounds', [])
                  if isinstance(row, dict) and isinstance(row.get('decision_answer'), dict)}
        chosen = []
        for index, question in enumerate(questions):
            attempt = _question_attempt(pending, key, tool, call, index, question, marker)
            if attempt is None or (call, index) not in asked:
                continue  # Only a question the pre-tool hook saw asked, unanswered, can be answered.
            keys = [question.get(field) for field in ('id', 'header', 'question', 'title', 'prompt')]
            values = [answers[item] for item in keys if isinstance(item, str) and item in answers]
            if not values or any(not isinstance(value, str) or value not in {'Approve', 'Decline'} for value in values) or len(set(values)) != 1:
                return False
            chosen.append((attempt, values[0]))
        if len(chosen) > 1:
            return False  # One native round cannot receive contradictory duplicate questions.
        for attempt, choice in chosen:
            source = {'origin': 'host-question-result', 'session_id': pending['session'], 'tool': tool,
                      'call_id': call, 'response_sha256': digest(json.dumps(response, sort_keys=True)), 'at': _clock()}
            if not _promote_question_answer(runs, secret, marker, attempt, choice, source):
                return False
        return bool(chosen)


def question_decision_valid(runs: Path, pending: dict) -> bool:
    """UI evidence is descriptive only; native authority still requires its owner."""
    answer = pending.get('decision_answer')
    if not isinstance(answer, dict) or answer.get('choice') not in {'Approve', 'Decline'}:
        return False
    source = answer.get('source') or {}
    if (answer.get('round_nonce') != pending.get('nonce') or source.get('session_id') != pending.get('session')
            or not isinstance(answer.get('question_call_id'), str) or not answer['question_call_id']
            or type(answer.get('question_index')) is not int or not 0 <= answer['question_index'] < 3
            or any(not DIGEST_RE.fullmatch(str(answer.get(field, ''))) for field in ('question_sha256', 'review_page_sha256'))
            or type(source.get('at')) not in (int, float) or source['at'] < pending['rendered_at']):
        return False
    if source.get('origin') == 'host-question-reply':
        return any(event.get('event_id') == source.get('event_id') and event.get('prompt') == source.get('prompt_sha256')
            and event.get('at') == source['at'] for event in capture_events(runs, pending['session']))
    return (source.get('origin') == 'host-question-result' and source.get('tool') in QUESTION_TOOLS
            and source.get('call_id') == answer['question_call_id']
            and bool(DIGEST_RE.fullmatch(str(source.get('response_sha256', '')))))


def pending_native_reply(runs: Path, key: str, pending: dict) -> dict | None:
    """Observe an existing exact native reply without consuming or replaying it."""
    if not pending_path(runs, key).is_file():
        return None
    events = capture_events(runs, pending['session'])
    captured = captured_prompts(runs, pending['session'])
    if not any(at is not None and at < pending['rendered_at'] and digest_ not in pending['paste_digests']
               for digest_, at in captured):
        return None
    for event in reversed(events):
        exact = event['prompt'] in pending['paste_digests']
        if 'chat_summary' in pending:
            secret = run_secret(runs, create=False)
            short = bool(pending.get('allow_short_reply') and secret and reply_of(event) in APPROVE_REPLIES
                         and _shown_round(runs, key, secret, pending, pending['session'], events, event))
        else:
            short = bool(pending.get('allow_short_reply')
                         and event['prompt'] in LEGACY_DIGESTS
                         and event.get('question') == {'key': key, 'nonce': pending['nonce']})
        if (type(event.get('at')) in (int, float) and event['at'] >= pending['rendered_at']
                and (exact or short) and event_available(runs, pending['session'], event)):
            return host_capture_context(event, pending['session'])
    return None


def pending_matches_owner(pending: dict, record: dict, observer_session: str) -> bool:
    """An observer may see only its exact resume challenge before ownership changes."""
    return (pending.get('session') == observer_session
        and pending.get('page', {}).get('record_nonce') == record.get('nonce')
        and (observer_session == record.get('session_id') or pending.get('action') == 'resume'))


def resume_target(runs: Path, secret: bytes, session: str) -> tuple[str, dict] | None:
    """Discover a sealed draft target without treating render as delivery or authority."""
    marker = _question_marker(runs, secret, session)
    key = marker.get('key')
    if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', key):
        return None
    path = pending_path(runs, key)
    if not path.is_file() or path.is_symlink():
        return None
    pending = _read_pending(path, secret)
    if (pending.get('action') != 'resume' or pending.get('session') != session
            or pending.get('nonce') != marker.get('nonce')):
        return None
    return key, pending


def issued_requests(runs: Path, key: str, secret: bytes, record: dict,
                    *, observer_session: str | None = None) -> list[dict]:
    """Read current and authenticated historical requests, never borrow owner authority."""
    owner = str(record.get('session_id') or '')
    if not owner:
        return []
    if observer_session is None:
        path = pending_path(runs, key)
        if path.is_file() and not path.is_symlink():
            pending = _read_pending(path, secret)
            if pending.get('action') == 'resume' and pending.get('session') != owner:
                raise Refusal('observer-session-required')
    observer = observer_session or owner
    sessions = [observer]
    if observer == owner:
        for entry in record.get('continuations', []):
            prior = entry.get('from_session')
            if isinstance(prior, str) and prior not in sessions and continuation_ancestor_valid(runs, record, prior, owner):
                sessions.append(prior)
    result = []
    for session in sessions:
        marker = _question_marker(runs, secret, session)
        rows = marker.get('issued_rounds', [])
        if not isinstance(rows, list) or len(rows) > 64:
            raise Refusal('pending-unreadable')
        for row in rows:
            if not isinstance(row, dict) or not hmac.compare_digest(str(row.get('mac', '')), _seal(secret, row)):
                raise Refusal('pending-unreadable')
            issuance = row.get('issuance') or {}
            if (issuance.get('key') == key and issuance.get('origin') in {'host-stop-response', 'host-question-answer'}
                    and row.get('session') == session and row.get('page', {}).get('record_nonce') == record.get('nonce')
                    and (observer == owner or row.get('action') == 'resume')):
                result.append(row)
    return result


def _claim_event(runs: Path, session: str, event: dict) -> None:
    """Single consumption across records, including legacy captures with stable identity."""
    if event.get('_transcript_context') is not None:
        _claim_transcript(runs, event['_transcript_context'], (runs / '.secret').read_bytes())
        return
    identity = digest(json.dumps([session, event.get('event_id'), event.get('at'), event['prompt']]))
    path = runs / 'consumed-prompts' / f'{identity}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    restrict(path.parent, directory=True)
    try:
        with path.open('x', encoding='utf-8') as handle:
            json.dump({'session': session, 'event_id': event.get('event_id'), 'at': _clock()}, handle)
    except FileExistsError:
        raise Refusal('code-used') from None
    restrict(path, directory=False)


def host_capture_context(event: dict, session: str) -> dict:
    """Mode authority comes from parsed top-level host capture, never env or project config."""
    if event.get('_transcript_context') is not None:
        context = event['_transcript_context']
        if not capture_context_valid(context, session, event['prompt']):
            raise ValueError('invalid typed transcript instruction context')
        return context
    return {'origin': 'host-hook-capture', 'session_id': session,
            'permission_mode': event.get('permission_mode'), 'prompt_sha256': event['prompt'],
            'event_id': event.get('event_id'), 'at': event.get('at')}


# New claims reserve this physical serialized growth for capture, reply and bound
# session metadata. Historical receipts keep their existing provenance validation.
RECOVERY_MAX_BYTES = 1_048_576
RECOVERY_CAPTURE_GROWTH_BYTES = 65_536


def _capture_reservation(pending: dict) -> dict:
    value = dict(pending)
    value.pop('capture', None)
    value.pop('pasted', None)
    value['session'] = None
    return value


def _used_marker(runs: Path, key: str, secret: bytes, pending: dict) -> dict:
    """Build the same sealed retention payload before render and before claim."""
    retained = [row for row in used_recovery_rounds(runs, key, secret)
                if row['nonce'] != pending['nonce']
                and row.get('action') in RECOVERABLE_MINOR_ACTIONS
                and consumed_capture_valid(runs, row.get('capture'), row['rendered_at'])]
    if len(retained) >= 64:
        raise Refusal('recovery-capacity')
    recovery = dict(pending)
    recovery['mac'] = _seal(secret, recovery)
    used = {'action': pending['action'], 'code_sha256': digest(pending['code']),
            'used_at': int(_clock()), 'recovery': recovery, 'prior_recoveries': retained}
    completed = completed_resume_pointer(runs, key, secret)
    if completed is not None:
        used['completed_resume'] = completed
    used['mac'] = _seal(secret, used)
    return used


def _retain_used_round(runs: Path, key: str, secret: bytes, pending: dict) -> None:
    """Refuse before claim if retained evidence cannot fit; never truncate it."""
    used = _used_marker(runs, key, secret, pending)
    base = _used_marker(runs, key, secret, _capture_reservation(pending))
    physical_size = private_serialized_size(used)
    if (physical_size > RECOVERY_MAX_BYTES
            or physical_size - private_serialized_size(base) > RECOVERY_CAPTURE_GROWTH_BYTES):
        raise Refusal('recovery-capacity')
    _write_private(used_path(runs, key), used)


def _read_used_marker(path: Path, secret: bytes) -> dict:
    """Bound actual bytes read even if a file grows after its size check."""
    try:
        info = path.lstat()
        if path.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400 or info.st_size > RECOVERY_MAX_BYTES:
            raise Refusal('recovery-unreadable')
        with path.open('rb') as stream:
            raw = stream.read(RECOVERY_MAX_BYTES + 1)
        if len(raw) > RECOVERY_MAX_BYTES:
            raise Refusal('recovery-unreadable')
        used = json.loads(raw)
        if (not isinstance(used, dict) or (any(field in used for field in ('recovery', 'prior_recoveries', 'completed_resume'))
                and not hmac.compare_digest(str(used.get('mac', '')), _seal(secret, used)))):
            raise Refusal('recovery-unreadable')
        return used
    except FileNotFoundError:
        raise
    except (OSError, ValueError, TypeError) as exc:
        raise Refusal('recovery-unreadable') from exc


def used_recovery_rounds(runs: Path, key: str, secret: bytes) -> list[dict]:
    """Read bounded sealed recovery rounds; old replay markers remain compatible."""
    path = used_path(runs, key)
    try:
        used = _read_used_marker(path, secret)
        if 'recovery' not in used and 'prior_recoveries' not in used:
            return []  # Legacy replay marker has no reusable authority.
        if not hmac.compare_digest(str(used.get('mac', '')), _seal(secret, used)):
            raise Refusal('recovery-unreadable')
        prior = used.get('prior_recoveries', [])
        if not isinstance(prior, list) or len(prior) > 64:
            raise Refusal('recovery-unreadable')
        rows = ([used['recovery']] if isinstance(used.get('recovery'), dict) else []) + prior
        if len(rows) > 65 or len({row.get('nonce') for row in rows if isinstance(row, dict)}) != len(rows):
            raise Refusal('recovery-unreadable')
        for row in rows:
            if (not isinstance(row, dict) or not isinstance(row.get('page'), dict)
                    or not isinstance(row.get('nonce'), str)
                    or not isinstance(row.get('session'), str)
                    or not isinstance(row.get('paste_lines'), list) or not row['paste_lines']
                    or not all(isinstance(line, str) for line in row['paste_lines'])
                    or not isinstance(row.get('paste_digests'), list) or not row['paste_digests']
                    or not all(isinstance(value, str) and DIGEST_RE.fullmatch(value) for value in row['paste_digests'])
                    or not hmac.compare_digest(str(row.get('mac', '')), _seal(secret, row))
                    or not hmac.compare_digest(str(row.get('code', '')), compute_code(secret, row['page'], row['nonce']))):
                raise Refusal('recovery-unreadable')
        return rows
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise Refusal('recovery-unreadable') from exc


@_transcript_operation
@_round_transaction
def recover_consumed_round(runs: Path, key: str, secret: bytes | None, *, action: str,
                           live_page: dict, session: str, required_session: str | None = None,
                           pasted_line: str | None = None, ancestor_record: dict | None = None,
                           allowed_cwds: set[str] | None = None,
                           historical_cwds: set[str] | None = None,
                           recovery_condition: dict | None = None) -> tuple[dict, str] | None:
    """Finish only an identical already-consumed owner operation; never claim again.

    Opting-in native owners retain their full context checks and lease. Ordinary consume() deliberately continues rejecting replayed approval lines.
    """
    if runner_launched():
        raise Refusal('runner-launched')
    if action not in RECOVERABLE_MINOR_ACTIONS:
        raise Refusal('recovery-not-supported')
    if secret is None:
        return None
    rows = [row for row in used_recovery_rounds(runs, key, secret) if row.get('action') == action
            and consumed_capture_valid(runs, row.get('capture'), row.get('rendered_at'))]
    if not rows:
        return None
    path = pending_path(runs, key)
    if path.exists():
        current = _read_pending(path, secret)
        if current['nonce'] not in {row['nonce'] for row in rows}:
            return None  # A newer genuine round uses ordinary consumption, never recovery.
    exact = [row for row in rows if canonical(row['page']) == canonical(live_page)]
    if not exact:
        raise Refusal('page-changed')
    pending = exact[0]
    bound = pending.get('session')
    if session == 'auto':
        session = required_session or str(bound or '')
    context = pending.get('capture') or {}
    if not session or not bound or context.get('session_id') != bound or (required_session and required_session != session):
        raise Refusal('session-mismatch')
    if bound != session:
        if (action not in {'add-class', 'supplement-v415-authority'} or ancestor_record is None or required_session != session
                or not allowed_cwds or not continuation_ancestor_valid(runs, ancestor_record, bound, session)):
            raise Refusal('session-mismatch')
        try:
            current = current_host_context(runs, ancestor_record, allowed_cwds, historical_cwds=historical_cwds)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise Refusal('approval-not-captured') from exc
        if not full_access_authorization(ancestor_record, current):
            raise Refusal('approval-not-captured')
    if action == 'resume':
        if recovery_condition is None or pending.get('recovery_condition') != recovery_condition:
            raise Refusal('recovery-condition-changed')
        if not claimed_resume_context_valid(runs, pending, allowed_cwds or set()):
            raise Refusal('recovery-context-changed')
    wanted = set(pending.get('paste_digests', []))
    if pending.get('allow_short_reply') and pending.get('pasted') in signed_reply_texts():
        wanted.add(digest(pending['pasted']))
    if context.get('prompt_sha256') not in wanted:
        raise Refusal('approval-not-captured')
    proof = context.get('transcript_proof')
    if proof is not None and any(proof.get(field) != expected for field, expected in {
            'key': key, 'round_nonce': pending['nonce'], 'action': action,
            'page_sha256': hashlib.sha256(canonical(live_page)).hexdigest(), 'rendered_at': pending['rendered_at']}.items()):
        raise Refusal('approval-not-captured')
    if pasted_line is not None and normalize(pasted_line) not in {
            normalize(line) for line in [*pending['paste_lines'], pasted(pending)]}:
        raise Refusal('approval-not-captured')
    if context.get('origin') != 'codex-host-transcript':
        # A legacy global hook receipt does not prove which owner claimed it.
        # Keep historical validation and the unresolved request; never infer ownership.
        raise Refusal('recovery-claim-owner-unavailable')
    if path.exists():
        current = _read_pending(path, secret)
        if current['nonce'] != pending['nonce']:
            raise Refusal('code-superseded')
        path.unlink()  # The claim already exists; only the same retained round may be removed.
    return pending, session


def completed_resume_pointer(runs: Path, key: str, secret: bytes) -> dict | None:
    """A bounded pointer identifies an already-verified resume in signed native history."""
    used_recovery_rounds(runs, key, secret)
    path = used_path(runs, key)
    try:
        used = _read_used_marker(path, secret)
    except FileNotFoundError:
        return None
    value = used.get('completed_resume')
    if value is None:
        return None
    if (not hmac.compare_digest(str(used.get('mac', '')), _seal(secret, used))
            or not isinstance(value, dict) or set(value) != {'round_nonce', 'record_nonce', 'page_sha256', 'capture_sha256', 'session', 'sequence'}
            or not re.fullmatch(r'[0-9a-f]{32}', str(value.get('round_nonce')))
            or not all(isinstance(value.get(field), str) and value[field] for field in ('record_nonce', 'session'))
            or not all(DIGEST_RE.fullmatch(str(value.get(field))) for field in ('page_sha256', 'capture_sha256'))
            or type(value.get('sequence')) is not int or value['sequence'] < 1):
        raise Refusal('recovery-unreadable')
    return value


@_round_transaction
def retire_used_recovery(runs: Path, key: str, secret: bytes, pending: dict, *, resume_sequence: int | None = None) -> None:
    """Drop one recovery only after the native owner freshly verifies saved success."""
    rows = used_recovery_rounds(runs, key, secret)
    if not any(row['nonce'] == pending['nonce'] and row == pending for row in rows):
        return
    path = used_path(runs, key)
    used = _read_used_marker(path, secret)
    if pending['action'] == 'resume':
        if type(resume_sequence) is not int or resume_sequence < 1:
            raise Refusal('recovery-unreadable')
        previous = completed_resume_pointer(runs, key, secret)
        if (previous is None or previous['record_nonce'] != pending['page']['record_nonce']
                or previous['sequence'] <= resume_sequence):
            used['completed_resume'] = {'round_nonce': pending['nonce'], 'record_nonce': pending['page']['record_nonce'],
                'page_sha256': hashlib.sha256(canonical(pending['page'])).hexdigest(),
                'capture_sha256': hashlib.sha256(canonical(pending['capture'])).hexdigest(),
                'session': pending['session'], 'sequence': resume_sequence}
    if isinstance(used.get('recovery'), dict) and used['recovery']['nonce'] == pending['nonce']:
        used.pop('recovery')
    used['prior_recoveries'] = [row for row in used.get('prior_recoveries', []) if row['nonce'] != pending['nonce']]
    used['mac'] = _seal(secret, used)
    _write_private(path, used)
    current_path = pending_path(runs, key)
    if current_path.exists():
        current = _read_pending(current_path, secret)
        if current['nonce'] == pending['nonce'] and current['page'] == pending['page']:
            current_path.unlink()


def consumed_issued_request(runs: Path, key: str, secret: bytes, pending: dict) -> dict | None:
    """A consumed round is internal owner work, never another manual paste."""
    for recovery in used_recovery_rounds(runs, key, secret):
        if (all(recovery.get(field) == pending.get(field) for field in ('session', 'nonce', 'action', 'page', 'rendered_at'))
                and consumed_capture_valid(runs, recovery.get('capture'), pending['rendered_at'])):
            return recovery['capture']
    return None


def consumed_capture_valid(runs: Path, context: object, rendered_at: object) -> bool:
    """Check retained host provenance against its persistent single-consumption receipt."""
    if isinstance(context, dict) and context.get('origin') == 'codex-host-transcript':
        return _transcript_receipt_valid(runs, context, rendered_at)
    fields = {"origin", "session_id", "permission_mode", "prompt_sha256", "event_id", "at"}
    if (not isinstance(context, dict) or set(context) != fields or context["origin"] != "host-hook-capture"
            or not isinstance(context["session_id"], str) or not context["session_id"]
            or not DIGEST_RE.fullmatch(str(context["prompt_sha256"]))):
        return False
    at = context["at"]
    if (type(at) not in (int, float) or type(rendered_at) not in (int, float)
            or not float("-inf") < at < float("inf") or not float("-inf") < rendered_at < float("inf")
            or at < rendered_at):
        return False
    session = context["session_id"]
    for event in capture_events(runs, session):
        if host_capture_context(event, session) != context:
            continue
        identity = digest(json.dumps([session, event.get("event_id"), event.get("at"), event["prompt"]]))
        try:
            receipt = json.loads((runs / "consumed-prompts" / (identity + ".json")).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return isinstance(receipt, dict) and receipt.get("session") == session and receipt.get("event_id") == event.get("event_id")
    return False


def append_continuation(record: dict, pending: dict, session: str, *, retain_hook: bool = False) -> None:
    """Retain original consent while authenticating a new native owning-session binding."""
    context = pending.get('capture')
    if not record.get('continuations') and not retain_hook and (not isinstance(context, dict) or context.get('origin') != 'codex-host-transcript'):
        return
    if not capture_context_valid(context, session):
        raise ValueError('continuation requires retained native capture provenance')
    record['continuation_format'] = 1
    record.setdefault('continuations', []).append({
        'from_session': record['session_id'], 'to_session': session, 'record_nonce': record['nonce'],
        'page': pending['page'], 'round_nonce': pending['nonce'], 'capture': context,
        'rendered_at': pending['rendered_at']})


def retain_transcript_decision(record: dict, pending: dict) -> bool:
    """Sign source participation for decisions whose legacy state was otherwise unsigned."""
    context = pending.get('capture')
    if not isinstance(context, dict) or context.get('origin') != 'codex-host-transcript':
        return False
    if not capture_context_valid(context):
        raise ValueError('decision requires typed native capture provenance')
    entry = {'record_nonce': record['nonce'], 'action': pending['action'], 'page': pending['page'],
             'round_nonce': pending['nonce'], 'rendered_at': pending['rendered_at'],
             'session_id': context['session_id'], 'capture': context}
    history = record['approvals'].setdefault('transcript_decisions', [])
    if history and history[-1] == entry:
        return False
    history.append(entry)
    return True


def transcript_decisions_valid(record: dict) -> bool:
    approvals = record.get('approvals') or {}
    if not isinstance(approvals, dict):
        return False
    if 'transcript_decisions' not in approvals:
        return True
    entries = approvals['transcript_decisions']
    if not isinstance(entries, list) or not entries:
        return False
    seen = set()
    for entry in entries:
        if (not isinstance(entry, dict) or set(entry) != {'record_nonce', 'action', 'page', 'round_nonce',
                'rendered_at', 'session_id', 'capture'} or entry['record_nonce'] != record.get('nonce')
                or not isinstance(entry['page'], dict) or entry['page'].get('action') != entry['action']
                or not capture_context_valid(entry['capture'], entry['session_id'])
                or entry['capture']['origin'] != 'codex-host-transcript'):
            return False
        context, proof = entry['capture'], entry['capture']['transcript_proof']
        page_nonce = entry['page'].get('record_nonce')
        nonce_bound = (entry['record_nonce'] == entry['round_nonce'] if entry['action'] == 'create' else
                       entry['record_nonce'] in page_nonce.split(',') if entry['action'] == 'retire' and isinstance(page_nonce, str) else
                       entry['record_nonce'] == page_nonce)
        if (proof['action'] != entry['action'] or proof['round_nonce'] != entry['round_nonce']
                or proof['rendered_at'] != entry['rendered_at']
                or proof['page_sha256'] != hashlib.sha256(canonical(entry['page'])).hexdigest()
                or not nonce_bound or context['event_id'] in seen):
            return False
        seen.add(context['event_id'])
    return True


def transcript_records_present(record: dict) -> bool:
    """Only recognized strict provenance locations activate the new signing domain."""
    approvals = record.get('approvals') or {}
    if not isinstance(approvals, dict):
        return False
    candidates = [approvals.get('authorization_context')]
    for name, field in (('continuations', 'capture'),):
        candidates.extend(entry.get(field) for entry in record.get(name, []) if isinstance(entry, dict))
    candidates.extend(entry.get('capture') for entry in approvals.get('transcript_decisions', []) if isinstance(entry, dict))
    candidates.extend(entry.get('current_host_context') for entry in approvals.get('policy_adoptions', []) if isinstance(entry, dict))
    classes = approvals.get('classes', [])
    if isinstance(classes, list):
        candidates.extend(entry['added'].get('authorization_context')
                          for entry in classes if isinstance(entry, dict) and isinstance(entry.get('added'), dict))
    histories = [record.get('minor_amendments', []), record.get('minor_execution_permissions', []), record.get('member_checkpoint_reconciliations', [])]
    member_fields = ('historical_scope_supplements', 'manifest_coordinator_permissions', 'v415_coordinator_permissions',
                     'v415_ci_read_corrections', 'member_read_corrections', 'member_path_permissions', 'implementation_withdrawals')
    for member in [*record.get('members', []), *record.get('minor_amendment_members', [])]:
        if isinstance(member, dict):
            histories.extend(member.get(name, []) for name in member_fields)
    for history in histories:
        if isinstance(history, list):
            candidates.extend(entry['accepted'].get('authorization_context') for entry in history
                              if isinstance(entry, dict) and isinstance(entry.get('accepted'), dict))
    return any(capture_context_valid(value) and value['origin'] == 'codex-host-transcript' for value in candidates)


def continuation_history_valid(record: dict) -> bool:
    present = ('continuation_format' in record, 'continuations' in record)
    if not any(present):
        return True
    if (not all(present) or type(record['continuation_format']) is not int or record['continuation_format'] != 1
            or not isinstance(record['continuations'], list) or not record['continuations']):
        return False
    previous = None
    seen = set()
    rebinds = (record.get('approvals') or {}).get('mode_authorizations') or []
    for index, entry in enumerate(record['continuations']):
        previous = rebind_owner(previous, rebinds, index)
        if index and previous is None:
            return False
        if (not isinstance(entry, dict) or set(entry) != {'from_session', 'to_session', 'record_nonce',
                'page', 'round_nonce', 'capture', 'rendered_at'}
                or not all(isinstance(entry[name], str) and entry[name] for name in ('from_session', 'to_session'))
                or entry['record_nonce'] != record.get('nonce')
                or not isinstance(entry['page'], dict) or entry['page'].get('action') not in ('resume', 'rebind')
                or entry['page'].get('record_nonce') != record.get('nonce')
                or not re.fullmatch(r'[0-9a-f]{32}', str(entry['round_nonce']))
                or not capture_context_valid(entry['capture'], entry['to_session'])
                or type(entry['rendered_at']) not in (int, float)
                or type(entry['capture']['at']) not in (int, float)
                or not float('-inf') < entry['rendered_at'] <= entry['capture']['at'] < float('inf')
                or (previous is not None and entry['from_session'] != previous)):
            return False
        context = entry['capture']
        identity = (context['origin'], context['event_id'], context['at'], context['prompt_sha256'])
        if identity in seen:
            return False
        seen.add(identity)
        if context['origin'] == 'codex-host-transcript':
            proof = context['transcript_proof']
            if (proof['action'] != entry['page']['action'] or proof['round_nonce'] != entry['round_nonce']
                    or proof['page_sha256'] != hashlib.sha256(canonical(entry['page'])).hexdigest()
                    or proof['rendered_at'] != entry['rendered_at']):
                return False
        previous = entry['to_session']
    previous = rebind_owner(previous, rebinds, len(record['continuations']))
    return previous == record.get('session_id')


def continuation_ancestor_valid(runs: Path, record: dict, from_session: str, to_session: str) -> bool:
    """Verify signed minor ancestry and every consumed resume, without granting authority.

    Callers still resolve the full native operational record and current context before executing an operation.
    """
    try:
        import check_plan_completion as ck
    except ImportError:
        return False
    try:
        secret = ck._secret(create=False)
        if (record.get('schema') not in (1, 2) or not from_session or to_session != record.get('session_id')
                or runs.resolve() != ck._runs_dir().resolve() or secret is None
                or not hmac.compare_digest(str(record.get('approvals_hmac', '')), ck._sign(record, secret,
                    minor_protocol=ck.MINOR_AMENDMENT_PROTOCOL, execution_protocol=ck.MINOR_EXECUTION_PROTOCOL))
                or not continuation_history_valid(record)):
            return False
        if record['schema'] == 1:
            ctx = ck.Context(str(Path(record['repo_root']) / record['plan']), ck.Budget(15))
            loaded = ck.load_record(ctx, None)
            if loaded.record is None or canonical(loaded.record) != canonical(record):
                return False
            scope = {'kind': 'plan', 'plan': ctx.rel, 'version': ctx.version}
        else:
            scope = {'kind': 'minor', 'minor': record.get('minor')}
        found = False
        for entry in record.get('continuations', []):
            if (entry['page'].get('scope') != scope
                    or not consumed_capture_valid(runs, entry['capture'], entry['rendered_at'])):
                return False
            if entry['from_session'] == from_session:
                found = True
        return from_session == to_session or (found and bool(record.get('continuations'))
            and record['continuations'][-1]['to_session'] == to_session)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, ck.Malformed):
        return False


def check_continuation_write(runs: Path, previous: dict, record: dict) -> None:
    """Every writer preserves the authenticated ordered prefix; only a consumed resume appends."""
    old, new = previous.get('continuations', []), record.get('continuations', [])
    if (not continuation_history_valid(record) or not isinstance(old, list)
            or not isinstance(new, list) or new[:len(old)] != old or len(new) not in (len(old), len(old) + 1)
            or (old and record.get('continuation_format') != previous.get('continuation_format'))):
        raise ValueError('continuation history must remain an unchanged ordered prefix')
    if len(new) == len(old) + 1:
        entry = new[-1]
        if (entry['from_session'] != previous.get('session_id')
                or not consumed_capture_valid(runs, entry['capture'], entry['rendered_at'])):
            raise ValueError('continuation append lacks its genuine consumed decision')
    elif old and record.get('session_id') != previous.get('session_id'):
        raise ValueError('session rebinding requires append-only continuation provenance')
    old_decisions = (previous.get('approvals') or {}).get('transcript_decisions', [])
    new_decisions = (record.get('approvals') or {}).get('transcript_decisions', [])
    if (not transcript_decisions_valid(record) or not isinstance(old_decisions, list)
            or new_decisions[:len(old_decisions)] != old_decisions
            or len(new_decisions) not in (len(old_decisions), len(old_decisions) + 1)):
        raise ValueError('native transcript decision history must remain append-only')
    if len(new_decisions) > len(old_decisions):
        entry = new_decisions[-1]
        if not consumed_capture_valid(runs, entry['capture'], entry['rendered_at']):
            raise ValueError('native transcript decision lacks its genuine consumption receipt')


def _record_host_binding(record: dict) -> dict:
    if not continuation_history_valid(record) or not transcript_decisions_valid(record):
        raise ValueError('native transcript provenance is invalid')
    session = record.get('session_id')
    original = (record.get('approvals') or {}).get('authorization_context') or {}
    candidates = [original, *(entry['capture'] for entry in record.get('continuations', [])),
                  *(entry['capture'] for entry in (record.get('approvals') or {}).get('transcript_decisions', []))]
    candidates = [value for value in candidates if isinstance(value, dict) and value.get('session_id') == session]
    return max(candidates, key=lambda value: _timestamp(value.get('at', 0))) if candidates else original


@_transcript_operation
def _transcript_current_context(runs: Path, context: dict, allowed_cwds: set[str]) -> dict:
    proof = context['transcript_proof']
    if not consumed_capture_valid(runs, context, proof['rendered_at']):
        raise ValueError('retained transcript proof is unavailable')
    source = proof['source']
    path = _transcript_path(Path(source['path']), context['session_id'])
    info = path.stat()
    scanned = _read_transcript(path, context['session_id'], allowed_cwds,
                               prefix_length=source['prefix_length'], selected_offset=proof['event_offset'])
    selected = scanned['selected_event']
    current = scanned['current']
    if (scanned['partial'] or (info.st_dev, info.st_ino) != (source['device'], source['inode'])
            or scanned['source_identity'] != (source['device'], source['inode'])
            or scanned['complete_length'] < source['prefix_length']
            or scanned['anchored_prefix_sha256'] != source['prefix_sha256']
            or selected is None or selected['sha256'] != proof['event_sha256']
            or selected['prompt_sha256'] != context['prompt_sha256'] or current['permission_mode'] != 'bypassPermissions'):
        raise ValueError('current transcript no longer establishes full-access authority')
    return {**context, **current}

def full_access_authorization(record: dict, context: dict | None = None) -> bool:
    """The caller must first verify the signed run; legacy records default conservative."""
    if context is None and (record.get('continuations') or (record.get('approvals') or {}).get('transcript_decisions')):
        context = _record_host_binding(record)
    context = context if context is not None else record.get('approvals', {}).get('authorization_context') or {}
    return (context.get('origin') in {'host-hook-capture', 'codex-host-transcript'}
            and context.get('permission_mode') == 'bypassPermissions'
            and context.get('session_id') == record.get('session_id'))


def validate_policy(value: object) -> dict:
    """An explicit, reviewable policy cannot add destinations, members or spending caps."""
    if not isinstance(value, dict) or not set(value) <= {'corrections', 'planned_actions', 'correction_paths'}:
        raise ValueError('policy holds corrections, correction_paths and planned_actions only')
    if value.get('corrections') not in (None, 'within-approved-scope'):
        raise ValueError('unknown correction policy')
    actions = value.get('planned_actions', [])
    if not isinstance(actions, list):
        raise ValueError('planned_actions must be a list')  # noqa: TRY004 - malformed JSON uses one controlled validation error
    correction_paths = value.get('correction_paths', [])
    if not isinstance(correction_paths, list):
        raise ValueError('correction_paths must be a list')  # noqa: TRY004 - malformed JSON uses one controlled validation error
    checks = [*actions, *([{'class': 'ask-first:correction', 'paths': correction_paths}] if correction_paths else [])]
    for item in checks:
        if not isinstance(item, dict) or set(item) != {'class', 'paths'}:
            raise ValueError('a planned action needs class and paths')
        name, paths = item['class'], item['paths']
        if not isinstance(name, str) or not (name == 'ci-security-change' or re.fullmatch(r'ask-first:[a-z][a-z0-9-]*', name)):
            raise ValueError('unsupported planned action class')
        if not isinstance(paths, list) or not paths:
            raise ValueError('a planned action needs literal repository paths')
        for path in paths:
            if (not isinstance(path, str) or not path or '\\' in path or ':' in path
                    or path.startswith('/') or any(part in {'', '.', '..'} for part in path.split('/'))
                    or any(char in path for char in '*?[')):
                raise ValueError('planned paths must be literal relative repository paths')
    return {'corrections': value.get('corrections'), 'planned_actions': actions, 'correction_paths': correction_paths}


# --------------------------------------------------------------------------- approval-mode authority
# One function decides ask, proceed or stop for an approval action from the generated table
# (APPROVAL_MODE_TABLE, owned by docs/policy/approval-modes.json). The strictest of the action
# row, the blocker-category row, the mode copied into the signed run record and the current
# mode wins (`stop` over `ask` over `proceed`). Full access is an input to the existing
# correction policy, not a second gate: in `manual` the table says `ask` even in full access.

_STRICT = {'proceed': 0, 'ask': 1, 'stop': 2}
ABOVE_BASELINE_CLASSES = frozenset({'spend', 'unattended-with-bypass', 'defer-gaps', 'carry-gaps',
                                    'gap-migration', 'archive-minor', 'minor-close-pr'})


class Decision(dict):
    """`result` is ask, proceed or stop; `reason` is a fixed id; `mode` is the governing mode."""

    @property
    def result(self) -> str:
        return self['result']

    @property
    def reason(self) -> str:
        return self['reason']

    @property
    def mode(self) -> str:
        return self['mode']


def _strictest(*values: str) -> str:
    return max(values, key=_STRICT.__getitem__)


def _cell(row: dict, mode: str, holds: bool | None) -> tuple[str, bool]:
    """The row's value for a mode, and whether an unmet condition decided it."""
    value = row[mode]
    if 'condition' not in row or holds is True:
        return value, False
    fallback = row.get('otherwise', {}).get(mode)
    if fallback is None:
        fallback = value if value != 'proceed' else ('stop' if mode == 'full-auto' else 'ask')
    return _strictest(value, fallback), True


def mode_from_record(record: dict) -> str | None:
    """The mode copied into a signed run record at `record create`, or None for an older record."""
    stored = (record.get('approvals') or {}).get('approval_mode')
    value = stored.get('value') if isinstance(stored, dict) else None
    return value if value in ('manual', 'auto', 'full-auto') else None


def no_user_pause(record: dict) -> bool:
    """A pause the user recorded is never undone by a mode; a mode-authorized pause may be.

    A pause counts as mode-authorized only when the signed `mode_authorizations` list holds a
    matching entry, so the unsigned `pause` field cannot claim that origin on its own.
    """
    pause = record.get('pause')
    if pause is None:
        return True
    if not isinstance(pause, dict) or pause.get('origin') != 'mode-authorized':
        return False
    entries = (record.get('approvals') or {}).get('mode_authorizations')
    return isinstance(entries, list) and any(
        isinstance(entry, dict) and entry.get('action') == 'pause' and entry.get('origin') == 'mode-authorized'
        and entry.get('at') == pause.get('at') for entry in entries)


def paths_within(paths: object, approved: object) -> bool | None:
    """True when every requested path is already approved; None when either side cannot be read."""
    if (not isinstance(paths, (list, tuple, set)) or not paths or not isinstance(approved, (list, tuple, set))
            or not all(isinstance(item, str) for item in (*paths, *approved))):
        return None
    return set(paths) <= set(approved)


def named_in_plan(record: dict, approval_class: str, paths: object) -> bool | None:
    """True when the approved plan named this action with exact literal paths that cover the request."""
    try:
        policy = validate_policy((record.get('approvals') or {}).get('autonomy_policy') or {})
    except ValueError:
        return None
    planned = [item for item in policy['planned_actions'] if item['class'] == approval_class]
    if not planned:
        return False
    if not isinstance(paths, (list, tuple)) or not paths or not all(isinstance(path, str) for path in paths):
        return None
    return set(paths) <= {path for item in planned for path in item['paths']}


def baseline_limits_only(classes: object) -> bool | None:
    """True when the plan declares no approval class beyond the catalog baseline."""
    if not isinstance(classes, (list, tuple, set)) or not all(isinstance(item, str) for item in classes):
        return None
    return not (set(classes) & ABOVE_BASELINE_CLASSES)


def authority(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,
              host: str | None = None, env: dict | None = None, mode: object = None) -> Decision:
    """Decide ask, proceed or stop for `action` (and its blocker `category`, when it answers one).

    `facts` maps condition ids to True, False or None (None cannot be evaluated and falls to the
    stricter result). `mode` lets a caller pass an already-read `approval_mode.Mode`.
    """
    facts = facts or {}
    table = APPROVAL_MODE_TABLE
    if mode is None:
        try:
            import approval_mode  # installed as a sibling in ~/.nexus-hub/scripts/
            mode = approval_mode.effective(host, os.environ if env is None else env)
        except Exception:  # noqa: BLE001 - an unprovable mode is manual, never a crash
            mode = None
    current = getattr(mode, 'value', None)
    proven = current in ('manual', 'auto', 'full-auto')
    modes = [current if proven else table['fallback']]
    stored = mode_from_record(record or {})
    if stored is not None:
        modes.append(stored)
    row = table['actions'].get(action)
    cat = table['categories'].get(category) if category else None
    if row is None or (category and cat is None):
        return Decision(result='ask', reason='unknown-action' if row is None else 'unknown-category', mode=modes[0])
    cells = []
    for item in modes:
        for label, source in (('action', row), ('category', cat)):
            if source is not None:
                holds = facts.get(source['condition']) if 'condition' in source else None
                value, unmet = _cell(source, item, holds)
                cells.append((value, f"{label}-condition-unmet:{source['condition']}" if unmet else f'{label}-table', item))
    result = _strictest(*(cell[0] for cell in cells))
    if result == 'stop' and modes[0] == 'manual':
        result = 'ask'  # manual always asks; a stop belongs to a mode that is in force now, not only to the record's
    _, reason, governing = next(cell for cell in cells if cell[0] == result)
    if not proven:
        reason = 'mode-not-proven'  # the table already ran as manual; say why
    return Decision(result=result, reason=reason, mode=governing)


def detect_host(env: dict | None = None) -> str | None:
    """The host key the guard covers (`claude`) when this process runs under it, else None."""
    env = os.environ if env is None else env
    return 'claude' if env.get('CLAUDECODE') else None


def current_mode(env: dict | None = None, host: str | None = None) -> object | None:
    """The effective approval mode, or None when it cannot be read (the caller then acts as manual)."""
    env = dict(os.environ if env is None else env)
    try:
        import approval_mode  # installed as a sibling in ~/.nexus-hub/scripts/
        return approval_mode.effective(host if host is not None else detect_host(env), env)
    except Exception:  # noqa: BLE001 - an unreadable store is manual, never a crash
        return None


def mode_snapshot(env: dict | None = None) -> dict:
    """What `record create` copies into the signed record: the effective mode at that moment."""
    mode = current_mode(env)
    value = getattr(mode, 'value', None)
    if value not in ('manual', 'auto', 'full-auto'):
        return {'value': 'manual', 'reason': 'mode-not-proven', 'counter': None, 'sealed_at': None}
    return {'value': value, 'reason': getattr(mode, 'reason', None), 'counter': getattr(mode, 'counter', None),
            'sealed_at': getattr(mode, 'sealed_at', None)}


def mode_decision(action: str, record: dict | None, facts: dict | None = None, *, category: str | None = None,
                  env: dict | None = None, host: str | None = None, mode: object = None) -> Decision:
    """`authority`, with any failure of it read as `ask`: an error never proceeds."""
    try:
        decision = authority(action, record, facts, category=category,
                             host=host if host is not None else detect_host(env), env=env, mode=mode)
        if decision.get('result') not in _STRICT:
            raise ValueError('authority returned an unknown result')
        return decision
    except Exception:  # noqa: BLE001 - fail closed
        return Decision(result='ask', reason='authority-error', mode='manual')


def record_mode_authorization(record: dict, action: str, decision: dict, mode: object, *, at: float | str,
                              **extra: object) -> dict:
    """Append a signed `mode-authorized` entry to the record's approvals. It never claims a captured answer."""
    entry = {'origin': 'mode-authorized', 'action': action, 'record_nonce': record.get('nonce'),
             'mode': decision.get('mode'), 'reason': decision.get('reason'),
             'counter': getattr(mode, 'counter', None), 'sealed_at': getattr(mode, 'sealed_at', None), 'at': at,
             'runner_launched': os.environ.get(RUNNER_ENV) == '1', **extra}
    if action == 'resume':
        entry['after_continuations'] = len(record.get('continuations') or [])
    record.setdefault('approvals', {}).setdefault('mode_authorizations', []).append(entry)
    return entry


def route_by_mode(action: str, record: dict, *, session: str | None, runs: Path, text: str | None = None,
                  pending_exists: bool = False, env: dict | None = None, facts: dict | None = None,
                  has_record: bool = True, category: str | None = None) -> tuple[str, Decision | None, object | None]:
    """Decide whether `pause` or `resume` follows the approval mode: ('skip'|'stop'|'proceed', decision, mode).

    `skip` means the captured-answer flow runs unchanged. It is returned for a runner-launched session,
    user-supplied text, an unbound session, a round already rendered for this record (the user may have
    answered it), any failure, and every result other than `proceed` or `stop`. A `proceed` for a pause
    needs the record's own session; a resume needs a genuine user prompt in the target session.
    """
    env = dict(os.environ if env is None else env)
    skip = ('skip', None, None)
    if text or session in (None, 'auto') or pending_exists:
        return skip
    if env.get(RUNNER_ENV) == '1' and not (has_record and start_approval_genuine(record)):
        return skip
    try:
        mode = current_mode(env)
        decision = mode_decision(action, record, {'no-user-pause': no_user_pause(record), **(facts or {})},
                                 category=category, env=env, mode=mode)
        if decision.result == 'stop':
            return ('stop', decision, mode)
        if decision.result != 'proceed':
            return skip
        if has_record and action != 'resume' and session != str(record.get('session_id') or ''):
            return skip  # only the record's own session acts on it
        if action in ('resume', 'create') and not session_has_prompt(runs, str(session)):
            return skip
        return ('proceed', decision, mode)
    except Exception:  # noqa: BLE001 - fail closed: the captured flow asks
        return skip


def start_approval_genuine(record: dict) -> bool:
    """True when the run's own start was approved outside a runner: a captured user answer, or a signed
    mode-authorized `create` that was itself not runner-launched. A runner-launched session may follow the
    mode only for such a run (plan 3.1)."""
    try:
        approvals = record.get('approvals') or {}
        if capture_context_valid(approvals.get('authorization_context')):
            return True
        entries = approvals.get('mode_authorizations') or []
        first = entries[0] if entries else None
        return (isinstance(first, dict) and first.get('action') == 'create' and first.get('origin') == 'mode-authorized'
                and first.get('runner_launched') is False)
    except Exception:  # noqa: BLE001
        return False


MODE_ENTRY_FIELDS = frozenset({'at', 'page_sha256', 'origin', 'mode', 'reason', 'counter', 'sealed_at',
                               'runner_launched', 'mode_mac'})


def mode_entry_mac(key: bytes, action: str, page: dict, accepted: dict) -> str:
    """The entry's own seal: domain-separated, over the action, the page digest and every other field."""
    body = {'domain': 'nexus-mode-authorized-entry-v1', 'action': action,
            'page_sha256': hashlib.sha256(canonical(page)).hexdigest(),
            'accepted': {k: v for k, v in accepted.items() if k != 'mode_mac'}}
    return hmac.new(key, canonical(body), hashlib.sha256).hexdigest()


def mode_accepted(key: bytes, action: str, page: dict, decision: dict, mode: object, at: str) -> dict:
    """The `accepted` block of a mode-authorized member-history entry. It holds no captured prompt."""
    accepted = {'at': at, 'page_sha256': hashlib.sha256(canonical(page)).hexdigest(), 'origin': 'mode-authorized',
                'mode': decision.get('mode'), 'reason': decision.get('reason'),
                'counter': getattr(mode, 'counter', None), 'sealed_at': getattr(mode, 'sealed_at', None),
                'runner_launched': os.environ.get(RUNNER_ENV) == '1'}
    accepted['mode_mac'] = mode_entry_mac(key, action, page, accepted)
    return accepted


def mode_accepted_valid(key: bytes | None, record: dict, action: str, page: dict, accepted: object) -> bool:
    """Accept a mode-authorized entry only when every condition holds; callers verify the record signature first.

    The entry's seal verifies, its mode and the record's stored mode both say `proceed` for this action in the
    generated table (a row with a condition cannot be proved offline and is refused), the page digest matches,
    the field types are exact, and the run's start was genuine. A forged, unsigned, reshaped, wrong-mode or
    replayed entry fails here; `page` is bound to the record by the caller's page checks.
    """
    try:
        if key is None or not isinstance(accepted, dict) or set(accepted) != MODE_ENTRY_FIELDS:
            return False
        mode = accepted['mode']
        row = APPROVAL_MODE_TABLE['actions'].get(action)
        if (accepted['origin'] != 'mode-authorized' or mode not in ('auto', 'full-auto') or row is None
                or 'condition' in row or row[mode] != 'proceed'):
            return False
        stored = mode_from_record(record)
        if stored is not None and row[stored] != 'proceed':
            return False
        if (not isinstance(accepted['at'], str) or not accepted['at'] or not isinstance(accepted['reason'], str)
                or type(accepted['runner_launched']) is not bool
                or not (accepted['counter'] is None or type(accepted['counter']) is int)
                or not (accepted['sealed_at'] is None or isinstance(accepted['sealed_at'], str))
                or accepted['page_sha256'] != hashlib.sha256(canonical(page)).hexdigest()
                or not isinstance(accepted['mode_mac'], str)):
            return False
        return (hmac.compare_digest(accepted['mode_mac'], mode_entry_mac(key, action, page, accepted))
                and start_approval_genuine(record))
    except Exception:  # noqa: BLE001 - anything unreadable is invalid
        return False


def session_has_prompt(runs: Path, session: str) -> bool:
    """True when the capture log holds a genuine user prompt for this session (not a headless shell)."""
    try:
        return bool(capture_events(runs, session))
    except Exception:  # noqa: BLE001
        return False


def rebind_owner(owner: str | None, rebinds: list, applied_after: int) -> str | None:
    """Apply the mode rebinds recorded after `applied_after` continuations; None when the chain breaks."""
    for entry in rebinds:
        if (not isinstance(entry, dict) or entry.get('action') != 'resume'
                or entry.get('after_continuations') != applied_after):
            continue
        if owner is not None and entry.get('from_session') != owner:
            return None
        if not isinstance(entry.get('to_session'), str) or not entry['to_session']:
            return None
        owner = entry['to_session']
    return owner


def stop_lines(kind: str, name: str, why: str, command: str) -> tuple[str, str, str]:
    """The three lines every stop prints: the limit or action, why the rule exists, the continue command."""
    return (f'STOPPED: {kind} ({name})', why, command)


def blocker_fingerprint(entry: dict) -> str:
    return hashlib.sha256(canonical({key: entry.get(key) for key in
        ('category', 'version', 'approval_class', 'request', 'purpose', 'why', 'evidence')})).hexdigest()


def add_blocker(record: dict, entry: dict) -> int:
    """Same open condition reuses its index; changed evidence invalidates its challenge."""
    blockers = record.setdefault('blockers', [])
    scope = ('category', 'version', 'approval_class', 'request')
    for index, old in enumerate(blockers):
        if isinstance(old, dict) and old.get('open') and all(old.get(k) == entry.get(k) for k in scope):
            fields = ('evidence', 'purpose', 'why')
            if any(old.get(key) != entry.get(key) for key in fields):
                old.update({key: entry.get(key) for key in fields}, at=entry['at'])
            return index
    blockers.append(entry)
    return len(blockers) - 1


def effective_source_branch(record: dict | None) -> str | None:
    """The branch the run's approvals apply to: the last rebind's branch, else the approved one."""
    record = record or {}
    for entry in reversed(record.get("rebinds") or []):
        if isinstance(entry, dict) and isinstance(entry.get("source_branch"), str) and entry["source_branch"]:
            return entry["source_branch"]
    return (record.get("approvals") or {}).get("source_branch")


def authorization(record: dict, approval_class: str, request: dict, context: dict | None = None) -> dict:
    """Report existing authority only; this probe spends no retry or money budget."""
    if not full_access_authorization(record, context):
        raise ValueError('trusted full-access authorization is unavailable')
    approvals = record.get('approvals') or {}
    if approval_class == 'release' and approvals.get('conditional_outcome') is not None:
        raise ValueError('a captured decline does not authorize a release')
    policy = validate_policy(approvals.get('autonomy_policy') or {})
    entries = [item for item in approvals.get('classes', []) if item.get('class') == approval_class]
    if not isinstance(request, dict):
        raise ValueError('request must be an object')  # noqa: TRY004 - malformed JSON uses one controlled validation error
    identity = {key: approvals.get(key) for key in ('repo', 'remote_url', 'push_remote_url',
                'source_branch', 'target_branch', 'release_version', 'tag')}
    identity['source_branch'] = effective_source_branch(record)  # a rebind re-targets the approvals to one branch
    permitted = set(identity) | {'paths', 'locally_reproduced', 'verified'}
    if not set(request) <= permitted:
        raise ValueError('request contains an unapproved scope field')
    if any(request[key] != identity[key] for key in set(request) & set(identity)):
        raise ValueError('request differs from the frozen approval scope')
    planned = [item for item in policy['planned_actions'] if item['class'] == approval_class]
    if planned:
        paths = request.get('paths')
        allowed = {path for item in planned for path in item['paths']}
        if not isinstance(paths, list) or not paths or not all(isinstance(path, str) for path in paths) or not set(paths) <= allowed:
            raise ValueError('request is outside the explicitly approved planned paths')
    elif not entries and not (approval_class == 'repush' and policy['corrections'] == 'within-approved-scope'
                              and any(item.get('class') == 'push-merge' for item in approvals.get('classes', []))):
        raise ValueError('action is outside the approved plan')
    correction = approval_class == 'repush' and policy['corrections'] == 'within-approved-scope'
    if correction:
        paths = request.get('paths')
        if not isinstance(paths, list) or not paths or not all(isinstance(path, str) for path in paths) or not set(paths) <= set(policy['correction_paths']):
            raise ValueError('correction paths are outside the approved correction scope')
    if approval_class == 'repush' and (request.get('locally_reproduced') is not True or request.get('verified') is not True):
        raise ValueError('a correction still requires local reproduction and fresh verification')
    return {'origin': 'approved-plan', 'class': approval_class, 'request': request,
            'scope': identity, 'bounds': [item.get('bound') for item in entries],
            'counters_consumed': False, 'consent_bound': None if correction else [item.get('bound') for item in entries],
            'verification_and_spend_limits_unchanged': True, 'authorization_prompt_sha256':
                (approvals.get('authorization_context') or {}).get('prompt_sha256')}



def _timestamp(value: object) -> float:
    import datetime
    import math
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value):
            raise ValueError('invalid evidence timestamp')
        return float(value)
    if isinstance(value, str):
        return datetime.datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()  # noqa: FURB162 - Python 3.10 compatibility
    raise ValueError('missing evidence timestamp')


@_transcript_operation
def codex_transcript_context(path: Path, session: str, event: dict, allowed_cwds: set[str],
                             *, historical_cwds: set[str] | None = None) -> dict:
    """Corroborate an existing capture against its real runtime-owned Codex transcript.

    This adapter supports the locally verified vscode format only. A supplied path
    selects evidence; it does not supply permission values or an approval receipt.
    """
    root = Path.home() / '.codex' / 'sessions'
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root.resolve()) or path.is_symlink():
        raise ValueError('host transcript must be a canonical Codex session log')
    if not resolved.name.endswith(f'-{session}.jsonl'):
        raise ValueError('host transcript filename does not match the bound session')
    meta = context = None
    matched = None
    with resolved.open(encoding='utf-8') as handle:
        for line in handle:
            _check_transcript_deadline()
            try:
                row = json.loads(line)
            except ValueError:
                continue  # a live append may end in one unfinished JSON line
            if not isinstance(row, dict):
                continue
            payload = row.get('payload')
            if not isinstance(payload, dict):
                continue
            if row.get('type') == 'session_meta':
                meta = payload
            elif row.get('type') == 'turn_context':
                context = payload
            elif row.get('type') == 'event_msg' and payload.get('type') == 'user_message':
                message = payload.get('message')
                if not isinstance(message, str) or (
                        digest(message) != event['prompt']
                        and digest(canonical_reply_word(message) or '\x00') != event['prompt']):
                    continue
                at = _timestamp(row.get('timestamp'))
                if abs(at - _timestamp(event.get('at'))) > 10:
                    continue
                if (not isinstance(meta, dict) or meta.get('id') != session
                        or meta.get('originator') != 'codex_vscode' or meta.get('source') != 'vscode'
                        or not isinstance(context, dict) or context.get('approval_policy') != 'never'
                        or context.get('sandbox_policy') != {'type': 'danger-full-access'}
                        or str(Path(str(context.get('cwd', ''))).resolve()) not in (allowed_cwds | (historical_cwds or set()))):
                    raise ValueError('host transcript does not establish this session full-access context')
                matched = {'origin': 'codex-host-transcript', 'session_id': session,
                           'permission_mode': 'bypassPermissions', 'prompt_sha256': event['prompt'],
                           'at': event['at'], 'transcript_event_at': row['timestamp'],
                           'transcript_path': str(resolved), 'event_id': event.get('event_id')}
    # Permission may change after the instruction: inspect the latest actual turn context.
    if matched is not None and (not isinstance(context, dict) or context.get('approval_policy') != 'never'
            or context.get('sandbox_policy') != {'type': 'danger-full-access'}
            or str(Path(str(context.get('cwd', ''))).resolve()) not in allowed_cwds):
        matched['permission_mode'] = 'manual'
    if matched is None:
        raise ValueError('genuine user capture was not corroborated in the host transcript')
    return matched


def policy_adoption_declaration(record: dict, policy: dict) -> str:
    """Render the exact user declaration binding this run to its validated policy."""
    # Hook digests normalize whitespace, so JSON string spaces must remain distinct.
    encoded = canonical(validate_policy(policy)).decode('utf-8').replace(' ', r'\u0020')
    return f"Adopt autonomy policy for run {record['nonce']}: {encoded}"


@_transcript_operation
def adopt_policy(runs: Path, record: dict, instruction: str, policy: dict,
                 transcript: Path | None = None, allowed_cwds: set[str] | None = None,
                 *, historical_cwds: set[str] | None = None) -> None:
    """Bind declared policy intent and independently current mode, without NLP inference."""
    policy = validate_policy(policy)
    session = str(record.get('session_id') or '')
    matches = [event for event in capture_events(runs, session)
               if event['prompt'] == digest(instruction)]
    if not matches:
        selected = _transcript_instruction(runs, record, instruction, policy, allowed_cwds or set())
        matches = [selected] if selected is not None else []
    if not matches:
        raise ValueError('instruction must equal a genuine whole user capture')
    matches = [event for event in matches
               if _timestamp(event.get('at')) > _timestamp(record.get('created'))]
    if not matches:
        raise ValueError('policy adoption requires a user instruction after run creation')
    approvals = record['approvals']
    prior = approvals.get('policy_adoptions') or []
    available = [event for event in matches if event_available(runs, session, event)]
    current_adoption = prior[-1] if prior else {}
    retries = [event for event in matches
               if approvals.get('autonomy_policy') == policy
               and current_adoption.get('prompt_sha256') == event['prompt']
               and current_adoption.get('event_id') == event.get('event_id')
               and current_adoption.get('at') == event.get('at')
               and current_adoption.get('policy') == policy]
    candidates = available or retries
    if not candidates:
        raise Refusal('code-used')
    if len(candidates) != 1:
        raise ValueError('instruction matches multiple eligible genuine captures')
    event = candidates[0]
    retry = not available
    if not retry:
        if event.get('question'):
            raise ValueError('a question-bound reply cannot declare a new autonomy policy')
        if instruction != policy_adoption_declaration(record, policy):
            raise ValueError('policy adoption requires the exact run-bound policy declaration')
    context = host_capture_context(event, session)
    if context.get('permission_mode') != 'bypassPermissions':
        if transcript is None:
            raise ValueError('trusted host permission evidence is unavailable')
        context = codex_transcript_context(transcript, session, event, allowed_cwds or set(), historical_cwds=historical_cwds)
    if context.get('permission_mode') != 'bypassPermissions':
        raise ValueError('current host mode requires a genuine manual decision')
    # Selected instruction provenance is not proof of the latest permission mode.
    view = {**record, 'approvals': {**approvals, 'authorization_context': context}}
    current = current_host_context(runs, record if context.get('transcript_proof') is not None else view,
                                   allowed_cwds or set(), historical_cwds=historical_cwds)
    if not full_access_authorization(record, current):
        raise ValueError('current trusted full-access evidence is unavailable')
    # Only an identical same-record retry may reuse already-consumed provenance.
    if retry:
        return
    if event.get('_transcript_context') is not None:
        latest = _transcript_instruction(runs, record, instruction, policy, allowed_cwds or set())
        if latest != event:
            raise ValueError('a newer runtime user event superseded the policy instruction')
    _claim_event(runs, session, event)
    approvals['authorization_context'] = context
    approvals['autonomy_policy'] = policy
    approvals.setdefault('policy_adoptions', []).append({
        'origin': 'captured-user-instruction', 'prompt_sha256': event['prompt'],
        'event_id': event.get('event_id'), 'at': event['at'], 'policy': policy,
        'current_host_context': current})


@_transcript_operation
def user_continuation(runs: Path, record: dict, index: int, fingerprint: str,
                      allowed_cwds: set[str], *, historical_cwds: set[str] | None = None) -> dict:
    """Resume one legacy hook stop from a fresh user turn, never claim technical repair."""
    blockers = record.get('blockers') or []
    if (record.get('pause') or not 0 <= index < len(blockers)
            or not all(isinstance(item, dict) for item in blockers)
            or sum(bool(item.get('open')) for item in blockers) != 1):
        raise ValueError('continuation requires exactly one open blocker and no pause')
    entry = blockers[index]
    if (entry.get('open') is not True or blocker_fingerprint(entry) != fingerprint
            or set(entry) - {'at', 'category', 'evidence', 'open'}
            or entry.get('category') != 'no-progress'
            or not re.fullmatch(r'progress score unchanged over [1-9][0-9]* refusals: \S[^\r\n]*',
                                str(entry.get('evidence', '')))):
        raise ValueError('only the unchanged legacy hook no-progress stop can resume')
    policy = validate_policy(record.get('approvals', {}).get('autonomy_policy'))
    if policy.get('corrections') != 'within-approved-scope':
        raise ValueError('the signed plan does not authorize scoped correction continuation')
    session = str(record.get('session_id') or '')
    events = capture_events(runs, session)
    if not events or events[-1]['prompt'] != digest('Continue'):
        raise ValueError('the latest whole user capture must be Continue')
    event = events[-1]
    identity = digest(json.dumps([session, event.get('event_id'), event.get('at'), event['prompt']]))
    at = _timestamp(event.get('at'))
    identities = [digest(json.dumps([session, item.get('event_id'), item.get('at'), item['prompt']]))
                  for item in events]
    if (identities.count(identity) != 1
            or not max(_timestamp(entry.get('at')), _timestamp(record.get('created'))) < at <= _clock()
            or any(_timestamp(item.get('at')) > at for item in events)):
        raise ValueError('continuation needs a unique fresh nonfuture user event')
    if not event_available(runs, session, event):
        raise Refusal('code-used')
    captured_question = event.get('question') or {}
    if captured_question:
        key = captured_question.get('key') if isinstance(captured_question, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', key):
            raise ValueError('captured manual question provenance is unavailable')
        if pending_path(runs, key).exists():
            raise ValueError('the captured Continue answers a pending manual question')
    question = question_path(runs, session)
    if question.exists():
        active = json.loads(question.read_text(encoding='utf-8'))
        secret = (runs / '.secret').read_bytes()
        if (not isinstance(active, dict) or active.get('session') != session
                or not isinstance(active.get('key'), str)
                or not re.fullmatch(r'[A-Za-z0-9_-]+', active['key'])
                or not hmac.compare_digest(str(active.get('mac', '')), _seal(secret, active))):
            raise ValueError('active manual question provenance is unavailable')
        # A consumed create/answer leaves its question marker; only a pending round competes.
        if pending_path(runs, active['key']).exists():
            raise ValueError('a pending manual question requires its own answer')
    current = current_host_context(runs, record, allowed_cwds, historical_cwds=historical_cwds)
    if not full_access_authorization(record, current):
        raise ValueError('current trusted full-access evidence is unavailable')
    selected = host_capture_context(event, session)
    if selected.get('permission_mode') is None:
        if current.get('origin') != 'codex-host-transcript' or not current.get('transcript_path'):
            raise ValueError('the continuation lacks trusted host permission evidence')
        selected = codex_transcript_context(Path(current['transcript_path']), session, event,
                                           allowed_cwds, historical_cwds=historical_cwds)
    if not full_access_authorization(record, selected):
        raise ValueError('the user continuation was not captured in full-access mode')
    if capture_events(runs, session) != events:
        raise ValueError('a newer user capture superseded the continuation')
    _claim_event(runs, session, event)
    return {'origin': 'existing-approved-plan-user-continuation', 'event_id': event.get('event_id'),
            'event_identity_sha256': identity,
            'prompt_sha256': event['prompt'], 'at': event['at'], 'fingerprint': fingerprint,
            'policy': policy, 'capture_context': selected, 'current_host_context': current,
            'native_predicates_changed': False, 'technical_repair_claimed': False}


def resolution(record: dict, index: int, fingerprint: str, evidence_file: Path | None, context: dict | None = None) -> dict:
    """Resolve a repaired condition, preserving real predicates and honest evidence provenance."""
    if not full_access_authorization(record, context):
        raise ValueError('trusted full-access authorization is unavailable')
    blockers = record.get('blockers') or []
    if not 0 <= index < len(blockers) or not isinstance(blockers[index], dict):
        raise ValueError('no blocker at that index')
    entry = blockers[index]
    if not entry.get('open') or blocker_fingerprint(entry) != fingerprint:
        raise ValueError('blocker is closed or its condition changed')
    category = entry.get('category')
    if category in {'approval-not-covered', 'ci-security-change'}:
        name = entry.get('approval_class') or category
        covered = authorization(record, name, entry.get('request') or {}, context)
        return {'origin': 'existing-plan-authorization', 'fingerprint': fingerprint, 'coverage': covered}
    if category not in {'unreproducible-red-check', 'platform-unavailable', 'no-progress'}:
        raise ValueError('this condition requires a genuine manual decision')
    if evidence_file is None:
        raise ValueError('a fresh condition-repair receipt is required')
    raw = evidence_file.read_bytes()
    proof = json.loads(raw)
    if (not isinstance(proof, dict) or proof.get('condition') != fingerprint
            or type(proof.get('exit_code')) is not int or proof['exit_code'] != 0
            or not isinstance(proof.get('command'), list) or not proof['command']
            or not all(isinstance(item, str) and item for item in proof['command'])
            or _timestamp(proof.get('completed_at')) < _timestamp(entry.get('at'))
            or _timestamp(proof.get('completed_at')) > _clock() + 5):
        raise ValueError('repair receipt does not establish a fresh successful probe for this condition')
    expected = (entry.get('request') or {}).get('verification') or {}
    if not isinstance(expected, dict) or expected.get('command') != proof['command']:
        raise ValueError('repair receipt does not rerun the recorded failing probe')
    output = Path(str(proof.get('output_path', '')))
    if not output.is_file() or hashlib.sha256(output.read_bytes()).hexdigest() != proof.get('output_sha256'):
        raise ValueError('repair receipt output is absent or changed')
    return {'origin': 'agent-verification-receipt', 'fingerprint': fingerprint,
            'receipt_sha256': hashlib.sha256(raw).hexdigest(), 'receipt_path': str(evidence_file.resolve()),
            'probe': proof, 'native_predicates_changed': False}



def _observed_hook_context(runs: Path, session: str, *, strict: bool = False) -> dict:
    """Observe genuine hook mode evidence without granting any execution authority."""
    events = capture_events(runs, session)
    current = host_capture_context(events[-1], session) if events else {}
    path = runs / 'host-context' / f'{hashlib.sha256(session.encode()).hexdigest()}.json'
    try:
        info = path.lstat()
        if strict and (path.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400 or info.st_size > 65536):
            raise ValueError('current hook context cannot be verified')
    except FileNotFoundError:
        return current
    except (OSError, ValueError):
        if strict:
            raise ValueError('current hook context cannot be verified') from None
        return current
    try:
        observed = json.loads(path.read_text(encoding='utf-8'))
        secret = (runs / '.secret').read_bytes()
        valid = (observed.get('session_id') == session
                 and hmac.compare_digest(str(observed.get('mac', '')), _seal(secret, observed)))
        if strict and not valid:
            raise ValueError('current hook context cannot be verified')
        if valid and _timestamp(observed.get('at')) >= _timestamp(current.get('at', 0)):
            current = observed
    except (OSError, ValueError, TypeError, AttributeError):
        if strict:
            raise ValueError('current hook context cannot be verified') from None
    return current


def claimed_resume_context_valid(runs: Path, pending: dict, allowed_cwds: set[str]) -> bool:
    """An unchanged manual resume claim can finish; unknown mode stays unknown."""
    try:
        context = pending.get('capture')
        if pending.get('action') != 'resume' or not consumed_capture_valid(runs, context, pending['rendered_at']):
            return False
        if context['origin'] == 'codex-host-transcript':
            observed = _transcript_current_context(runs, context, allowed_cwds)
            return observed.get('session_id') == pending['session'] and observed.get('permission_mode') == 'bypassPermissions'
        events = capture_events(runs, pending['session'])
        if not events:
            return False
        latest = host_capture_context(events[-1], pending['session'])
        observed = _observed_hook_context(runs, pending['session'], strict=True)
        if context.get('permission_mode') is None and latest != context:
            return False
        return (observed.get('session_id') == context['session_id']
                and observed.get('permission_mode') == context.get('permission_mode'))
    except (OSError, ValueError, TypeError, KeyError):
        return False


@_transcript_operation
def current_host_context(runs: Path, record: dict, allowed_cwds: set[str],
                         *, historical_cwds: set[str] | None = None) -> dict:
    """Refresh mode from genuine host evidence; creation mode is never sticky authority."""
    session = str(record.get('session_id') or '')
    original = _record_host_binding(record)
    current = _observed_hook_context(runs, session)
    if original.get('transcript_proof') is not None:
        if (isinstance(current.get('permission_mode'), str) and current['permission_mode'] != 'bypassPermissions'
                and _timestamp(current.get('at', 0)) >= _timestamp(original.get('at', 0))):
            raise ValueError('current host mode requires a genuine manual decision')
        return _transcript_current_context(runs, original, allowed_cwds)
    if isinstance(current.get('permission_mode'), str):
        if current['permission_mode'] != 'bypassPermissions':
            raise ValueError('current host mode requires a genuine manual decision')
        return current
    if original.get('origin') == 'codex-host-transcript' and original.get('transcript_path'):
        event = {'prompt': original.get('prompt_sha256'), 'at': original.get('at')}
        context = codex_transcript_context(Path(original['transcript_path']), session, event, allowed_cwds,
                                           historical_cwds=historical_cwds)
        if context.get('permission_mode') == 'bypassPermissions':
            return context
    raise ValueError('current trusted full-access evidence is unavailable')


def event_available(runs: Path, session: str, event: dict) -> bool:
    if event.get('_transcript_context') is not None:
        return not _receipt_path(runs, event['_transcript_context']).exists()
    identity = digest(json.dumps([session, event.get('event_id'), event.get('at'), event['prompt']]))
    return not (runs / 'consumed-prompts' / f'{identity}.json').exists()


@_transcript_operation
def _transcript_instruction(runs: Path, record: dict, instruction: str, policy: dict,
                            allowed_cwds: set[str]) -> dict | None:
    """Read an exact later policy instruction from an already authenticated native source."""
    origin = _record_host_binding(record)
    if not isinstance(origin, dict) or origin.get('transcript_proof') is None:
        return None
    _transcript_current_context(runs, origin, allowed_cwds)
    source = origin['transcript_proof']['source']
    scanned = _read_transcript(Path(source['path']), record['session_id'], allowed_cwds)
    event = scanned['last_event']
    if scanned['partial'] or not _event_matches(event, instruction) or scanned['current']['permission_mode'] != 'bypassPermissions':
        raise ValueError('policy adoption requires the latest complete genuine user instruction')
    if event['offset'] <= origin['transcript_proof']['event_offset']:
        expected = hashlib.sha256(canonical({'record_nonce': record['nonce'], 'policy': policy})).hexdigest()
        if (event['offset'] != origin['transcript_proof']['event_offset']
                or origin['transcript_proof']['action'] != 'adopt-policy'
                or origin['transcript_proof']['page_sha256'] != expected):
            return None
    if not event['context'] or not event['context']['valid'] or event['context']['permission_mode'] != 'bypassPermissions':
        raise ValueError('policy instruction was not received in full-access mode')
    proof = {**origin['transcript_proof'], 'event_offset': event['offset'], 'event_sha256': event['sha256'],
             'action': 'adopt-policy', 'page_sha256': hashlib.sha256(canonical({'record_nonce': record['nonce'], 'policy': policy})).hexdigest()}
    identity = hashlib.sha256(canonical([record['session_id'], source['path'], source['device'], source['inode'],
                                         event['offset'], event['sha256']])).hexdigest()
    context = {'origin': 'codex-host-transcript', 'session_id': record['session_id'], 'permission_mode': 'bypassPermissions',
               'prompt_sha256': digest(instruction), 'event_id': identity, 'at': event['at'],
               'transcript_path': source['path'], 'transcript_proof': proof}
    return {'session': record['session_id'], 'prompt': digest(instruction), 'event_id': identity, 'at': event['at'],
            'permission_mode': 'bypassPermissions', '_transcript_context': context}
