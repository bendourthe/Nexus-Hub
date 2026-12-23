#!/usr/bin/env python3
"""Decide whether a full /implement run is complete, incomplete, blocked, or paused.

Implements catalog/skills/workflow/implement-phase/references/completion-contract.md,
which owns the predicate list, the verdicts, and the run-record rules. Read the
contract before changing this file; this module does not restate the rules, it
executes them.

Subcommands:
    check <plan> [--json] [--session ID]   verdict line first, then one line per predicate
    score <plan> [--session ID]            "<met-count> <head> <latest-ci-run-id|->"
    record render <plan> --session ID [--approvals F | --action A]
                                           open an approval round; print the exact paste line
    record create|answer|pause|resume|block <plan> ...
                                           write the run record (approval-origin enforced)
    record retire <plan>                   move a per-plan record aside (never deletes it)
    members <vX.Y>                         a minor's member plans, in version order
    record render|create|answer|pause|resume|block|path --minor <vX.Y> ...
                                           the schema-2 minor record (completion_minor.py)
    record member-start --minor <vX.Y> --member <vX.Y.Z> --session ID --head SHA
                                           pass the member gate; record the member's start_head
    record add-class --minor <vX.Y> --session ID --class archive-member [--text LINE]
                                           add one class to a running minor record from the
                                           user's pasted `record render --action add-class` line
    record add-class <plan> --session ID --class carry-gaps [--class archive-minor --class minor-close-pr]
                                           add exactly those closing classes to an existing
                                           one-plan record from the user's pasted line
    check-minor <vX.Y> [--json] [--session ID]
                                           the minor verdict, then per-member and minor lines
    score-minor <vX.Y> [--session ID]      the minor's progress score

Exit codes: 0 PLAN COMPLETE (or MINOR COMPLETE), 1 INCOMPLETE, 3 BLOCKED, 4 PAUSED, 2 malformed input.

Output never carries free text from the plan, the gaps file, git, or gh: only
fixed predicate ids and statuses, so a gate can hand it to a model safely.
"""

from __future__ import annotations

import argparse
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import wraps
import datetime as dt
import hashlib
import hmac
import importlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import approval_binding
import approval_page
import repo_host

EXIT_COMPLETE, EXIT_INCOMPLETE, EXIT_MALFORMED, EXIT_BLOCKED, EXIT_PAUSED = (
    0,
    1,
    2,
    3,
    4,
)
SCHEMA = 1
SCHEMA_MINOR = 2
BUDGET_SECONDS = 20.0

BLOCKER_CATEGORIES = (
    "approval-not-covered",
    "unreproducible-red-check",
    "user-edit-guard",
    "destructive-outside-approval",
    "ci-security-change",
    "no-progress",
    "record-tampered",
    "platform-unavailable",
)
APPROVAL_CLASSES = {
    "push-merge",
    "release",
    "repush",
    "release-notes",
    "refactor-moves",
    "spend",
    "defer-gaps",
    "unattended-with-bypass",
    # Minor-level classes (schema 2). `cleanup-merged` is also offered to a one-plan run.
    "cleanup-merged",
    "carry-gaps",
    "gap-migration",
    "archive-minor",
    "minor-close-pr",
    # Optional, unbound, and valid only beside `archive-minor`: archive each member as it
    # is released (completion contract, "Member archive").
    "archive-member",
}
MINOR_ONLY_CLASSES = {"gap-migration", "archive-minor", "minor-close-pr", "archive-member"}
# A one-plan run that is the last of its minor archives it through the same two
# classes; `carry-gaps` records the gaps a one-plan run leaves open in the next
# version (completion contract, "Single-plan carry and archive").
PLAN_CLOSE_CLASSES = {"archive-minor", "minor-close-pr"}
PLAN_ONLY_CLASSES = {"carry-gaps"}

# On Windows, a console program started by a process with no console of its own
# (a hook or agent launched without one, or a detached test) opens a visible
# window that takes keyboard focus. Every child here has its output captured and
# its prompts disabled, so it never needs a window.
NO_WINDOW: dict = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
GAP_TYPES = {"NI", "DF", "BG", "MT", "WN", "QG"}
REQUIRED_SECTIONS = (
    "Architecture refactor",
    "Known-gaps reconciliation",
    "Living docs architecture",
    "Git-tree hygiene",
    "CI/CD coverage",
    "Tier 3 deep pass",
    "Goal-vs-codebase review",
    "Human/manual testing suggestions",
    "Full-suite testing and stabilization",
    "Publication and integration",
)

PLAN_REL_RE = re.compile(r"^docs/(?:[^/]+/)*plans/[^/]+\.md$")
# A range such as "T001-T007" in a phase summary line is not a task; the lookahead stops
# it from being read as a pathless duplicate of its first task.
TASK_RE = re.compile(r"^- \[([ xX])\]\s+(T\d{3,})\b(?!-T?\d)(.*)$", re.MULTILINE)
CHECKBOX_RE = re.compile(r"^(\s*- )\[[ xX]\]", re.MULTILINE)
STATUS_LINE_RE = re.compile(r"^\*\*Status\*\*:[^\n]*$", re.MULTILINE)
STATUS_VALUE_RE = re.compile(
    r"^\*\*Status\*\*:[ \t]*(`?)(queued|in-progress|complete|superseded|shipped|blocked)\1[ \t]*\r?$"
)
FIRST_SECTION_RE = re.compile(r"^## ", re.MULTILINE)
VERSION_RE = re.compile(r"^\*\*Version\*\*:\s*(v?\d+\.\d+\.\d+)", re.MULTILINE)
SLUG_RE = re.compile(r"^\*\*Slug\*\*:\s*(\S+)", re.MULTILINE)
GAP_ITEM_RE = re.compile(r"^#### (?P<type>[A-Z]{2})-\d+\b(?P<title>.*)$", re.MULTILINE)


import runpy as _process_runpy
from pathlib import Path as _ProcessPath

_PROCESS_POLICY = _process_runpy.run_path(str(_ProcessPath(__file__).resolve().parents[0] / "nexus_process.py"))
_PROCESS_POLICY["install_no_window_default"]()


class Malformed(Exception):
    """Input the contract says must exit 2."""


class Budget:
    def __init__(self, seconds: float) -> None:
        self.deadline = time.monotonic() + seconds

    def remaining(self) -> float:
        return max(0.0, self.deadline - time.monotonic())


# --------------------------------------------------------------------------- tools


def _runs_dir() -> Path:
    override = os.environ.get("NEXUS_HUB_RUNS_DIR")
    return Path(override) if override else Path.home() / ".nexus-hub" / "runs"


def _env() -> dict[str, str]:
    env = dict(os.environ)
    # WN-13: inherited Git repository selectors must not redirect record checks.
    for name in (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
        "GIT_CEILING_DIRECTORIES", "GIT_PREFIX", "GIT_NAMESPACE", "GIT_EXEC_PATH",
        "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS",
    ):
        env.pop(name, None)
    for name in tuple(env):
        if name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            env.pop(name)
    env.update(
        GH_PROMPT_DISABLED="1",
        GIT_TERMINAL_PROMPT="0",
        NO_COLOR="1",
        GH_NO_UPDATE_NOTIFIER="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    return env


def _run(argv: list[str], budget: Budget, cwd: Path | None = None) -> tuple[int, str]:
    """Run a command inside the shared budget; (rc, stdout). rc -1 means it did not run."""
    rc, out, _err = _run_with_stderr(argv, budget, cwd)
    return rc, out


def _run_with_stderr(
    argv: list[str], budget: Budget, cwd: Path | None = None
) -> tuple[int, str, str]:
    """Like `_run`, also returning stderr; (rc, stdout, stderr)."""
    timeout = budget.remaining()
    if timeout <= 0:
        return -1, "", ""
    try:
        proc = subprocess.run(
            argv,
            cwd=cwd,
            env=_env(),
            capture_output=True,
            text=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return -1, "", ""
    return proc.returncode, proc.stdout, proc.stderr


# --------------------------------------------------------------------------- plan


def plan_normalized_text(text: str) -> str:
    """A plan with every checkbox and the header Status value normalized.

    Ticks and the Status value change as the run progresses, so neither counts as an
    edit. Only the FIRST `**Status**:` line above the first `## ` heading is
    normalized, and only when its whole value is one known token (optionally in
    backticks); any other text on it, and every other Status line, is kept, so an
    instruction appended there is an edit like any other.
    """
    text = CHECKBOX_RE.sub(r"\1[ ]", text)
    section = FIRST_SECTION_RE.search(text)
    header_end = section.start() if section else len(text)
    status = STATUS_LINE_RE.search(text, 0, header_end)
    if status and STATUS_VALUE_RE.match(status.group(0)):
        text = text[: status.start()] + "**Status**:" + text[status.end() :]
    return text


def plan_hash_text(text: str) -> str:
    """sha256 of a plan under `plan_normalized_text`."""
    return hashlib.sha256(plan_normalized_text(text).encode("utf-8")).hexdigest()


def legacy_plan_hash_text(text: str) -> str:
    """The pre-v4.13.6 hash (checkboxes only), still accepted for older records."""
    return hashlib.sha256(CHECKBOX_RE.sub(r"\1[ ]", text).encode("utf-8")).hexdigest()


def record_key(root: Path, repo: str, scope: str) -> str:
    """sha256 of the repository root, the resolved owner/repo, and `plan:<path>` or `minor:vX.Y`."""
    return hashlib.sha256("\n".join((str(root), repo, scope)).encode("utf-8")).hexdigest()


class RepoContext:
    """The repository a check runs in: absolute tools, remotes, and the record key repo."""

    def __init__(self, start: Path, budget: Budget) -> None:
        self.budget = budget
        self.notices: list[str] = []
        self.committed_ledgers: dict[tuple[str, str, str], tuple] = {}
        self.migration_proof_lines: dict[str, tuple[str, ...]] = {}
        self.git = repo_host.absolute_tool("git", None)
        if not self.git:
            raise Malformed("git not found")
        rc, out = _run([self.git, "-C", str(start), "rev-parse", "--show-toplevel"], budget)
        if rc == -1:
            raise _minor_module().ObservationUnavailable("repository")
        if rc != 0:
            raise Malformed("plan is not inside a git repository")
        self.root = Path(out.strip()).resolve()
        # Re-resolve git outside the tree now that the tree is known.
        self.git = repo_host.absolute_tool("git", self.root)
        if not self.git:
            raise Malformed("git resolves inside the working tree; refusing")
        self.gh = repo_host.absolute_tool("gh", self.root)
        self.remote_url = self._git_out("remote", "get-url", "origin")
        self.push_remote_url = self._git_out("remote", "get-url", "--push", "--all", "origin")
        self._default_repo: str | None = None
        self._key_repo: str | None = None

    def run(self, argv: list[str], cwd: Path | None = None) -> tuple[int, str]:
        return _run(argv, self.budget, cwd)

    @property
    def default_repo(self) -> str:
        """The verified origin repository, resolved only when no frozen repo exists."""
        if self._default_repo is None:
            repo, _reason = repo_host.resolve_repo(
                self.root, git=self.git, gh=self.gh or "", run=self.run
            )
            self._default_repo = repo or ""
        return self._default_repo

    @property
    def key_repo(self) -> str:
        """The owner/repo a record key names: the verified push URL's, else the fetch URL's.

        No `gh` call, so the key does not depend on the network; an unresolvable
        remote keys on the empty string.
        """
        if self._key_repo is None:
            self._key_repo = (
                self.url_repo(self.push_remote_url) or self.url_repo(self.remote_url) or ""
            ).lower()
        return self._key_repo

    def url_repo(self, url: str) -> str | None:
        """The verified repository one remote URL names, or None.

        An SSH alias is resolved with the ssh git itself runs (v4.13.5 WN-2).
        """
        repo, _reason = repo_host.repo_from_url(
            url, repo_root=self.root, run=self.run, git=self.git
        )
        return repo

    def _git_out(self, *args: str) -> str:
        rc, out = _run([self.git, "-C", str(self.root), *args], self.budget)
        return out.strip() if rc == 0 else ""

    def scoped_record_path(self, scope: str) -> Path:
        return _runs_dir() / f"{record_key(self.root, self.key_repo, scope)}.json"


_ARCHIVED_PLAN_RE = re.compile(r"docs/archives/v(\d+)/v\1\.(\d+)/(plans/[^/]+\.md)\Z")


def archived_plan_origins(rel: str) -> list[str]:
    """Every active-tree path an archived plan at `rel` can have been moved from."""
    found = _ARCHIVED_PLAN_RE.match(rel)
    if not found:
        return []
    major, minor, rest = found.groups()
    return [tree.format(M=major, m=minor) + "/" + rest for tree in _minor_module().ACTIVE_TREES]


# How many commits of an archived plan's former path are searched for its approved text.
ARCHIVED_PLAN_HISTORY_LIMIT = 200


def approved_plan_text(rctx: RepoContext, rel: str, frozen: object) -> str | None:
    """The committed text at `rel` whose plan hash is `frozen`, newest first, or None."""
    rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "log", "--format=%H",
                        f"-n{ARCHIVED_PLAN_HISTORY_LIMIT}", "--", rel])
    if rc != 0:
        return None
    for commit in out.split():
        rc, text = rctx.run([rctx.git, "-C", str(rctx.root), "show", f"{commit}:{rel}"])
        if rc == 0 and frozen in (plan_hash_text(text), legacy_plan_hash_text(text)):
            return text
    return None


def approved_plan_source(rctx: RepoContext, rels: list[str], frozen: object) -> tuple[str, str, str] | None:
    """(commit, path, text) of the newest committed text at any of `rels` whose plan hash is `frozen`."""
    for rel in dict.fromkeys(rels):
        rc, out = rctx.run([rctx.git, "-C", str(rctx.root), "log", "--format=%H",
                            f"-n{ARCHIVED_PLAN_HISTORY_LIMIT}", "--", rel])
        if rc == -1:
            raise _minor_module().ObservationUnavailable("plan.history")
        if rc != 0:
            continue
        for commit in out.split():
            rc, text = rctx.run([rctx.git, "-C", str(rctx.root), "show", f"{commit}:{rel}"])
            if rc == 0 and frozen in (plan_hash_text(text), legacy_plan_hash_text(text)):
                return commit, rel, text
    return None


def frozen_plan_holds(ctx: Context, frozen: object) -> bool:
    """True when the plan is the frozen plan, or that plan only marked superseded since.

    BG-19: the approved text is found by the frozen hash in the history of the plan's
    current path, and only the BG-13 `superseded_only_change` difference is accepted;
    any other edit, or a frozen hash with no committed text, still fails.
    """
    if not isinstance(frozen, str) or not frozen:
        return False
    if frozen == ctx.plan_hash():
        return True
    approved = approved_plan_text(ctx, ctx.rel, frozen)
    return approved is not None and _minor_module().superseded_only_change(approved, ctx.text)


class Context(RepoContext):
    def __init__(self, plan_arg: str, budget: Budget) -> None:
        plan = Path(plan_arg).expanduser()
        if not plan.is_file():
            raise Malformed(f"plan not found: {plan_arg}")
        self.plan = plan.resolve()
        super().__init__(self.plan.parent, budget)
        self.rel = self.plan.relative_to(self.root).as_posix()
        if not PLAN_REL_RE.match(self.rel):
            raise Malformed("plan path must match docs/**/plans/*.md")
        try:
            self.text = self.plan.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise Malformed(f"plan unreadable: {exc.__class__.__name__}") from exc
        self.tasks = [
            (tid, mark.lower() == "x", _task_path(rest))
            for mark, tid, rest in TASK_RE.findall(self.text)
        ]
        if not self.tasks:
            raise Malformed("plan has no T### task lines")
        found = VERSION_RE.search(self.text)
        if not found:
            raise Malformed("plan has no **Version** line")
        self.version = (
            found.group(1) if found.group(1).startswith("v") else "v" + found.group(1)
        )
        slug = SLUG_RE.search(self.text)
        self.slug = slug.group(1) if slug else self.plan.stem
        self.version_dir = self.plan.parent.parent

    def plan_hash(self) -> str:
        """The plan hash a new record freezes (see `plan_hash_text`)."""
        return plan_hash_text(self.text)

    def plan_hash_matches(self, frozen: object) -> bool:
        """True when a frozen hash equals the current plan under either hash rule.

        An archived plan also matches when its approved text, found by that hash in the
        history of its former active-tree path, differs from it only in relative links and
        tree mentions that resolve to the same targets once the archive tree is mapped back;
        any other edit still fails.
        """
        if frozen in (plan_hash_text(self.text), legacy_plan_hash_text(self.text)):
            return True
        for origin in archived_plan_origins(self.rel):
            approved = self._approved_text_at(origin, frozen)
            if approved is None:
                continue
            rest = self.rel.split("/", 4)[4]
            archive_tree, origin_tree = self.rel[: -len(rest) - 1], origin[: -len(rest) - 1]
            current = _minor_module().archive_normalized_plan(self.text, self.rel, archive_tree, origin_tree)
            before = _minor_module().archive_normalized_plan(approved, origin, archive_tree, origin_tree)
            if plan_hash_text(current) == plan_hash_text(before):
                return True
        return False

    def _approved_text_at(self, origin: str, frozen: object) -> str | None:
        """The committed text at `origin` whose plan hash is `frozen`, newest first, or None."""
        return approved_plan_text(self, origin, frozen)

    def record_paths(self) -> list[Path]:
        """[the `plan:<path>` key, the pre-v4.13.6 key], in lookup order."""
        return plan_record_paths(self.root, self.key_repo, self.remote_url, self.rel)

    def record_path(self) -> Path:
        """The existing record for this plan, else where a new one is written."""
        paths = self.record_paths()
        found = next((p for p in paths if p.is_file()), None)
        if found is None:
            found = find_record_by_content(
                self.root, lambda r: r.get("schema") == SCHEMA and r.get("plan") == self.rel
            )
        return found or paths[0]


def find_records_by_content(root: Path, match: Callable[[dict], bool]) -> list[Path]:
    """Every record for this repository root that `match` accepts, wherever its key points.

    The key names the resolved owner/repo, which a remote-URL change moves. Without
    this lookup a changed remote would hide the record, and the run would read as
    having none instead of reporting `approval.remote unmet`; and a per-plan record
    off its key would be invisible to the one-authority rule.
    """
    runs = _runs_dir()
    if not runs.is_dir():
        return []
    found: list[Path] = []
    for path in sorted(runs.glob("*.json")):
        if path.name.endswith(".gate.json"):
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        if isinstance(record, dict) and record.get("repo_root") == str(root) and match(record):
            found.append(path)
    return found


def find_record_by_content(root: Path, match: Callable[[dict], bool]) -> Path | None:
    """The first record `find_records_by_content` returns, or None."""
    return next(iter(find_records_by_content(root, match)), None)


def plan_record_files(root: Path, key_repo: str, remote_url: str, rel: str) -> list[Path]:
    """Every existing per-plan record for `rel`: its keys, then any found by content."""
    found = [p for p in plan_record_paths(root, key_repo, remote_url, rel) if p.is_file()]
    for path in find_records_by_content(
        root, lambda r: r.get("schema") == SCHEMA and r.get("plan") == rel
    ):
        if path not in found:
            found.append(path)
    return found


def plan_record_paths(root: Path, key_repo: str, remote_url: str, rel: str) -> list[Path]:
    """Where a per-plan record lives: the v4.13.6 key first, then the legacy key.

    The legacy key hashed the root, the raw fetch URL, and the path; it is still read
    so a run recorded before the upgrade keeps its authority.
    """
    legacy = hashlib.sha256("\n".join((str(root), remote_url, rel)).encode("utf-8")).hexdigest()
    return [
        _runs_dir() / f"{record_key(root, key_repo, 'plan:' + rel)}.json",
        _runs_dir() / f"{legacy}.json",
    ]


_PROOF_REFUSED_RE = re.compile(r"^[^/\\]*[*?\[\]]|^:|^[A-Za-z]:|^[/\\]|(^|[/\\])\.\.([/\\]|$)")


def _task_path(rest: str) -> str:
    """The path whose history proves a task (known gap QG-24).

    The last word names it, so a final `Proof: <path>` pair works as well; `Proof:`
    anywhere else is ordinary text. One trailing `.`, `,` or `;` and surrounding
    backticks are removed. A word that `git log` would read as any change in the
    repository (a glob in its first path segment such as `*.py` or `**/x`, a
    leading `:` magic pathspec, a bare `.`) or a path outside the repository
    (absolute, or with a `..` part) gives no path, so the task stays unmet instead
    of being guessed. A glob under a literal folder (`extensions/*/tests/*.py`)
    keeps its pathspec meaning, as folder and dated paths do.
    """
    tokens = rest.split()
    if not tokens:
        return ""
    word = tokens[-1]
    if word[-1:] in ".,;":
        word = word[:-1]
    word = word.strip("`")
    if not word or word == "." or _PROOF_REFUSED_RE.search(word):
        return ""
    return word


# --------------------------------------------------------------------------- record


def _secret(create: bool) -> bytes | None:
    reader = getattr(approval_binding, "run_secret", None)
    if reader is None:
        # A bundle that mixes this checker with an older approval_binding.py: refuse in plain words
        # instead of a traceback (the helpers are installed together, never mixed).
        raise Malformed("approval_binding.py does not match this checker (approval-mode protocol); install the matching helpers together")
    return reader(_runs_dir(), create)


# One owner-only helper for records and pending approval rounds alike.
_restrict = approval_binding.restrict


def _canonical(obj: object) -> bytes:
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


_SIGNED_FIELDS = (
    "approvals",
    "plan_sha256",
    "session_id",
    "repo",
    "deferrable_gap_types",
    # Fixed at `record create` and never rewritten: deleting `start_head` turned
    # every ticked task `met` with no commit check.
    "start_head",
    "nonce",
    "created",
)
# A schema-2 record also signs what makes it a minor record, so removing `scope`,
# `minor`, or a member, or relabelling it schema 1, fails verification. `excluded`
# is signed because it decides which late plans count as approved exclusions, and
# `completed` because it ends the record's authority (a forged one would silence it).
_SIGNED_MINOR_FIELDS = ("schema", "scope", "minor", "members", "excluded", "completed")
T027_DISPOSITION_PROTOCOL = 1
CHECKPOINT_PROTOCOL = 1
PLAN_AMENDMENT_PROTOCOL = 1
PLAN_REPAIR_ACTIONS = ("amend-plan", "resolve-legacy-blocker")
PLAN_CLASS_ACTION = "add-plan-class"
PLAN_NAME_GAPS_ACTION = "name-gaps"
REBIND_PROTOCOL = 1
PLAN_REBIND_ACTION = "rebind"
AUTHORITY_BRIDGE_PROTOCOL = 1
AUTHORITY_BRIDGE_FIELDS = ("v415_authority_format", "v415_authority_receipts", "v415_publication_operations")


def require_authority_bridge_protocol(record: dict) -> bool:
    if not any(field in record for field in AUTHORITY_BRIDGE_FIELDS):
        return False
    if (not all(field in record for field in AUTHORITY_BRIDGE_FIELDS)
            or type(record.get("v415_authority_format")) is not int or record["v415_authority_format"] != 1
            or record.get("schema") != SCHEMA_MINOR or record.get("scope") != "minor" or record.get("minor") != "v4.15"
            or any(getattr(module, "AUTHORITY_BRIDGE_PROTOCOL", None) != 1 for module in (_minor_module(), approval_binding, approval_page))):
        raise MinorConflict("bridge-consumer-incompatible")
    return True
MINOR_EXECUTION_PROTOCOL = 1
MINOR_EXECUTION_FIELDS = ("minor_execution_format", "minor_execution_permissions")


def require_minor_execution_protocol(record: dict, protocol: int | None) -> bool:
    """Typed authority needs explicit participation by every reader and signer."""
    present = [name in record for name in MINOR_EXECUTION_FIELDS]
    if not any(present):
        return False
    if (not all(present) or type(protocol) is not int or protocol != MINOR_EXECUTION_PROTOCOL
            or type(record.get("minor_execution_format")) is not int
            or record["minor_execution_format"] != MINOR_EXECUTION_PROTOCOL
            or record.get("schema") != SCHEMA_MINOR or record.get("scope") != "minor"
            or not isinstance(record.get("minor_execution_permissions"), list)
            or not record["minor_execution_permissions"]):
        raise MinorConflict("minor-execution-protocol-required")
    if getattr(_minor_module(), "MINOR_EXECUTION_PROTOCOL", None) != MINOR_EXECUTION_PROTOCOL:
        raise MinorConflict("minor-execution-consumer-incompatible")
    return True


MINOR_AMENDMENT_PROTOCOL = 1
MINOR_AMENDMENT_FIELDS = ("minor_amendment_format", "minor_amendments", "minor_amendment_members")


def require_minor_amendment_protocol(record: dict, protocol: int | None) -> bool:
    """Extension readers explicitly participate; legacy signatures cannot opt in accidentally."""
    if not isinstance(record, dict):
        raise MinorConflict("minor-amendment-record-invalid")
    present = [name in record for name in MINOR_AMENDMENT_FIELDS]
    if not any(present):
        return False
    if (not all(present) or type(protocol) is not int or protocol != MINOR_AMENDMENT_PROTOCOL
            or type(record.get("minor_amendment_format")) is not int
            or record["minor_amendment_format"] != MINOR_AMENDMENT_PROTOCOL
            or record.get("schema") != SCHEMA_MINOR or record.get("scope") != "minor"
            or not isinstance(record["minor_amendments"], list) or not record["minor_amendments"]
            or not isinstance(record["minor_amendment_members"], list)):
        raise MinorConflict("minor-amendment-protocol-required")
    if getattr(_minor_module(), "MINOR_AMENDMENT_PROTOCOL", None) != MINOR_AMENDMENT_PROTOCOL:
        raise MinorConflict("minor-amendment-consumer-incompatible")
    return True


def _hmac_payload(record: dict) -> dict:
    if not all(callable(getattr(approval_binding, name, None)) for name in ('transcript_decisions_valid', 'transcript_records_present')):
        raise MinorConflict('transcript-protocol-consumer-incompatible')
    bridge = require_authority_bridge_protocol(record)
    fields = _SIGNED_FIELDS
    if record.get("schema") == SCHEMA and "completed" in record:
        # The completion stamp ends a one-plan record's liveness, so it is signed once
        # present; a record without it signs exactly as before and still verifies.
        fields = _SIGNED_FIELDS + ("completed",)
    if record.get("schema") != SCHEMA:
        # Anything that is not a schema-1 record signs the minor fields too; a schema-1
        # payload stays exactly as it was, so existing records still verify.
        fields = _SIGNED_FIELDS + _SIGNED_MINOR_FIELDS
    if record.get("schema") != SCHEMA and "implementation_controller" in record:
        fields += ("implementation_controller",)
    payload = {k: record.get(k) for k in fields}
    if bridge:
        payload["v415_authority_domain"] = "nexus-v415-authority-bridge-v1"
        payload.update({field: record[field] for field in AUTHORITY_BRIDGE_FIELDS})
    if any(name in record for name in MINOR_AMENDMENT_FIELDS):
        payload["minor_amendment_domain"] = "nexus-native-minor-amendment-v1"
        payload.update({name: record.get(name) for name in MINOR_AMENDMENT_FIELDS})
    if any(name in record for name in MINOR_EXECUTION_FIELDS):
        payload["minor_execution_domain"] = "nexus-native-minor-execution-v1"
        payload.update({name: record.get(name) for name in MINOR_EXECUTION_FIELDS})
    if any(name in record for name in ('continuation_format', 'continuations')):
        if not callable(getattr(approval_binding, 'continuation_history_valid', None)):
            raise MinorConflict('continuation-protocol-consumer-incompatible')
        if not approval_binding.continuation_history_valid(record):
            raise MinorConflict('continuation-provenance-invalid')
        payload['continuation_domain'] = 'nexus-native-continuation-v1'
        payload.update({name: record.get(name) for name in ('continuation_format', 'continuations')})
    if not approval_binding.transcript_decisions_valid(record):
        raise MinorConflict('transcript-decision-provenance-invalid')
    if approval_binding.transcript_records_present(record):
        payload['transcript_approval_domain'] = 'nexus-native-transcript-approval-v1'
    if "plan_amendments" in record:
        if (record.get("schema") != SCHEMA or any(getattr(module, "PLAN_AMENDMENT_PROTOCOL", None) != PLAN_AMENDMENT_PROTOCOL
                                                  for module in (_minor_module(), approval_binding, approval_page))):
            raise MinorConflict("plan-amendment-consumer-incompatible")
        payload["plan_amendment_domain"] = "nexus-native-plan-amendment-v1"
        payload["plan_amendments"] = record["plan_amendments"]
    if "rebinds" in record:
        if (record.get("schema") != SCHEMA or any(getattr(module, "REBIND_PROTOCOL", None) != REBIND_PROTOCOL
                                                  for module in (_minor_module(), approval_binding, approval_page))):
            raise MinorConflict("rebind-consumer-incompatible")
        payload["rebind_domain"] = "nexus-native-rebind-v1"
        payload["rebinds"] = record["rebinds"]
    if "member_checkpoint_reconciliations" in record:
        payload["member_checkpoint_domain"] = "nexus-v4159-member-checkpoint-v1"
        payload["member_checkpoint_reconciliations"] = record["member_checkpoint_reconciliations"]
    if "v415_t027_unmeasured" in record:
        payload["v415_t027_domain"] = "nexus-v4159-t027-unmeasured-v1"
        payload["v415_t027_unmeasured"] = record["v415_t027_unmeasured"]
    return payload


def _sign(record: dict, key: bytes, *, minor_protocol: int | None = None, execution_protocol: int | None = None) -> str:
    if "member_checkpoint_reconciliations" in record and (record.get("schema") != SCHEMA_MINOR or record.get("scope") != "minor" or getattr(_minor_module(), "CHECKPOINT_PROTOCOL", None) != CHECKPOINT_PROTOCOL or getattr(approval_binding, "CHECKPOINT_PROTOCOL", None) != CHECKPOINT_PROTOCOL):
        raise MinorConflict("checkpoint-consumer-incompatible")
    if "v415_t027_unmeasured" in record and (
            record.get("schema") != SCHEMA_MINOR or record.get("scope") != "minor"
            or getattr(_minor_module(), "T027_DISPOSITION_PROTOCOL", None) != T027_DISPOSITION_PROTOCOL):
        raise MinorConflict("t027-consumer-incompatible")
    require_minor_amendment_protocol(record, minor_protocol)
    require_minor_execution_protocol(record, execution_protocol)
    return hmac.new(key, _canonical(_hmac_payload(record)), hashlib.sha256).hexdigest()



# Schema-2 mutation snapshots remain outside the signed JSON payload.
class MinorConflict(Malformed):
    """A stale or foreign controller must retry from a fresh verified snapshot."""


class MinorSnapshot(dict):
    def __init__(self, record: dict, path: Path, raw: bytes, ctx: RepoContext) -> None:
        super().__init__(record)
        self.record_path = path.resolve()
        self.loaded_sha256 = hashlib.sha256(raw).hexdigest()
        self.context = ctx


_MINOR_LEASE = ContextVar('minor_record_lease', default=None)


@contextmanager
def _minor_os_lock(lock_path: Path, budget):
    """One bounded stdlib OS lease; persistent sidecar is never stolen or deleted."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    _restrict(lock_path.parent, directory=True)
    handle = lock_path.open('a+b')
    locked = False
    try:
        _restrict(lock_path, directory=False)
        if lock_path.stat().st_size == 0:
            handle.write(b'0')
            handle.flush()
        deadline = time.monotonic() + min(3.0, budget.remaining())
        while True:
            handle.seek(0)
            try:
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise MinorConflict('minor-record-busy') from exc
                time.sleep(0.025)
        yield
    finally:
        try:
            if locked:
                handle.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


@contextmanager
def minor_creation_lease(ctx: RepoContext, token: str):
    """All linked roots serialize first discovery and creation for this minor."""
    cm = _minor_module()
    cm.parse_minor(sys.modules[__name__], token)
    common = cm._common_dir(ctx, ctx.root)
    if not common or not Path(common).is_absolute() or str(Path(common).resolve()) != common:
        raise MinorConflict('creation-common-directory-unavailable')
    identity = hashlib.sha256(_canonical([os.path.normcase(common), 'minor:' + token])).hexdigest()
    lock_path = _runs_dir() / 'creation-locks' / (identity + '.lock')
    with _minor_os_lock(lock_path, ctx.budget):
        yield


@contextmanager
def minor_lease(path: Path, expected: str | None, ctx: RepoContext):
    """Full-byte CAS under the unchanged original-record-adjacent lease."""
    path = path.resolve()
    active = _MINOR_LEASE.get()
    if active is not None:
        if active['path'] != path:
            raise MinorConflict('nested-minor-record-conflict')
        yield active
        return
    with _minor_os_lock(path.with_name(path.stem + '.mutation.lock'), ctx.budget):
        raw = path.read_bytes() if path.exists() else None
        actual = hashlib.sha256(raw).hexdigest() if raw is not None else None
        if actual != expected:
            raise MinorConflict('minor-record-changed')
        current = json.loads(raw) if raw is not None else None
        if current is not None:
            cm = _minor_module()
            try:
                cm.require_controller(sys.modules[__name__], ctx, current, path)
            except MinorConflict as exc:
                # BG-16: a completed record outlives its removed controller (BG-14). This is
                # only a first gate: `completed` is signed, so each command's `_verified`
                # still refuses a record whose stamp was added without the key.
                if str(exc) != 'controller-mismatch' or not cm._retired_controller_ok(sys.modules[__name__], ctx, current, path):
                    raise
        active = {'path': path, 'expected': expected, 'ctx': ctx}
        token = _MINOR_LEASE.set(active)
        try:
            yield active
            latest = path.read_bytes() if path.exists() else None
            latest_digest = hashlib.sha256(latest).hexdigest() if latest is not None else None
            if latest_digest != active['expected']:
                raise MinorConflict('minor-record-changed')
        finally:
            _MINOR_LEASE.reset(token)


@contextmanager
def minor_transaction(record: MinorSnapshot):
    if not isinstance(record, MinorSnapshot):
        raise MinorConflict('minor-snapshot-required')
    with minor_lease(record.record_path, record.loaded_sha256, record.context) as lease:
        yield lease


def minor_operation(function):
    """Serialize native minor entry points before consuming genuine input."""
    @wraps(function)
    def wrapped(args):
        if not _scoped(args):
            return function(args)
        cm = _minor_module()
        ctx = cm.repo_context(sys.modules[__name__], args)
        path = cm.record_file(sys.modules[__name__], ctx, args.minor)
        raw = path.read_bytes() if path.exists() else None
        expected = hashlib.sha256(raw).hexdigest() if raw is not None else None
        with minor_lease(path, expected, ctx):
            return function(args)
    return wrapped


def resolve_minor_controller(path: Path, session: str, *, budget_seconds: float = BUDGET_SECONDS, minor_protocol: int | None = None, execution_protocol: int | None = None) -> tuple[RepoContext, MinorSnapshot]:
    """Trusted siblings resolve execution identity; raw JSON is only a lookup hint."""
    raw = path.read_bytes()
    record = json.loads(raw)
    require_minor_amendment_protocol(record, minor_protocol)
    require_minor_execution_protocol(record, execution_protocol)
    key = _secret(create=False)
    if (not isinstance(record, dict) or key is None
            or not hmac.compare_digest(str(record.get('approvals_hmac', '')), _sign(record, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL))
            or record.get('session_id') != session):
        raise MinorConflict('record-tampered-or-session-mismatch')
    binding = record.get('implementation_controller') or {}
    root = Path(str(binding.get('repo_root') or record.get('repo_root', '')))
    ctx = RepoContext(root, Budget(min(BUDGET_SECONDS, budget_seconds)))
    cm = _minor_module()
    snapshot = MinorSnapshot(record, path, raw, ctx)
    cm.require_controller(sys.modules[__name__], ctx, snapshot, snapshot.record_path)
    if not cm._verified(sys.modules[__name__], ctx, snapshot.get('minor'), snapshot, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL):
        raise MinorConflict('minor-authority-unverified')
    return ctx, snapshot


def historical_host_cwds(record: dict) -> set[str]:
    """Caller supplies only an authenticated record; no unsigned redirect confers authority."""
    binding = record.get('implementation_controller') or {}
    origin = binding.get('origin_root')
    return {str(Path(origin).resolve())} if isinstance(origin, str) else set()


def _replace_record(tmp: Path, path: Path) -> None:
    """os.replace, retried briefly when Windows reports the target open in another reader.

    Python opens files without FILE_SHARE_DELETE, so a parallel reader holding the record
    makes the rename fail with PermissionError. The last attempt raises unchanged.
    """
    for delay in (0.05, 0.1, 0.2, 0.4):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(delay)
    os.replace(tmp, path)


def _write_record(path: Path, record: dict, *, lineage: dict | None = None) -> None:
    """Write a record. `lineage` is the record this one derives from when it is not the file at `path` (a rebind copy)."""
    minor = record.get('schema') == SCHEMA_MINOR and record.get('scope') == 'minor'
    if not minor:
        if lineage is not None or path.is_file():
            if lineage is not None:
                previous = lineage
            else:
                try:
                    previous = json.loads(path.read_bytes())
                except (OSError, ValueError):
                    previous = None
            _check_rebind_write(previous or {}, record)
            approval_binding.check_continuation_write(_runs_dir(), previous or {}, record)
            _check_plan_owner_write(previous or {}, record, path)
            _check_plan_amendment_write(previous or {}, record)
            if isinstance(previous, dict) and any(name in previous for name in MINOR_AMENDMENT_FIELDS):
                raise MinorConflict("minor-amendment-history-removed")
            if isinstance(previous, dict) and any(name in previous for name in MINOR_EXECUTION_FIELDS):
                raise MinorConflict("minor-execution-history-removed")
            if isinstance(previous, dict) and "member_checkpoint_reconciliations" in previous:
                raise MinorConflict("checkpoint-history-removed")
            if isinstance(previous, dict) and "v415_t027_unmeasured" in previous:
                raise MinorConflict("t027-history-removed")
            if isinstance(previous, dict) and any(field in previous for field in AUTHORITY_BRIDGE_FIELDS):
                raise MinorConflict("bridge-history-removed")
        path.parent.mkdir(parents=True, exist_ok=True)
        _restrict(path.parent, directory=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        _restrict(tmp, directory=False)
        _replace_record(tmp, path)

        return
    active = _MINOR_LEASE.get()
    if minor and active is None:
        with minor_transaction(record):
            _write_record(path, record)
        return
    if minor:
        path = path.resolve()
        if active['path'] != path:
            raise MinorConflict('minor-record-path-changed')
        if isinstance(record, MinorSnapshot) and record.loaded_sha256 != active['expected']:
            raise MinorConflict('minor-snapshot-changed')
        raw = path.read_bytes() if path.exists() else None
        actual = hashlib.sha256(raw).hexdigest() if raw is not None else None
        if actual != active['expected']:
            raise MinorConflict('minor-record-changed')
        key = _secret(create=False)
        if key is None or not hmac.compare_digest(str(record.get('approvals_hmac', '')), _sign(record, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)):
            raise MinorConflict('unsigned-minor-write')
        previous = json.loads(raw) if raw is not None else {}
        approval_binding.check_continuation_write(_runs_dir(), previous, record)
        _minor_module().check_authority_bridge_write(sys.modules[__name__], active["ctx"], previous, record)
        if "member_checkpoint_reconciliations" in previous or "member_checkpoint_reconciliations" in record:
            _minor_module().check_checkpoint_write(sys.modules[__name__], active["ctx"], previous, record)
        if "v415_t027_unmeasured" in previous or "v415_t027_unmeasured" in record:
            _minor_module().check_t027_write(sys.modules[__name__], active['ctx'], previous, record)
        _minor_module().check_minor_execution_write(sys.modules[__name__], active['ctx'], previous, record)
        _minor_module().check_minor_amendment_write(sys.modules[__name__], active['ctx'], previous, record)
        _minor_module().check_historical_scope_write(sys.modules[__name__], active['ctx'], previous, record)
        _minor_module().check_manifest_permission_write(sys.modules[__name__], active['ctx'], previous, record)
        _minor_module().check_v415_compatibility_write(sys.modules[__name__], active['ctx'], previous, record)
        _minor_module().check_member_paths_write(sys.modules[__name__], active['ctx'], previous, record)
        _minor_module().check_read_correction_write(sys.modules[__name__], active['ctx'], previous, record)
        _minor_module().check_implementation_withdrawal_write(sys.modules[__name__], active['ctx'], previous, record)
    path.parent.mkdir(parents=True, exist_ok=True)
    _restrict(path.parent, directory=True)
    descriptor, name = tempfile.mkstemp(prefix=path.stem + '.', suffix='.tmp', dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as handle:
            json.dump(record, handle, indent=2, sort_keys=True)
            handle.write('\n')
        _restrict(tmp, directory=False)
        _replace_record(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    if minor:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        active['expected'] = digest
        if isinstance(record, MinorSnapshot):
            record.loaded_sha256 = digest


class RecordState:
    """The loaded record plus the verdict its state forces, if any."""

    def __init__(self) -> None:
        self.record: dict | None = None
        self.forced: tuple[str, int] | None = None  # (verdict line, exit code)
        self.notices: list[str] = []


TAMPERED = ("BLOCKED: record-tampered", EXIT_BLOCKED)


def read_record(ctx: RepoContext, path: Path, *, max_bytes: int | None = None) -> dict | None:
    """The raw record at `path`, or None when it sits in a working tree or is unreadable.

    Callers treat None for an existing file as `record-tampered`. Unavailable
    Git provenance or an explicit read bound raises ObservationUnavailable instead of asserting integrity.
    """
    rc, out = _run(
        [ctx.git, "-C", str(path.parent), "rev-parse", "--is-inside-work-tree"],
        ctx.budget,
    )
    if rc == -1:
        raise _minor_module().ObservationUnavailable("record.provenance")
    if rc == 0 and out.strip() == "true":
        tracked_rc, _ = _run(
            [ctx.git, "-C", str(path.parent), "ls-files", "--error-unmatch", "--", path.name],
            ctx.budget,
        )
        if tracked_rc == -1:
            raise _minor_module().ObservationUnavailable("record.provenance")
        if tracked_rc != 1:
            return None
    return _read_record_json(ctx, path, max_bytes=max_bytes)


def _read_record_json(ctx: RepoContext, path: Path, max_bytes: int | None = None) -> dict | None:
    """Parse fresh bytes after the caller verifies record provenance."""
    try:
        with path.open("rb") as handle:
            raw = handle.read() if max_bytes is None else handle.read(max_bytes + 1)
    except OSError as exc:
        if max_bytes is not None:
            raise _minor_module().ObservationUnavailable("record.unreadable") from exc
        return None
    if max_bytes is not None and len(raw) > max_bytes:
        raise _minor_module().ObservationUnavailable("record.text-limit")
    try:
        record = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(record, dict):
        return None
    return MinorSnapshot(record, path, raw, ctx) if record.get("schema") == SCHEMA_MINOR else record


def _record_batch_provenance(ctx: RepoContext, parent: Path, names: frozenset[str]) -> tuple:
    """Observe one parent's Git identity and exact tracked record membership."""
    argv = [ctx.git, "-C", str(parent)]
    rc, out = _run([*argv, "rev-parse", "--is-inside-work-tree"], ctx.budget)
    if rc == -1:
        raise _minor_module().ObservationUnavailable("record.provenance")
    if rc != 0 or out.strip() != "true":
        return rc, out, frozenset()
    identity = []
    for option in ("--absolute-git-dir", "--show-toplevel"):
        identity_rc, value = _run([*argv, "rev-parse", option], ctx.budget)
        if identity_rc != 0 or not value.strip():
            raise _minor_module().ObservationUnavailable("record.provenance")
        identity.append(value)
    tracked_rc, tracked = _run(
        [ctx.git, "--literal-pathspecs", "-C", str(parent), "ls-files", "-z", "--"], ctx.budget
    )
    if tracked_rc != 0:
        raise _minor_module().ObservationUnavailable("record.provenance")
    return tuple(identity), frozenset(tracked.split("\0")) & names


@contextmanager
def record_read_batch(ctx: RepoContext, paths: list[Path]) -> Iterator[Callable[[Path], dict | None]]:
    """Validate provenance before and after a successful discovery batch.

    The caller must leave the context before returning discovered authority. Each
    read parses fresh bytes; standalone reads and later lease batches stay fresh.
    """
    allowed = frozenset(str(path) for path in paths)
    parent = paths[0].parent if paths else None
    if any(str(path.parent) != str(parent) for path in paths):
        raise _minor_module().ObservationUnavailable("record.provenance")
    names = frozenset(path.name for path in paths)
    before = _record_batch_provenance(ctx, parent, names) if parent else None
    tracked = before[-1] if before is not None else frozenset()
    active = True

    def read(path: Path) -> dict | None:
        if not active or str(path) not in allowed:
            raise _minor_module().ObservationUnavailable("record.provenance")
        return None if path.name in tracked else _read_record_json(ctx, path)

    try:
        yield read
    finally:
        active = False
    # Only normal exits return authority; never mask an already verified failure.
    if parent and _record_batch_provenance(ctx, parent, names) != before:
        raise _minor_module().ObservationUnavailable("record.provenance")


def load_record(ctx: Context, session: str | None) -> RecordState:
    """Load this plan's record, dispatching on `schema`.

    Schema 1 is the per-plan record, unchanged. A schema-2 (minor) record lives
    under a `minor:vX.Y` key and is loaded by `completion_minor.load_minor`; one
    found under a plan key is tampered, as is any unknown schema.
    """
    state = RecordState()
    path = ctx.record_path()
    if not path.is_file():
        return state
    record = read_record(ctx, path)
    if record is None or record.get("schema") != SCHEMA:
        state.forced = TAMPERED
        return state
    return _load_schema1(ctx, record, session, state)


def _load_schema1(
    ctx: Context, record: dict, session: str | None, state: RecordState
) -> RecordState:
    tampered = TAMPERED
    if session and record.get("session_id") != session:
        state.notices.append("run record bound to another session ignored")
        return state
    key = _secret(create=False)
    if (
        record.get("schema") != SCHEMA
        or key is None
        or not ctx.plan_hash_matches(record.get("plan_sha256"))
        or not hmac.compare_digest(
            str(record.get("approvals_hmac", "")), _sign(record, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
        )
    ):
        state.forced = tampered
        return state
    if "plan_amendments" in record and not _minor_module().plan_amendments_valid(sys.modules[__name__], ctx, record):
        state.forced = tampered
        return state
    if ("rebinds" in record or _minor_module().has_rebind_continuation(record)) and not _minor_module().rebinds_valid(sys.modules[__name__], ctx, record):
        state.forced = tampered
        return state
    # No expiry: an approval holds until its run completes or the user retires it
    # (completion contract, "Run record lifetime"), however long the run takes.
    state.record = record
    if record.get("pause"):
        state.forced = ("PAUSED", EXIT_PAUSED)
        return state
    open_blockers = [b for b in record.get("blockers", []) if b.get("open")]
    if open_blockers:
        state.forced = (f"BLOCKED: {open_blockers[0]['category']}", EXIT_BLOCKED)
    return state


def effective_source_branch(record: dict | None) -> str | None:
    """Resolve the branch only after the approval protocol has been checked."""
    return approval_binding.effective_source_branch(record)


def _signed_start_exclusion(ctx: RepoContext, record: dict | None, start: str | None, problem: str | None) -> str | None:
    """The signed start commit when a rebound run counts from another commit and the signed one exists locally."""
    signed = (record or {}).get("start_head")
    if problem or not (record or {}).get("rebinds") or not isinstance(signed, str) or signed == start:
        return None
    return signed  # run_start already proved it exists locally


def run_start(ctx: RepoContext, record: dict | None) -> tuple[str | None, str | None]:
    """(start commit tasks count from, problem). A rebound run counts from its mapped start commit.

    The mapped commit is checked again on every call: it must exist, be an ancestor of HEAD and
    still have the recorded tree. Otherwise the problem is set and no task may read `met`.
    """
    record = record or {}
    start = record.get("start_head")
    mapped = next((e["start"] for e in reversed(record.get("rebinds") or [])
                   if isinstance(e, dict) and isinstance(e.get("start"), dict)), None)
    if mapped is None:
        return start, None
    commit = mapped.get("mapped")
    git = [ctx.git, "-C", str(ctx.root)]
    if (not isinstance(commit, str) or _run([*git, "cat-file", "-e", commit + "^{commit}"], ctx.budget)[0] != 0
            or _run([*git, "merge-base", "--is-ancestor", commit, "HEAD"], ctx.budget)[0] != 0):
        problem = True
    else:
        rc, tree = _run([*git, "rev-parse", "--verify", "-q", commit + "^{tree}"], ctx.budget)
        problem = rc != 0 or tree.strip() != mapped.get("start_tree")
        signed = record.get("start_head")
        if not problem and signed != commit:
            # The mapping only counts work after the signed start's own history; without that
            # history the exclusion cannot be applied, so nothing may read met.
            problem = not isinstance(signed, str) or _run([*git, "cat-file", "-e", signed + "^{commit}"], ctx.budget)[0] != 0
    if problem:
        ctx.notices.append("the rebound start commit is no longer part of this branch or has changed; tasks cannot be verified against it")
        return start, "rebind-start-unverifiable"
    return commit, None


def _semver_key(value: object) -> tuple[int, int, int] | None:
    """`(major, minor, patch)` for an exact `vX.Y.Z`, else None (malformed members never sort)."""
    match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", value) if isinstance(value, str) else None
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def _successors(record: dict, version: str) -> list[dict]:
    """Later well-formed members in version order; malformed entries are left to the member gates."""
    own = _semver_key(version)
    if own is None:
        return []
    later = [m for m in record.get("members") or [] if isinstance(m, dict)
             and (key := _semver_key(m.get("version"))) is not None and key > own]
    return [{key: m.get(key) for key in ("version", "source_branch", "target_branch", "start_head")}
            for m in sorted(later, key=lambda m: _semver_key(m.get("version")))]


def project(record: dict, version: str) -> dict | None:
    """The per-plan view of a record, so `evaluate`, the gates, and the runner keep one path.

    A schema-1 record is its own view. A schema-2 record yields the member whose
    `version` matches (members are identified by version, never by path), with the
    record's frozen remote and repository and the member's own branches, tag,
    cleanup, and classes plus the minor-level classes. Returns None when no member
    has that version.
    """
    if record.get("schema") == SCHEMA:
        return record
    cm = _minor_module()
    members = cm.effective_members(sys.modules[__name__], record)
    member = next(
        (m for m in members if isinstance(m, dict) and m.get("version") == version),
        None,
    )
    if member is None:
        return None
    minor = record.get("approvals") or {}
    own = member.get("approvals") or {}
    cleanup = own.get("cleanup") or {"branches": [], "worktrees": []}
    archives = [{"version": m.get("version"), "archived": m["archived"]} for m in members
                if isinstance(m, dict) and isinstance(m.get("archived"), dict)]
    approvals = {
        "plan": member.get("plan_path"),
        "remote_url": minor.get("remote_url"),
        "push_remote_url": minor.get("push_remote_url"),
        "repo": record.get("repo"),
        "source_branch": member.get("source_branch"),
        "target_branch": member.get("target_branch") or "develop",
        "release_version": member.get("release_version") or version,
        "tag": member.get("tag") or version,
        "cleanup": cleanup,
        "classes": cm.member_classes(record, member),
        "spend_caps": minor.get("spend_caps") or {},
        **cm.member_authorization(record, member),
        **({'transcript_decisions': minor['transcript_decisions']} if 'transcript_decisions' in minor else {}),
        "supplemental_gap_migrations": minor.get("supplemental_gap_migrations", []),
        "condition_probe_bindings": minor.get("condition_probe_bindings", []),
        "conditional_outcome": own.get("conditional_outcome"),
    }
    view = {
        "schema": record.get("schema"),
        "scope": "member",
        "version": member["version"],
        "plan_path": member.get("plan_path"),
        "member_start_head": member.get("start_head"),
        "minor": record.get("minor"),
        "plan": member.get("plan_path"),
        "plan_sha256": member.get("plan_sha256"),
        "repo_root": record.get("repo_root"),
        "remote_url": record.get("remote_url"),
        "repo": record.get("repo"),
        "session_id": record.get("session_id"),
        **({name: record[name] for name in ('continuation_format', 'continuations')}
           if 'continuation_format' in record else {}),
        "worktree": (member.get("implementation") or {}).get("worktree") or member.get("worktree") or record.get("worktree"),
        "start_head": member.get("start_head") or (member.get("implementation") or {}).get("base_head") or record.get("start_head"),
        # Ordinary new gaps never migrate; exact frozen recording tasks have a separate disposition.
        "minor_start_head": record.get("start_head"),
        **({"member_checkpoint_reconciliations": record["member_checkpoint_reconciliations"], "checkpoint_member": member} if "member_checkpoint_reconciliations" in record and member["version"] == cm.T027_MEMBER else {}),
        **({"v415_t027_unmeasured": record["v415_t027_unmeasured"]} if "v415_t027_unmeasured" in record else {}),
        **({"amendment_gap_grants": cm.amendment_gap_grants(record)} if "minor_amendments" in record else {}),
        "successors": _successors(record, version),
        "nonce": record.get("nonce"),
        "created": record.get("created"),
        "approvals": approvals,
        # Minor runs have no deferrable state: a gap is fixed or migrated.
        "deferrable_gap_types": [],
        "cleanup": cleanup,
        "blockers": record.get("blockers") or [],
        "pause": record.get("pause"),
        # A member archived on release carries its signed archived identity, and the view
        # carries every member's, so no archive commit counts as this member's task work;
        # a record where no member has one projects exactly as before.
        **({"archived": member["archived"]} if "archived" in member else {}),
        **({"member_archives": archives} if archives else {}),
    }
    if any(field in record for field in AUTHORITY_BRIDGE_FIELDS):
        view["v415_authority"] = cm.authority_bridge_projection(sys.modules[__name__], record, version)
    return cm.checkpoint_projected_view(record, member, view) if "member_checkpoint_reconciliations" in record else view


def _parse_time(value: object) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------- predicates


def evaluate(ctx: Context, record: dict | None, *, task_authority: V415TaskAuthority | None = None) -> tuple[list[tuple[str, str]], int]:
    """Return ([(predicate id, status)], deferred item count)."""
    results: list[tuple[str, str]] = []
    approvals = (record or {}).get("approvals", {})
    start, start_problem = run_start(ctx, record)
    ctx.task_exclude = _signed_start_exclusion(ctx, record, start, start_problem)
    disposition, outcome = conditional_status(ctx, record)
    if disposition != "n/a":
        results.append(("release.disposition", disposition))
    t027_deferred = False
    held = _minor_module().v217_hold_tasks(sys.modules[__name__], ctx, record)
    if held:
        ctx.notices.append("v2.17.2 HOLD, skipped without scoring: " + ", ".join(sorted(held)))
    history: dict[str, str] = {}
    if (start and not start_problem and record and task_authority is None and outcome is None
            and not held and _minor_module().archive_active(record)):
        paths = list(dict.fromkeys(p for _, checked, p in ctx.tasks if checked and p and DATE_PLACEHOLDER not in p))
        if len(paths) >= 16 and _start_is_ancestor(ctx, start):
            history = _minor_module().archive_task_batch(ctx, ctx.version, paths, start, record)
    for tid, checked, path in ctx.tasks:
        if checked and path in history:
            results.append((f"task.{tid}", history[path]))
            continue
        if tid in held:
            results.append((f"task.{tid}", "n/a"))
            continue
        skipped = outcome is not None and tid in outcome["request"]["tasks"]
        t027 = tid == "T027" and not checked and _minor_module().t027_task_deferred(
            sys.modules[__name__], ctx, record)
        t027_deferred = t027_deferred or t027
        results.append((f"task.{tid}", "deferred" if t027 else "met" if checked and skipped else (
            ("cannot-verify" if checked and path else "unmet") if start_problem else _task_status(
                ctx, checked, path, start, record, task_id=tid, task_authority=task_authority))))
    # A dependent local proof uses this evaluation's fresh outcome directly.
    # The token is never stored on the record, context, or across evaluate calls.
    if outcome is None:
        gaps_status, deferred = _gaps_status(ctx, record)
    else:
        # BG-20: a verified outcome on a plan marked superseded since carries the frozen hash.
        frozen = (record or {}).get('plan_sha256')
        held = frozen if frozen_plan_holds(ctx, frozen) else ctx.plan_hash()
        proof = (ctx, hashlib.sha256(_canonical(outcome)).hexdigest(), (record or {}).get('nonce'), held)
        gaps_status, deferred = _gaps_status(ctx, record, proof)
    results.append(("gaps.version", gaps_status))
    if t027_deferred and (gaps_status != "deferred" or not _minor_module().t027_gap_open(sys.modules[__name__], ctx, record)):
        # Keep the accepted unmeasured task visible after its gap really migrates.
        deferred += 1
    evidence = _evidence_file(ctx, record)
    results.append(
        ("evidence.file", "met" if evidence and _has_sections(evidence) else "unmet")
    )
    results.append(("tests.evidence", _tests_status(ctx, evidence, start)))
    results.append(("approval.remote", _approved_remote_status(ctx, record)))
    repo = approvals.get("repo") or ctx.default_repo
    branch = effective_source_branch(record) or f"feat/{ctx.version}-{ctx.slug}"
    target = approvals.get("target_branch") or "develop"
    results.append(("integration.merged", _pr_merged(ctx, repo, branch)))
    results.append(("integration.checks", _pr_checks(ctx, repo, branch, target, start)))
    tag = approvals.get("tag") or ctx.version
    release_tag = "n/a" if outcome else _tag_status(ctx, tag)
    results.append(("release.tag", release_tag))
    results.append(("release.changelog", "n/a" if outcome else _changelog_status(ctx)))
    results.append(("release.version-sync", _version_sync(ctx, start)))
    results.append(("release.github", "n/a" if outcome else _release_status(ctx, repo, tag)))
    # Main ancestry can only be checked once the release tag exists.
    results.append(("release.main", _main_contains(ctx, tag) if release_tag == "met" else release_tag))
    cleanup = approvals.get("cleanup") or {}
    results.append(
        ("cleanup.branches", _branches_gone(ctx, cleanup.get("branches") or [branch]))
    )
    results.append(
        ("cleanup.worktree", _worktrees_gone(ctx, cleanup.get("worktrees"), branch))
    )
    classes = {c.get("class") for c in approvals.get("classes") or [] if isinstance(c, dict)}
    # A minor member's projection never carries it: the minor verdict owns the final pass.
    if record is not None and record.get("schema") == SCHEMA and "cleanup-merged" in classes:
        results.append(("cleanup.merged", _cleanup_merged_status(ctx, record, repo, branch)))
    if record is None or record.get("schema") == SCHEMA:
        results += _plan_close_results(ctx, record, repo)
    return results, deferred


def _plan_close_results(ctx: Context, record: dict | None, repo: str) -> list[tuple[str, str]]:
    """`gaps.carried`, `archive.minor`, and `archive.empty-dirs` for a one-plan run.

    A minor member's projection never reaches here: the minor close owns its gaps
    and its archive (completion contract, "Single-plan carry and archive").
    """
    cm, me = _minor_module(), sys.modules[__name__]
    last = cm.last_plan_status(me, ctx, ctx.version, repo)
    results = [("gaps.carried", cm.gaps_carried_status(me, ctx, ctx.version, record, last))]
    if last == "unmet":
        return results + [("archive.minor", "n/a"), ("archive.empty-dirs", "n/a")]
    if last == "cannot-verify":
        return results + [("archive.minor", "cannot-verify"), ("archive.empty-dirs", "cannot-verify")]
    token = "v{}.{}".format(*cm.minor_of(ctx.version))
    return results + [
        ("archive.minor", cm.archive_minor_status(me, ctx, token, record)),
        ("archive.empty-dirs", cm.empty_dirs_status(ctx)),
    ]


def _approved_remote_status(ctx: RepoContext, record: dict | None) -> str:
    if record is None:
        return "cannot-verify"
    if record.get("schema") == SCHEMA_MINOR and record.get("scope") == "minor":
        # An authenticated parent has no single branch: verify every frozen member route.
        members = _minor_module().effective_members(sys.modules[__name__], record)
        if not isinstance(members, list) or not members:
            return "cannot-verify"
        views, versions = [], set()
        for member in members:
            if (not isinstance(member, dict)
                    or not re.fullmatch(r"v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)", str(member.get("version", "")))
                    or not isinstance(member.get("approvals"), dict)):
                return "cannot-verify"
            version = member["version"]
            if version in versions:
                return "cannot-verify"
            versions.add(version)
            view = project(record, version)
            branch = (view or {}).get("approvals", {}).get("source_branch")
            if not isinstance(branch, str) or not branch.strip():
                return "cannot-verify"
            views.append(view)
        statuses = [_approved_remote_status(ctx, view) for view in views]
        if all(status == "met" for status in statuses):
            return "met"
        return "unmet" if all(status in {"met", "unmet"} for status in statuses) else "cannot-verify"
    approvals = record.get("approvals", {})
    expected_url = approvals.get("push_remote_url")
    if not expected_url or ctx.push_remote_url != expected_url:
        return "unmet"
    branch = str(effective_source_branch(record) or f"feat/{ctx.version}-{ctx.slug}")
    # v4.13.5 WN-2 and WN-3: the push must go to origin, over a route no override
    # can redirect, to a host resolved with the ssh git itself runs.
    status, pushed_repo, reason = repo_host.verify_push_route(
        ctx.root, ctx.push_remote_url, git=ctx.git, run=ctx.run, branch=branch
    )
    if status != "met":
        ctx.notices.append(f"approval.remote {status}: {reason}")
        return status
    approved_repo = str(approvals.get("repo") or "")
    return "met" if pushed_repo and pushed_repo.lower() == approved_repo.lower() else "unmet"


# A plan can name a dated record it creates (a decision record) by its template, for
# example `docs/decisions/proposed/policy/YYYY-MM-DD-slug.md`, because the date is not
# known when the plan is frozen. No file can carry that literal name.
DATE_PLACEHOLDER = "YYYY-MM-DD"


def _conditional_blocks(text: str) -> dict[str, str]:
    matches = list(TASK_RE.finditer(text))
    return {match[2]: text[match.start(): matches[i + 1].start() if i + 1 < len(matches) else len(text)]
            for i, match in enumerate(matches)}


def _conditional_path(path: object) -> str:
    if (not isinstance(path, str) or not re.fullmatch(r"[A-Za-z0-9_./-]+", path) or path.startswith(("/", "-"))
            or any(part in {"", ".", ".."} for part in path.split("/")) or ":" in path):
        raise ValueError("conditional evidence needs an exact repository-relative path")
    return path


def _conditional_blob(ctx: Context, commit: str, path: str) -> bytes:
    spec = commit + ":" + path
    rc, size = _run([ctx.git, "-C", str(ctx.root), "cat-file", "-s", spec], ctx.budget)
    if rc != 0 or not size.strip().isdigit() or int(size) > 16 * 1024 * 1024:
        raise ValueError("conditional evidence is unreadable or too large")
    try:
        proc = subprocess.run([ctx.git, "-C", str(ctx.root), "cat-file", "blob", spec],
                              capture_output=True, timeout=ctx.budget.remaining(), env=_env(), **NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("cannot verify conditional evidence") from exc
    if proc.returncode:
        raise ValueError("cannot verify conditional evidence")
    return proc.stdout


def _commit_identity(ctx: RepoContext, commit: str) -> tuple | None:
    """The fields a history rewrite keeps: tree, author, committer, message, parent trees.

    BG-18: the message is compared without its trailing newlines, because git
    normalizes them and a rewrite may add or drop one. Every other byte still counts.
    """
    rc, raw = _run([ctx.git, "-C", str(ctx.root), "cat-file", "commit", commit], ctx.budget)
    if rc != 0 or "\n\n" not in raw:
        return None
    header, message = raw.split("\n\n", 1)
    fields: dict[str, list[str]] = {}
    for line in header.split("\n"):
        if not line.startswith(" "):
            key, _, value = line.partition(" ")
            fields.setdefault(key, []).append(value)
    if any(len(fields.get(key, [])) != 1 for key in ("tree", "author", "committer")):
        return None
    parents = fields.get("parent", [])
    parent_trees: tuple[str, ...] = ()
    if parents:
        rc, trees = _run([ctx.git, "-C", str(ctx.root), "rev-parse", *(p + "^{tree}" for p in parents)], ctx.budget)
        if rc != 0 or len(trees.split()) != len(parents):
            return None
        parent_trees = tuple(trees.split())
    return fields["tree"][0], fields["author"][0], fields["committer"][0], message.rstrip("\n"), parent_trees


def _faithful_twin(ctx: RepoContext, merge: str, tip: str) -> str | None:
    """BG-17: the single commit on `tip` that a history rewrite made from `merge`.

    A rewrite keeps the tree, author and committer (with dates), message and the
    ordered parent trees; only the ids change. Zero or several matches return None.
    """
    want = _commit_identity(ctx, merge)
    if want is None:
        return None
    count = len(want[4])
    rc, listing = _run([ctx.git, "-C", str(ctx.root), "-c", "log.showSignature=false", "log", "--no-color",
                        "--format=%H %T", f"--min-parents={count}", f"--max-parents={count}", tip], ctx.budget)
    if rc != 0:
        return None
    matches = [sha for sha, tree in (line.split() for line in listing.splitlines() if line.strip())
               if tree == want[0] and sha != merge and _commit_identity(ctx, sha) == want]
    return matches[0] if len(matches) == 1 else None


def conditional_request(ctx: Context, record: dict, request: object) -> dict:
    """Validate the complete bounded decline displayed before genuine native consent.

    This is not authority by itself. Only a consumed answer stored inside signed
    approvals can make these named task and release dispositions effective.
    """
    fields = {"outcome", "plan_sha256", "condition", "tasks", "evidence", "head", "merge"}
    if record.get("schema") != SCHEMA_MINOR or not isinstance(request, dict) or set(request) != fields or request["outcome"] != "declined":
        raise ValueError("conditional outcome must be one complete declined disposition")
    parts = ctx.version.split(".")
    active = f"docs/releases/{parts[0]}/{'.'.join(parts[:2])}/plans/"
    archived = active.replace("docs/releases/", "docs/archives/", 1)
    existing = (record.get("approvals") or {}).get("conditional_outcome") or {}
    origin = (existing.get("origin") or {}).get("plan_path")
    if not ctx.rel.startswith(active) and not (ctx.rel.startswith(archived) and origin == ctx.rel.replace("docs/archives/", "docs/releases/", 1)):
        raise ValueError("conditional outcome requires its canonical active plan or authenticated archive binding")
    # BG-19: a frozen plan marked superseded afterwards still holds.
    if (request["plan_sha256"] != record.get("plan_sha256") or not frozen_plan_holds(ctx, request["plan_sha256"])
            or not isinstance(request["condition"], str) or not 1 <= len(request["condition"]) <= 500):
        raise ValueError("conditional outcome differs from the frozen plan")
    if not re.search(r"(?i)On a full decline, stop after the merge: no tag\b", ctx.text):
        raise ValueError("frozen plan does not authorize this no-tag decline")
    start = record.get("start_head")
    if any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value)
           for value in (start, request["head"], request["merge"])):
        raise ValueError("conditional outcome needs exact start, head and merge commits")
    tasks, evidence = request["tasks"], request["evidence"]
    if (not isinstance(tasks, list) or not tasks or len(tasks) > 128
            or any(not isinstance(t, str) for t in tasks) or len(set(tasks)) != len(tasks)
            or not isinstance(evidence, list) or not evidence or len(evidence) > 32):
        raise ValueError("conditional outcome needs unique tasks and committed evidence")
    blocks = _conditional_blocks(ctx.text)
    checked = {tid: (done, path) for tid, done, path in ctx.tasks}
    tracked: set[str] = set()
    for commit in (start, request["head"], request["merge"]):
        rc, names = _run([ctx.git, "-C", str(ctx.root), "ls-tree", "-r", "--name-only", "-z", commit], ctx.budget)
        if rc != 0:
            raise ValueError("conditional protected tree cannot be enumerated")
        tracked.update(name for name in names.split("\0") if name)
    rc, names = _run([ctx.git, "-C", str(ctx.root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], ctx.budget)
    if rc != 0:
        raise ValueError("conditional protected index cannot be enumerated")
    tracked.update(name for name in names.split("\0") if name)
    protected: set[str] = set()
    hashes = {}
    for tid in tasks:
        block = blocks.get(tid, "")
        prompt = block.split("**Prompt**:", 1)[-1].lstrip()
        if (tid not in checked or not checked[tid][0] or not prompt.startswith("> Run only ")
                or not re.match(r"> Run only (?:if at least one slot passed every gate|for slots that passed every gate|on admission)\.", prompt)):
            raise ValueError("only checked frozen admission-conditional tasks may be declined")
        protected.add(_conditional_path(checked[tid][1]))
        for path in re.findall(r"`([^`\n]+)`", block):
            if re.fullmatch(r"[A-Za-z0-9_./-]+\.[A-Za-z0-9]+", path):
                if "/" in path:
                    protected.add(_conditional_path(path))
                else:
                    protected.update(_conditional_path(candidate) for candidate in tracked if candidate.rsplit("/", 1)[-1] == path)
        hashes[tid] = hashlib.sha256(block.encode()).hexdigest()
    # A task may cite its trial result. Bound immutable release captures are proof,
    # not unchanged application inputs; the evidence checks below still apply.
    evidence_tree = active.removesuffix("plans/")
    current_evidence_tree = archived.removesuffix("plans/") if ctx.rel.startswith(archived) else evidence_tree
    protected.difference_update(
        proof_path for item in evidence if isinstance(item, dict)
        and isinstance(item.get("path"), str)
        and item["path"].startswith(evidence_tree + "development/")
        for proof_path in (item["path"], current_evidence_tree + item["path"][len(evidence_tree):])
    )
    approvals = record.get("approvals") or {}
    if _approved_remote_status(ctx, record) != "met":
        raise ValueError("conditional outcome remote cannot be verified")
    repo, branch = approvals.get("repo"), effective_source_branch(record)
    target, tag = approvals.get("target_branch") or "develop", approvals.get("tag") or ctx.version
    # Every query stays fresh; only independent I/O overlaps within the shared budget.
    queries = (
        lambda: _gh_json(ctx, repo, "pr", "view", branch, "--json", "state,headRefName,baseRefName,headRefOid,mergeCommit"),
        lambda: _run([ctx.git, "-C", str(ctx.root), "ls-remote", "origin", "refs/heads/" + target], ctx.budget),
        lambda: _pr_checks(ctx, repo, branch, target, start),
        lambda: _run([ctx.git, "-C", str(ctx.root), "ls-remote", "--tags", "origin", "refs/tags/" + tag], ctx.budget),
        lambda: _gh_json(ctx, repo, "release", "view", tag, "--json", "tagName"),
    )

    def query_with_budget(query):
        if ctx.budget.remaining() <= 0:
            raise ValueError("conditional remote budget exhausted")
        return query()

    if ctx.budget.remaining() <= 0:
        raise ValueError("conditional remote budget exhausted")
    try:
        # Existing subprocess helpers bound running jobs; cancellation stops queued jobs.
        # The context manager joins running workers even when a query raises.
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(query_with_budget, query) for query in queries]
            try:
                pr, (rc, remote), checks, (tag_rc, tags), release = [future.result() for future in futures]
            finally:
                for future in futures:
                    future.cancel()
    except Exception as exc:
        raise ValueError("conditional remote verification failed") from exc
    if ctx.budget.remaining() <= 0:
        raise ValueError("conditional remote budget exhausted")
    if (not isinstance(pr, dict) or pr.get("state") != "MERGED" or pr.get("headRefName") != branch
            or pr.get("baseRefName") != target or pr.get("headRefOid") != request["head"]
            or not isinstance(pr.get("mergeCommit"), dict)
            or pr["mergeCommit"].get("oid") != request["merge"]):
        raise ValueError("conditional outcome does not identify the approved merged pull request")
    tip = remote.split()[0] if rc == 0 and remote.strip() else ""
    if not tip or any(_run([ctx.git, "-C", str(ctx.root), "merge-base", "--is-ancestor", a, b], ctx.budget)[0]
                      for a, b in ((start, request["head"]), (request["head"], request["merge"]))):
        raise ValueError("conditional outcome merge ancestry cannot be verified")
    # BG-17: after a history rewrite the signed merge is off the target branch, but
    # its faithful twin (same tree, people, dates, message and parent trees) landed.
    landed = request["merge"]
    if _run([ctx.git, "-C", str(ctx.root), "merge-base", "--is-ancestor", landed, tip], ctx.budget)[0]:
        landed = _faithful_twin(ctx, request["merge"], tip)
        if not landed:
            raise ValueError("conditional outcome merge ancestry cannot be verified")
    if checks != "met":
        raise ValueError("conditional outcome requires verified green integration checks")
    for commit in (request["head"], request["merge"]):
        if _run([ctx.git, "-C", str(ctx.root), "diff", "--quiet", start, commit, "--", *sorted(protected)], ctx.budget)[0]:
            raise ValueError("conditional protected input changed")
    baseline = landed
    if record.get("successors"):
        # Only later members of the signed frozen run may advance these inputs.
        for later in record.get("successors") or []:
            later_start, later_branch = later.get("start_head"), later.get("source_branch")
            if not later_start or not later_branch or later.get("target_branch") != target:
                continue
            later_pr = _gh_json(ctx, repo, "pr", "view", later_branch, "--json", "state,headRefName,baseRefName,headRefOid,mergeCommit")
            if (not isinstance(later_pr, dict) or later_pr.get("state") != "MERGED"
                    or later_pr.get("headRefName") != later_branch or later_pr.get("baseRefName") != target):
                continue
            later_merge = (later_pr.get("mergeCommit") or {}).get("oid")
            later_head = later_pr.get("headRefOid")
            if (not later_merge or not later_head or any(
                    _run([ctx.git, "-C", str(ctx.root), "merge-base", "--is-ancestor", a, b], ctx.budget)[0]
                    for a, b in ((baseline, later_start), (later_start, later_head), (later_head, later_merge), (later_merge, tip)))
                    or _pr_checks(ctx, repo, later_branch, target, later_start) != "met"):
                continue
            baseline = later_merge
    if _run([ctx.git, "-C", str(ctx.root), "diff", "--quiet", baseline, "--", *sorted(protected)], ctx.budget)[0]:
        raise ValueError("conditional protected input changed outside a later approved merge")
    rc, untracked = _run([ctx.git, "-C", str(ctx.root), "ls-files", "--others", "--exclude-standard", "--", *sorted(protected)], ctx.budget)
    if rc != 0 or untracked.strip():
        raise ValueError("conditional protected input is untracked or unreadable")
    seen = set()
    for item in evidence:
        if not isinstance(item, dict) or set(item) != {"path", "sha256"}:
            raise ValueError("conditional evidence needs path and sha256")
        path = _conditional_path(item["path"])
        if path in seen or not isinstance(item["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"]):
            raise ValueError("conditional evidence is duplicated or has an invalid digest")
        seen.add(path)
        raw = _conditional_blob(ctx, request["merge"], path)
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("conditional committed evidence differs from its digest")
        original = (record.get("approvals") or {}).get("conditional_outcome") or {}
        origin_path = (original.get("origin") or {}).get("plan_path", ctx.rel)
        current_path = path
        old_tree, new_tree = origin_path.rsplit("/plans/", 1)[0], ctx.rel.rsplit("/plans/", 1)[0]
        if old_tree != new_tree and path.startswith(old_tree + "/"):
            current_path = new_tree + path[len(old_tree):]
        blob = ctx._git_out("rev-parse", request["merge"] + ":" + path)
        if ctx._git_out("hash-object", "--path=" + current_path, current_path) != blob:
            raise ValueError("conditional current evidence differs from the merged proof")
        if old_tree.startswith("docs/releases/") and old_tree == new_tree:
            import minor_close
            archived_tree = old_tree.replace("docs/releases/", "docs/archives/", 1)
            moved = archived_tree + path[len(old_tree):] if path.startswith(old_tree + "/") else path
            if minor_close.plan_repairs(ctx.root, [(path, path, moved)], old_tree, archived_tree):
                raise ValueError("conditional evidence needs archive repair; choose immutable captures")
    local, _ = _run([ctx.git, "-C", str(ctx.root), "show-ref", "--verify", "--quiet", "refs/tags/" + tag], ctx.budget)
    if local != 1 or tag_rc != 0 or tags.strip():
        raise ValueError("conditional no-tag outcome has a tag or tag absence cannot be verified")
    if release is not GH_NOT_FOUND:
        raise ValueError("conditional no-release outcome has a release or absence cannot be verified")
    if ctx.budget.remaining() <= 0:
        raise ValueError("conditional verification budget exhausted")
    return {"request": request, "plan_path": ctx.rel, "protected_paths": sorted(protected), "task_sha256": hashes}


def conditional_status(ctx: Context, record: dict | None) -> tuple[str, dict | None]:
    receipt = ((record or {}).get("approvals") or {}).get("conditional_outcome")
    if receipt is None:
        return "n/a", None
    try:
        if not isinstance(receipt, dict) or (receipt.get("capture") or {}).get("origin") != "native-answer":
            raise ValueError("conditional outcome lacks native captured authority")
        current = conditional_request(ctx, record, receipt.get("request"))
        if any(receipt.get(k) != v for k, v in current.items()):
            raise ValueError("conditional outcome binding changed")
    except (ValueError, OSError, KeyError, TypeError):
        ctx.notices.append("conditional-outcome-not-verified")
        return "cannot-verify", None
    return "met", receipt


def conditional_answer_page(ctx: Context, record: dict, blocker: dict, proposal: dict | None = None) -> dict | None:
    if proposal is None and blocker.get("approval_class") != "conditional-outcome":
        return None
    technical = proposal is not None and blocker.get("category") == "platform-unavailable" and blocker.get("approval_class") is None
    if not technical and blocker.get("category") != "approval-not-covered":
        raise Malformed("conditional disposition requires its own scoped approval decision")
    if proposal is not None and not technical:
        raise Malformed("a supplied disposition may qualify only its existing technical blocker")
    try:
        return conditional_request(ctx, record, proposal if proposal is not None else blocker.get("request"))
    except ValueError as exc:
        raise Malformed(str(exc)) from exc


def conditional_capture(pending: dict) -> dict:
    """Called only after the existing binder consumes a genuine answer."""
    binding = json.loads(json.dumps(pending["page"]["conditional_outcome"]))
    binding["origin"] = json.loads(json.dumps(binding))
    binding["capture"] = {"origin": "native-answer",
                          "page_sha256": hashlib.sha256(_canonical(pending["page"])).hexdigest(),
                          "prompt_sha256": approval_binding.digest(approval_binding.pasted(pending))}
    return binding


def conditional_rebind(receipt: dict | None, rel: str, text: str) -> None:
    """Move only the current binding inside the authenticated archive transaction."""
    if receipt is None:
        return
    old = receipt["plan_path"]
    if old == rel and receipt["request"]["plan_sha256"] == plan_hash_text(text):
        return
    expected = old.replace("docs/releases/", "docs/archives/", 1)
    if old == expected or rel != expected:
        raise Malformed("conditional outcome permits only its canonical native archive move")
    receipt["plan_path"] = rel
    receipt["request"]["plan_sha256"] = plan_hash_text(text)
    blocks = _conditional_blocks(text)
    receipt["task_sha256"] = {tid: hashlib.sha256(blocks[tid].encode()).hexdigest()
                               for tid in receipt["request"]["tasks"]}


# The per-member facts (original hashes, evidence exclusions, task-target remaps, unchanged-task
# literals, gates) are declared data: completion_minor.MEMBER_DECLARATIONS, keyed by each
# member's original plan path and frozen hash. A mint without a declaration is refused.
_V415_TASK_ISSUER = object()


@dataclass(frozen=True, slots=True)
class V415TaskAuthority:
    """An in-process capability issued only after the native full-parent checks.

    This is an explicit trusted-code interface, not a serialized record marker or
    a security boundary against arbitrary Python executing in this process.
    """

    root: Path
    repo: str
    minor: str
    member: str
    original_sha256: str
    plan_rel: str
    plan_sha256: str
    _issuer: object = field(repr=False, compare=False)
    record_nonce: str | None = None
    member_start_head: str | None = None
    implementation_sha256: str | None = None
    source_branch: str | None = None
    target_branch: str | None = None
    historical_merge: str | None = None
    historical_tree: str | None = None
    rules: object = field(default=None, repr=False, compare=False)


def _v415_task_authority(*, root: Path, repo: str, minor: str, member: str,
                         original_sha256: str, plan_rel: str, plan_sha256: str,
                         record_nonce: str | None = None, member_start_head: str | None = None,
                         implementation_sha256: str | None = None, source_branch: str | None = None,
                         target_branch: str | None = None, historical_merge: str | None = None,
                         historical_tree: str | None = None, rules: dict | None = None) -> V415TaskAuthority | None:
    """Mint after completion_minor's full-parent factory verifies original identity."""
    if (repo != "bendourthe/Nexus-Hub" or minor != "v4.15"
            or not isinstance(rules, dict) or rules.get("plan_sha256") != original_sha256
            or not isinstance(rules.get("plan_path"), str)
            or not rules["plan_path"].rsplit("/", 1)[-1].startswith(member + "-")
            or not isinstance(plan_rel, str) or not PLAN_REL_RE.fullmatch(plan_rel)
            or not isinstance(plan_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", plan_sha256)):
        return None
    return V415TaskAuthority(Path(root).resolve(), repo, minor, member, original_sha256,
                             plan_rel, plan_sha256, _V415_TASK_ISSUER, record_nonce, member_start_head,
                             implementation_sha256, source_branch, target_branch, historical_merge, historical_tree, rules)


_V415_COMPARISON_CONTRACT = "catalog/skills/infrastructure/cicd-architect/references/repository-native-profiles.md"
_V415_PROOF_DOMAIN = b"nexus-v415-unchanged-task-v1\0"
_V415_GATE_TIMEOUT = 300
_V415_LOG_CAP = 8 * 1024 * 1024
_V415_JSON_DEPTH = 64


def _v415_fs(path: Path) -> Path:
    """Reuse the published installed sibling; only validated internal file operations use it."""
    try:
        return _sibling("validate_unicode_safety").filesystem_path(path)
    except (ImportError, AttributeError):
        raise Malformed("qualification-filesystem-helper-unavailable") from None


@contextmanager
def _v415_private_snapshot():
    root = Path(tempfile.mkdtemp(prefix="nq-")).resolve()
    try:
        yield root
    finally:
        # This exact freshly created directory is the only recursive cleanup target.
        if root.parent != Path(tempfile.gettempdir()).resolve() or not root.name.startswith("nq-"):
            raise Malformed("qualification-cleanup-containment")
        _v415_plain(root)
        def readonly(function, path, _error):
            os.chmod(_v415_fs(Path(path)), 0o700)
            function(_v415_fs(Path(path)))
        shutil.rmtree(_v415_fs(root), onerror=readonly)


def _v415_plain(path: Path) -> None:
    path = _v415_fs(path)
    for part in (path, *path.parents):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise Malformed("qualification-unsafe-path")


def _v415_read(path: Path, cap: int = _V415_LOG_CAP) -> bytes:
    path = _v415_fs(path)
    _v415_plain(path)
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > cap:
        raise Malformed("qualification-input-cap")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        data = stream.read(cap + 1)
        after = os.fstat(stream.fileno())
    _v415_plain(path)
    final = path.stat()
    # Windows CPython 3.12 can report st_ctime as birth time by path but change time by handle.
    def identity(value):
        return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns
    if (
        len(data) > cap
        or any(identity(value) != identity(before) for value in (opened, after, final))
        or before.st_ctime_ns != final.st_ctime_ns
        or opened.st_ctime_ns != after.st_ctime_ns
    ):
        raise Malformed("qualification-input-changed")
    return data


def _v415_git(ctx: Context, *args: str, raw_text: bool = False) -> str:
    rc, out = ctx.run([ctx.git, "-c", "core.longpaths=true", "-C", str(ctx.root), *args])
    if rc:
        raise Malformed("qualification-git-unavailable")
    return out if raw_text or "-z" in args else out.strip()


def _v415_evidence(rules: dict) -> tuple[str, ...]:
    return tuple(rules.get("evidence", ()))


def _v415_inputs(ctx: Context, ref: str, rules: dict, *, working: bool = False) -> dict:
    """All tracked modes/blobs; only exact final outputs and known plan marks normalize."""
    evidence = _v415_evidence(rules)
    frozen = _minor_module().declared_frozen_plan_paths()
    raw = _v415_git(ctx, "ls-tree", "-r", "-l", "-z", ref)
    rows, entries, total = [], {}, 0
    for entry in raw.split("\0"):
        if not entry:
            continue
        meta, path = entry.split("\t", 1)
        mode, kind, blob, size = meta.split()
        parts = path.split("/")
        if (mode not in {"100644", "100755"} or kind != "blob" or len(entries) >= 30000
                or path.startswith("/") or "\\" in path or "\ufffd" in path
                or any(p in {"", ".", ".."} or p.casefold() == ".git" or ":" in p or p.endswith((".", " ")) for p in parts)):
            raise Malformed("qualification-unsafe-tree")
        total += int(size)
        if total > 512 * 1024 * 1024:
            raise Malformed("qualification-tree-cap")
        entries[path] = (mode, blob)
        if path in evidence:
            continue
        value = blob
        if path in frozen:
            text = _v415_git(ctx, "show", f"{ref}:{path}", raw_text=True)
            if "\ufffd" in text:
                raise Malformed("qualification-invalid-plan-text")
            value = "plan:" + plan_hash_text(text)
        rows.append([path, mode, value])
    if working:
        if not _minor_module().v415_index_flags_visible(ctx):
            raise Malformed("qualification-hidden-index-flags")
        changed = _v415_git(ctx, "status", "--porcelain=v1", "--untracked-files=all", "-z")
        for line in changed.split("\0"):
            if not line:
                continue
            path = line[3:]
            if line[:2] not in {" M", "M ", "MM"} or path not in entries:
                raise Malformed("qualification-dirty-candidate")
            if path in evidence:
                continue
            if (path not in frozen
                    or plan_hash_text(_v415_read(ctx.root / path).decode("utf-8").replace("\r\n", "\n").replace("\r", "\n"))
                    != plan_hash_text(_v415_git(ctx, "show", f"{ref}:{path}", raw_text=True))):
                raise Malformed("qualification-dirty-candidate")
            if line[0] == "M":
                staged = _v415_git(ctx, "ls-files", "--stage", "--", path).split()
                if (not staged or staged[0] != entries[path][0]
                        or plan_hash_text(_v415_git(ctx, "show", ":" + path, raw_text=True))
                        != plan_hash_text(_v415_git(ctx, "show", f"{ref}:{path}", raw_text=True))):
                    raise Malformed("qualification-dirty-candidate")
            if os.name != "nt" and bool((ctx.root / path).stat().st_mode & 0o111) != (entries[path][0] == "100755"):
                raise Malformed("qualification-dirty-candidate")
    return {"fingerprint": hashlib.sha256(_canonical(rows)).hexdigest(), "entries": entries,
            "tree": _v415_git(ctx, "rev-parse", f"{ref}^{{tree}}"), "count": len(entries)}


def _v415_sha(data: bytes) -> str:
    return hashlib.sha256(data if b"\0" in data else data.replace(b"\r\n", b"\n")).hexdigest()


def _v415_producer_sha() -> str:
    return _v415_sha(Path(__file__).read_bytes())


def _v415_json_depth(data: str | bytes) -> int:
    """Return the maximum container depth without recursion; UTF-8 bytes never alias ASCII syntax."""
    text = data.decode("latin-1") if isinstance(data, bytes) else data
    depth = deepest = 0
    in_string = escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            deepest = max(deepest, depth)
        elif char in "]}":
            depth -= 1
    return deepest


def _v415_json(data: str | bytes):
    # CPython 3.12 raised the C recursion limit, so RecursionError alone no longer bounds depth.
    if _v415_json_depth(data) > _V415_JSON_DEPTH:
        raise Malformed("qualification-json-depth")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise Malformed("qualification-json-duplicate-key")
            result[key] = value
        return result
    def finite(_value):
        raise Malformed("qualification-json-nonfinite")
    try:
        return json.loads(data, object_pairs_hook=unique, parse_constant=finite)
    except RecursionError:
        raise Malformed("qualification-json-depth") from None


def _v415_blob_bytes(ctx: Context, ref: str, path: str, *, working: bool = False) -> bytes:
    if working:
        return _v415_read(ctx.root / path)
    # Exact Git blob output, including binary evidence, never passes a text decoder.
    rc, out = ctx.run([ctx.git, "-C", str(ctx.root), "rev-parse", f"{ref}:{path}"])
    if rc or not re.fullmatch(r"[0-9a-f]{40,64}", out.strip()):
        raise Malformed("qualification-reference-unavailable")
    if int(_v415_git(ctx, "cat-file", "-s", out.strip())) > _V415_LOG_CAP:
        raise Malformed("qualification-reference-cap")
    proc = subprocess.run([ctx.git, "-C", str(ctx.root), "cat-file", "blob", out.strip()],
                          capture_output=True, timeout=max(0.01, ctx.budget.remaining()), env=_env(), check=False, **NO_WINDOW)
    if proc.returncode or len(proc.stdout) > _V415_LOG_CAP:
        raise Malformed("qualification-reference-cap")
    return proc.stdout


def _v415_semantic(ctx: Context, ref: str, rules: dict, inputs: dict, *, working: bool = False) -> dict:
    sections, markers = [], 0
    for path in _v415_evidence(rules):
        if path not in inputs["entries"]:
            continue
        text = _v415_blob_bytes(ctx, ref, path, working=working).decode("utf-8").replace("\r\n", "\n")
        markers += len(re.findall(r"^```v415-ci-comparison$", text, re.MULTILINE))
        if len(re.findall(r"^## CI/CD coverage\s*$", text, re.MULTILINE)) > 1:
            raise Malformed("qualification-comparison-shape")
        match = re.search(r"^## CI/CD coverage\s*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
        if match and "```v415-ci-comparison\n" in match.group(1):
            sections.append((path, match.group(1)))
    if len(sections) != 1 or markers != 1:
        raise Malformed("qualification-comparison-missing")
    evidence, section = sections[0]
    blocks = re.findall(r"^```v415-ci-comparison\n(.*?)\n```", section, re.MULTILINE | re.DOTALL)
    if len(blocks) != 1:
        raise Malformed("qualification-comparison-shape")
    data = _v415_json(blocks[0])
    if (not isinstance(data, dict) or set(data) != {"source_fingerprint", "contract", "steps", "fields", "required_proof"}
            or data["source_fingerprint"] != inputs["fingerprint"]):
        raise Malformed("qualification-comparison-binding")
    references = {}
    def bind(reference):
        if (not isinstance(reference, dict) or set(reference) != {"path", "sha256"}
                or reference["path"] not in inputs["entries"] or reference["path"] in _v415_evidence(rules)):
            raise Malformed("qualification-reference-shape")
        if reference["path"] in references:
            if reference != references[reference["path"]]:
                raise Malformed("qualification-reference-binding")
            return
        digest = _v415_sha(_v415_blob_bytes(ctx, ref, reference["path"], working=working))
        if digest != reference["sha256"]:
            raise Malformed("qualification-reference-binding")
        references[reference["path"]] = reference
    if data["contract"].get("path") != _V415_COMPARISON_CONTRACT:
        raise Malformed("qualification-contract-binding")
    bind(data["contract"])
    for key, number, count in (("steps", "step", 6), ("fields", "field", 23)):
        rows = data[key]
        if not isinstance(rows, list) or len(rows) != count:
            raise Malformed("qualification-comparison-incomplete")
        for index, row in enumerate(rows, 1):
            if (not isinstance(row, dict) or set(row) != {number, "observation", "references"}
                    or type(row[number]) is not int or row[number] != index
                    or not isinstance(row["observation"], str) or len(row["observation"].strip()) < 16
                    or re.search(r"\b(?:TBD|TODO|UNEVALUATED|unverified|unavailable|partial|not run)\b", row["observation"], re.IGNORECASE)
                    or not isinstance(row["references"], list) or not 1 <= len(row["references"]) <= 8):
                raise Malformed("qualification-comparison-incomplete")
            for reference in row["references"]:
                bind(reference)
    if not isinstance(data["required_proof"], dict) or set(data["required_proof"]) != {"real_installer", "target_os"}:
        raise Malformed("qualification-required-proof")
    for category in data["required_proof"].values():
        if not isinstance(category, list) or not 1 <= len(category) <= 16:
            raise Malformed("qualification-required-proof")
        for reference in category:
            bind(reference)
    return {"evidence": evidence, "section_sha256": hashlib.sha256(section.encode()).hexdigest(),
            "references": sorted(references.values(), key=lambda r: r["path"]),
            "review": "coordinator-authored; structure-and-binding-only"}


def _v415_gates(rules: dict, tid: str) -> list[list[str]]:
    entry = (rules.get("no_change") or {}).get(tid) or {}
    if "gates" in entry:
        return [list(gate) for gate in entry["gates"]]
    return [["-m", "pytest", "-q", "tests/validators/test_ci_workflow_contract.py"],
            ["scripts/validate_workflow_security.py"], ["scripts/check_required_check_coverage.py"],
            ["scripts/check_installer_parity.py"], *[list(gate) for gate in entry.get("extra_gates", ())]]


def _v415_semantic_required(rules: dict, tid: str) -> bool:
    return ((rules.get("no_change") or {}).get(tid) or {}).get("semantic", True) is not False


def _v415_case(ctx: Context, tid: str, authority: V415TaskAuthority | None) -> str:
    if (type(authority) is not V415TaskAuthority or authority._issuer is not _V415_TASK_ISSUER
            or str(ctx.root).startswith(("\\\\?\\", "\\\\.\\"))
            or authority.root != ctx.root.resolve() or authority.member != ctx.version
            or authority.repo != "bendourthe/Nexus-Hub" or authority.minor != "v4.15"
            or not isinstance(authority.rules, dict) or authority.rules.get("plan_sha256") != authority.original_sha256
            or authority.plan_rel != ctx.rel or authority.plan_sha256 != ctx.plan_hash()
            or any(not isinstance(value, str) or not value for value in (authority.record_nonce, authority.source_branch, authority.target_branch))
            or not isinstance(authority.member_start_head, str) or not re.fullmatch(r"[0-9a-f]{40,64}", authority.member_start_head)
            or not isinstance(authority.implementation_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", authority.implementation_sha256)):
        raise Malformed("qualification-authority-unavailable")
    if (authority.historical_merge is None) != (authority.historical_tree is None) or any(
            value is not None and (not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40,64}", value))
            for value in (authority.historical_merge, authority.historical_tree)):
        raise Malformed("qualification-authority-unavailable")
    entry = (authority.rules.get("no_change") or {}).get(tid)
    target = entry.get("target") if isinstance(entry, dict) else None
    if target is None or (tid, True, target) not in ctx.tasks:
        raise Malformed("qualification-task-unavailable")
    return target


def _v415_proof_path(authority: V415TaskAuthority, tid: str) -> Path:
    key = hashlib.sha256(_canonical([authority.repo, authority.minor, authority.record_nonce, authority.member, tid])).hexdigest()
    return _v415_fs(_runs_dir() / "v415-qualification" / key / "latest.json")


def _v415_proof_identity(authority: V415TaskAuthority, tid: str, target: str) -> dict:
    return {"repo": authority.repo, "minor": authority.minor, "member": authority.member,
            "original_sha256": authority.original_sha256, "record_nonce": authority.record_nonce,
            "start_head": authority.member_start_head, "implementation_sha256": authority.implementation_sha256,
            "source_branch": authority.source_branch, "target_branch": authority.target_branch,
            "task_id": tid, "literal": target}


@contextmanager
def _v415_windows_gate(command: list[str], snapshot: Path, env: dict, output):
    """Atomically create a hidden process inside a private kill-on-close Windows job."""
    import ctypes
    import ctypes.wintypes as w
    import msvcrt

    size_t = ctypes.c_size_t
    class BasicLimits(ctypes.Structure):
        _fields_ = [("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong), ("flags", w.DWORD),
                    ("minimum", size_t), ("maximum", size_t), ("active", w.DWORD), ("affinity", size_t),
                    ("priority", w.DWORD), ("scheduling", w.DWORD)]
    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("basic", BasicLimits), ("io", ctypes.c_ulonglong * 6), ("process_memory", size_t),
                    ("job_memory", size_t), ("peak_process", size_t), ("peak_job", size_t)]
    class Accounting(ctypes.Structure):
        _fields_ = [("times", ctypes.c_longlong * 4), ("faults", w.DWORD), ("total", w.DWORD),
                    ("active", w.DWORD), ("terminated", w.DWORD)]
    class Startup(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
                    *[(name, w.DWORD) for name in ("x", "y", "width", "height", "columns", "rows", "fill", "flags")],
                    ("show", w.WORD), ("reserved_size", w.WORD), ("reserved_bytes", w.LPVOID),
                    ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE)]
    class StartupEx(ctypes.Structure):
        _fields_ = [("startup", Startup), ("attributes", w.LPVOID)]
    class ProcessInfo(ctypes.Structure):
        _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    signatures = (
        ("CreateJobObjectW", [w.LPVOID, w.LPCWSTR], w.HANDLE),
        ("SetInformationJobObject", [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD], w.BOOL),
        ("QueryInformationJobObject", [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPVOID], w.BOOL),
        ("InitializeProcThreadAttributeList", [w.LPVOID, w.DWORD, w.DWORD, ctypes.POINTER(size_t)], w.BOOL),
        ("UpdateProcThreadAttribute", [w.LPVOID, w.DWORD, size_t, w.LPVOID, size_t, w.LPVOID, w.LPVOID], w.BOOL),
        ("DeleteProcThreadAttributeList", [w.LPVOID], None),
        ("CreateProcessW", [w.LPCWSTR, w.LPWSTR, w.LPVOID, w.LPVOID, w.BOOL, w.DWORD,
                            w.LPVOID, w.LPCWSTR, w.LPVOID, ctypes.POINTER(ProcessInfo)], w.BOOL),
        ("GetExitCodeProcess", [w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL),
        ("WaitForSingleObject", [w.HANDLE, w.DWORD], w.DWORD),
        ("TerminateJobObject", [w.HANDLE, w.UINT], w.BOOL),
        ("CloseHandle", [w.HANDLE], w.BOOL),
    )
    for name, arguments, result in signatures:
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    def checked(result):
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
    job = kernel.CreateJobObjectW(None, None)
    checked(job)
    process, attributes = ProcessInfo(), None
    try:
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE; no breakaway permissions.
        checked(kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
        size = size_t()
        kernel.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
        if not size.value:
            raise OSError("qualification-atomic-job-unavailable")
        buffer = ctypes.create_string_buffer(size.value)
        checked(kernel.InitializeProcThreadAttributeList(buffer, 2, 0, ctypes.byref(size)))
        attributes = buffer
        jobs = (w.HANDLE * 1)(job)
        checked(kernel.UpdateProcThreadAttribute(attributes, 0, 0x2000D, ctypes.byref(jobs), ctypes.sizeof(jobs), None, None))
        with open(os.devnull, "rb") as input_stream:
            inherited = [msvcrt.get_osfhandle(input_stream.fileno()), msvcrt.get_osfhandle(output.fileno())]
            old_flags = [os.get_handle_inheritable(handle) for handle in inherited]
            try:
                for handle in inherited:
                    os.set_handle_inheritable(handle, True)
                handles = (w.HANDLE * 2)(*inherited)
                checked(kernel.UpdateProcThreadAttribute(attributes, 0, 0x20002, ctypes.byref(handles), ctypes.sizeof(handles), None, None))
                startup = StartupEx()
                startup.startup.cb, startup.startup.flags = ctypes.sizeof(startup), 0x100
                startup.startup.stdin, startup.startup.stdout, startup.startup.stderr = inherited[0], inherited[1], inherited[1]
                startup.attributes = ctypes.addressof(attributes)
                environment = ctypes.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in sorted(env.items(), key=lambda item: item[0].upper())) + "\0\0")
                line = ctypes.create_unicode_buffer(subprocess.list2cmdline(command))
                checked(kernel.CreateProcessW(command[0], line, None, None, True,
                        subprocess.CREATE_NO_WINDOW | 0x80000 | 0x400, environment, str(snapshot), ctypes.byref(startup), ctypes.byref(process)))
            finally:
                for handle, original in zip(inherited, old_flags):
                    os.set_handle_inheritable(handle, original)
        checked(kernel.CloseHandle(process.thread))
        process.thread = None
        def poll():
            state = kernel.WaitForSingleObject(process.process, 0)
            if state == 258:
                return None
            if state != 0:
                raise OSError("qualification-process-observation-unavailable")
            code = w.DWORD()
            checked(kernel.GetExitCodeProcess(process.process, ctypes.byref(code)))
            return code.value
        yield poll
    finally:
        try:
            checked(kernel.TerminateJobObject(job, 1))
            deadline = time.monotonic() + 5
            while True:
                accounting = Accounting()
                checked(kernel.QueryInformationJobObject(job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None))
                if not accounting.active:
                    break
                if time.monotonic() >= deadline:
                    raise OSError("qualification-process-tree-not-drained")
                time.sleep(0.01)
        finally:
            for handle in (process.thread, process.process, job):
                if handle:
                    kernel.CloseHandle(handle)
            if attributes is not None:
                kernel.DeleteProcThreadAttributeList(attributes)


@contextmanager
def _v415_gate_process(command: list[str], snapshot: Path, env: dict, output):
    if os.name == "nt":
        with _v415_windows_gate(command, snapshot, env, output) as poll:
            yield poll
        return
    import signal
    if not all(hasattr(os, name) for name in ("waitid", "WNOWAIT", "P_PID")):
        raise OSError("qualification-owned-process-observation-unavailable")
    process = subprocess.Popen(command, cwd=snapshot, env=env, stdin=subprocess.DEVNULL,
                               stdout=output, stderr=subprocess.STDOUT, start_new_session=True, **NO_WINDOW)
    def poll():
        result = os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        if result is None:
            return None
        return result.si_status if result.si_code == os.CLD_EXITED else -result.si_status
    try:
        yield poll
    finally:
        # WNOWAIT retains our leader's identity until the private process group is stopped.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            # The owned leader/group already exited; the mandatory leader reap still runs below.
            pass
        finally:
            process.wait(timeout=5)


def _v415_interpreter_site(root: Path) -> str | None:
    """The running interpreter's own user package folder, passed by path.

    A Microsoft Store Python installs packages only there; the sealed child
    runs with PYTHONNOUSERSITE and a redirected home, so it would not find
    the gate's own test runner. A folder inside the repository is refused.
    """
    import site

    if not site.ENABLE_USER_SITE:
        return None
    folder = Path(site.getusersitepackages())
    if not folder.is_dir() or folder.resolve().is_relative_to(root.resolve()):
        return None
    return str(folder)


def _v415_run_gate(snapshot: Path, argv: list[str], report: Path, env: dict) -> dict:
    """Only called with the compiled gate argv and a private materialized snapshot."""
    command = [sys.executable, *[(str(snapshot / p) if p.endswith(".py") else p) for p in argv]]
    _v415_plain(report)
    with report.open("xb") as output:
        try:
            with _v415_gate_process(command, snapshot, env, output) as poll:
                deadline = time.monotonic() + _V415_GATE_TIMEOUT
                code = poll()
                while code is None:
                    if time.monotonic() >= deadline or os.fstat(output.fileno()).st_size > _V415_LOG_CAP:
                        code = -1
                        break
                    time.sleep(0.025)
                    code = poll()
        except (OSError, subprocess.SubprocessError):
            code = -1
    _restrict(report, directory=False)
    data = _v415_read(report)
    if len(data) > _V415_LOG_CAP:
        raise Malformed("qualification-report-cap")
    return {"argv": argv, "exit_code": code, "report": report.name, "sha256": hashlib.sha256(data).hexdigest()}


def _v415_publish_proof(path: Path, attempt: Path, body: dict, key: bytes, filename: str) -> None:
    sealed = {**body, "seal": hmac.new(key, _V415_PROOF_DOMAIN + _canonical(body), hashlib.sha256).hexdigest()}
    _v415_plain(attempt)
    retained = attempt / filename
    with retained.open("xb") as handle:
        handle.write(_canonical(sealed))
        handle.flush()
        os.fsync(handle.fileno())
    _restrict(retained, directory=False)
    temporary = attempt / ("sealed-" + secrets.token_hex(12) + ".json")
    with temporary.open("xb") as handle:
        handle.write(_canonical(sealed))
        handle.flush()
        os.fsync(handle.fileno())
    _restrict(temporary, directory=False)
    _v415_plain(path)
    os.replace(temporary, path)


def _qualify_v415_task(ctx: Context, tid: str, authority: V415TaskAuthority) -> Path:
    """Execute fixed gates on a clean committed copy; no approvals or run records change."""
    target = _v415_case(ctx, tid, authority)
    if not _minor_module().v415_index_flags_visible(ctx):
        raise Malformed("qualification-hidden-index-flags")
    if authority.historical_merge is not None or _v415_git(ctx, "status", "--porcelain=v1", "--untracked-files=all"):
        raise Malformed("qualification-clean-active-candidate-required")
    commit = _v415_git(ctx, "rev-parse", "HEAD")
    if ctx.run([ctx.git, "-C", str(ctx.root), "merge-base", "--is-ancestor", authority.member_start_head, commit])[0]:
        raise Malformed("qualification-baseline-not-in-candidate")
    inputs = _v415_inputs(ctx, commit, authority.rules)
    baseline = _v415_inputs(ctx, authority.member_start_head, authority.rules)
    if target not in inputs["entries"] or baseline["entries"].get(target) != inputs["entries"][target]:
        raise Malformed("qualification-target-changed")
    gates = _v415_gates(authority.rules, tid)
    if any((p not in inputs["entries"]) for gate in gates for p in gate if p.endswith(".py")):
        raise Malformed("qualification-gate-missing")
    semantic = _v415_semantic(ctx, commit, authority.rules, inputs) if _v415_semantic_required(authority.rules, tid) else None
    path = _v415_proof_path(authority, tid)
    _v415_plain(path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    _restrict(path.parent, directory=True)
    attempt = path.parent / ("attempt-" + secrets.token_hex(12))
    attempt.mkdir()
    _restrict(attempt, directory=True)
    body = {"kind": "v415-unchanged-task", "receipt_schema": 1,
            **_v415_proof_identity(authority, tid, target), "created": _now(), "candidate": commit,
            "tree": inputs["tree"], "fingerprint": inputs["fingerprint"], "tracked_count": inputs["count"],
            "exclusions": list(_v415_evidence(authority.rules)), "target_blob": list(inputs["entries"][target]),
            "semantic": semantic, "gate_definitions": gates, "gates": [], "outcome": "fail",
            "gate_sources": {p: inputs["entries"][p][1] for gate in gates for p in gate if p.endswith(".py")},
            "runtime": {"python": sys.version.split()[0], "implementation": sys.implementation.name},
            "producer_sha256": _v415_producer_sha()}
    key = _secret(create=False)
    if key is None:
        raise Malformed("qualification-secret-unavailable")
    _v415_publish_proof(path, attempt, body, key, "incomplete.json")
    try:
        with _v415_private_snapshot() as private_root:
            _restrict(private_root, directory=True)
            snapshot, home = private_root / "s", private_root / "h"
            home.mkdir()
            env = _env()
            for name in list(env):
                if (name.startswith(("PYTHON", "PYTEST")) or name in {"BASH_ENV", "ENV", "NODE_OPTIONS"}
                        or any(word in name.upper() for word in ("TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "KEY"))):
                    env.pop(name, None)
            tool_paths = [str(Path(sys.executable).parent), str(Path(ctx.git).parent)]
            for entry in env.get("PATH", "").split(os.pathsep):
                if not Path(entry).is_absolute() or Path(entry).resolve().is_relative_to(ctx.root):
                    continue
                tool_paths.append(entry)
            env["PATH"] = os.pathsep.join(tool_paths)
            env.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / "a"), LOCALAPPDATA=str(home / "l"),
                       NEXUS_HUB_HOME=str(home / "n"), NEXUS_HUB_RUNS_DIR=str(home / "r"),
                       NEXUS_EDIT_GUARD_DIR=str(home / "g"), NEXUS_EDIT_GUARD_SESSION="v415-qualification",
                       PYTHONNOUSERSITE="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
            interpreter_site = _v415_interpreter_site(ctx.root)
            if interpreter_site:
                env["PYTHONPATH"] = interpreter_site
            for args in ([ctx.git, "-c", "core.longpaths=true", "init", "-q", "--template=", str(snapshot)],
                         [ctx.git, "-C", str(snapshot), "config", "core.longpaths", "true"],
                         [ctx.git, "-C", str(snapshot), "-c", "core.hooksPath=" + str(home / "hooks"), "fetch", "-q", "--no-tags", "--depth=1", str(ctx.root), commit],
                         [ctx.git, "-C", str(snapshot), "-c", "core.autocrlf=false", "-c", "core.hooksPath=" + str(home / "hooks"), "checkout", "-q", "--detach", "FETCH_HEAD"]):
                process = subprocess.run(args, env=env, capture_output=True, timeout=120, check=False, **NO_WINDOW)
                if process.returncode:
                    raise Malformed("qualification-snapshot-unavailable")
            # Checkout object identity, not the source workspace, defines every executed input.
            for rel in inputs["entries"]:
                _v415_plain(snapshot / rel)
                os.chmod(_v415_fs(snapshot / rel), 0o500 if inputs["entries"][rel][0] == "100755" else 0o400)
            for index, argv in enumerate(gates):
                report = attempt / f"gate-{index}.log"
                result = _v415_run_gate(snapshot, argv, report, env)
                result["report"] = attempt.name + "/" + report.name
                body["gates"].append(result)
                if result["exit_code"] != 0:
                    raise Malformed("qualification-gate-failed")
                output = _v415_read(report).decode("utf-8", errors="replace")
                if argv[:2] == ["-m", "pytest"] and not re.search(r"\b[1-9]\d* passed\b", output):
                    raise Malformed("qualification-gate-incomplete")
                if tid == "T016":
                    result_data = _v415_json(output)
                    if (result_data.get("status") != "pass" or result_data.get("scope") != "full"
                            or result_data.get("errors") != [] or not result_data.get("documents")
                            or result_data.get("candidate") != {"revision": commit, "working_tree": "clean"}
                            or not any(row.get("id") == "completion" for row in result_data["documents"])
                            or any(row.get("status") not in {"verified", "verified-opt-out"} for row in result_data["documents"])):
                        raise Malformed("qualification-handbook-incomplete")
            clean = subprocess.run([ctx.git, "-C", str(snapshot), "status", "--porcelain=v1", "--untracked-files=all"],
                                   env=env, capture_output=True, timeout=30, check=False, **NO_WINDOW)
            if (clean.returncode or clean.stdout.strip()
                    or not _minor_module().v415_index_flags_visible(SimpleNamespace(root=snapshot, git=ctx.git, run=ctx.run))):
                raise Malformed("qualification-snapshot-changed")
        if (_v415_git(ctx, "rev-parse", "HEAD") != commit
                or _v415_git(ctx, "status", "--porcelain=v1", "--untracked-files=all")
                or not _minor_module().v415_index_flags_visible(ctx)
                or _v415_inputs(ctx, commit, authority.rules)["fingerprint"] != inputs["fingerprint"]
                or _v415_producer_sha() != body["producer_sha256"]):
            raise Malformed("qualification-candidate-changed")
        body["outcome"] = "pass"
    finally:
        _v415_publish_proof(path, attempt, body, key, "receipt.json")
    return path


def qualify_v415_task(ctx: Context, tid: str, authority: V415TaskAuthority) -> Path:
    try:
        return _qualify_v415_task(ctx, tid, authority)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        raise Malformed("qualification-input-or-execution-unavailable") from None


def v415_no_change_status(ctx: Context, tid: str, path: str, start: str | None,
                           authority: V415TaskAuthority | None) -> str:
    """Bounded read-only proof verification; never executes a gate."""
    try:
        target = _v415_case(ctx, tid, authority)
        if target != path or start != authority.member_start_head:
            return "unmet"
        location = _v415_proof_path(authority, tid)
        if not location.exists():
            return "unmet"
        body = _v415_json(_v415_read(location, 512 * 1024))
        seal = body.pop("seal")
        key = _secret(create=False)
        expected = {"kind", "receipt_schema", "created", "candidate", "tree", "fingerprint", "tracked_count", "exclusions", "target_blob",
                    "semantic", "gate_definitions", "gate_sources", "runtime", "gates", "outcome", "producer_sha256", *_v415_proof_identity(authority, tid, target)}
        if (set(body) != expected or key is None or not isinstance(seal, str)
                or not hmac.compare_digest(seal, hmac.new(key, _V415_PROOF_DOMAIN + _canonical(body), hashlib.sha256).hexdigest())
                or any(body.get(k) != v for k, v in _v415_proof_identity(authority, tid, target).items())
                or body["kind"] != "v415-unchanged-task" or body["receipt_schema"] != 1 or body["outcome"] != "pass"
                or type(body["receipt_schema"]) is not int or type(body["tracked_count"]) is not int
                or not 1 <= body["tracked_count"] <= 30000
                or any(not isinstance(body[k], str) or not re.fullmatch(r"[0-9a-f]{64}", body[k]) for k in ("fingerprint", "producer_sha256"))
                or not isinstance(body["tree"], str) or not re.fullmatch(r"[0-9a-f]{40,64}", body["tree"])
                or body["exclusions"] != list(_v415_evidence(authority.rules)) or body["gate_definitions"] != _v415_gates(authority.rules, tid)):
            return "unmet"
        if not isinstance(body["created"], str) or dt.datetime.fromisoformat(body["created"]).tzinfo is None:
            return "unmet"
        candidate = body["candidate"]
        if not isinstance(candidate, str) or not re.fullmatch(r"[0-9a-f]{40,64}", candidate):
            return "unmet"
        if ctx.run([ctx.git, "-C", str(ctx.root), "merge-base", "--is-ancestor", start, candidate])[0]:
            return "unmet"
        reference = candidate
        if authority.historical_merge is not None:
            if (_v415_git(ctx, "rev-parse", f"{authority.historical_merge}^{{tree}}") != authority.historical_tree
                    or ctx.run([ctx.git, "-C", str(ctx.root), "merge-base", "--is-ancestor", candidate, authority.historical_merge])[0]):
                return "unmet"
            reference = authority.historical_merge
        else:
            if ctx.run([ctx.git, "-C", str(ctx.root), "merge-base", "--is-ancestor", candidate, "HEAD"])[0]:
                return "unmet"
            if body["producer_sha256"] != _v415_producer_sha():
                return "unmet"
            current = _v415_inputs(ctx, "HEAD", authority.rules, working=True)
            if current["fingerprint"] != body["fingerprint"]:
                return "unmet"
        inputs = _v415_inputs(ctx, candidate, authority.rules)
        publication = inputs if reference == candidate else _v415_inputs(ctx, reference, authority.rules)
        baseline = _v415_inputs(ctx, start, authority.rules)
        if (inputs["fingerprint"] != body["fingerprint"] or publication["fingerprint"] != body["fingerprint"]
                or inputs["tree"] != body["tree"] or inputs["count"] != body["tracked_count"]
                or list(inputs["entries"].get(target, ())) != body["target_blob"]
                or baseline["entries"].get(target) != inputs["entries"].get(target)
                or body["gate_sources"] != {p: inputs["entries"][p][1] for gate in body["gate_definitions"] for p in gate if p.endswith(".py")}
                or not isinstance(body["runtime"], dict) or set(body["runtime"]) != {"python", "implementation"}
                or any(not isinstance(value, str) or not value for value in body["runtime"].values())):
            return "unmet"
        if _v415_semantic_required(authority.rules, tid) and (body["semantic"] != _v415_semantic(ctx, candidate, authority.rules, inputs)
                    or body["semantic"] != _v415_semantic(ctx, reference, authority.rules, publication)
                    or (authority.historical_merge is None and body["semantic"] != _v415_semantic(ctx, "HEAD", authority.rules, current, working=True))):
            return "unmet"
        gates = _v415_gates(authority.rules, tid)
        if not isinstance(body["gates"], list) or len(body["gates"]) != len(gates):
            return "unmet"
        for expected_argv, gate in zip(gates, body["gates"]):
            if (set(gate) != {"argv", "exit_code", "report", "sha256"} or gate["argv"] != expected_argv
                    or type(gate["exit_code"]) is not int or gate["exit_code"] != 0
                    or not re.fullmatch(r"attempt-[0-9a-f]{24}/gate-[0-9]+\.log", gate["report"])
                    or hashlib.sha256(_v415_read(location.parent / gate["report"])).hexdigest() != gate["sha256"]):
                return "unmet"
        return "met"
    except (Malformed, OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        return "unmet"


def _v415_task_target(ctx: Context, path: str, task_id: str | None,
                      authority: V415TaskAuthority | None, record: dict | None) -> str:
    if (type(authority) is not V415TaskAuthority or authority._issuer is not _V415_TASK_ISSUER
            or authority.repo != "bendourthe/Nexus-Hub" or authority.minor != "v4.15"
            or authority.member != ctx.version or authority.root != ctx.root.resolve()
            or authority.plan_rel != ctx.rel or authority.plan_sha256 != ctx.plan_hash()
            or not isinstance(authority.rules, dict) or authority.rules.get("plan_sha256") != authority.original_sha256):
        return path
    corrected = _minor_module().declared_task_target(authority.rules, task_id, path)
    if corrected is None:
        return path
    # A verified archive's existing predicate searches both the archive and its
    # original active location and excludes archive-only/uncertain changes.
    archived = (record or {}).get("archived")
    if isinstance(archived, dict):
        source, destination = archived.get("from"), archived.get("plan_path")
        if isinstance(source, str) and isinstance(destination, str) and "/plans/" in source and "/plans/" in destination:
            active_root = source.rsplit("/plans/", 1)[0]
            if corrected.startswith(active_root + "/"):
                candidate = destination.rsplit("/plans/", 1)[0] + corrected[len(active_root):]
                if _minor_module().task_origin(ctx.version, candidate, archived) == corrected:
                    return candidate
    return corrected


def _task_range(ctx: RepoContext, start: str) -> list[str]:
    """Revision arguments for "work since the start": a rebound run also excludes the signed start's history."""
    extra = getattr(ctx, "task_exclude", None)
    return ["HEAD", f"^{start}", f"^{extra}"] if extra else [f"{start}..HEAD"]


def _start_is_ancestor(ctx: Context, start: str) -> bool:
    """True when `start` is an ancestor of HEAD, so `<start>..HEAD` means "work since the start".

    A start that is not an ancestor (history rewritten or replaced) or not in the object
    store makes that range cover most of the history, which would credit any task whose path
    was ever touched. Such a task reads `cannot-verify`, with one plain notice per start.
    """
    seen = ctx.__dict__.setdefault("_start_ancestry", {})
    if start not in seen:
        rc, _ = _run([ctx.git, "-C", str(ctx.root), "merge-base", "--is-ancestor", start, "HEAD"], ctx.budget)
        seen[start] = rc == 0
        if rc != 0:
            ctx.notices.append(
                f"task start commit {start[:12]} is not an ancestor of HEAD or is missing locally; "
                "tasks cannot be verified against it (the branch history was rewritten or replaced)"
            )
    return seen[start]


def _task_status(ctx: Context, checked: bool, path: str, start: str | None, record: dict | None = None,
                 *, task_id: str | None = None, task_authority: V415TaskAuthority | None = None) -> str:
    if not checked or not path:
        return "unmet"
    if not start:
        return "met"
    if not _start_is_ancestor(ctx, start):
        return "cannot-verify"
    path = _v415_task_target(ctx, path, task_id, task_authority, record)
    # Once any member of the minor carries a signed archived identity, an archive commit
    # (any member's, or the close's) never counts as task work (contract, "Member archive").
    archives = record if _minor_module().archive_active(record) else None
    if path.count(DATE_PLACEHOLDER) == 1:
        return _dated_task_status(ctx, path, start, archives)
    if archives is not None:
        status = _minor_module().archive_task_status(ctx, ctx.version, path, start, archives)
        return v415_no_change_status(ctx, task_id, path, start, task_authority) if status == "unmet" else status
    rc, out = _run(
        [
            ctx.git,
            "-C",
            str(ctx.root),
            "log",
            "--full-history",
            "--format=%H",
            *_task_range(ctx, start),
            "--",
            path,
        ],
        ctx.budget,
    )
    if rc != 0:
        return "cannot-verify"
    return "met" if out.strip() else v415_no_change_status(ctx, task_id, path, start, task_authority)


def _dated_task_status(ctx: Context, path: str, start: str, archives: dict | None = None) -> str:
    """Met only when exactly one file with a real date in the placeholder's place changed.

    The placeholder must appear once; zero or several dated matches are unmet, so a
    second dated file cannot make a stale task pass and nothing is guessed when none matches.
    With `archives` (a minor where an archive happened), archive commits are skipped and
    the path's original location is searched too, as for any other task line.
    """
    head, tail = path.split(DATE_PLACEHOLDER)
    pattern = re.compile(re.escape(head) + r"\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])" + re.escape(tail) + r"\Z")
    folder = head.rsplit("/", 1)[0] if "/" in head else "."
    if archives is not None:
        return _dated_archive_status(ctx, path, start, archives, pattern, folder)
    rc, out = _run(
        [ctx.git, "-C", str(ctx.root), "log", "--full-history", "--format=", "--name-only", "--no-renames",
         *_task_range(ctx, start), "--", folder],
        ctx.budget,
    )
    if rc != 0:
        return "cannot-verify"
    matches = {line.strip() for line in out.splitlines() if pattern.match(line.strip())}
    return "met" if len(matches) == 1 else "unmet"


def _dated_archive_status(ctx: Context, path: str, start: str, archives: dict, pattern: re.Pattern[str], folder: str) -> str:
    """`_dated_task_status` once an archive happened: archive commits never count.

    The path's original location (before a member archive or the close re-pointed it)
    is searched too, and a match there is read in its archived form, so one dated file
    found at both places counts once.
    """
    cm = _minor_module()
    landing = cm.archive_landing(ctx, archives)
    if landing is None:
        return "cannot-verify"
    excluded = landing.excluded
    origin = cm.task_origin(ctx.version, path, archives.get("archived"))
    folders, old_tree, new_tree = [folder], "", ""
    if origin is not None:
        rest = len(path) - len(cm.ARCHIVE_TREE.format(M=cm.minor_of(ctx.version)[0], m=cm.minor_of(ctx.version)[1]))
        old_tree, new_tree = origin[: len(origin) - rest], path[: len(path) - rest]
        head = origin.split(DATE_PLACEHOLDER)[0]
        folders.append(head.rsplit("/", 1)[0] if "/" in head else ".")
    rc, out = _run(
        [ctx.git, "-c", "core.quotePath=false", "-C", str(ctx.root), "log", "--full-history", "--format=@@%H", "--name-only",
         "-z", "--no-renames", *_task_range(ctx, start), "--", *folders],
        ctx.budget,
    )
    if rc != 0:
        return "cannot-verify"
    matches: set[str] = set()
    shas: set[str] = set()
    current = ""
    for token in out.split("\0"):
        name = token.lstrip("\n")
        if name.startswith("@@"):
            current = name[2:].strip()
            shas.add(current)
            continue
        if not name or current in excluded:
            continue
        if old_tree and name.startswith(old_tree + "/"):
            name = new_tree + name[len(old_tree):]
        if pattern.match(name):
            matches.add(name)
    if cm.uncertain_for(landing, folders, shas):
        return "cannot-verify"
    return "met" if len(matches) == 1 else "unmet"


def _in_archive_tree(ctx: Context) -> bool:
    """True when the plan sits in its minor's archive tree (a member archived on release)."""
    cm = _minor_module()
    try:
        major, minor = cm.minor_of(ctx.version)
    except (ValueError, IndexError):
        return False
    return ctx.version_dir.resolve() == (ctx.root / cm.ARCHIVE_TREE.format(M=major, m=minor)).resolve()


def _gaps_ledger(ctx: Context, record: dict | None = None) -> Path | None:
    """The minor's known-gaps ledger for `gaps.version`; None when two layouts both hold one.

    A plan in an active tree reads `<version dir>/known-gaps.md`, as always. A member
    archived on release sits in the archive tree while its minor's ledger stays active
    until the close, so its ledger is resolved across every layout: reading only the
    archive folder would find no ledger and read every open gap as met. Only a member
    whose record carries its signed `archived` identity is read this way.
    """
    gaps = ctx.version_dir / "known-gaps.md"
    if not (_in_archive_tree(ctx) and isinstance((record or {}).get("archived"), dict)):
        return gaps
    cm = _minor_module()
    found = [ctx.root / rel for rel in cm.ledger_rels(*cm.minor_of(ctx.version)) if (ctx.root / rel).is_file()]
    if len(found) > 1:
        return None
    return found[0] if found else gaps


def _gaps_status(ctx: Context, record: dict | None, _decline_evaluation: tuple | None = None) -> tuple[str, int]:
    gaps = _gaps_ledger(ctx, record)
    if gaps is None:
        return "cannot-verify", 0
    if not gaps.exists():
        return "met", 0
    try:
        text = gaps.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return "cannot-verify", 0
    # A version heading may carry a title (`## v4.3.0 - agentic-verification`); an exact
    # match alone missed it and read every open gap as met.
    section = _section(text, f"## {ctx.version}", level="## ", titled=True)
    if section is None:
        return "met", 0
    open_block = _section(section, "### Open Items", level="### ")
    if open_block is None:
        return "met", 0
    deferrable = set((record or {}).get("deferrable_gap_types") or [])
    own_tasks = {tid for tid, _, _ in ctx.tasks}
    unmet = deferred = 0
    items = list(GAP_ITEM_RE.finditer(open_block))
    migration_ledgers = None
    carry_pass = {}
    if any(MIGRATED_MARKER_RE.search(item.group("title")) for item in items):
        migration_ledgers = _minor_module().load_ledgers(ctx.root)[0]
    for index, item in enumerate(items):
        end = items[index + 1].start() if index + 1 < len(items) else len(open_block)
        body = open_block[item.start() : end]
        # Only the ledger's resolution marker counts ("- RESOLVED ..." or "-- RESOLVED ..."),
        # never the word inside a title such as "Unresolved flake".
        if RESOLVED_MARKER_RE.search(item.group("title")):
            continue
        # A minor member's gap migrated at the minor close is closed only when the
        # migration verifies (completion contract, "Minor gaps and archive"); a
        # per-plan run has no migration, so the marker alone stays unmet.
        if MIGRATED_MARKER_RE.search(item.group("title")) and (
            _migration_met(ctx, record, gaps, item.group(0), migration_ledgers, _decline_evaluation, carry_pass) or _plan_migration_met(ctx, record, gaps, item.group(0), migration_ledgers)
        ):
            continue
        # A minor member's open item whose id is in the frozen migratable list waits for
        # the minor close, where `gaps.minor` decides it; the member gate must not wait on it.
        if _pending_migration(ctx, record, text, item.group(0), _decline_evaluation):
            deferred += 1
            continue
        source = re.search(r"\*\*Source phase\*\*:([^\n]*)", body)
        from_own_task = bool(
            source and set(re.findall(r"T\d{3,}", source.group(1))) & own_tasks
        )
        if item.group("type") in deferrable and not from_own_task:
            deferred += 1
        else:
            unmet += 1
    if migration_ledgers is not None:
        current, unreadable = _minor_module().load_ledgers(ctx.root)
        if unreadable or [(ledger.rel, ledger.text) for ledger in current] != [(ledger.rel, ledger.text) for ledger in migration_ledgers]:
            return "cannot-verify", 0
    if unmet:
        return "unmet", 0
    return ("deferred" if deferred else "met"), deferred


RESOLVED_MARKER_RE = re.compile(r"\s-{1,2}\s*RESOLVED\b")
MIGRATED_MARKER_RE = re.compile(r"\s-{1,2}\s*MIGRATED to v\d+\.\d+\.\d+\s*$")


def _plan_migration_met(ctx: Context, record: dict | None, gaps: Path, heading: str, ledgers: list | None = None) -> bool:
    """True when a one-plan run carrying `carry-gaps` moved this item to the next minor."""
    if not record or record.get("schema") != SCHEMA or not _has_class(record, "carry-gaps"):
        return False
    cm = _minor_module()
    if ledgers is None:
        ledgers, _unreadable = cm.load_ledgers(ctx.root)
    resolved_gaps = gaps.resolve()
    ledger = next((ledger for ledger in ledgers if ledger.path == resolved_gaps), None)
    found = cm.LEDGER_ITEM_RE.match(heading.lstrip("#").strip())
    if ledger is None or found is None:
        return False
    # Ids repeat across version sections, so only this plan's own section counts.
    item = next((i for i in ledger.items if i.gid == found.group("id") and i.state == "migrated"
                 and cm.section_version(i.section) == ctx.version), None)
    return item is not None and cm.plan_migration_met(
        ledgers, ledger, item, proof_cache=ctx.migration_proof_lines)


def _has_class(record: dict | None, name: str) -> bool:
    classes = ((record or {}).get("approvals") or {}).get("classes") or []
    return any(isinstance(c, dict) and c.get("class") == name for c in classes)


def _migration_met(ctx: Context, record: dict | None, gaps: Path, heading: str, ledgers: list | None = None, _decline_evaluation: tuple | None = None, carry_pass: dict | None = None) -> bool:
    """True when this migrated item of a minor member verifies against the minor record."""
    if not record or record.get("scope") != "member" or not record.get("minor"):
        return False
    cm = _minor_module()
    if ledgers is None:
        ledgers, _unreadable = cm.load_ledgers(ctx.root)
    resolved_gaps = gaps.resolve()
    ledger = next((ledger for ledger in ledgers if ledger.path == resolved_gaps), None)
    found = cm.LEDGER_ITEM_RE.match(heading.lstrip("#").strip())
    if ledger is None or found is None:
        return False
    item = next((i for i in ledger.items if i.gid == found.group("id") and i.state == "migrated"), None)
    if item is None:
        return False
    status, _reason = cm.verify_migration(ctx, record, str(record["minor"]), ledgers, ledger, item, _decline_evaluation=_decline_evaluation, _carry_pass=carry_pass)
    return status == "met"


def _pending_migration(ctx: Context, record: dict | None, text: str, heading: str, _decline_evaluation: tuple | None = None) -> bool:
    """True for a frozen inherited item or exact predeclared recording-only opportunity.

    A security or high-severity item is deferred only when the approval also names it
    individually; otherwise it blocks the member's `gaps.version`, since it could never
    migrate at the close.
    """
    if not record or record.get("scope") != "member" or not record.get("minor"):
        return False
    found = re.match(r"^#### ([A-Z]{2}-\d+)\b", heading)
    if found is None:
        return False
    cm = _minor_module()
    items = [i for i in cm.parse_ledger(text) if i.gid == found.group(1)]
    if len(items) != 1:
        return False
    item = items[0]
    # The same gate the close uses, so an item that could never migrate there (created
    # during the run, or sensitive at the record's start) is never deferred here either.
    status, _reason = cm.migration_gate(ctx, record, cm.minor_of(str(record["minor"])), item.gid, item, _decline_evaluation=_decline_evaluation)
    return status == "met"


def _section(text: str, heading: str, level: str, titled: bool = False) -> str | None:
    lines = text.splitlines(keepends=True)
    start = None
    for index, line in enumerate(lines):
        stripped = line.rstrip()
        if start is None and (stripped == heading or (titled and stripped.startswith(heading + " "))):
            start = index + 1
        elif (
            start is not None
            and line.startswith(level)
            and not line.startswith(level + "#")
        ):
            return "".join(lines[start:index])
    return "".join(lines[start:]) if start is not None else None


def _evidence_file(ctx: Context, record: dict | None = None) -> str | None:
    folders = [ctx.version_dir / "development"]
    if _in_archive_tree(ctx) and isinstance((record or {}).get("archived"), dict):
        # A member archived on release: its own evidence moved with it, while a shared
        # unprefixed evidence file stays in the active tree until the minor close.
        cm = _minor_module()
        major, minor = cm.minor_of(ctx.version)
        folders += [ctx.root / tree.format(M=major, m=minor) / "development" for tree in cm.ACTIVE_TREES]
    candidates = [(folder / f"{ctx.version}-last-phase-evidence.md", False) for folder in folders]
    candidates += [(folder / "last-phase-evidence.md", True) for folder in folders]
    for candidate, needs_name in candidates:
        if candidate.is_file():
            text = candidate.read_text(encoding="utf-8", errors="replace")
            if not needs_name or ctx.plan.name in text:
                return text
    return None


def _has_sections(text: str) -> bool:
    return all(
        re.search(rf"^## {re.escape(name)}\s*$", text, re.MULTILINE)
        for name in REQUIRED_SECTIONS
    )


def _tests_status(ctx: Context, evidence: str | None, start: str | None) -> str:
    if evidence is None:
        return "unmet"
    section = _section(evidence, "## Full-suite testing and stabilization", level="## ")
    if (
        not section
        or not re.search(r"\b(passed|PASS)\b", section)
        # A quoted run that reports failures is not passing evidence ("3 failed, 0 passed").
        or re.search(r"\b[1-9]\d* (failed|errors?)\b", section)
        or "`" not in section
    ):
        return "unmet"
    if start:
        rc, out = _run(
            [ctx.git, "-C", str(ctx.root), "diff", "--name-only", f"{start}..HEAD"],
            ctx.budget,
        )
        if rc != 0:
            return "cannot-verify"
        changed = [p for p in out.split() if "test" in p.lower()]
    else:
        changed = [
            p
            for p in re.findall(r"[\w./-]*tests?[\w./-]*\.\w+", section)
            if (ctx.root / p).exists()
        ]
    return "met" if any(p in section for p in changed) else "unmet"


# `gh` exits 1 both when GitHub answers "that does not exist" and when it cannot be
# asked at all (HTTP 401, network), so only the whole stderr line tells them apart.
# A not-found answer is definitive evidence that the work is not done yet (unmet), and
# must never read as an unreachable platform: that verdict is terminal and would stop a
# run whose next step is simply to open the pull request or publish the release.
GH_NOT_FOUND = object()
_GH_NOT_FOUND_LINES = (
    re.compile(r'no pull requests found for branch ".*"'),
    # WN-13: a just-opened PR can exist before its first check is reported.
    re.compile(r"no checks reported on the '[^'\r\n]+' branch"),
    re.compile(r"release not found"),
)


def _gh_json(ctx: Context, repo: str, *args: str) -> object | None:
    if not ctx.gh or not repo:
        return None
    tail: list[str] = []
    if len(args) > 2 and args[0] == "pr" and args[1] in ("view", "checks") and not args[2].startswith("-"):
        # The branch is the one positional argument: terminate options before it.
        args, tail = (args[0], args[1], *args[3:]), ["--", args[2]]
    elif len(args) > 2 and args[0] == "pr" and args[1] in ("view", "checks", "merge") and args[2].startswith("-"):
        return None
    rc, out, err = _run_with_stderr([ctx.gh, *args, "--repo", repo, *tail], ctx.budget, cwd=ctx.root)
    if rc == 1 and any(p.fullmatch(err.strip()) for p in _GH_NOT_FOUND_LINES):
        return GH_NOT_FOUND
    if rc != 0:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def _pr_merged(ctx: Context, repo: str, branch: str) -> str:
    data = _gh_json(ctx, repo, "pr", "view", branch, "--json", "state")
    if data is GH_NOT_FOUND:
        return "unmet"
    if not isinstance(data, dict):
        return "cannot-verify"
    return "met" if data.get("state") == "MERGED" else "unmet"


REQUIRED_CHECKS_PATH = "docs/policy/required-checks.json"


def _committed_blob(ctx: Context, *revs: str | None, path: str) -> tuple[str, str] | None:
    """(rev, text) of `path` at the first rev that has it, or None.

    Gates read committed content only (v4.13.2 WN-12): an edit to the working tree
    must not change what "required" means or what runs at a turn end.
    """
    for rev in revs:
        if not rev:
            continue
        rc, out = _run([ctx.git, "-C", str(ctx.root), "show", f"{rev}:{path}"], ctx.budget)
        if rc == 0:
            return rev, out
    return None


def _required_contexts(ctx: Context, target: str, start: str | None = None) -> list[str] | None:
    """The target branch's required contexts from the manifest on `origin/<target>`,
    falling back to the run's `start_head`; None defers to `gh pr checks --required`."""
    found = _committed_blob(ctx, f"origin/{target}", start, path=REQUIRED_CHECKS_PATH)
    if found is None:
        return None
    try:
        branches = json.loads(found[1]).get("branches", {})
    except (ValueError, AttributeError):
        return None
    contexts = branches.get(target, {}).get("contexts") if isinstance(branches, dict) else None
    return list(contexts) if isinstance(contexts, list) else None


def _pr_checks(ctx: Context, repo: str, branch: str, target: str, start: str | None = None) -> str:
    required = _required_contexts(ctx, target, start)
    args = ["pr", "checks", branch, "--json", "name,bucket"]
    if required is None:
        args.append("--required")
    data = _gh_json(ctx, repo, *args)
    if data is GH_NOT_FOUND:
        return "unmet"
    if not isinstance(data, list):
        return "cannot-verify"
    buckets = {str(c.get("name")): c.get("bucket") for c in data if isinstance(c, dict)}
    names = required if required is not None else list(buckets)
    if not names:
        return "cannot-verify"
    return (
        "met" if all(buckets.get(n) in ("pass", "skipping") for n in names) else "unmet"
    )


def _tag_status(ctx: Context, tag: str) -> str:
    rc, out = _run([ctx.git, "-C", str(ctx.root), "tag", "-l", tag], ctx.budget)
    if rc != 0:
        return "cannot-verify"
    if out.strip() != tag:
        return "unmet"
    rc, out = _run(
        [
            ctx.git,
            "-C",
            str(ctx.root),
            "ls-remote",
            "--tags",
            "origin",
            f"refs/tags/{tag}",
        ],
        ctx.budget,
    )
    if rc != 0:
        return "cannot-verify"
    return "met" if out.strip() else "unmet"


def _changelog_status(ctx: Context) -> str:
    changelog = ctx.root / "CHANGELOG.md"
    try:
        before = changelog.stat()
    except FileNotFoundError:
        return "unmet"
    except OSError:
        return "cannot-verify"
    try:
        text = changelog.read_text(encoding="utf-8")
        after = changelog.stat()
    except (OSError, UnicodeDecodeError):
        return "cannot-verify"
    if any(getattr(before, key) != getattr(after, key) for key in ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")):
        return "cannot-verify"
    bare = ctx.version.lstrip("v")
    heading = re.compile(rf"^#{{1,2}}[ \t]+\[{re.escape(bare)}\](?:\([^()\r\n]+\))?(?:[ \t]+[^\r\n]*)?[ \t]*$")
    lines = text.splitlines()
    masked, _ = _minor_module().fence_mask(lines)
    return "met" if any(not mask and heading.fullmatch(line) for line, mask in zip(lines, masked)) else "unmet"


VERSION_SYNC_PATH = "scripts/check_version_sync.py"
# Runs a script's committed source as if it were the working-tree file: `__file__`
# and sys.path[0] name the real location, so the script's own root discovery and
# sibling imports behave as before, but its code is the committed blob.
_RUN_BLOB = (
    "import sys\n"
    "source, real = sys.argv[1], sys.argv[2]\n"
    "sys.argv = [real]\n"
    "sys.path.insert(0, real.rsplit('/', 1)[0])\n"
    "code = compile(open(source, encoding='utf-8').read(), real, 'exec')\n"
    "exec(code, {'__name__': '__main__', '__file__': real})\n"
)


def _version_sync(ctx: Context, start: str | None = None) -> str:
    """Run the project's version-sync script from the run's `start_head` tree (or
    HEAD without a record), so a working-tree edit to the script cannot change the gate."""
    found = _committed_blob(ctx, start or "HEAD", path=VERSION_SYNC_PATH)
    if found is None:
        return "n/a"
    # Outside the runs directory and the repository: neither may gain a stray file.
    blob = Path(tempfile.gettempdir()) / f"nexus-version-sync-{os.getpid()}-{secrets.token_hex(4)}.py"
    try:
        blob.write_text(found[1], encoding="utf-8")
        real = (ctx.root / VERSION_SYNC_PATH).as_posix()
        rc, _ = _run([sys.executable, "-c", _RUN_BLOB, str(blob), real], ctx.budget, cwd=ctx.root)
    except OSError:
        return "cannot-verify"
    finally:
        blob.unlink(missing_ok=True)
    if rc == -1:
        return "cannot-verify"
    return "met" if rc == 0 else "unmet"


def _release_status(ctx: Context, repo: str, tag: str) -> str:
    data = _gh_json(ctx, repo, "release", "view", tag, "--json", "isDraft")
    if data is GH_NOT_FOUND:
        return "unmet"
    if not isinstance(data, dict):
        return "cannot-verify"
    return "met" if data.get("isDraft") is False else "unmet"


def _main_contains(ctx: Context, tag: str) -> str:
    rc, out = _run(
        [ctx.git, "-C", str(ctx.root), "ls-remote", "origin", "refs/heads/main"],
        ctx.budget,
    )
    if rc != 0 or not out.strip():
        return "cannot-verify"
    main_sha = out.split()[0]
    rc, _ = _run(
        [ctx.git, "-C", str(ctx.root), "merge-base", "--is-ancestor", tag, main_sha],
        ctx.budget,
    )
    if rc == 0:
        return "met"
    return "unmet" if rc == 1 else "cannot-verify"


def _branches_gone(ctx: Context, branches: list[str]) -> str:
    for branch in branches:
        rc, out = _run(
            [ctx.git, "-C", str(ctx.root), "branch", "--list", branch], ctx.budget
        )
        if rc != 0:
            return "cannot-verify"
        if out.strip():
            return "unmet"
    rc, out = _run(
        [ctx.git, "-C", str(ctx.root), "ls-remote", "--heads", "origin", *branches],
        ctx.budget,
    )
    if rc != 0:
        return "cannot-verify"
    return "unmet" if out.strip() else "met"


def _worktrees_gone(ctx: Context, worktrees: list[str] | None, branch: str) -> str:
    rc, out = _run(
        [ctx.git, "-C", str(ctx.root), "worktree", "list", "--porcelain"], ctx.budget
    )
    if rc != 0:
        return "cannot-verify"
    listed = {
        line[len("worktree ") :].strip()
        for line in out.splitlines()
        if line.startswith("worktree ")
    }
    if worktrees:
        wanted = {str(Path(w).resolve()) for w in worktrees}
        return (
            "unmet" if any(str(Path(w).resolve()) in wanted for w in listed) else "met"
        )
    return "unmet" if f"branch refs/heads/{branch}" in out else "met"


def _cleanup_merged_status(ctx: Context, record: dict, repo: str, branch: str) -> str:
    """`cleanup.merged`: the sealed final-pass receipt postdates the plan's merge (contract)."""
    data = _gh_json(ctx, repo, "pr", "view", branch, "--json", "state,mergeCommit")
    if data is GH_NOT_FOUND:
        return "unmet"
    if not isinstance(data, dict):
        return "cannot-verify"
    if data.get("state") != "MERGED":
        return "unmet"
    merge = (data.get("mergeCommit") or {}).get("oid") if isinstance(data.get("mergeCommit"), dict) else None
    try:
        cleanup_merged = _sibling("cleanup_merged")  # call-time only: it imports this module
    except ImportError:
        return "cannot-verify"
    target = str((record.get("approvals") or {}).get("target_branch") or "develop")
    return cleanup_merged.receipt_status(
        ctx.root, ctx.git, ctx.run, ctx.record_path(), record.get("nonce"), merge, target
    )


# --------------------------------------------------------------------------- verdict


def verdict(
    ctx: Context, session: str | None
) -> tuple[str, int, list[tuple[str, str]], RecordState]:
    state = load_record(ctx, session)
    if state.forced and state.record is None and state.forced[1] == EXIT_BLOCKED:
        return state.forced[0], state.forced[1], [], state
    results, deferred = evaluate(ctx, state.record)
    if state.forced:
        return state.forced[0], state.forced[1], results, state
    unmet = [pid for pid, status in results if status in ("unmet", "cannot-verify")]
    if unmet:
        return "INCOMPLETE: " + " ".join(unmet), EXIT_INCOMPLETE, results, state
    head = ctx._git_out("rev-parse", "HEAD") or "-"
    nonce = (state.record or {}).get("nonce", "-")
    line = f"PLAN COMPLETE {ctx.rel} {head} {nonce}"
    if deferred:
        line += f" ({deferred} deferred)"
    return line, EXIT_COMPLETE, results, state


def mode_notice(record: dict | None) -> None:
    """One stderr line with the effective approval mode, its reason and the mode stored in the record.

    Printed only once a mode file exists or a record carries a mode, so a machine that never set a mode
    sees the same output as before. It decides nothing; the table and `authority` do.
    """
    try:
        import approval_mode  # installed as a sibling in ~/.nexus-hub/scripts/

        home = os.environ.get('NEXUS_HUB_HOME')
        env = dict(os.environ)
        if not home:
            env['NEXUS_HUB_HOME'] = str(_runs_dir().parent)
        mode = approval_mode.effective('claude' if os.environ.get('CLAUDECODE') else None, env)
    except Exception:  # noqa: BLE001 - a notice must never change a verdict
        return
    stored = approval_binding.mode_from_record(record or {})
    if mode.reason == 'absent' and stored is None:
        return
    print(
        f"notice: approval mode {mode.value} ({mode.reason}); run record mode {stored or 'not recorded'}",
        file=sys.stderr,
    )


def cmd_check(args: argparse.Namespace) -> int:
    ctx = Context(args.plan, Budget(BUDGET_SECONDS))
    line, code, results, state = verdict(ctx, args.session)
    record = state.record
    if code == EXIT_COMPLETE and record is not None and record.get("schema") == SCHEMA:
        mark_completed(ctx, record, line.split()[3] if len(line.split()) > 3 else "-")
    for notice in [*state.notices, *ctx.notices]:
        print(f"notice: {notice}", file=sys.stderr)
    mode_notice(record)
    print(line)
    if args.json:
        print(
            json.dumps(
                {"verdict": line, "exit": code, "predicates": dict(results)},
                sort_keys=True,
            )
        )
    else:
        for pid, status in results:
            print(f"{pid} {status}")
    return code


def cmd_score(args: argparse.Namespace) -> int:
    ctx = Context(args.plan, Budget(BUDGET_SECONDS))
    state = load_record(ctx, args.session)
    results, _ = evaluate(ctx, state.record)
    met = sum(1 for _, status in results if status in ("met", "deferred", "n/a"))
    head = ctx._git_out("rev-parse", "HEAD") or "-"
    approvals = (state.record or {}).get("approvals", {})
    repo = approvals.get("repo") or ctx.default_repo
    branch = effective_source_branch(state.record) or f"feat/{ctx.version}-{ctx.slug}"
    runs = _gh_json(
        ctx,
        repo,
        "run",
        "list",
        "--branch",
        branch,
        "--limit",
        "1",
        "--json",
        "databaseId",
    )
    run_id = (
        str(runs[0]["databaseId"])
        if isinstance(runs, list) and runs and "databaseId" in runs[0]
        else "-"
    )
    print(f"{met} {head} {run_id}")
    return 0


# --------------------------------------------------------------------------- record commands


def normalize(text: str) -> str:
    return approval_binding.normalize(text)


def _digest(text: str) -> str:
    return approval_binding.digest(text)


def _approvals_from_file(path: str, minor: bool = False) -> dict:
    try:
        spec = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Malformed(f"approvals file unreadable: {exc.__class__.__name__}") from exc
    if not isinstance(spec, dict):
        raise Malformed("approvals file must hold a JSON object")
    classes = spec.get("classes")
    if not isinstance(classes, list) or not classes or not all(isinstance(c, dict) for c in classes):
        raise Malformed("approvals file needs a non-empty 'classes' list")
    for entry in classes:
        name = str(entry.get("class", ""))
        if not (name in APPROVAL_CLASSES or name.startswith("ask-first:")):
            raise Malformed(f"approval class not approvable in advance: {name}")
        if name in PLAN_ONLY_CLASSES and minor:
            raise Malformed(f"approval class {name} belongs to a one-plan run; a minor run migrates gaps")
        if name in MINOR_ONLY_CLASSES - PLAN_CLOSE_CLASSES and not minor:
            raise Malformed(f"approval class {name} belongs to a minor run (record ... --minor vX.Y)")
    defer = next((c.get("bound") for c in classes if c["class"] == "defer-gaps"), []) or []
    if not set(defer) <= GAP_TYPES:
        raise Malformed("defer-gaps bound must list gap types from NI DF BG MT WN QG")
    try:
        if 'autonomy' in spec:
            approval_binding.validate_policy(spec['autonomy'])
    except ValueError as exc:
        raise Malformed(str(exc)) from exc
    return spec


def _blocked(category: str) -> int:
    print(f"BLOCKED: {category}")
    return EXIT_BLOCKED


def _refused(reason: str) -> int:
    """An approval that was not recorded: the blocker line first, then the fixed reason id."""
    print("BLOCKED: approval-not-covered")
    print(f"reason: {reason}")
    if reason == 'recovery-capacity':
        print('Older claimed operations remain retained. Finish them only through the native owner after it verifies the retained original consent, then render a new question. Unsupported legacy claims or changed conditions require explicit reconciliation; do not replay a claimed approval.')
    elif reason == 'recovery-claim-owner-unavailable':
        print('The retained hook capture does not prove which native question claimed it. The original request and consent remain retained. Use supported native reconciliation with exact owner-bound proof; do not replay the approval or assume another paste fixes this condition.')
    return EXIT_BLOCKED


def _create_page(ctx: Context, spec: dict) -> dict:
    try:
        _validate_policy_paths(ctx.root, spec.get('autonomy') or {})
    except ValueError as exc:
        raise Malformed(str(exc)) from exc
    page = approval_binding.create_page(
        rel=ctx.rel,
        version=ctx.version,
        plan_sha256=ctx.plan_hash(),
        repo=str(spec.get("repo") or ctx.default_repo),
        head=ctx._git_out("rev-parse", "HEAD"),
        spec=spec,
    )
    page['native_context'] = plan_owner_descriptor(ctx)
    return page


def plan_owner_descriptor(ctx: Context) -> dict:
    """Render-time identity for pre-create observation, never execution authority."""
    return {'schema': 1, 'repo_root': str(ctx.root), 'plan': ctx.rel,
            'record_key': ctx.record_path().stem, 'plan_sha256': ctx.plan_hash(),
            'version': ctx.version}


def resolve_plan_controller(path: Path, session: str | None = None, *, budget_seconds: float = BUDGET_SECONDS) -> tuple[Context, dict]:
    """Verify a schema-1 controller through its native Context and frozen plan."""
    # Read through the bounded native reader after deriving its declared root.
    info = path.lstat()
    if path.is_symlink() or _private_reparse(path) or info.st_size > 1_048_576:
        raise Malformed('plan controller unreadable')
    try:
        candidate = json.loads(path.read_text(encoding='utf-8'))
        root = Path(candidate['repo_root']).resolve()
        rel = candidate['plan']
        if not isinstance(rel, str) or not PLAN_REL_RE.match(rel):
            raise ValueError('invalid plan')
        plan = (root / rel).resolve()
        plan.relative_to(root)
        ctx = Context(str(plan), Budget(budget_seconds))
        state = load_record(ctx, session)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Malformed('plan controller identity unavailable') from exc
    if (ctx.root.resolve() != root or ctx.record_path().resolve() != path.resolve()
            or state.record is None or type(state.record.get('schema')) is not int or state.record.get('schema') != SCHEMA):
        raise Malformed('plan controller verification failed')
    return ctx, state.record


def _precreate_pending(session: str, allow_resume: bool) -> tuple[str, dict] | None:
    """The sealed create (or opt-in resume) round this session issued, with its record key."""
    secret = _secret(False)
    if secret is None:
        return None
    marker = approval_binding._question_marker(_runs_dir(), secret, session)
    if not marker:
        return None
    key = marker.get('key')
    if not isinstance(key, str) or not re.fullmatch(r'[a-f0-9]{64}', key):
        raise Malformed('pre-create record key unavailable')
    pending_path = approval_binding.pending_path(_runs_dir(), key)
    if pending_path.exists():
        pending = approval_binding._read_pending(pending_path, secret)
    else:
        # A consumed create can fail before its atomic record write. Keep its
        # evidenced obligation from the sealed issuance; never ask for a replay.
        rows = marker.get('issued_rounds', [])
        if not isinstance(rows, list) or len(rows) > 64:
            raise Malformed('pre-create issued context unavailable')
        matches = [row for row in rows if isinstance(row, dict) and row.get('nonce') == marker.get('nonce')
            and row.get('issuance', {}).get('key') == key]
        if not matches:
            return None
        if len(matches) != 1 or not hmac.compare_digest(str(matches[0].get('mac', '')), approval_binding._seal(secret, matches[0])):
            raise Malformed('pre-create issued context unverified')
        pending = matches[0]
    if pending.get('action') != 'create' and not (allow_resume and pending.get('action') == 'resume'):
        return None
    if pending.get('session') != session or pending.get('nonce') != marker.get('nonce'):
        raise Malformed('pre-create session or nonce mismatch')
    return key, pending


def _minor_scope(pending: dict) -> bool:
    page = pending.get('page')
    return isinstance(page, dict) and isinstance(page.get('scope'), dict) and page['scope'].get('kind') == 'minor'


def precreate_minor_round(session: str) -> tuple[Path, dict, dict] | None:
    """A whole-minor create or resume round waiting for the owner: (record path, owner record, round).

    A create round has no record yet, so the owner is this session with no nonce, exactly as for a
    plan create. A resume round names an existing signed minor record, which is verified before use.
    Nothing here grants authority; it only lets the turn-end hook and the question observer see the
    round instead of failing on a plan-only descriptor.
    """
    found = _precreate_pending(session, True)
    if found is None or not _minor_scope(found[1]):
        return None
    key, pending = found
    path = _runs_dir() / f"{key}.json"
    if pending['action'] == 'create':
        if path.exists():
            raise Malformed('create review targets an existing native record; reconcile through its owner')
        return path, {'session_id': session, 'nonce': None, 'version': pending['page']['scope'].get('minor')}, pending
    record = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None
    if not isinstance(record, dict) or record.get('schema') != 2:
        raise Malformed('observer minor resume has no native record')
    _context, record = resolve_minor_controller(path, record['session_id'], budget_seconds=3,
        minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if pending['page'].get('record_nonce') != record.get('nonce'):
        raise Malformed('observer minor resume does not match its native record')
    return path, record, pending


def precreate_owner_context(session: str, *, allow_resume: bool = False) -> tuple[Context, Path, dict] | None:
    """Resolve an exact sealed create or opt-in observer resume, without granting authority.

    A whole-minor round has no plan context; `precreate_minor_round` resolves it.
    """
    found = _precreate_pending(session, allow_resume)
    if found is None or _minor_scope(found[1]):
        return None
    key, pending = found
    page = pending['page']
    descriptor = page.get('native_context') if pending['action'] == 'create' else pending.get('render_context', {}).get('descriptor')
    if not isinstance(descriptor, dict) or type(descriptor.get('schema')) is not int or descriptor.get('schema') != 1:
        raise Malformed('pre-create native context unavailable; render a replacement review page')
    try:
        root = Path(descriptor['repo_root']).resolve()
        plan = (root / descriptor['plan']).resolve()
        plan.relative_to(root)
        ctx = Context(str(plan), Budget(BUDGET_SECONDS))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Malformed('pre-create native context unavailable') from exc
    if (descriptor != plan_owner_descriptor(ctx) or descriptor['record_key'] != key
            or page.get('scope') != {'kind': 'plan', 'version': ctx.version, 'plan': ctx.rel}
            or ctx.root.resolve() != root):
        raise Malformed('pre-create native context changed')
    if pending['action'] == 'resume':
        ctx, record = resolve_plan_controller(ctx.record_path())
        if (page != _action_page(ctx, record, 'resume', None)
                or pending.get('recovery_condition') != approval_binding.resume_condition(record)):
            raise Malformed('observer resume native context changed')
        return ctx, ctx.record_path(), record
    if page.get('members') != [{'plan': ctx.rel, 'version': ctx.version, 'plan_sha256': ctx.plan_hash()}]:
        raise Malformed('pre-create frozen plan changed')
    if ctx.record_path().exists():
        raise Malformed('create review targets an existing native record; reconcile through its owner')
    return ctx, ctx.record_paths()[0], {'session_id': session, 'nonce': None, 'version': ctx.version}


def plan_issued_requests(ctx: Context, record: dict, *, observer_session: str | None = None) -> list[dict]:
    """Read sealed schema-1 rounds, including the create round that became this run."""
    secret = _secret(False)
    if secret is None:
        return []
    current_session = str(record.get('session_id') or '')
    sessions = {current_session, *(entry.get('from_session') for entry in record.get('continuations', []))}
    observer = observer_session or current_session
    if observer != current_session:
        resolved = precreate_owner_context(observer, allow_resume=True)
        if resolved is None or resolved[1] != ctx.record_path() or resolved[2] != record:
            raise Malformed('observer plan resume is not the verified native owner')
    rows = []
    for session in sessions:
        if not approval_binding.continuation_ancestor_valid(_runs_dir(), record, session, current_session):
            raise Malformed('plan issued-request session ancestry unavailable')
        marker = approval_binding._question_marker(_runs_dir(), secret, session)
        rows.extend(marker.get('issued_rounds', []))
    if observer not in sessions:
        rows.extend(approval_binding.issued_requests(_runs_dir(), ctx.record_path().stem, secret, record,
            observer_session=observer))
        sessions.add(observer)
    if not isinstance(rows, list) or len(rows) > 64:
        raise Malformed('issued plan rounds unavailable')
    result = []
    for row in rows:
        if not isinstance(row, dict) or not hmac.compare_digest(str(row.get('mac', '')), approval_binding._seal(secret, row)):
            raise Malformed('issued plan round unverified')
        page = row.get('page', {})
        if (row.get('issuance', {}).get('key') != ctx.record_path().stem
                or row.get('issuance', {}).get('origin') not in {'host-stop-response', 'host-question-answer'}
                or row.get('session') not in sessions
                or page.get('scope') != {'kind': 'plan', 'version': ctx.version, 'plan': ctx.rel}):
            continue
        if ((row.get('action') == 'create' and row.get('nonce') == record.get('nonce'))
                or page.get('record_nonce') == record.get('nonce')):
            result.append(row)
    return result


def plan_owner_results(ctx: Context, record: dict, issued: list[dict]) -> list[dict]:
    """Retire only exact native effects in the fully verified current plan record."""
    if not record:
        return []
    _context, verified = resolve_plan_controller(ctx.record_path(), str(record.get('session_id') or ''))
    if verified != record:
        raise Malformed('plan owner changed during result verification')
    results = []
    for pending in issued:
        page = pending.get('page', {})
        if (page.get('action') != pending.get('action')
                or page.get('scope') != {'kind': 'plan', 'version': ctx.version, 'plan': ctx.rel}):
            continue
        evidence = None
        if pending.get('action') == 'create' and pending.get('nonce') == record.get('nonce'):
            approvals = record.get('approvals', {})
            if (approvals.get('page_sha256') == hashlib.sha256(approval_binding.canonical(page)).hexdigest()
                    and pending.get('session') == (approvals.get('authorization_context') or {}).get('session_id')
                    and approval_binding.consumed_capture_valid(_runs_dir(), approvals.get('authorization_context'), pending['rendered_at'])):
                evidence = approvals
        elif pending.get('action') == 'resume':
            for entry in record.get('continuations', []):
                if (entry.get('page') == page and entry.get('round_nonce') == pending.get('nonce')
                        and entry.get('to_session') == pending.get('session')
                        and approval_binding.consumed_capture_valid(_runs_dir(), entry.get('capture'), pending['rendered_at'])):
                    evidence = entry
                    break
        elif pending.get('action') in PLAN_REPAIR_ACTIONS:
            history = (record.get('plan_amendments', []) if pending['action'] == 'amend-plan'
                       else record.get('approvals', {}).get('resolutions', []))
            for entry in history:
                if not isinstance(entry, dict):
                    continue
                accepted = entry.get('accepted') if pending['action'] == 'amend-plan' else entry
                capture = (accepted or {}).get('authorization_context' if pending['action'] == 'amend-plan' else 'capture')
                if (entry.get('page') == page and (accepted or {}).get('round_nonce') == pending.get('nonce')
                        and approval_binding.consumed_capture_valid(_runs_dir(), capture, pending['rendered_at'])):
                    evidence = entry
                    break
        elif pending.get('action') == PLAN_REBIND_ACTION:
            for entry in record.get('continuations', []):
                if (entry.get('page') == page and entry.get('round_nonce') == pending.get('nonce')
                        and entry.get('to_session') == pending.get('session')
                        and approval_binding.consumed_capture_valid(_runs_dir(), entry.get('capture'), pending['rendered_at'])):
                    evidence = entry
                    break
        elif pending.get('action') == PLAN_CLASS_ACTION:
            for entry in record.get('approvals', {}).get('classes', []):
                added = entry.get('added') if isinstance(entry, dict) else None
                if (isinstance(added, dict) and added.get('page') == page and added.get('round_nonce') == pending.get('nonce')
                        and approval_binding.consumed_capture_valid(_runs_dir(), added.get('authorization_context'), pending['rendered_at'])):
                    evidence = entry
                    break
        elif pending.get('action') == PLAN_NAME_GAPS_ACTION:
            for entry in record.get('approvals', {}).get('classes', []):
                rounds = entry.get('named_rounds') if isinstance(entry, dict) and entry.get('class') == 'carry-gaps' else None
                for named in rounds if isinstance(rounds, list) else []:
                    if (isinstance(named, dict) and named.get('page') == page and named.get('round_nonce') == pending.get('nonce')
                            and approval_binding.consumed_capture_valid(_runs_dir(), named.get('authorization_context'), pending['rendered_at'])):
                        evidence = named
                        break
                if evidence is not None:
                    break
        elif pending.get('action') in {'answer', 'pause'}:
            for entry in record.get('approvals', {}).get('native_owner_results', []):
                if (entry.get('page') != page or entry.get('round_nonce') != pending.get('nonce')
                        or entry.get('session_id') != pending.get('session')
                        or not approval_binding.consumed_capture_valid(_runs_dir(), entry.get('capture'), pending['rendered_at'])):
                    continue
                effect = entry.get('effect', {})
                if pending['action'] == 'pause' and effect.get('text_sha256') in pending.get('paste_digests', []):
                    evidence = entry
                elif pending['action'] == 'answer':
                    if (effect.get('open') is False and effect.get('answered')
                            and approval_binding.blocker_fingerprint(effect) == page.get('blocker', {}).get('fingerprint')):
                        evidence = entry
        if evidence is not None:
            results.append({'request_id': 'native:' + ctx.record_path().stem + ':' + pending['nonce'],
                'verified': True, 'evidence': 'The native plan owner verifies the exact persisted effect and genuine consumed capture.',
                'authority_receipt': hashlib.sha256(approval_binding.canonical(evidence)).hexdigest()})
    return results


def _retain_plan_owner_result(record: dict, pending: dict, effect: dict) -> None:
    """Store genuine owner evidence in the existing signed approvals payload."""
    capture = pending.get('capture')
    if not approval_binding.consumed_capture_valid(_runs_dir(), capture, pending['rendered_at']):
        raise Malformed('native owner result lacks genuine consumed capture')
    record['approvals'].setdefault('native_owner_results', []).append({
        'page': pending['page'], 'round_nonce': pending['nonce'], 'rendered_at': pending['rendered_at'],
        'capture': capture, 'session_id': record['session_id'], 'effect': effect.copy()})


def _check_plan_owner_write(previous: dict, record: dict, path: Path) -> None:
    """Keep the optional signed owner-effect history append-only and capture-bound."""
    old = previous.get('approvals', {}).get('native_owner_results', [])
    new = record.get('approvals', {}).get('native_owner_results', [])
    if (not isinstance(old, list) or not isinstance(new, list) or new[:len(old)] != old
            or len(new) not in (len(old), len(old) + 1)):
        raise ValueError('native plan owner results must remain an unchanged ordered prefix')
    if len(new) == len(old):
        return
    entry = new[-1]
    if (not isinstance(entry, dict) or set(entry) != {'page', 'round_nonce', 'rendered_at', 'capture', 'session_id', 'effect'}
            or entry['session_id'] != previous.get('session_id')
            or entry['page'].get('record_nonce') != record.get('nonce')
            or entry['page'].get('action') not in {'answer', 'pause'}
            or not approval_binding.consumed_capture_valid(_runs_dir(), entry['capture'], entry['rendered_at'])):
        raise ValueError('native plan owner result lacks its genuine exact capture')
    action = entry['page']['action']
    effect = entry['effect']
    if action == 'pause':
        matched = record.get('pause') == effect
    else:
        index = entry['page'].get('blocker', {}).get('index')
        blockers = record.get('blockers', [])
        matched = type(index) is int and 0 <= index < len(blockers) and blockers[index] == effect and effect.get('open') is False
    if not matched:
        raise ValueError('native plan owner result differs from its persisted effect')
    issued = {'session': entry['session_id'], 'nonce': entry['round_nonce'], 'action': entry['page']['action'],
              'page': entry['page'], 'rendered_at': entry['rendered_at']}
    context = approval_binding.consumed_issued_request(_runs_dir(), path.stem, _secret(False) or b'', issued)
    if context != entry['capture']:
        raise ValueError('native plan owner result lacks its exact consumed round')


def _check_rebind_write(previous: dict, record: dict) -> None:
    """Keep the signed rebind history an ordered prefix that grows by one entry with one new continuation."""
    old, new = previous.get("rebinds", []), record.get("rebinds", [])
    if (not isinstance(old, list) or not isinstance(new, list) or new[:len(old)] != old
            or len(new) not in (len(old), len(old) + 1)):
        raise MinorConflict("rebind-history-removed")
    if len(new) == len(old) + 1:
        grown = len(record.get("continuations", [])) == len(previous.get("continuations", [])) + 1
        if not grown or new[-1].get("continuation_index") != len(record["continuations"]) - 1:
            raise MinorConflict("rebind-continuation-missing")
        for name in ("approvals", "nonce", "created", "start_head", "plan_sha256", "blockers", "pause", "plan_amendments", "repo"):
            if record.get(name) != previous.get(name) and not (name == "approvals" and _approvals_only_gained_decisions(previous, record)):
                raise MinorConflict("rebind-changed-saved-state")


def _approvals_only_gained_decisions(previous: dict, record: dict) -> bool:
    """A rebind may only append the native transcript decision a Codex capture retains."""
    old, new = dict(previous.get("approvals") or {}), dict(record.get("approvals") or {})
    old_rows, new_rows = old.pop("transcript_decisions", []), new.pop("transcript_decisions", [])
    return old == new and isinstance(old_rows, list) and isinstance(new_rows, list) and new_rows[:len(old_rows)] == old_rows


def _check_plan_amendment_write(previous: dict, record: dict) -> None:
    """Keep the signed plan amendment history an ordered prefix that only grows by one entry."""
    old = previous.get("plan_amendments", [])
    new = record.get("plan_amendments", [])
    if (not isinstance(old, list) or not isinstance(new, list) or new[:len(old)] != old
            or len(new) not in (len(old), len(old) + 1)):
        raise MinorConflict("plan-amendment-history-removed")


def _action_page(ctx: Context, record: dict, action: str, blocker: int | None) -> dict:
    category = None
    if action == "answer":
        blockers = record.get("blockers", [])
        if blocker is None or not 0 <= blocker < len(blockers) or not blockers[blocker].get("open"):
            raise Malformed("no open blocker at that index")
        category = blockers[blocker].get("category")
    page = approval_binding.action_page(
        action,
        rel=ctx.rel,
        version=ctx.version,
        record_nonce=str(record.get("nonce", "")),
        blocker=blocker,
        category=category,
        fingerprint=approval_binding.blocker_fingerprint(blockers[blocker]) if action == 'answer' else None,
    )
    if action == 'answer':
        page['blocker'].update(request=blockers[blocker].get('request') or {}, purpose=blockers[blocker].get('purpose'), why=blockers[blocker].get('why'))
        binding = conditional_answer_page(ctx, record, blockers[blocker])
        if binding is not None:
            page['conditional_outcome'] = binding
    return page


def _round_key(ctx: Context, action: str | None = None) -> str:
    """One approval round per record: a newer render replaces the older one.

    A rebind round is keyed by the plan's current key, not by whichever file exists now,
    because the same decision may move a newer record at that key aside.
    """
    if action == PLAN_REBIND_ACTION:
        return ctx.record_paths()[0].stem
    return ctx.record_path().stem


def _consume(
    ctx: Context,
    action: str,
    page: dict,
    session: str,
    text: str | None,
    required_session: str | None = None,
    recovery_condition: dict | None = None,
) -> tuple[dict, str] | int:
    try:
        pending, bound = approval_binding.consume(
            _runs_dir(),
            _round_key(ctx, action),
            _secret(create=False),
            action=action,
            live_page=page,
            session=session,
            required_session=required_session,
            pasted_line=text,
            recovery_condition=recovery_condition,
            allowed_cwds=_host_cwds(ctx),
            deadline=ctx.budget.deadline,
        )
    except approval_binding.Refusal as refusal:
        if action == 'resume' and refusal.reason == 'code-used':
            try:
                recovered = approval_binding.recover_consumed_round(
                    _runs_dir(), _round_key(ctx), _secret(False), action=action,
                    live_page=page, session=session, required_session=required_session,
                    pasted_line=text, recovery_condition=recovery_condition,
                    allowed_cwds=_host_cwds(ctx),
                    deadline=ctx.budget.deadline,
                )
                return recovered if recovered is not None else _refused(refusal.reason)
            except approval_binding.Refusal as recovery_refusal:
                return _refused(recovery_refusal.reason)
        return _refused(refusal.reason)
    return pending, bound


def _sibling(name: str) -> ModuleType:
    """Import sibling script `name` at call time.

    Layering is one-way: siblings such as `completion_minor` and `cleanup_merged`
    import this module, so this module never imports them statically (that would be
    an import cycle). Both layouts resolve the plain name, because this file puts its
    own directory on `sys.path`: the flat `~/.nexus-hub/scripts/` install and the
    repository's `scripts/` directory alike.
    """
    return importlib.import_module(name)


def _minor_module() -> ModuleType:
    """The minor-scope sibling, imported only when a minor scope is named."""
    return _sibling("completion_minor")


def _scoped(args: argparse.Namespace) -> bool:
    """True for a `--minor vX.Y` invocation; exactly one of plan and --minor is required."""
    minor = getattr(args, "minor", None)
    if bool(minor) == bool(getattr(args, "plan", None)):
        raise Malformed("name one plan, or one minor with --minor vX.Y")
    return bool(minor)


def cmd_members(args: argparse.Namespace) -> int:
    return _minor_module().cmd_members(sys.modules[__name__], args)


def cmd_baseline_classes(args: argparse.Namespace) -> int:
    """Print which approval classes a `full-auto` create can start with, from the table the checker enforces."""
    above = approval_binding.ABOVE_BASELINE_CLASSES
    print("baseline: " + " ".join(sorted(c for c in APPROVAL_CLASSES if c not in above)))
    print("above the baseline: " + " ".join(sorted(above)))
    print(
        "A full-auto create stops for any class above the baseline, for a spec with an autonomy policy, "
        "and for every minor run."
    )
    return 0


def cmd_check_minor(args: argparse.Namespace) -> int:
    return _minor_module().cmd_check_minor(sys.modules[__name__], args)


def cmd_score_minor(args: argparse.Namespace) -> int:
    return _minor_module().cmd_score_minor(sys.modules[__name__], args)


def cmd_check_member(args: argparse.Namespace) -> int:
    return _minor_module().cmd_check_member(sys.modules[__name__], args)


def cmd_qualify_task(args: argparse.Namespace) -> int:
    """Only an authenticated active native parent can execute the compiled gates."""
    cm, me = _minor_module(), sys.modules[__name__]
    rctx = cm.repo_context(me, args)
    rctx.budget = Budget(1800)
    state = cm.load_minor(me, rctx, args.minor, args.session, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if state.forced:
        print(state.forced[0])
        return state.forced[1]
    if state.record is None:
        raise MinorConflict("qualification-parent-unavailable")
    record = state.record
    member = next((m for m in record["members"] if m["version"] == args.member), None)
    plan = next((p for p in cm.scan_plans(rctx.root, *cm.parse_minor(me, args.minor)) if p.version == args.member), None)
    if member is None or plan is None:
        raise MinorConflict("qualification-member-unavailable")
    with minor_transaction(record):
        authority = cm.v415_task_authority(me, rctx, record, member, plan)
        if authority is None:
            raise MinorConflict("qualification-authority-unavailable")
        ctx = Context(str(authority.root / authority.plan_rel), Budget(1800))
        qualify_v415_task(ctx, args.task, authority)
    print(f"QUALIFIED {args.member} {args.task}")
    return 0


def cmd_record_member_implement_start(args: argparse.Namespace) -> int:
    return _minor_module().cmd_record_member_implement_start(sys.modules[__name__], args)


def cmd_record_member_start(args: argparse.Namespace) -> int:
    return _minor_module().cmd_record_member_start(sys.modules[__name__], args)


def _covering_minor(ctx: Context) -> int | None:
    """The refusal when a valid, uncompleted minor record covers this plan's version."""
    token = _minor_module().covering_minor(sys.modules[__name__], ctx, ctx.version)
    if token is None:
        return None
    print(f"BLOCKED: approval-not-covered (minor record {token} covers {ctx.version})")
    return EXIT_BLOCKED


def _single_class(args: argparse.Namespace) -> None:
    """A minor run adds one class at a time; `--class` repeats only for a one-plan run."""
    names = getattr(args, "added_class", None)
    if isinstance(names, list):
        if len(names) > 1:
            raise Malformed("a minor run adds one class at a time")
        args.added_class = names[0] if names else None


def cmd_record_add_class(args: argparse.Namespace) -> int:
    if _scoped(args):
        _single_class(args)
        return _minor_module().cmd_record_add_class(sys.modules[__name__], args)
    return _minor_module().cmd_record_add_plan_class(sys.modules[__name__], args)


def cmd_record_render(args: argparse.Namespace) -> int:
    mode = render_mode(args)  # a flag conflict is refused before any round opens
    if (args.action in PLAN_REPAIR_ACTIONS or getattr(args, "evidence", None)) and _scoped(args):
        raise Malformed("--action amend-plan, resolve-legacy-blocker and --evidence apply to one plan, not --minor")
    if getattr(args, "evidence", None) and args.action != "resolve-legacy-blocker":
        raise Malformed("--evidence requires --action resolve-legacy-blocker")
    if getattr(args, "conditional_outcome", None) and (args.action != "answer" or not _scoped(args) or not args.member):
        raise Malformed("--conditional-outcome requires a minor-member answer")
    if (args.action == PLAN_NAME_GAPS_ACTION) != bool(getattr(args, "named_gaps", None)):
        raise Malformed("--action name-gaps needs --name-gap, and --name-gap needs --action name-gaps")
    if args.action == PLAN_NAME_GAPS_ACTION and _scoped(args):
        raise Malformed("--action name-gaps applies to one plan, not --minor")
    if _scoped(args):
        _single_class(args)
        return _minor_module().cmd_record_render(sys.modules[__name__], args)
    if (args.action == PLAN_REBIND_ACTION) and _scoped(args):
        raise Malformed("--action rebind applies to one plan, not --minor")
    if args.action != PLAN_REBIND_ACTION and any(getattr(args, n, None) for n in ("source", "branch", "replay_of", "map_start")):
        raise Malformed("--source, --branch, --replay-of and --map-start require --action rebind")
    if args.action in ("add-class", PLAN_CLASS_ACTION):
        args.action = PLAN_CLASS_ACTION
    elif getattr(args, "added_class", None) is not None:
        raise Malformed("--class requires --action add-class")
    if args.action == "reconcile-member-checkpoint" or getattr(args, "checkpoint_scope", None) is not None or getattr(args, "head", None) is not None:
        raise Malformed("reconcile-member-checkpoint requires --minor")
    if args.action == "permit-member-execution-paths" or getattr(args, "execution", None) is not None:
        raise Malformed("permit-member-execution-paths and --execution require --minor")
    if args.action == "permit-member-paths" or getattr(args, "paths", None) is not None:
        raise Malformed("permit-member-paths and --paths require --minor")
    if args.action == "amend-minor" or getattr(args, "amendment", None) is not None:
        raise Malformed("--action amend-minor and --amendment require --minor")
    if args.action == "correct-ci-read":
        raise Malformed("--action correct-ci-read requires --minor")
    if args.action == "correct-read" or getattr(args, "path", None) is not None:
        raise Malformed("--action correct-read and --path require --minor")
    if args.action == "withdraw-implementation":
        raise Malformed("--action withdraw-implementation requires --minor")
    if args.action == "defer-t027-unmeasured" or getattr(args, "gap", None) is not None:
        raise Malformed("--action defer-t027-unmeasured and --gap require --minor")
    if getattr(args, "member", None) is not None:
        raise Malformed("--member requires --minor with --action answer, supplement-scope or permit-manifest")
    if args.action in ("supplement-scope", "permit-manifest", "permit-outputs") or getattr(args, "outputs", None) is not None:
        raise Malformed("--action supplement-scope, permit-manifest, permit-outputs and --outputs require --minor")
    if getattr(args, "merge", None) is not None:
        raise Malformed("--merge requires --minor with --action supplement-scope")
    ctx = Context(args.plan, Budget(BUDGET_SECONDS))
    display: dict | None = None
    if args.action == "create":
        if not args.approvals:
            raise Malformed("record render --action create needs --approvals")
        covered = _covering_minor(ctx)
        if covered is not None:
            return covered
        page = _create_page(ctx, _approvals_from_file(args.approvals))
        minor = _minor_module()
        display = minor.page_display(
            ctx.root, ctx.version, [(ctx.version, ctx.rel, ctx.text)], earlier=False,
            summary=minor.summary_input(sys.modules[__name__], ctx.root, args.summary),
        )
    elif args.action == "retire":
        page = _retire_page(ctx)
        if page is None:
            print("no live run record to retire for this plan", file=sys.stderr)
            return EXIT_MALFORMED
    elif args.action == PLAN_REBIND_ACTION:
        found = _minor_module().rebind_render_page(sys.modules[__name__], ctx, args)
        if isinstance(found, int):
            return found
        page, display = found
    elif args.action == PLAN_CLASS_ACTION:
        found = _minor_module().plan_class_render_page(sys.modules[__name__], ctx, args)
        if isinstance(found, int):
            return found
        page, display = found
    elif args.action == PLAN_NAME_GAPS_ACTION:
        found = _minor_module().name_gaps_render_page(sys.modules[__name__], ctx, args)
        if isinstance(found, int):
            return found
        page, display = found
    elif args.action in PLAN_REPAIR_ACTIONS:
        found = _minor_module().plan_repair_page(sys.modules[__name__], ctx, args)
        if isinstance(found, int):
            return found
        page, display = found
    else:
        loaded = _load_for_update(args, allow_other_session=args.action == "resume")
        if isinstance(loaded, int):
            return loaded
        page = _action_page(ctx, loaded[1], args.action, args.blocker)
    session = None if args.session == "auto" else args.session
    blocker = args.blocker if args.action in ("answer", "resolve-legacy-blocker") else None

    def data_of(pending: dict) -> dict:
        return approval_page.render_data(pending, scope=ctx.version, blocker=blocker, display=display)

    try:
        pending = approval_binding.render(
            _runs_dir(),
            _round_key(ctx, args.action),
            _secret(create=True) or b"",
            action=args.action,
            scope=ctx.version,
            page=page,
            session=session,
            blocker=blocker,
            platform=args.platform,
            allow_short_reply=mode == "question",
            host_transcript=Path(args.host_transcript) if getattr(args, 'host_transcript', None) else None,
            allowed_cwds=_host_cwds(ctx),
            check=lambda pending: approval_page.render_page(data_of(pending)),
            describe=lambda pending: approval_page.summary_block(data_of(pending)),
            render_context={'descriptor': plan_owner_descriptor(ctx),
                            'display': None if args.action in PLAN_REPAIR_ACTIONS else display},
            recovery_condition=approval_binding.resume_condition(loaded[1]) if args.action == 'resume' else None,
            deadline=ctx.budget.deadline,
        )
    except approval_binding.Refusal as refusal:
        return _refused(refusal.reason)
    except approval_page.PageError as exc:
        print(f"approval page not rendered: {exc}", file=sys.stderr)
        return EXIT_MALFORMED
    return emit_approval(data_of(pending), mode, pending)


def emit_approval(data: dict, mode: str, pending: dict) -> int:
    """Describe the actual selected evidence source without claiming a host callback."""
    if mode in ('question', 'question-unbound') and pending.get('transcript_source') is not None:
        value = approval_page.question_data(data)
        # The transcript source changes where the typed word is read, never how the round is answered.
        value['capture'].update({'source': 'codex-host-transcript', 'requires_genuine_prompt_submit': False,
                                'requires_genuine_transcript_user_event': True})
        print(json.dumps(value, sort_keys=True))
        return 0
    return approval_page.emit(data, mode)


def render_mode(args: argparse.Namespace) -> str:
    """`record render` prints the short-reply question by default (approval-modes plan, phase 1).

    `--json` and `--page` keep their output; `--code-line` is the only way to print
    the legacy paste line(s). `--question` is accepted and equals the default. With
    `--session auto` the question prints without enabling short replies.
    """
    chosen = [flag for flag in ("json", "page", "code_line") if getattr(args, flag, False)]
    if len(chosen) > 1:
        raise Malformed("choose one of --json, --page and --code-line")
    if getattr(args, "question", False) and chosen:
        raise Malformed("--question cannot be combined with --json, --page or --code-line")
    if args.json:
        return "json"
    if args.page:
        return "page"
    if getattr(args, "code_line", False):
        return "lines"
    return "question-unbound" if args.session in (None, "auto") else "question"


def _mode_create_route(args: argparse.Namespace, ctx: Context, spec: dict) -> tuple[str, dict | None, object | None]:
    """`full-auto` starts a baseline run without a captured answer; everything else keeps the captured flow.

    Baseline means the approval classes carry nothing above the catalog baseline and the spec holds no
    autonomy policy. The target session must hold a genuine captured user prompt (the /implement request),
    no round may be pending for this plan, and a runner-launched session never takes this route.
    """
    try:
        pending = approval_binding.pending_path(_runs_dir(), _round_key(ctx)).exists()
        baseline = approval_binding.baseline_limits_only([str(c.get('class')) for c in spec['classes']])
        if spec.get('autonomy'):
            baseline = False
        return approval_binding.route_by_mode(
            'create', {}, session=args.session, runs=_runs_dir(), pending_exists=pending,
            facts={'baseline-limits-only': baseline}, has_record=False)
    except Exception:  # noqa: BLE001 - fail closed: the captured flow asks
        return ('skip', None, None)


def _session_auto_hint(ctx: Context, session: str | None) -> None:
    """One plain line after the refusal when `--session auto` met full-auto with no captured paste.

    The no-question start needs the host session id; `auto` binds only a captured paste. This changes no
    binding or authorization: it only says why the refusal happened, after the unchanged BLOCKED lines.
    """
    try:
        if session != "auto" or approval_binding.pending_path(_runs_dir(), _round_key(ctx)).exists():
            return
        mode = approval_binding.current_mode()
        if getattr(mode, "value", None) == "full-auto":
            print("full-auto: pass --session <host session id>; on Claude Code that is $CLAUDE_CODE_SESSION_ID; 'auto' binds only a captured paste")
    except Exception:  # noqa: BLE001 - a hint must never change a refusal
        return


def cmd_record_create(args: argparse.Namespace) -> int:
    if _scoped(args):
        return _minor_module().cmd_record_create(sys.modules[__name__], args)
    ctx = Context(args.plan, Budget(BUDGET_SECONDS))
    covered = _covering_minor(ctx)
    if covered is not None:
        return covered
    spec = _approvals_from_file(args.approvals)
    page = _create_page(ctx, spec)
    kind, decision, mode = _mode_create_route(args, ctx, spec)
    if kind == 'stop':
        for line in approval_binding.stop_lines(
            'action', 'create',
            'Full-auto starts a run only with the baseline limits, and this plan asks for more than the baseline.',
            f'record render {ctx.rel} --action create --session {args.session} and answer it, or run: nexus-hub settings set approvals manual'):
            print(line)
        return EXIT_BLOCKED
    if kind == 'proceed':
        pending, session = None, args.session
    else:
        consumed = _consume(ctx, "create", page, args.session, None)
        if isinstance(consumed, int):
            _session_auto_hint(ctx, args.session)
            return consumed
        pending, session = consumed
    approved_repo = str(page["repo"])
    pushed_repo = ctx.url_repo(ctx.push_remote_url)
    if not pushed_repo or pushed_repo.lower() != approved_repo.lower():
        return _refused("push-remote-outside-approval")
    paste = (approval_binding.pasted(pending) if pending is not None
             else f"Created by the {decision.mode} approval mode; no captured answer.")
    defer = next(
        (c.get("bound") for c in spec["classes"] if c["class"] == "defer-gaps"), []
    ) or []
    approvals = {
        "plan": ctx.rel,
        "remote_url": ctx.remote_url,
        "push_remote_url": ctx.push_remote_url,
        "repo": approved_repo,
        "source_branch": spec.get("source_branch"),
        "target_branch": spec.get("target_branch") or "develop",
        "release_version": spec.get("release_version") or ctx.version,
        "tag": spec.get("tag") or ctx.version,
        "cleanup": spec.get("cleanup") or {"branches": [], "worktrees": []},
        # The user approved the page, and the pasted line is their verbatim text.
        "classes": [{**c, "text": paste} for c in spec["classes"]],
        "page_sha256": hashlib.sha256(approval_binding.canonical(page)).hexdigest(),
        "authorization_context": pending.get('capture') if pending is not None else None,
        "autonomy_policy": page.get('autonomy'),
        # The mode in force when the run was approved: a later weaker mode waits for the next run.
        "approval_mode": approval_binding.mode_snapshot(),
    }
    record = {
        "schema": SCHEMA,
        "plan": ctx.rel,
        "plan_sha256": ctx.plan_hash(),
        "repo_root": str(ctx.root),
        "remote_url": ctx.remote_url,
        "repo": approvals["repo"],
        "session_id": session,
        "worktree": str(ctx.root),
        "start_head": page["head"],
        # The round nonce the approval was bound to becomes the run's nonce.
        "nonce": pending["nonce"] if pending is not None else secrets.token_hex(16),
        "created": _now(),
        "approvals": approvals,
        "deferrable_gap_types": sorted(defer),
        "cleanup": approvals["cleanup"],
        "blockers": [],
        "pause": None,
    }
    if pending is not None:
        approval_binding.retain_transcript_decision(record, pending)
    else:
        approval_binding.record_mode_authorization(record, 'create', decision, mode, at=record['created'])
    record["approvals_hmac"] = _sign(record, _secret(create=True) or b"", minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    new_path, legacy_path = ctx.record_paths()
    _write_record(new_path, record)
    if legacy_path.is_file():
        # A new record replaces a pre-v4.13.6 one, which would otherwise still be read.
        _retire(legacy_path)
    print(f"RECORDED {ctx.rel} nonce={record['nonce']}" + (f" ({decision.mode} mode)" if pending is None else ""))
    return 0


def _private_reparse(path: Path) -> bool:
    """Inspect the local entry without following symlinks, junctions or cloud reparse points."""
    try:
        details = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(details.st_mode) or bool(getattr(details, 'st_file_attributes', 0) & 0x400)


def _retire(path: Path, *, destination: Path | None = None) -> Path:
    """Move a record aside to `runs/retired/`, never deleting it."""
    directory = _runs_dir().resolve() / 'retired'
    retired = destination or (directory / f"{path.stem}.{int(time.time())}.{secrets.token_hex(8)}.json")
    if (_private_reparse(directory)
            or directory.resolve() != directory or retired.parent.resolve() != directory
            or retired.is_symlink() or retired.exists()):
        raise MinorConflict('retirement-destination-conflict')
    retired.parent.mkdir(parents=True, exist_ok=True)
    _restrict(retired.parent, directory=True)
    os.replace(path, retired)
    return retired


def lock_live(record_path: Path) -> bool:
    """True when a runner holds the lock beside this record (run_plan.py's naming)."""
    lock = record_path.with_name(record_path.stem + ".runner.lock")
    try:
        age = time.time() - lock.stat().st_mtime
    except OSError:
        return False
    try:
        import run_plan  # a sibling, imported only when a lock exists

        stale = float(run_plan.LOCK_STALE_SECONDS)
    except ImportError:
        stale = 6 * 3600.0
    return age <= stale


def record_live(ctx: RepoContext, path: Path) -> tuple[bool, dict | None]:
    """(live, record): not yet stamped complete, or unreadable (counted as someone's)."""
    record = read_record(ctx, path)
    if record is None:
        return True, record
    return not record.get("completed"), record


def mark_completed(ctx: Context, record: dict, head: str) -> None:
    """Stamp a one-plan record complete once its check reports PLAN COMPLETE, and re-sign it.

    The stamp ends the record's liveness, so another run may take the plan and
    cleanup no longer protects its branches; the record still verifies, so the same
    check keeps reporting PLAN COMPLETE.
    """
    key = _secret(create=False)
    if key is None or record.get("completed"):
        return
    record["completed"] = {"at": _now(), "head": head}
    record["approvals_hmac"] = _sign(record, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    _write_record(ctx.record_path(), record)


def _retire_page(ctx: Context) -> dict | None:
    """The page a retire paste approves: the nonces of the live records it moves aside."""
    live = []
    for path in plan_record_files(ctx.root, ctx.key_repo, ctx.remote_url, ctx.rel):
        is_live, record = record_live(ctx, path)
        if is_live:
            live.append(str((record or {}).get("nonce") or path.stem))
    if not live:
        return None
    return approval_binding.action_page(
        "retire", rel=ctx.rel, version=ctx.version, record_nonce=",".join(sorted(live))
    )


def _mode_retire_stop(ctx: Context, foreign: list[Path], session: str | None) -> int | None:
    """In `full-auto` a live run of another session is never retired by an agent, and nothing asks.

    The caller's own session, a completed record and a runner-launched session keep their flows. Any
    failure of the check is read as no stop, so the captured-answer flow (an ask) runs instead.
    """
    if os.environ.get(approval_binding.RUNNER_ENV) == "1":
        return None
    try:
        for path in foreign:
            record = read_record(ctx, path)
            if not isinstance(record, dict):
                continue
            decision = approval_binding.mode_decision("retire", record, {})
            if decision.result == "stop":
                for line in approval_binding.stop_lines(
                    "action", "retire",
                    "Retiring another session's live run removes its authority, pause and blockers, and this mode never asks.",
                    "retire it from the record's own session, or set nexus-hub settings set approvals manual for a new run, then record render --action retire",
                ):
                    print(line)
                return EXIT_BLOCKED
    except Exception:  # noqa: BLE001 - fail closed: the captured-answer flow asks
        return None
    return None


def cmd_record_retire(args: argparse.Namespace) -> int:
    """Move this plan's per-plan records aside, so a minor run can hold the only authority.

    A completed record or one bound to the caller's own `--session` moves at once. Another session's live record moves only after the user pastes
    the line `record render <plan> --action retire` printed, because retiring it
    removes that run's authority, pause, and blockers.
    """
    ctx = Context(args.plan, Budget(BUDGET_SECONDS))
    found = plan_record_files(ctx.root, ctx.key_repo, ctx.remote_url, ctx.rel)
    if not found:
        print("no run record for this plan", file=sys.stderr)
        return 1
    if any(lock_live(p) for p in found):
        return _blocked("owned-by-another-run (a runner holds this record)")
    session = getattr(args, "session", None)
    foreign = []
    for path in found:
        is_live, record = record_live(ctx, path)
        own = bool(session) and session != "auto" and (record or {}).get("session_id") == session
        if is_live and not own:
            foreign.append(path)
    if foreign:
        stop = _mode_retire_stop(ctx, foreign, session)
        if stop is not None:
            return stop
        page = _retire_page(ctx)
        if not session or page is None:
            return _refused("not-rendered")
        consumed = _consume(ctx, "retire", page, session, getattr(args, "text", None))
        if isinstance(consumed, int):
            return consumed
        pending, _session = consumed
        if (pending.get('capture') or {}).get('origin') == 'codex-host-transcript':
            for path in found:
                record = read_record(ctx, path)
                # Retirement can preserve an unreadable/tampered old record, but
                # must never turn its contents into freshly signed authority.
                if record is None or record.get('schema') != SCHEMA or not isinstance(record.get('nonce'), str):
                    continue
                if record['nonce'] not in str(pending['page'].get('record_nonce', '')).split(','):
                    continue
                key = _secret(create=False) or b''
                try:
                    signature = _sign(record, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
                except (Malformed, ValueError, TypeError, KeyError):
                    continue
                if not hmac.compare_digest(str(record.get('approvals_hmac', '')), signature):
                    continue
                approval_binding.retain_transcript_decision(record, pending)
                record['approvals_hmac'] = _sign(record, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
                _write_record(path, record)
    for path in found:
        _retire(path)
    print(f"RETIRED {ctx.rel}")
    return 0


def _load_for_update(
    args: argparse.Namespace, *, allow_other_session: bool = False
) -> tuple[Context, dict] | int:
    ctx = Context(args.plan, Budget(BUDGET_SECONDS))
    session = None if allow_other_session or getattr(args, "session", None) == "auto" else args.session
    state = load_record(ctx, session)
    if state.record is None:
        if state.forced:
            return (
                _blocked(state.forced[0].removeprefix("BLOCKED: "))
                if state.forced[1] == EXIT_BLOCKED
                else EXIT_MALFORMED
            )
        print("no run record for this plan and session", file=sys.stderr)
        return EXIT_MALFORMED
    return ctx, state.record


def _consume_action(
    args: argparse.Namespace, action: str
) -> tuple[Context, dict, dict, str] | int:
    loaded = _load_for_update(args, allow_other_session=action == "resume")
    if isinstance(loaded, int):
        return loaded
    ctx, record = loaded
    page = _action_page(ctx, record, action, getattr(args, "blocker", None))
    # Only a genuine resume capture may carry the record into another session.
    # Pause and blocker answers still require the existing owner's session.
    required = None if action == "resume" else str(record.get("session_id") or "")
    consumed = _consume(
        ctx, action, page, args.session, args.text, required,
        approval_binding.resume_condition(record) if action == 'resume' else None,
    )
    if isinstance(consumed, int):
        return consumed
    return ctx, record, consumed[0], consumed[1]


def cmd_record_answer(args: argparse.Namespace) -> int:
    if getattr(args, "conditional_outcome", None) and (not _scoped(args) or not args.member):
        raise Malformed("--conditional-outcome requires a minor-member answer")
    if _scoped(args):
        return _minor_module().cmd_record_answer(sys.modules[__name__], args)
    if getattr(args, "member", None) is not None:
        raise Malformed("--member requires --minor")
    consumed = _consume_action(args, "answer")
    if isinstance(consumed, int):
        return consumed
    ctx, record, pending, _session = consumed
    approval_binding.retain_transcript_decision(record, pending)
    record["blockers"][args.blocker].update(open=False, answered=_now())
    record["approvals"]["classes"].append(
        {"class": "answer", "blocker": args.blocker, "text": approval_binding.pasted(pending)}
    )
    _retain_plan_owner_result(record, pending, record['blockers'][args.blocker])
    record["approvals_hmac"] = _sign(record, _secret(create=False) or b"", minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    _write_record(ctx.record_path(), record)
    print(f"ANSWERED blocker {args.blocker}")
    return 0


def mode_stop(action: str, session: str, plan: str) -> int:
    """The three lines of a stop (plan call A8): what stopped, why the rule exists, the command that continues."""
    for line in approval_binding.stop_lines(
        'action', action, 'A pause you recorded is only undone by you, and this mode never asks.',
        f'python ~/.nexus-hub/scripts/check_plan_completion.py record render {plan} --action {action} --session {session}'
        '  (or run: nexus-hub settings set approvals manual)',
    ):
        print(line)
    return EXIT_BLOCKED


def _mode_route(args: argparse.Namespace, action: str) -> int | None:
    """Follow the approval mode for a plan pause or resume; None continues with the captured-answer flow."""
    try:
        ctx = Context(args.plan, Budget(BUDGET_SECONDS))
        state = load_record(ctx, None if action == 'resume' else args.session)
        record = state.record
        if record is None:
            return None
        pending = approval_binding.pending_path(_runs_dir(), _round_key(ctx)).exists()
        kind, decision, mode = approval_binding.route_by_mode(
            action, record, session=args.session, runs=_runs_dir(), text=getattr(args, 'text', None), pending_exists=pending)
    except Exception:  # noqa: BLE001 - fail closed
        return None
    if kind == 'stop':
        return mode_stop(action, args.session, ctx.rel)
    if kind != 'proceed':
        return None
    at = _now()
    previous = str(record.get('session_id') or '')
    if action == 'pause':
        approval_binding.record_mode_authorization(record, 'pause', decision, mode, at=at)
        record['pause'] = {'at': at, 'origin': 'mode-authorized'}
    else:
        approval_binding.record_mode_authorization(record, 'resume', decision, mode, at=at, from_session=previous, to_session=args.session)
        record['pause'] = None
        record['session_id'] = args.session
    record['approvals_hmac'] = _sign(record, _secret(create=False) or b'', minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    _write_record(ctx.record_path(), record)
    print('PAUSED' if action == 'pause' else f'RESUMED {ctx.rel} session bound', f'({decision.mode} mode)')
    return 0


def cmd_record_pause(args: argparse.Namespace) -> int:
    if _scoped(args):
        return _minor_module().cmd_record_action(sys.modules[__name__], args, "pause")
    routed = _mode_route(args, 'pause')
    if routed is not None:
        return routed
    consumed = _consume_action(args, "pause")
    if isinstance(consumed, int):
        return consumed
    ctx, record, pending, _session = consumed
    record["pause"] = {"at": _now(), "text_sha256": pending["paste_digests"][0]}
    _retain_plan_owner_result(record, pending, record['pause'])
    record['approvals_hmac'] = _sign(record, _secret(False) or b'', minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    if approval_binding.retain_transcript_decision(record, pending):
        record['approvals_hmac'] = _sign(record, _secret(create=False) or b'', minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    _write_record(ctx.record_path(), record)
    print("PAUSED")
    return 0


def cmd_record_resume(args: argparse.Namespace) -> int:
    if _scoped(args):
        return _minor_module().cmd_record_action(sys.modules[__name__], args, "resume")
    routed = _mode_route(args, 'resume')
    if routed is not None:
        return routed
    consumed = _consume_action(args, "resume")
    if isinstance(consumed, int):
        return consumed
    ctx, record, pending, session = consumed
    approval_binding.append_continuation(record, pending, session, retain_hook=True)
    record["pause"] = None
    record["session_id"] = session
    record["approvals_hmac"] = _sign(record, _secret(create=False) or b"", minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    _write_record(ctx.record_path(), record)
    _context, persisted = resolve_plan_controller(ctx.record_path(), session)
    matches = [(index, entry) for index, entry in enumerate(persisted.get('continuations', []), 1)
        if entry.get('round_nonce') == pending['nonce'] and entry.get('page') == pending['page']
        and entry.get('to_session') == session and entry.get('capture') == pending.get('capture')
        and entry.get('rendered_at') == pending.get('rendered_at')]
    if len(matches) != 1:
        raise Malformed('native resume effect was not persisted')
    sequence, effect = matches[0]
    for retained in approval_binding.used_recovery_rounds(_runs_dir(), _round_key(ctx), _secret(False) or b''):
        if (all(retained.get(field) == pending.get(field) for field in ('nonce', 'session', 'action', 'page', 'rendered_at'))
                and retained.get('capture') == effect['capture']):
            approval_binding.retire_used_recovery(_runs_dir(), _round_key(ctx), _secret(False) or b'', retained,
                resume_sequence=sequence)
            break
    print("RESUMED")
    return 0


def uncovered_gap_request(record: dict, request: dict) -> bool:
    """An explicit nonempty gap-id request exceeds the frozen migration class.

    This only permits recording a blocker. It grants no migration authority.
    """
    ids = request.get('ids')
    minor = _minor_module()
    if not isinstance(ids, list) or not ids or not all(
        isinstance(pid, str) and minor.GAP_ID_RE.fullmatch(pid) for pid in ids
    ):
        return False
    bound, _named = minor.migration_class(record)
    return not {minor.normalize_gap_id(pid) for pid in ids} <= bound


def cmd_record_block(args: argparse.Namespace) -> int:
    if getattr(args, "items", None) and not _scoped(args):
        raise Malformed("--item requires minor-scoped approval coverage")
    if _scoped(args):
        return _minor_module().cmd_record_block(sys.modules[__name__], args)
    if args.member:
        raise Malformed("--member applies only with --minor")
    if args.category not in BLOCKER_CATEGORIES:
        raise Malformed(f"unknown blocker category: {args.category}")
    loaded = _load_for_update(args)
    if isinstance(loaded, int):
        return loaded
    ctx, record = loaded
    approved = {c.get("class") for c in record["approvals"].get("classes", [])}
    remote_mismatch = (
        args.category == "approval-not-covered"
        and args.approval_class == "push-merge"
        and _approved_remote_status(ctx, record) != "met"
    )
    request = _json_request(getattr(args, 'request', '{}'))
    uncovered = args.approval_class == 'gap-migration' and uncovered_gap_request(record, request)
    if args.approval_class and args.approval_class in approved and not remote_mismatch and not uncovered:
        print(
            f"rejected: the approvals already answer {args.approval_class}",
            file=sys.stderr,
        )
        return EXIT_MALFORMED
    entry = {'category': args.category, 'evidence': args.evidence[:2000], 'open': True, 'at': _now(),
             'approval_class': args.approval_class, 'request': request,
             'purpose': getattr(args, 'purpose', None), 'why': getattr(args, 'why', None)}
    approval_binding.add_blocker(record, entry)
    _write_record(ctx.record_path(), record)
    print(f"BLOCKED: {args.category}")
    return EXIT_BLOCKED


# --------------------------------------------------------------------------- cli



def _continuation_record(args: argparse.Namespace) -> tuple[RepoContext, dict, dict, Path] | int:
    """Load the verified owner and scoped view, including open blockers but never tampering."""
    if _scoped(args):
        module = _minor_module()
        ctx = module.repo_context(sys.modules[__name__], args)
        state = module.load_minor(sys.modules[__name__], ctx, args.minor, args.session, accept_completed=True, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
        record = state.record
        if record is None:
            return state.forced[1] if state.forced else EXIT_MALFORMED
        view = project(record, args.member) if getattr(args, 'member', None) else record
        if view is None:
            raise Malformed('member is not in this approved minor')
        if state.forced:
            first = next((item for item in record.get('blockers', []) if isinstance(item, dict) and item.get('open')), None)
            suffix = f" ({first['version']})" if first and first.get('version') else ''
            allowed = f"BLOCKED: {first.get('category')}{suffix}" if first else None
            if state.forced[0] != allowed:
                print(state.forced[0])
                return state.forced[1]
        path = module.record_file(sys.modules[__name__], ctx, args.minor)
    else:
        loaded = _load_for_update(args)
        if isinstance(loaded, int):
            return loaded
        ctx, record = loaded
        view, path = record, ctx.record_path()
    if record.get('pause'):
        print('PAUSED')
        return EXIT_PAUSED
    if record.get('completed'):
        return _blocked('approval-not-covered')
    return ctx, record, view, path


def _validate_scoped_paths(root: Path, paths: object) -> None:
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        raise ValueError('request paths must be a list of literal repository paths')
    for path in paths:
        # Reuse the policy literal-path validator and then inspect actual filesystem routing.
        approval_binding.validate_policy({'planned_actions': [{'class': 'ask-first:path-scope', 'paths': [path]}]})
        if not (root / path).resolve().is_relative_to(root.resolve()):
            raise ValueError('a scoped path escapes the approved repository through a link')


def _validate_policy_paths(root: Path, value: object) -> None:
    policy = approval_binding.validate_policy(value)
    _validate_scoped_paths(root, policy['correction_paths'])
    for item in policy['planned_actions']:
        _validate_scoped_paths(root, item['paths'])


def _host_cwds(ctx: RepoContext) -> set[str]:
    paths = {str(ctx.root.resolve())}
    paths.update(str(Path(line[9:]).resolve()) for line in ctx._git_out('worktree', 'list', '--porcelain').splitlines() if line.startswith('worktree '))
    return paths


def _json_request(value: str) -> dict:
    try:
        result = json.loads(value)
    except ValueError as exc:
        raise Malformed('request must be a JSON object') from exc
    if not isinstance(result, dict):
        raise Malformed('request must be a JSON object')
    return result


@minor_operation
def cmd_record_adopt_policy(args: argparse.Namespace) -> int:
    loaded = _continuation_record(args)
    if isinstance(loaded, int):
        return loaded
    ctx, record, _view, path = loaded
    if args.session != record.get('session_id'):
        return _refused('session-mismatch')
    try:
        policy = json.loads(Path(args.policy).read_text(encoding='utf-8'))
        _validate_policy_paths(ctx.root, policy)
        if args.render:
            print('Reviewed autonomy policy:')
            print(json.dumps(approval_binding.validate_policy(policy), sort_keys=True, indent=2, ensure_ascii=True))
            print('Exact declaration:')
            print(approval_binding.policy_adoption_declaration(record, policy))
            return 0
        if not args.instruction_file:
            raise ValueError('--instruction-file is required unless --render is used')
        instruction = Path(args.instruction_file).read_text(encoding='utf-8')
        cwds = _host_cwds(ctx)
        approval_binding.adopt_policy(_runs_dir(), record, instruction, policy,
            Path(args.host_transcript) if args.host_transcript else None, cwds,
            historical_cwds=historical_host_cwds(record), deadline=ctx.budget.deadline)
    except (OSError, ValueError, approval_binding.Refusal) as exc:
        print(f'policy not adopted: {exc}', file=sys.stderr)
        return EXIT_BLOCKED
    record['approvals_hmac'] = _sign(record, _secret(create=False) or b'', minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    _write_record(path, record)
    print('ADOPTED approved-plan policy from genuine captured user instruction')
    return 0


def authorization_probe(args: argparse.Namespace) -> tuple[dict, Path, dict] | int:
    """Verify existing exact authority without appending or writing signed history."""
    loaded = _continuation_record(args)
    if isinstance(loaded, int):
        return loaded
    ctx, record, view, path = loaded
    if args.session != record.get('session_id'):
        return _refused('session-mismatch')
    if args.approval_class != _minor_module().AUTHORITY_BRIDGE_ACTION and _approved_remote_status(ctx, view) != 'met':
        return _blocked('approval-not-covered')
    try:
        current = approval_binding.current_host_context(_runs_dir(), record, _host_cwds(ctx),
            historical_cwds=historical_host_cwds(record), deadline=ctx.budget.deadline)
        request = _json_request(args.request)
        if args.approval_class == _minor_module().AUTHORITY_BRIDGE_ACTION:
            request = _minor_module()._execution_json(args.request)
            event = _minor_module().authority_bridge_authorization(sys.modules[__name__], ctx, record, request, current, getattr(args, "member", None))
            return record, path, event
        _validate_scoped_paths(ctx.root, request.get('paths', []))
        if (getattr(args, "minor", None) == "v4.15" and args.approval_class == "ci-security-change"
                and _minor_module().member_declares_execution(sys.modules[__name__], record, getattr(args, "member", None))):
            view = _minor_module().execution_authorization_view(sys.modules[__name__], ctx, record, view, args.member, request)
        event = approval_binding.authorization(view, args.approval_class, request, current)
    except ValueError as exc:
        print(f'authorization not covered: {exc}', file=sys.stderr)
        return EXIT_BLOCKED
    event['member'] = getattr(args, 'member', None)
    return record, path, event


@minor_operation
def cmd_verify_t027_live(args: argparse.Namespace) -> int:
    """Disclose only the revision from a current, exact, live comparison grant."""
    args.member = _minor_module().BRIDGE_BUDGET_VERSION
    args.approval_class = _minor_module().AUTHORITY_BRIDGE_ACTION
    args.request = json.dumps({"receipt_id": args.receipt, "operation": "run-t027-comparison"})
    result = authorization_probe(args)
    if isinstance(result, int):
        return result
    record, _, event = result
    owner = _minor_module()
    if (event.get("kind") != owner.T027_LIVE_KIND or event.get("execution_authorized") is not True
            or event.get("receipt_id") != args.receipt or event.get("capture_verified") is not True):
        return _blocked("t027-live-grant-required")
    entry = next(item for item in owner.authority_bridge_history(sys.modules[__name__], record.context, record)
                 if owner._amendment_digest(item) == args.receipt)
    print(json.dumps({"receipt": args.receipt, "reviewed_head": entry["page"]["payload"]["reviewed_head"],
                      "ledger_commitment": entry["page"]["payload"]["ledger_commitment"]}))
    return 0


@minor_operation
def cmd_record_authorize(args: argparse.Namespace) -> int:
    probed = authorization_probe(args)
    if isinstance(probed, int):
        return probed
    record, path, event = probed
    if event.get("execution_authorized") is False:
        print("INACTIVE: captured T027 budget grants no execution under no-Claude and unavailable billing enforcement")
        return EXIT_BLOCKED
    events = record['approvals'].setdefault('continuations', [])
    if event not in events:
        events.append(event)
        record['approvals_hmac'] = _sign(record, _secret(create=False) or b'', minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
        _write_record(path, record)
    print('AUTHORIZED ' + json.dumps(event, sort_keys=True))
    return 0


def _native_user_edit_probe(ctx: RepoContext, view: dict, entry: dict, current: dict) -> dict:
    """Only the unchanged installed official guard can establish that an edit condition is clean."""
    import argparse
    import contextlib
    import io
    import runpy
    policy = approval_binding.validate_policy(view.get('approvals', {}).get('autonomy_policy') or {})
    allowed = sorted({path for item in policy['planned_actions']
                      if item['class'] == 'ask-first:user-edit-baseline' for path in item['paths']})
    paths = (entry.get('request') or {}).get('paths') or allowed
    _validate_scoped_paths(ctx.root, paths)
    approval_binding.authorization(view, 'ask-first:user-edit-baseline', {'paths': paths}, current)
    guard = Path.home() / '.agents' / 'skills' / 'user-edit-preservation' / 'scripts' / 'edit_guard.py'
    if not guard.is_file() or any(guard.resolve().is_relative_to(Path(root)) for root in _host_cwds(ctx)):
        raise ValueError('official guard is unavailable outside the repository')
    functions = runpy.run_path(str(guard))
    store = functions['store_dir']()
    checks = []
    for path in paths:
        args = argparse.Namespace(path=str(ctx.root / path), session=str(view.get('session_id')), stamp=False)
        with contextlib.redirect_stdout(io.StringIO()):
            code = functions['cmd_check'](args, store)
        if code != 0:
            raise ValueError('official user-edit check still reports an unresolved condition')
        checks.append({'path': path, 'exit_code': code})
    return {'origin': 'native-user-edit-check', 'fingerprint': approval_binding.blocker_fingerprint(entry),
            'guard_sha256': hashlib.sha256(guard.read_bytes()).hexdigest(), 'checks': checks,
            'native_predicates_changed': False}


@minor_operation
def cmd_record_resolve(args: argparse.Namespace) -> int:
    loaded = _continuation_record(args)
    if isinstance(loaded, int):
        return loaded
    ctx, record, view, path = loaded
    if args.session != record.get('session_id'):
        return _refused('session-mismatch')
    if _approved_remote_status(ctx, view) != 'met':
        return _blocked('approval-not-covered')
    try:
        entry = record.get('blockers', [])[args.blocker]
        if getattr(args, 'member', None) is not None and entry.get('version') != args.member:
            raise ValueError('member differs from the blocker')
        probe_bindings = [binding for binding in record.get('approvals', {}).get('condition_probe_bindings', [])
                          if binding.get('blocker') == args.blocker]
        if probe_bindings:
            if not _scoped(args) or len(probe_bindings) != 1:
                raise ValueError('condition probe binding is ambiguous')
            _minor_module().repair_scope_record(sys.modules[__name__], ctx, args.minor, args.session,
                                                probe_bindings[0]['scope_id'])
        current = approval_binding.current_host_context(_runs_dir(), record, _host_cwds(ctx),
            historical_cwds=historical_host_cwds(record), deadline=ctx.budget.deadline)
        _validate_scoped_paths(ctx.root, (entry.get('request') or {}).get('paths', []))
        if entry.get('category') == 'user-edit-guard':
            if not entry.get('open') or approval_binding.blocker_fingerprint(entry) != args.fingerprint:
                raise ValueError('blocker is closed or its condition changed')
            result = _native_user_edit_probe(ctx, view, entry, current)
        elif entry.get('category') == 'no-progress' and not args.evidence_file:
            _validate_policy_paths(ctx.root, view.get('approvals', {}).get('autonomy_policy'))
            result = approval_binding.user_continuation(_runs_dir(), view, args.blocker, args.fingerprint,
                _host_cwds(ctx), historical_cwds=historical_host_cwds(record), deadline=ctx.budget.deadline)
        else:
            result = approval_binding.resolution(view, args.blocker, args.fingerprint,
                        Path(args.evidence_file) if args.evidence_file else None, current)
        if probe_bindings:
            completed = _parse_time(result.get('probe', {}).get('completed_at'))
            bound_at = _parse_time(probe_bindings[0].get('at'))
            if completed is None or bound_at is None or completed < bound_at:
                raise ValueError('condition proof predates the signed probe binding')
    except (OSError, ValueError, IndexError, TypeError, KeyError, approval_binding.Refusal) as exc:
        print(f'condition not resolved: {exc}', file=sys.stderr)
        return EXIT_BLOCKED
    entry.update(open=False, answered=_now(), resolution=result)
    # Blockers are mutable, but automatic provenance is also retained inside the signed approvals.
    record['approvals'].setdefault('resolutions', []).append({'blocker': args.blocker, **result})
    record['approvals_hmac'] = _sign(record, _secret(create=False) or b'', minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL)
    _write_record(path, record)
    print(f'RESOLVED blocker {args.blocker} ({result["origin"]})')
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check_plan_completion", description=__doc__.splitlines()[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="print the completion verdict")
    check.add_argument("plan")
    check.add_argument("--json", action="store_true")
    check.add_argument("--session")
    check.set_defaults(func=cmd_check)
    score = sub.add_parser("score", help="print the monotonic progress score")
    score.add_argument("plan")
    score.add_argument("--session")
    score.set_defaults(func=cmd_score)
    check_minor = sub.add_parser("check-minor", help="print the minor verdict (schema-2 record)")
    check_minor.add_argument("minor", help="a minor scope token such as v0.5")
    check_minor.add_argument("--repo", default=".", help="a path inside the repository")
    check_minor.add_argument("--json", action="store_true")
    check_minor.add_argument("--session")
    check_minor.add_argument("--detail", action="store_true", help="bounded local read-only diagnostics; never writes completion")
    check_minor.set_defaults(func=cmd_check_minor)
    member_check = sub.add_parser("check-member", help="read-only member check using parent minor approval")
    member_check.add_argument("--minor", required=True)
    member_check.add_argument("--member", required=True)
    member_check.add_argument("--session", required=True)
    member_check.add_argument("--repo", default=".", help="the parent minor controller repository")
    member_check.add_argument("--json", action="store_true")
    member_check.set_defaults(func=cmd_check_member)
    qualify = sub.add_parser("qualify-task", help="execute fixed native proof for an exact unchanged declared task")
    qualify.add_argument("--minor", required=True)
    qualify.add_argument("--member", required=True)
    qualify.add_argument("--task", required=True)
    qualify.add_argument("--session", required=True)
    qualify.add_argument("--repo", default=".")
    qualify.set_defaults(func=cmd_qualify_task)
    probe = sub.add_parser('probe-condition', help='read-only proof for a signed corrective condition')
    probe.add_argument('--minor', required=True)
    probe.add_argument('--member', required=True)
    probe.add_argument('--repo', default='.')
    probe.add_argument('--session', required=True)
    probe.add_argument('--blocker', type=int, required=True)
    probe.set_defaults(func=lambda args: _minor_module().cmd_probe_condition(sys.modules[__name__], args))
    score_minor = sub.add_parser("score-minor", help="print the minor's monotonic progress score")
    score_minor.add_argument("minor", help="a minor scope token such as v0.5")
    score_minor.add_argument("--repo", default=".", help="a path inside the repository")
    score_minor.add_argument("--session")
    score_minor.set_defaults(func=cmd_score_minor)
    members = sub.add_parser(
        "members", help="list a minor's member plans in version order (excluded ones on stderr)"
    )
    members.add_argument("minor", help="a minor scope token such as v0.5")
    members.add_argument("--integration-branch", default="develop")
    members.add_argument("--repo", default=".", help="a path inside the repository")
    members.set_defaults(func=cmd_members)
    baseline = sub.add_parser(
        "baseline-classes", help="list the approval classes a full-auto create may start with"
    )
    baseline.set_defaults(func=cmd_baseline_classes)
    record = sub.add_parser("record", help="write the run record").add_subparsers(
        dest="action", required=True
    )
    render = record.add_parser(
        "render", help="open an approval round and print the exact line the user pastes"
    )
    render.add_argument("plan", nargs="?")
    _add_minor_scope(render)
    render.add_argument(
        "--session",
        required=True,
        help="session id, or 'auto' to bind whichever session captures the paste. In full-auto the no-question create needs the host session id (on Claude Code $CLAUDE_CODE_SESSION_ID); 'auto' binds only a captured paste",
    )
    render.add_argument(
        "--action", choices=approval_page.ACTIONS, default="create"
    )
    render.add_argument("--approvals", help="JSON file of approval classes (create)")
    render.add_argument(
        "--summary",
        help="JSON file of the page's plain outcome bullets and parallel-plan check (create)",
    )
    render.add_argument("--blocker", type=int, help="open blocker index (answer, resolve-legacy-blocker)")
    render.add_argument("--evidence", action="append", help="with resolve-legacy-blocker: one repository evidence file (repeatable)")
    render.add_argument("--class", dest="added_class", action="append", help="with add-class: the class to add (one for a minor; repeat for a one-plan run: carry-gaps, archive-minor, minor-close-pr)")
    render.add_argument("--source", help="with rebind: the run record file name to move (see the candidate list a refusal prints)")
    render.add_argument("--branch", help="with rebind: re-target the run to this checked-out branch")
    render.add_argument("--replay-of", dest="replay_of", help="with rebind: also prove the new commits replay this old branch tip exactly")
    render.add_argument("--map-start", dest="map_start", action="store_true", help="with rebind: map the start commit even when the branch is unchanged")
    render.add_argument("--member", help="with --minor: the member version for the selected member action")
    render.add_argument("--merge", help="with --minor supplement-scope: the exact reviewed merge")
    render.add_argument("--outputs", help="with --minor permit-outputs: exact write_paths JSON file")
    render.add_argument("--amendment", help="with --minor amend-minor: exact new member grants JSON file")
    render.add_argument("--execution", help="with --minor permit-member-execution-paths: exact write_paths JSON file")
    render.add_argument("--paths", help="with --minor permit-member-paths: exact write_paths JSON file")
    render.add_argument("--path", help="with --minor correct-read: the one literal recorded read file to release")
    render.add_argument("--conditional-outcome", help="JSON disposition qualifying this member's existing technical blocker")
    render.add_argument("--scope", dest="checkpoint_scope", help="with reconcile-member-checkpoint: exact prospective T020 write_paths JSON")
    render.add_argument("--head", help="with reconcile-member-checkpoint: exact current worker HEAD")
    render.add_argument("--gap", help="with defer-t027-unmeasured: the exact new DF gap id")
    render.add_argument("--name-gap", dest="named_gaps", action="append", help="with name-gaps: a security or high-severity gap id such as v2.17#DF-151 (repeatable)")
    render.add_argument("--authority", help="with supplement-v415-authority: one fixed-kind exact payload JSON file")
    render.add_argument("--json", action="store_true", help="print the canonical page data")
    render.add_argument('--question', action='store_true', help='print the short-reply question (the default; accepted for compatibility)')
    render.add_argument('--code-line', dest='code_line', action='store_true', help='print the legacy whole-message paste line(s) instead of the question')
    render.add_argument('--host-transcript', help='explicitly bind this new round to the canonical current-session Codex transcript')
    render.add_argument(
        "--page", action="store_true", help="print the plain-language approval page"
    )
    render.add_argument(
        "--platform",
        help="completion-levers row (e.g. claude, codex); picks the paste shape. "
        "Absent or unknown means unverified: the plain approval line approves",
    )
    render.set_defaults(func=cmd_record_render)
    create = record.add_parser("create")
    create.add_argument("plan", nargs="?")
    _add_minor_scope(create)
    create.add_argument(
        "--session",
        required=True,
        help="session id, or 'auto' to bind the session that captured the paste line. In full-auto the no-question create needs the host session id (on Claude Code $CLAUDE_CODE_SESSION_ID); 'auto' binds only a captured paste",
    )
    create.add_argument(
        "--approvals",
        required=True,
        help="the same JSON file of approval classes the page was rendered from",
    )
    create.set_defaults(func=cmd_record_create)
    answer = record.add_parser("answer")
    answer.add_argument("plan", nargs="?")
    _add_minor_scope(answer)
    answer.add_argument("--session", required=True)
    answer.add_argument("--blocker", type=int, required=True)
    answer.add_argument("--member", help="with --minor: require this blocker's member version")
    answer.add_argument("--conditional-outcome", help="the same JSON disposition displayed at render")
    answer.add_argument("--pasted-line", "--text", dest="text", help="exact captured approval line, never a reason or note; mismatch leaves the round open")
    answer.set_defaults(func=cmd_record_answer)
    for name, func in (("pause", cmd_record_pause), ("resume", cmd_record_resume)):
        action = record.add_parser(name)
        action.add_argument("plan", nargs="?")
        _add_minor_scope(action)
        action.add_argument("--session", required=True)
        action.add_argument("--text", help="when given, must equal the pasted line")
        action.set_defaults(func=func)
    amend_plan = record.add_parser("amend-plan", help="re-bind a one-plan run record to the edited plan from a genuine decision")
    amend_plan.add_argument("plan")
    amend_plan.add_argument("--session", required=True)
    amend_plan.add_argument("--text", help="when given, must equal the captured decision")
    amend_plan.set_defaults(func=lambda args: _minor_module().cmd_record_amend_plan(sys.modules[__name__], args))
    rebind = record.add_parser("rebind", help="move a one-plan run record to this session (and optionally a new branch and start commit) from a genuine decision")
    rebind.add_argument("plan")
    rebind.add_argument("--session", required=True, help="session id, or 'auto' to bind whichever session captures the paste")
    rebind.add_argument("--source", help="the run record file name to move (live or retired)")
    rebind.add_argument("--branch", help="re-target the run to this checked-out branch")
    rebind.add_argument("--replay-of", dest="replay_of", help="also prove the new commits replay this old branch tip exactly")
    rebind.add_argument("--map-start", dest="map_start", action="store_true", help="map the start commit even when the branch is unchanged")
    rebind.add_argument("--text", help="when given, must equal the captured decision")
    rebind.add_argument("--dry-run", dest="dry_run", action="store_true", help="print what would change; consume nothing and write nothing")
    rebind.set_defaults(func=lambda args: _minor_module().cmd_record_rebind(sys.modules[__name__], args))
    plan_diff = record.add_parser("plan-diff", help="read-only: show what amend-plan would ask to approve for one plan")
    plan_diff.add_argument("plan")
    plan_diff.add_argument("--session", required=True)
    plan_diff.add_argument("--repo", help="a repository the plan path is relative to")
    plan_diff.set_defaults(func=lambda args: _minor_module().cmd_record_plan_diff(sys.modules[__name__], args))
    legacy = record.add_parser("resolve-legacy-blocker", help="close one saved technical blocker that has no recorded probe, on confirmed evidence")
    legacy.add_argument("plan")
    legacy.add_argument("--session", required=True)
    legacy.add_argument("--blocker", type=int, required=True)
    legacy.add_argument("--evidence", action="append", required=True, help="a repository evidence file (repeatable)")
    legacy.add_argument("--text", help="when given, must equal the captured decision")
    legacy.set_defaults(func=lambda args: _minor_module().cmd_record_resolve_legacy_blocker(sys.modules[__name__], args))
    add_class = record.add_parser(
        "add-class", help="add classes to a running record from the user's pasted line: one class with --minor, or carry-gaps, archive-minor, minor-close-pr to one plan"
    )
    add_class.add_argument("plan", nargs="?")
    add_class.add_argument("--minor")
    add_class.add_argument("--repo", default=".", help="a path inside the repository")
    add_class.add_argument("--session", required=True)
    add_class.add_argument("--class", dest="added_class", action="append", required=True, help="the class to add: archive-member for a minor; carry-gaps, archive-minor, minor-close-pr (repeatable) for a plan")
    add_class.add_argument("--text", help="when given, must equal the pasted line")
    add_class.set_defaults(func=cmd_record_add_class)
    name_gaps = record.add_parser(
        "name-gaps", help="name security or high-severity gaps under a one-plan run's existing carry-gaps approval, from a genuine decision"
    )
    name_gaps.add_argument("plan")
    name_gaps.add_argument("--session", required=True)
    name_gaps.add_argument("--name-gap", dest="named_gaps", action="append", required=True, help="a gap id such as v2.17#DF-151 (repeatable)")
    name_gaps.add_argument("--text", help="when given, must equal the captured decision")
    name_gaps.set_defaults(func=lambda args: _minor_module().cmd_record_name_gaps(sys.modules[__name__], args))
    checkpoint = record.add_parser("reconcile-member-checkpoint", help="accept only the declared member contribution and prospective T020 file")
    checkpoint.add_argument("--minor", required=True)
    checkpoint.add_argument("--repo", default=".")
    checkpoint.add_argument("--session", required=True)
    checkpoint.add_argument("--member", required=True)
    checkpoint.add_argument("--head", required=True)
    checkpoint.add_argument("--scope", dest="checkpoint_scope", required=True)
    checkpoint.add_argument("--text")
    checkpoint.set_defaults(func=lambda args: _minor_module().cmd_reconcile_checkpoint(sys.modules[__name__], args))
    t027 = record.add_parser("defer-t027-unmeasured", help="accept only the declared unmeasured effort-task disposition")
    t027.add_argument("--minor", required=True)
    t027.add_argument("--repo", default=".")
    t027.add_argument("--session", required=True)
    t027.add_argument("--member", required=True)
    t027.add_argument("--gap", required=True)
    t027.add_argument("--text", help="when given, must equal the genuinely captured reply")
    t027.set_defaults(func=lambda args: _minor_module().cmd_defer_t027(sys.modules[__name__], args))
    amend = record.add_parser("amend-minor", help="append exact members through a fresh captured decision")
    amend.add_argument("--minor", required=True)
    amend.add_argument("--repo", default=".")
    amend.add_argument("--session", required=True)
    amend.add_argument("--amendment", required=True)
    amend.add_argument("--text")
    amend.set_defaults(func=lambda args: _minor_module().cmd_record_amend_minor(sys.modules[__name__], args))
    supplement = record.add_parser("supplement-scope", help="append the reviewed exact historical scope from a genuine decision")
    supplement.add_argument("--minor", required=True)
    supplement.add_argument("--repo", default=".")
    supplement.add_argument("--session", required=True)
    supplement.add_argument("--member", required=True)
    supplement.add_argument("--merge", required=True)
    supplement.add_argument("--text", help="when given, must equal the captured decision")
    supplement.set_defaults(func=lambda args: _minor_module().cmd_record_supplement_scope(sys.modules[__name__], args))
    gap = record.add_parser("scope-gap", help="read-only: list exactly what supplement-scope would ask to approve for one merged member")
    gap.add_argument("--minor", required=True)
    gap.add_argument("--repo", default=".")
    gap.add_argument("--member", required=True)
    gap.add_argument("--merge", required=True)
    gap.set_defaults(func=lambda args: _minor_module().cmd_record_scope_gap(sys.modules[__name__], args))
    bridge = record.add_parser("supplement-v415-authority", help="capture one fixed v4.15 scope without changing original classes or global caps")
    bridge.add_argument("--minor", required=True, choices=("v4.15",))
    bridge.add_argument("--repo", default=".")
    bridge.add_argument("--session", required=True)
    bridge.add_argument("--authority", required=True)
    bridge.add_argument("--text")
    bridge.set_defaults(func=lambda args: _minor_module().cmd_supplement_v415_authority(sys.modules[__name__], args))
    live_grant = record.add_parser("verify-t027-live", help="read the revision bound to an authentic live comparison grant")
    live_grant.add_argument("--repo", required=True)
    live_grant.add_argument("--session", required=True)
    live_grant.add_argument("--receipt", required=True)
    live_grant.set_defaults(func=cmd_verify_t027_live, minor="v4.15")
    execute_bridge = record.add_parser("execute-v415-authority", help="perform or read-only reconcile one fixed captured effect through its durable native operation")
    execute_bridge.add_argument("--minor", required=True, choices=("v4.15",))
    execute_bridge.add_argument("--repo", default=".")
    execute_bridge.add_argument("--session", required=True)
    execute_bridge.add_argument("--receipt", required=True)
    execute_bridge.add_argument("--operation", required=True, choices=("prepare-release-notes", "release-notes", "repo-description", "push", "pr-create", "green-merge", "t027-budget"))
    execute_bridge.set_defaults(func=lambda args: _minor_module().cmd_execute_v415_authority(sys.modules[__name__], args))
    permit = record.add_parser("permit-manifest", help="capture the reviewed M5-only dormant manifest publication permission")
    permit.add_argument("--minor", required=True)
    permit.add_argument("--repo", default=".")
    permit.add_argument("--session", required=True)
    permit.add_argument("--member", required=True)
    permit.add_argument("--text", help="when given, must equal the captured decision")
    permit.set_defaults(func=lambda args: _minor_module().cmd_record_permit_manifest(sys.modules[__name__], args))
    execution = record.add_parser("permit-member-execution-paths", help="capture exact added-member hook or CI execution permission")
    execution.add_argument("--minor", required=True)
    execution.add_argument("--repo", default=".")
    execution.add_argument("--session", required=True)
    execution.add_argument("--member", required=True)
    execution.add_argument("--execution", required=True, help="JSON object containing only literal write_paths")
    execution.add_argument("--text")
    execution.set_defaults(func=lambda args: _minor_module().cmd_record_permit_member_execution_paths(sys.modules[__name__], args))
    member_paths = record.add_parser("permit-member-paths", help="append exact literal files to one admitted member's write list through a captured decision")
    member_paths.add_argument("--minor", required=True)
    member_paths.add_argument("--repo", default=".")
    member_paths.add_argument("--session", required=True)
    member_paths.add_argument("--member", required=True)
    member_paths.add_argument("--paths", required=True, help="JSON object containing literal write_paths")
    member_paths.add_argument("--text", help="when given, must equal the captured decision")
    member_paths.set_defaults(func=lambda args: _minor_module().cmd_record_permit_member_paths(sys.modules[__name__], args))
    outputs = record.add_parser("permit-outputs", help="capture exact v4.15 coordinator output permissions")
    outputs.add_argument("--minor", required=True)
    outputs.add_argument("--repo", default=".")
    outputs.add_argument("--session", required=True)
    outputs.add_argument("--member", required=True)
    outputs.add_argument("--outputs", required=True, help="JSON object containing literal write_paths")
    outputs.add_argument("--text", help="when given, must equal the captured decision")
    outputs.set_defaults(func=lambda args: _minor_module().cmd_record_permit_outputs(sys.modules[__name__], args))
    correction = record.add_parser("correct-ci-read", help="capture the exact declared CI read correction")
    correction.add_argument("--minor", required=True)
    correction.add_argument("--repo", default=".")
    correction.add_argument("--session", required=True)
    correction.add_argument("--member", required=True, help="the declared eligible member")
    correction.add_argument("--text", help="when given, must equal the captured decision")
    correction.set_defaults(func=lambda args: _minor_module().cmd_record_correct_ci_read(sys.modules[__name__], args))
    read_fix = record.add_parser("correct-read", help="release one exact literal read file of one unpublished member through a captured decision")
    read_fix.add_argument("--minor", required=True)
    read_fix.add_argument("--repo", default=".")
    read_fix.add_argument("--session", required=True)
    read_fix.add_argument("--member", required=True)
    read_fix.add_argument("--path", required=True, help="the literal recorded read file")
    read_fix.add_argument("--text", help="when given, must equal the captured decision")
    read_fix.set_defaults(func=lambda args: _minor_module().cmd_record_correct_read(sys.modules[__name__], args))
    withdraw = record.add_parser("withdraw-implementation", help="release one admitted, unstarted member's implementation claims through a captured decision")
    withdraw.add_argument("--minor", required=True)
    withdraw.add_argument("--repo", default=".")
    withdraw.add_argument("--session", required=True)
    withdraw.add_argument("--member", required=True)
    withdraw.add_argument("--text", help="when given, must equal the captured decision")
    withdraw.set_defaults(func=lambda args: _minor_module().cmd_record_withdraw_implementation(sys.modules[__name__], args))
    block = record.add_parser("block")
    block.add_argument("plan", nargs="?")
    _add_minor_scope(block)
    block.add_argument("--member", help="with --minor: the member version the blocker stops")
    block.add_argument("--session")
    block.add_argument("--category", required=True)
    block.add_argument("--evidence", required=True)
    block.add_argument("--approval-class")
    block.add_argument("--item", dest="items", action="append", help="canonical minor#gap item requiring uncovered migration authority; repeatable")
    block.add_argument("--purpose", help="concrete action displayed for the decision")
    block.add_argument("--why", help="why that action is needed, bound into the challenge")
    block.add_argument("--request", default="{}", help="JSON action scope, bound into blocker identity")
    block.set_defaults(func=cmd_record_block)
    handoff = record.add_parser('controller-handoff')
    handoff.add_argument('--minor', required=True)
    handoff.add_argument('--session', required=True)
    handoff.add_argument('--repo', required=True)
    handoff.add_argument('--to', required=True)
    handoff.add_argument('--head', required=True)
    handoff.add_argument('--expected-generation', type=int, required=True)
    handoff.add_argument('--apply', action='store_true')
    handoff.set_defaults(func=lambda args: _minor_module().cmd_record_controller_handoff(sys.modules[__name__], args))
    retire_owner = record.add_parser('retire-owner', help='retire one exact separately approved older minor authority')
    retire_owner.add_argument('--minor', required=True)
    retire_owner.add_argument('--repo', default='.')
    retire_owner.add_argument('--session', required=True)
    retire_owner.add_argument('--repair-scope', required=True)
    retire_owner.add_argument('--record', required=True)
    retire_owner.set_defaults(func=lambda args: _minor_module().cmd_record_retire_owner(sys.modules[__name__], args))
    bind = record.add_parser('bind-probe', help='bind one signed condition-repair probe; never resolves a condition')
    bind.add_argument('--minor', required=True)
    bind.add_argument('--member', required=True)
    bind.add_argument('--repo', default='.')
    bind.add_argument('--session', required=True)
    bind.add_argument('--blocker', type=int, required=True)
    bind.add_argument('--repair-scope', required=True)
    bind.set_defaults(func=lambda args: _minor_module().cmd_record_bind_probe(sys.modules[__name__], args))
    for name, func in (('authorize', cmd_record_authorize), ('adopt-policy', cmd_record_adopt_policy), ('resolve', cmd_record_resolve)):
        operation = record.add_parser(name)
        operation.add_argument('plan', nargs='?')
        _add_minor_scope(operation)
        operation.add_argument('--session', required=True)
        operation.add_argument('--member')
        if name == 'authorize':
            operation.add_argument('--approval-class', required=True)
            operation.add_argument('--request', default='{}', help='JSON fields matching the frozen action scope')
        elif name == 'adopt-policy':
            operation.add_argument('--render', action='store_true', help='review the policy and exact run-bound declaration without adopting or consuming it')
            operation.add_argument('--instruction-file', help='exact genuine user declaration; required unless --render is used')
            operation.add_argument('--policy', required=True)
            operation.add_argument('--host-transcript', help='canonical runtime-owned Codex session log, when old captures omitted mode')
        else:
            operation.add_argument('--blocker', type=int, required=True)
            operation.add_argument('--fingerprint', required=True)
            operation.add_argument('--evidence-file', help='fresh condition-repair receipt; no shell commands are executed')
        operation.set_defaults(func=func)
    implement = record.add_parser("member-implement-start", help="reserve a linked worker and its implementation scopes")
    implement.add_argument("--minor", required=True)
    implement.add_argument("--member", required=True)
    implement.add_argument("--session", required=True)
    implement.add_argument("--repo", default=".", help="the parent minor controller repository")
    implement.add_argument("--worktree", required=True, help="the dedicated canonical linked worktree")
    implement.add_argument("--head", required=True, help="the worker branch base commit")
    implement.add_argument("--claims", required=True, help="JSON depends_on, read_paths and write_paths")
    implement.set_defaults(func=cmd_record_member_implement_start)
    start = record.add_parser(
        "member-start", help="pass the member gate and record the member's start_head (minor runs)"
    )
    start.add_argument("--minor", required=True)
    start.add_argument("--member", required=True, help="the member version, such as v0.5.2")
    start.add_argument("--session", required=True)
    start.add_argument(
        "--head", required=True, help="the new member branch's base; must be the live integration tip"
    )
    start.add_argument("--repo", default=".", help="a path inside the repository")
    start.add_argument("--coordinator-claims", help="JSON publication-only write_paths for coordinator updates")
    start.set_defaults(func=cmd_record_member_start)
    where = record.add_parser("path", help="print the run record's path; exit 1 when none exists")
    where.add_argument("plan", nargs="?")
    _add_minor_scope(where)
    where.set_defaults(func=cmd_record_path)
    retire = record.add_parser(
        "retire", help="move a per-plan record aside so a minor run can hold the only authority"
    )
    retire.add_argument("plan")
    retire.add_argument(
        "--session", help="your session id; another session's live record needs the rendered retire line"
    )
    retire.add_argument("--text", help="when given, must equal the pasted line")
    retire.set_defaults(func=cmd_record_retire)
    rekey = record.add_parser(
        "rekey", help="move an archived plan's record off its removed worktree onto the current key"
    )
    rekey.add_argument("plan", help="the archived plan under docs/archives/")
    rekey.add_argument("--session", required=True, help="the session id the record is bound to")
    rekey.add_argument("--apply", action="store_true", help="move the record; without it, only report")
    rekey.set_defaults(func=cmd_record_rekey)
    return parser


def _add_minor_scope(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--minor", help="a minor scope token such as v0.5 (schema-2 record)")
    parser.add_argument("--repo", default=".", help="with --minor: a path inside the repository")


def cmd_record_rekey(args: argparse.Namespace) -> int:
    """Move one archived plan's record off a removed worktree onto the plan's current key.

    Only the unsigned `repo_root` and `plan` change, so the signature and every approval
    stay as approved. Refused unless exactly one record of this repository and session
    names a former active-tree path of the archived plan, its root no longer exists, and
    it verifies (signature, and the archive-aware plan hash). Dry run unless `--apply`.
    """
    ctx = Context(args.plan, Budget(BUDGET_SECONDS))
    origins = archived_plan_origins(ctx.rel)
    if not origins:
        print("REFUSED: plan-not-archived")
        return EXIT_BLOCKED
    target = ctx.record_paths()[0]
    if any(path.is_file() for path in ctx.record_paths()):
        print("REFUSED: record-present")
        return EXIT_BLOCKED
    runs = _runs_dir()
    candidates: list[tuple[Path, dict]] = []
    for path in sorted(runs.glob("*.json")) if runs.is_dir() else []:
        if path.name.endswith(".gate.json"):
            continue
        record = _read_record_json(ctx, path)
        if (
            isinstance(record, dict)
            and record.get("schema") == SCHEMA
            and record.get("session_id") == args.session
            and str(record.get("repo") or "").lower() == ctx.key_repo.lower()
            and record.get("plan") in origins
        ):
            candidates.append((path, record))
    if len(candidates) != 1:
        print("REFUSED: " + ("record-missing" if not candidates else "record-ambiguous"))
        return EXIT_BLOCKED
    source, record = candidates[0]
    old_root = str(record.get("repo_root") or "")
    if not old_root or old_root == str(ctx.root) or Path(old_root).exists():
        print("REFUSED: record-root-present")
        return EXIT_BLOCKED
    key = _secret(create=False)
    signed = key is not None and hmac.compare_digest(
        str(record.get("approvals_hmac", "")),
        _sign(record, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL),
    )
    if not signed or not ctx.plan_hash_matches(record.get("plan_sha256")):
        print(TAMPERED[0])
        return TAMPERED[1]
    print(f"REKEY {source.name} -> {target.name}")
    print(f"repo_root {old_root} -> {ctx.root}")
    print(f"plan {record.get('plan')} -> {ctx.rel}")
    if not args.apply:
        print("DRY RUN: rerun with --apply to move the record")
        return 0
    moved = dict(record)
    moved["repo_root"] = str(ctx.root)
    moved["plan"] = ctx.rel
    moved.setdefault("rekeys", []).append(
        {"at": _now(), "from_repo_root": old_root, "from_plan": record.get("plan"), "from_key": source.stem}
    )
    _write_record(target, moved)
    if not hmac.compare_digest(str(moved.get("approvals_hmac", "")), _sign(
        moved, key, minor_protocol=MINOR_AMENDMENT_PROTOCOL, execution_protocol=MINOR_EXECUTION_PROTOCOL,
    )):
        target.unlink()
        print(TAMPERED[0])
        return TAMPERED[1]
    source.unlink()
    print("REKEYED")
    return 0


def cmd_record_path(args: argparse.Namespace) -> int:
    if _scoped(args):
        path = _minor_module().minor_record_path(sys.modules[__name__], args)
    else:
        path = Context(args.plan, Budget(BUDGET_SECONDS)).record_path()
    print(path)
    return 0 if path.is_file() else 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except _minor_module().ObservationUnavailable as exc:
        print(f"INCOMPLETE: {exc}")
        if getattr(args, "json", False):
            print(json.dumps({"verdict": f"INCOMPLETE: {exc}", "exit": EXIT_INCOMPLETE,
                              "met": None, "head": None, "members": {},
                              "minor": {str(exc): "cannot-verify"}}, sort_keys=True))
        else:
            print(f"{exc} cannot-verify")
        return EXIT_INCOMPLETE
    except MinorConflict as exc:
        print(f"BLOCKED: {exc}")
        return EXIT_BLOCKED
    except Malformed as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_MALFORMED


if __name__ == "__main__":
    raise SystemExit(main())
